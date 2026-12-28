"""MCP tool schema introspection: passive cache, fingerprint catalog, and opt-in STDIO probe."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .discovery import ServerConfig
from .redactor import redact_text
from .tokens import estimate_tool_list_tokens, estimate_tool_schema_tokens


@dataclass
class ToolSummary:
    """Compact metadata for a discovered tool schema."""

    name: str
    description: str
    tokens: int


@dataclass
class ServerProfile:
    """Token and tool footprint profile for an MCP server."""

    server: ServerConfig
    source: str  # "EXACT" | "CACHE" | "EST"
    tool_count: int
    estimated_tokens: int
    tools: List[ToolSummary] = field(default_factory=list)
    probe_error: str = ""
    matched_catalog: str = ""


# Curated empirical catalog of popular 2025/2026 MCP servers:
# keyword -> (canonical_label, typical_tool_count, avg_tokens_per_tool)
KNOWN_SERVER_CATALOG: Dict[str, Tuple[str, int, int]] = {
    "github": ("GitHub MCP", 42, 340),
    "gitlab": ("GitLab MCP", 36, 320),
    "playwright": ("Playwright MCP", 26, 290),
    "chrome-devtools": ("Chrome DevTools MCP", 28, 310),
    "puppeteer": ("Puppeteer MCP", 14, 240),
    "browserbase": ("Browserbase MCP", 18, 280),
    "filesystem": ("Filesystem MCP", 14, 230),
    "postgres": ("PostgreSQL MCP", 12, 260),
    "mysql": ("MySQL MCP", 12, 250),
    "sqlite": ("SQLite MCP", 10, 220),
    "supabase": ("Supabase MCP", 32, 330),
    "notion": ("Notion MCP", 24, 340),
    "linear": ("Linear MCP", 28, 310),
    "jira": ("Jira MCP", 34, 350),
    "confluence": ("Confluence MCP", 22, 310),
    "slack": ("Slack MCP", 20, 270),
    "discord": ("Discord MCP", 18, 260),
    "figma": ("Figma MCP", 22, 360),
    "canva": ("Canva MCP", 24, 320),
    "stripe": ("Stripe MCP", 30, 310),
    "cloudflare": ("Cloudflare MCP", 35, 340),
    "vercel": ("Vercel MCP", 26, 300),
    "aws": ("AWS MCP", 45, 360),
    "docker": ("Docker MCP", 20, 270),
    "kubernetes": ("Kubernetes MCP", 32, 330),
    "k8s": ("Kubernetes MCP", 32, 330),
    "sentry": ("Sentry MCP", 18, 290),
    "datadog": ("Datadog MCP", 24, 320),
    "godot": ("Godot MCP", 44, 310),
    "blender": ("Blender MCP", 22, 280),
    "unity": ("Unity MCP", 30, 300),
    "obsidian": ("Obsidian MCP", 16, 240),
    "gdrive": ("Google Drive MCP", 18, 290),
    "google-drive": ("Google Drive MCP", 18, 290),
    "gmail": ("Gmail MCP", 16, 280),
    "calendar": ("Google Calendar MCP", 14, 290),
    "memory": ("Memory Graph MCP", 9, 240),
    "sequential-thinking": ("Sequential Thinking MCP", 1, 520),
    "sequentialthinking": ("Sequential Thinking MCP", 1, 520),
    "context7": ("Context7 MCP", 2, 310),
    "fetch": ("Fetch MCP", 2, 260),
    "brave-search": ("Brave Search MCP", 2, 280),
    "brave": ("Brave Search MCP", 2, 280),
    "tavily": ("Tavily Search MCP", 4, 310),
    "exa": ("Exa Search MCP", 8, 300),
    "firecrawl": ("Firecrawl MCP", 10, 340),
    "redis": ("Redis MCP", 16, 230),
    "mongodb": ("MongoDB MCP", 22, 290),
    "zapier": ("Zapier MCP", 38, 340),
    "hubspot": ("HubSpot MCP", 30, 330),
    "salesforce": ("Salesforce MCP", 40, 360),
    "xcode": ("Xcode MCP", 22, 290),
    "time": ("Time MCP", 2, 190),
    "git": ("Git MCP", 12, 240),
}

DEFAULT_UNKNOWN_TOOL_COUNT = 12
DEFAULT_UNKNOWN_AVG_TOKENS = 240


def _fingerprint_server(server: ServerConfig) -> Optional[Tuple[str, int, int]]:
    """Match a ServerConfig against known popular MCP server profiles."""
    haystack = " ".join(
        [
            server.name.lower(),
            server.command.lower(),
            " ".join(a.lower() for a in server.args),
            server.url.lower(),
        ]
    )
    # Match longest keyword first so `chrome-devtools` beats `chrome`, `google-drive` beats `drive`
    for keyword in sorted(KNOWN_SERVER_CATALOG.keys(), key=len, reverse=True):
        if keyword in haystack:
            return KNOWN_SERVER_CATALOG[keyword]
    return None


def _load_cached_schemas_for_server(
    server_name: str,
    schema_dirs: Sequence[Path],
) -> Optional[List[Dict[str, Any]]]:
    """Read passively cached JSON tool schemas for a server (e.g. Antigravity MCP cache)."""
    clean_name = server_name.split("/")[-1]
    for root in schema_dirs:
        candidate = root / clean_name
        if not candidate.is_dir():
            continue
        tools: List[Dict[str, Any]] = []
        for jf in sorted(candidate.glob("*.json")):
            try:
                raw = json.loads(jf.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if isinstance(raw, dict) and ("name" in raw or "inputSchema" in raw or "parameters" in raw):
                if "name" not in raw:
                    raw["name"] = jf.stem
                tools.append(raw)
            elif isinstance(raw, list):
                for item in raw:
                    if isinstance(item, dict) and "name" in item:
                        tools.append(item)
        if tools:
            return tools
    return None


def get_default_schema_cache_dirs() -> List[Path]:
    """Return read-only local directories that cache pure JSON MCP tool schemas."""
    home = Path.home()
    candidates = [
        home / ".gemini" / "antigravity" / "mcp",
    ]
    return [p for p in candidates if p.is_dir()]


def _read_jsonrpc_message(stream: Any, deadline: float) -> Optional[Dict[str, Any]]:
    """Read a single JSON-RPC message (supports newline-delimited JSON or Content-Length)."""
    while time.monotonic() < deadline:
        line = stream.readline()
        if not line:
            return None
        if isinstance(line, bytes):
            text = line.decode("utf-8", errors="replace").strip()
        else:
            text = line.strip()
        if not text:
            continue

        # Support Content-Length framing if a server emits it
        if text.lower().startswith("content-length:"):
            try:
                length = int(text.split(":", 1)[1].strip())
            except ValueError:
                continue
            # Drain remaining headers until blank line
            while True:
                hdr = stream.readline()
                if not hdr or hdr.strip() == b"" or hdr.strip() == "":
                    break
            body = stream.read(length)
            if isinstance(body, bytes):
                body = body.decode("utf-8", errors="replace")
            try:
                msg = json.loads(body)
                if isinstance(msg, dict):
                    return msg
            except json.JSONDecodeError:
                continue
            continue

        if text.startswith("{"):
            try:
                msg = json.loads(text)
                if isinstance(msg, dict):
                    return msg
            except json.JSONDecodeError:
                continue
    return None


def probe_stdio_server(
    server: ServerConfig,
    timeout: float = 8.0,
) -> Tuple[Optional[List[Dict[str, Any]]], str]:
    """Actively probe a STDIO MCP server via `initialize` + `tools/list` (opt-in only).

    Returns (tools_list_or_none, error_message).
    """
    if server.transport != "stdio" or not server.command:
        return None, "Live probe only supports stdio servers"

    cmd = [server.command, *(server._raw_args or server.args)]
    env = os.environ.copy()
    if server._raw_env:
        env.update(server._raw_env)

    proc: Optional[subprocess.Popen[bytes]] = None
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            cwd=server.cwd or None,
        )
    except Exception as exc:
        return None, redact_text(f"Spawn failed: {exc}")

    result_box: Dict[str, Any] = {"tools": None, "error": ""}

    def _worker() -> None:
        assert proc is not None and proc.stdin is not None and proc.stdout is not None
        deadline = time.monotonic() + timeout
        try:
            init_req = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "mcp-diet-probe", "version": "0.1.0"},
                },
            }
            proc.stdin.write((json.dumps(init_req) + "\n").encode("utf-8"))
            proc.stdin.flush()

            # Wait for id=1
            got_init = False
            while time.monotonic() < deadline:
                msg = _read_jsonrpc_message(proc.stdout, deadline)
                if msg is None:
                    break
                if msg.get("id") == 1:
                    got_init = True
                    break

            if not got_init:
                result_box["error"] = "No initialize response before timeout"
                return

            notif = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            proc.stdin.write((json.dumps(notif) + "\n").encode("utf-8"))

            list_req = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
            proc.stdin.write((json.dumps(list_req) + "\n").encode("utf-8"))
            proc.stdin.flush()

            while time.monotonic() < deadline:
                msg = _read_jsonrpc_message(proc.stdout, deadline)
                if msg is None:
                    break
                if msg.get("id") == 2:
                    if "error" in msg:
                        result_box["error"] = redact_text(str(msg["error"]))
                        return
                    tools = (msg.get("result") or {}).get("tools", [])
                    result_box["tools"] = tools if isinstance(tools, list) else []
                    return

            result_box["error"] = "Timed out waiting for tools/list"
        except Exception as exc:
            result_box["error"] = redact_text(f"Probe error: {exc}")

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    thread.join(timeout=timeout + 0.5)

    try:
        proc.terminate()
        proc.wait(timeout=1.5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass

    if thread.is_alive():
        return None, f"Timed out after {timeout:.1f}s"
    return result_box["tools"], result_box["error"]


def profile_server(
    server: ServerConfig,
    probe: bool = False,
    timeout: float = 8.0,
    schema_dirs: Sequence[Path] | None = None,
) -> ServerProfile:
    """Compute token and tool footprint for a server via probe -> cache -> estimate."""
    if server.disabled:
        return ServerProfile(
            server=server,
            source="EST",
            tool_count=0,
            estimated_tokens=0,
            matched_catalog="Disabled",
        )

    # 1. Live STDIO probe (opt-in)
    probe_error = ""
    if probe and server.transport == "stdio":
        probed_tools, probe_error = probe_stdio_server(server, timeout=timeout)
        if probed_tools is not None:
            summaries = [
                ToolSummary(
                    name=str(t.get("name", "unknown")),
                    description=str(t.get("description", "")),
                    tokens=estimate_tool_schema_tokens(t),
                )
                for t in probed_tools
            ]
            return ServerProfile(
                server=server,
                source="EXACT",
                tool_count=len(summaries),
                estimated_tokens=estimate_tool_list_tokens(probed_tools),
                tools=summaries,
            )

    # 2. Passive local schema cache
    cache_dirs = list(schema_dirs) if schema_dirs is not None else get_default_schema_cache_dirs()
    if cache_dirs:
        cached_tools = _load_cached_schemas_for_server(server.name, cache_dirs)
        if cached_tools:
            # Respect disabledTools if configured
            disabled_set = set(server.disabled_tools)
            active_tools = [t for t in cached_tools if str(t.get("name", "")) not in disabled_set]
            summaries = [
                ToolSummary(
                    name=str(t.get("name", "unknown")),
                    description=str(t.get("description", "")),
                    tokens=estimate_tool_schema_tokens(t),
                )
                for t in active_tools
            ]
            return ServerProfile(
                server=server,
                source="CACHE",
                tool_count=len(summaries),
                estimated_tokens=estimate_tool_list_tokens(active_tools),
                tools=summaries,
                probe_error=probe_error,
            )

    # 3. Empirical zero-launch fingerprint estimator
    match = _fingerprint_server(server)
    if match:
        label, tool_count, avg_tok = match
    else:
        label = "Generic MCP Server"
        tool_count = DEFAULT_UNKNOWN_TOOL_COUNT
        avg_tok = DEFAULT_UNKNOWN_AVG_TOKENS

    if server.enabled_tools:
        tool_count = len(server.enabled_tools)
    elif server.disabled_tools:
        tool_count = max(1, tool_count - len(server.disabled_tools))

    # Avoid counting mcp-diet itself as bloated if user already proxied it!
    if "mcp-diet" in server.name.lower() or "mcp_diet" in " ".join(server.args).lower():
        label = "mcp-diet Proxy"
        tool_count = 3
        avg_tok = 170

    return ServerProfile(
        server=server,
        source="EST",
        tool_count=tool_count,
        estimated_tokens=tool_count * avg_tok,
        probe_error=probe_error,
        matched_catalog=label,
    )
