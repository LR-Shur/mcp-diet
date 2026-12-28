"""Production-ready MCP STDIO Aggregator & Slimming Proxy (JSON-RPC 2.0 over stdio).

Collapses dozens or hundreds of downstream MCP tools into 3 lightweight meta-tools:
  1. `search_tools`  — BM25/keyword search across all downstream servers & tools
  2. `describe_tool` — On-demand exact JSON schema fetch for 1..5 specific tools
  3. `call_tool`     — Transparent forwarding of tool invocations to downstream servers

Result: Shrinks cold-start MCP context from 20,000–60,000+ tokens down to ~500–1,500 tokens!
"""

from __future__ import annotations

import atexit
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Dict, List, Mapping, Optional, Sequence, Tuple

from . import __version__
from .discovery import ServerConfig
from .redactor import redact_text
from .tokens import (
    PROXY_META_TOOL_SCHEMAS,
    calculate_diet_projection,
    estimate_tool_list_tokens,
    estimate_tool_schema_tokens,
    format_tokens,
)

SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")

PROXY_INSTRUCTIONS = (
    "You are connected through mcp-diet proxy, which collapses all downstream MCP tools into 3 meta-tools "
    "to save context tokens. Workflow: (1) call `search_tools` with a brief query (or empty query for server overview) "
    "to find relevant tools; (2) call `describe_tool` for the chosen `server::tool_name` to inspect its exact inputSchema; "
    "(3) call `call_tool` with `tool` and `arguments` to execute it."
)

_WORD_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)


def _tokenize_search(text: str) -> List[str]:
    """Split camelCase, snake_case, and prose into lowercase searchable tokens."""
    # Split camelCase before lowercasing
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", text or "")
    return [tok.lower() for tok in _WORD_RE.findall(spaced)]


def _read_framed_jsonrpc(stream: BinaryIO) -> Tuple[Optional[Dict[str, Any]], str]:
    """Read one JSON-RPC message from a binary stream.

    Returns `(message_dict_or_none, framing)` where framing is `'jsonl'` or `'lsp'`.
    """
    while True:
        raw_line = stream.readline()
        if not raw_line:
            return None, "jsonl"

        stripped = raw_line.strip()
        if not stripped:
            continue

        # Handle Content-Length framing (LSP-style) if client uses it
        if stripped.lower().startswith(b"content-length:"):
            try:
                content_len = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                continue
            while True:
                hdr = stream.readline()
                if not hdr or hdr.strip() == b"":
                    break
            body = stream.read(content_len)
            if not body:
                return None, "lsp"
            try:
                msg = json.loads(body.decode("utf-8", errors="replace"))
                if isinstance(msg, dict):
                    return msg, "lsp"
            except json.JSONDecodeError:
                continue
            continue

        # Standard MCP STDIO: newline-delimited JSON
        if stripped.startswith(b"{"):
            try:
                msg = json.loads(stripped.decode("utf-8", errors="replace"))
                if isinstance(msg, dict):
                    return msg, "jsonl"
            except json.JSONDecodeError:
                continue


def _write_framed_jsonrpc(stream: BinaryIO, payload: Mapping[str, Any], framing: str = "jsonl") -> None:
    """Write one JSON-RPC message using either newline-delimited JSON or Content-Length framing."""
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if framing == "lsp":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        stream.write(header + encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


@dataclass
class IndexedTool:
    """One downstream MCP tool indexed for fast search & on-demand lookup."""

    server_name: str
    tool_name: str
    qualified_name: str
    description: str
    input_schema: Dict[str, Any]
    schema_tokens: int
    required_params: List[str] = field(default_factory=list)
    param_names: List[str] = field(default_factory=list)
    search_tokens: List[str] = field(default_factory=list)


class DownstreamClient:
    """Persistent thread-safe JSON-RPC 2.0 STDIO connection to one downstream MCP server."""

    def __init__(self, server: ServerConfig, timeout: float = 25.0) -> None:
        self.server = server
        self.timeout = timeout
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._lock = threading.RLock()
        self._next_id = 1
        self._initialized = False
        self.tools: List[Dict[str, Any]] = []
        self.last_error: str = ""

    def _log(self, msg: str) -> None:
        sys.stderr.write(f"[mcp-diet:{self.server.name}] {redact_text(msg)}\n")
        sys.stderr.flush()

    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self) -> List[Dict[str, Any]]:
        """Spawn the downstream STDIO server, initialize MCP, and cache `tools/list`."""
        with self._lock:
            if self.is_alive() and self._initialized:
                return self.tools

            self.close()
            if self.server.transport != "stdio" or not self.server.command:
                self.last_error = "Only stdio downstream servers are supported by stdio proxy"
                return []

            cmd = [self.server.command, *(self.server._raw_args or self.server.args)]
            env = os.environ.copy()
            # Raw env stays strictly in-memory for child process execution; NEVER logged!
            if self.server._raw_env:
                env.update(self.server._raw_env)

            try:
                self._proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    cwd=self.server.cwd or None,
                )
            except Exception as exc:
                self.last_error = redact_text(f"Failed to start server: {exc}")
                self._log(self.last_error)
                return []

            # Drain downstream stderr in background so pipe buffer never deadlocks
            threading.Thread(target=self._drain_stderr, args=(self._proc,), daemon=True).start()

            try:
                self._send_request(
                    "initialize",
                    {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "mcp-diet-proxy", "version": __version__},
                    },
                )
                self._send_notification("notifications/initialized", {})
                tools_result = self._send_request("tools/list", {})
                raw_tools = (tools_result or {}).get("tools", [])
                if not isinstance(raw_tools, list):
                    raw_tools = []
                disabled = set(self.server.disabled_tools)
                self.tools = [
                    t for t in raw_tools if isinstance(t, dict) and str(t.get("name", "")) not in disabled
                ]
                self._initialized = True
                self.last_error = ""
                return self.tools
            except Exception as exc:
                self.last_error = redact_text(str(exc))
                self._log(f"Handshake failed: {self.last_error}")
                self.close()
                return []

    def _drain_stderr(self, proc: subprocess.Popen[bytes]) -> None:
        if proc.stderr is None:
            return
        try:
            for _ in proc.stderr:
                pass
        except Exception:
            pass

    def _send_notification(self, method: str, params: Optional[Dict[str, Any]] = None) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        msg: Dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params:
            msg["params"] = params
        _write_framed_jsonrpc(self._proc.stdin, msg, framing="jsonl")

    def _send_request(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None
        req_id = self._next_id
        self._next_id += 1
        req = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params,
        }
        _write_framed_jsonrpc(self._proc.stdin, req, framing="jsonl")

        box: Dict[str, Any] = {"msg": None, "err": None}

        def _reader() -> None:
            assert self._proc is not None and self._proc.stdout is not None
            try:
                while True:
                    msg, _ = _read_framed_jsonrpc(self._proc.stdout)
                    if msg is None:
                        box["err"] = RuntimeError("Downstream server closed stdout unexpectedly")
                        return
                    if msg.get("id") == req_id:
                        box["msg"] = msg
                        return
            except Exception as exc:
                box["err"] = exc

        reader_thread = threading.Thread(target=_reader, daemon=True)
        reader_thread.start()
        reader_thread.join(timeout=self.timeout)
        if reader_thread.is_alive():
            raise TimeoutError(f"Downstream request `{method}` timed out after {self.timeout:.1f}s")
        if box["err"] is not None:
            raise box["err"]

        resp = box["msg"]
        if not isinstance(resp, dict):
            raise RuntimeError("Invalid JSON-RPC response from downstream server")
        if "error" in resp and resp["error"] is not None:
            err = resp["error"]
            raise RuntimeError(redact_text(f"Downstream error: {err}"))
        result = resp.get("result")
        return result if isinstance(result, dict) else {"value": result}

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Forward a `tools/call` invocation to this downstream MCP server."""
        with self._lock:
            if not self.is_alive() or not self._initialized:
                self.start()
            if not self.is_alive():
                raise RuntimeError(
                    self.last_error or f"Downstream server `{self.server.name}` is unavailable"
                )
            return self._send_request(
                "tools/call",
                {"name": tool_name, "arguments": arguments or {}},
            )

    def close(self) -> None:
        """Terminate child process cleanly."""
        with self._lock:
            proc = self._proc
            self._proc = None
            self._initialized = False
            if proc is None:
                return
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


class McpDietProxy:
    """MCP STDIO aggregator exposing only `search_tools`, `describe_tool`, and `call_tool`."""

    def __init__(
        self,
        servers: Sequence[ServerConfig],
        timeout: float = 25.0,
    ) -> None:
        self.timeout = timeout
        self.clients: Dict[str, DownstreamClient] = {}
        for srv in servers:
            if srv.disabled or srv.transport != "stdio" or not srv.command:
                continue
            # Avoid infinite recursion if user's config already includes mcp-diet proxy
            if "mcp-diet" in srv.name.lower() or "mcp_diet" in " ".join(srv.args).lower():
                continue
            # Ensure unique server names across multiple config files
            key = srv.name
            idx = 2
            while key in self.clients:
                key = f"{srv.name}_{idx}"
                idx += 1
            self.clients[key] = DownstreamClient(srv, timeout=timeout)

        self._catalog_lock = threading.RLock()
        self._catalog_ready = False
        self._indexed_tools: List[IndexedTool] = []
        self._by_qualified: Dict[str, IndexedTool] = {}
        self._by_short: Dict[str, List[IndexedTool]] = {}
        self._raw_schema_tokens: int = 0
        self._doc_freq: Dict[str, int] = {}

        atexit.register(self.shutdown)

    def warm_catalog(self) -> Dict[str, Any]:
        """Connect all downstream servers in parallel and build the searchable tool index."""
        with self._catalog_lock:
            if self._catalog_ready:
                return self.get_stats()

            if self.clients:
                workers = min(8, len(self.clients))
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = {name: pool.submit(client.start) for name, client in self.clients.items()}
                    for name, fut in futures.items():
                        try:
                            fut.result(timeout=self.timeout + 2.0)
                        except Exception:
                            pass

            self._rebuild_index_locked()
            self._catalog_ready = True
            return self.get_stats()

    def _rebuild_index_locked(self) -> None:
        self._indexed_tools.clear()
        self._by_qualified.clear()
        self._by_short.clear()
        self._doc_freq.clear()
        all_raw_tools: List[Dict[str, Any]] = []

        for srv_name, client in self.clients.items():
            for raw in client.tools:
                all_raw_tools.append(raw)
                t_name = str(raw.get("name", ""))
                desc = str(raw.get("description", ""))
                schema = raw.get("inputSchema") or raw.get("parameters") or {"type": "object", "properties": {}}
                if not isinstance(schema, dict):
                    schema = {"type": "object", "properties": {}}
                props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
                req = schema.get("required") if isinstance(schema.get("required"), list) else []
                param_names = [str(k) for k in props.keys()]
                required_params = [str(k) for k in req]

                qualified = f"{srv_name}::{t_name}"
                toks = _tokenize_search(f"{srv_name} {t_name} {desc} {' '.join(param_names)}")
                item = IndexedTool(
                    server_name=srv_name,
                    tool_name=t_name,
                    qualified_name=qualified,
                    description=desc,
                    input_schema=schema,
                    schema_tokens=estimate_tool_schema_tokens(raw),
                    required_params=required_params,
                    param_names=param_names,
                    search_tokens=toks,
                )
                self._indexed_tools.append(item)
                self._by_qualified[qualified] = item
                self._by_short.setdefault(t_name, []).append(item)
                for unique_tok in set(toks):
                    self._doc_freq[unique_tok] = self._doc_freq.get(unique_tok, 0) + 1

        self._raw_schema_tokens = estimate_tool_list_tokens(all_raw_tools)

    def get_stats(self) -> Dict[str, Any]:
        """Return exact measured token compression metrics for the proxied stack."""
        raw_tools = len(self._indexed_tools)
        proj = calculate_diet_projection(self._raw_schema_tokens, raw_tools)
        return {
            "servers_configured": len(self.clients),
            "servers_connected": sum(1 for c in self.clients.values() if c.is_alive()),
            "raw_tools": raw_tools,
            "proxy_tools": 3,
            "raw_tokens": self._raw_schema_tokens,
            "proxy_meta_tokens": proj.meta_tool_tokens,
            "saved_tokens": proj.cold_start_saved_tokens,
            "saved_pct": proj.cold_start_saved_pct,
        }

    def _resolve_tool(self, identifier: str) -> Tuple[Optional[IndexedTool], Optional[str]]:
        """Resolve `server::tool` or unique `tool` name."""
        key = (identifier or "").strip()
        if not key:
            return None, "Missing required `tool` name."
        if key in self._by_qualified:
            return self._by_qualified[key], None
        matches = self._by_short.get(key, [])
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            options = ", ".join(m.qualified_name for m in matches)
            return None, f"Ambiguous tool `{key}`. Specify one of: {options}"
        return None, f"Tool `{key}` not found. Call `search_tools` to discover valid tool names."

    def handle_search_tools(self, args: Mapping[str, Any]) -> Dict[str, Any]:
        """Execute meta-tool #1: `search_tools`."""
        self.warm_catalog()
        query = str(args.get("query") or "").strip()
        server_filter = str(args.get("server") or "").strip().lower()
        try:
            limit = int(args.get("limit", 8))
        except (TypeError, ValueError):
            limit = 8
        limit = max(1, min(25, limit))

        pool = [
            t
            for t in self._indexed_tools
            if not server_filter or server_filter in t.server_name.lower()
        ]

        stats = self.get_stats()

        if not query:
            # Return compact server directory + sample tools
            by_srv: Dict[str, List[IndexedTool]] = {}
            for t in pool:
                by_srv.setdefault(t.server_name, []).append(t)
            overview = []
            for sname, items in sorted(by_srv.items()):
                overview.append(
                    {
                        "server": sname,
                        "tool_count": len(items),
                        "sample_tools": [i.qualified_name for i in items[:5]],
                    }
                )
            failed = {
                name: c.last_error for name, c in self.clients.items() if not c.is_alive() and c.last_error
            }
            payload: Dict[str, Any] = {
                "summary": (
                    f"{stats['raw_tools']} tools across {stats['servers_connected']} servers "
                    f"(diet: {format_tokens(stats['raw_tokens'])} -> {format_tokens(stats['proxy_meta_tokens'])} cold-start tokens, "
                    f"-{stats['saved_pct']:.1f}%)"
                ),
                "servers": overview,
                "hint": "Call search_tools(query='...') to search, then describe_tool(tool='server::name').",
            }
            if failed:
                payload["unavailable_servers"] = failed
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}

        q_tokens = _tokenize_search(query)
        q_lower = query.lower()
        n_docs = max(1, len(self._indexed_tools))

        scored: List[Tuple[float, IndexedTool]] = []
        for tool in pool:
            score = 0.0
            name_l = tool.tool_name.lower()
            qual_l = tool.qualified_name.lower()
            desc_l = tool.description.lower()

            if q_lower == name_l or q_lower == qual_l:
                score += 25.0
            elif q_lower in name_l:
                score += 12.0
            elif q_lower in desc_l:
                score += 5.0

            doc_tok_set = set(tool.search_tokens)
            name_tok_set = set(_tokenize_search(f"{tool.server_name} {tool.tool_name}"))
            for qt in q_tokens:
                idf = math.log(1.0 + n_docs / (1.0 + self._doc_freq.get(qt, 0)))
                if qt in name_tok_set:
                    score += 4.5 * idf
                elif qt in doc_tok_set:
                    score += 2.0 * idf
                elif any(qt in dt for dt in name_tok_set):
                    score += 2.5 * idf
                elif any(qt in dt for dt in doc_tok_set):
                    score += 0.9 * idf

            if score > 0:
                scored.append((score, tool))

        scored.sort(key=lambda pair: (-pair[0], pair[1].qualified_name))
        hits = []
        for sc, tool in scored[:limit]:
            first_line = (tool.description.strip().splitlines() or [""])[0]
            summary = first_line if len(first_line) <= 120 else first_line[:117] + "..."
            hits.append(
                {
                    "tool": tool.qualified_name,
                    "summary": summary,
                    "required": tool.required_params,
                    "params": tool.param_names[:8],
                    "score": round(sc, 2),
                }
            )

        out = {
            "query": query,
            "matches": hits,
            "total_matches": len(scored),
            "hint": "Call describe_tool(tool='server::tool_name') to load full schema before call_tool.",
        }
        return {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}]}

    def handle_describe_tool(self, args: Mapping[str, Any]) -> Dict[str, Any]:
        """Execute meta-tool #2: `describe_tool` (on-demand schema loading)."""
        self.warm_catalog()
        requested: List[str] = []
        if args.get("tool"):
            requested.append(str(args["tool"]))
        if isinstance(args.get("tools"), list):
            requested.extend(str(t) for t in args["tools"][:5])

        if not requested:
            return {
                "isError": True,
                "content": [{"type": "text", "text": "Provide `tool` or `tools` (1..5 names from search_tools)."}],
            }

        results: List[Dict[str, Any]] = []
        errors: List[str] = []
        for ident in requested[:5]:
            found, err = self._resolve_tool(ident)
            if err or found is None:
                errors.append(err or f"Unknown tool: {ident}")
                continue
            results.append(
                {
                    "tool": found.qualified_name,
                    "server": found.server_name,
                    "name": found.tool_name,
                    "description": found.description,
                    "inputSchema": found.input_schema,
                }
            )

        payload: Dict[str, Any] = {"tools": results}
        if errors:
            payload["errors"] = errors
        return {
            "isError": bool(errors and not results),
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        }

    def handle_call_tool(self, args: Mapping[str, Any]) -> Dict[str, Any]:
        """Execute meta-tool #3: `call_tool` (live downstream forwarding)."""
        self.warm_catalog()
        ident = str(args.get("tool") or "").strip()
        tool_args = args.get("arguments")
        if tool_args is None:
            tool_args = {}
        if not isinstance(tool_args, dict):
            return {
                "isError": True,
                "content": [{"type": "text", "text": "`arguments` must be a JSON object."}],
            }

        found, err = self._resolve_tool(ident)
        if err or found is None:
            return {"isError": True, "content": [{"type": "text", "text": err or "Tool not found."}]}

        client = self.clients.get(found.server_name)
        if client is None:
            return {
                "isError": True,
                "content": [{"type": "text", "text": f"Server `{found.server_name}` is not configured."}],
            }

        try:
            return client.call_tool(found.tool_name, tool_args)
        except Exception as exc:
            return {
                "isError": True,
                "content": [{"type": "text", "text": redact_text(f"call_tool failed: {exc}")}],
            }

    def handle_jsonrpc_request(self, msg: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
        """Process a single incoming MCP JSON-RPC 2.0 request/notification."""
        method = str(msg.get("method") or "")
        req_id = msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), Mapping) else {}

        # Notifications have no `id` and expect no reply
        if req_id is None and method.startswith("notifications/"):
            return None

        def _ok(result: Any) -> Dict[str, Any]:
            return {"jsonrpc": "2.0", "id": req_id, "result": result}

        def _err(code: int, message: str) -> Dict[str, Any]:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": redact_text(message)}}

        if method == "initialize":
            client_proto = str(params.get("protocolVersion") or "2024-11-05")
            negotiated = client_proto if client_proto in SUPPORTED_PROTOCOL_VERSIONS else "2024-11-05"
            return _ok(
                {
                    "protocolVersion": negotiated,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "mcp-diet-proxy", "version": __version__},
                    "instructions": PROXY_INSTRUCTIONS,
                }
            )

        if method == "ping":
            return _ok({})

        if method == "tools/list":
            # Always respond instantly with ONLY the 3 compact meta-tools!
            return _ok({"tools": PROXY_META_TOOL_SCHEMAS})

        if method == "resources/list":
            return _ok({"resources": []})

        if method == "prompts/list":
            return _ok({"prompts": []})

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") if isinstance(params.get("arguments"), Mapping) else {}
            if tool_name == "search_tools":
                return _ok(self.handle_search_tools(tool_args))
            if tool_name == "describe_tool":
                return _ok(self.handle_describe_tool(tool_args))
            if tool_name == "call_tool":
                return _ok(self.handle_call_tool(tool_args))
            return _err(-32602, f"Unknown meta-tool `{tool_name}`. Expected search_tools, describe_tool, or call_tool.")

        if req_id is None:
            return None
        return _err(-32601, f"Method not found: {method}")

    def serve_stdio(
        self,
        stdin: Optional[BinaryIO] = None,
        stdout: Optional[BinaryIO] = None,
        eager_warm: bool = False,
    ) -> int:
        """Run the MCP STDIO JSON-RPC 2.0 event loop until EOF."""
        in_stream = stdin or sys.stdin.buffer
        out_stream = stdout or sys.stdout.buffer

        if eager_warm:
            threading.Thread(target=self.warm_catalog, daemon=True).start()

        try:
            while True:
                msg, framing = _read_framed_jsonrpc(in_stream)
                if msg is None:
                    break
                response = self.handle_jsonrpc_request(msg)
                if response is not None:
                    _write_framed_jsonrpc(out_stream, response, framing=framing)
        except KeyboardInterrupt:
            pass
        finally:
            self.shutdown()
        return 0

    def shutdown(self) -> None:
        """Shut down all downstream MCP server subprocesses."""
        for client in self.clients.values():
            try:
                client.close()
            except Exception:
                pass
