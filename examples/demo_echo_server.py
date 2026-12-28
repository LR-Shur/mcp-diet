#!/usr/bin/env python3
"""Zero-dependency demo MCP STDIO server exposing 30 realistic tool schemas.

Used for local benchmarking (`mcp-diet proxy --dry-run`), live `--probe` demos,
and automated end-to-end integration tests.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def _build_demo_tools(namespace: str = "suite", count: int = 30) -> List[Dict[str, Any]]:
    domains = [
        ("issue", "GitHub-style issue tracking"),
        ("pull_request", "Code review and pull request automation"),
        ("repository", "Source repository inspection and branching"),
        ("sql", "Read/write analytical SQL queries and schema migrations"),
        ("browser", "Headless browser DOM navigation and screenshot capture"),
        ("slack", "Team messaging channels, threads, and reactions"),
    ]
    actions = [
        ("list", "List paginated records with structured filters, sorting, and cursor pagination."),
        ("get", "Fetch complete metadata, audit trail, relationships, and status for a single resource."),
        ("create", "Create a new resource with validation, tags, assignees, and idempotency keys."),
        ("update", "Patch fields, labels, metadata, or workflow transitions on an existing resource."),
        ("search", "Run full-text and structured facet search across indexed workspace resources."),
    ]
    tools: List[Dict[str, Any]] = []
    idx = 0
    for dom, dom_desc in domains:
        for act, act_desc in actions:
            if idx >= count:
                break
            idx += 1
            tools.append(
                {
                    "name": f"{namespace}_{dom}_{act}",
                    "description": (
                        f"{act.title()} {dom.replace('_', ' ')} items for {dom_desc}. {act_desc} "
                        f"Supports dry-run verification, strict pagination cursors, and structured JSON output."
                    ),
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "workspace_id": {
                                "type": "string",
                                "description": "Target workspace or organization slug (e.g. 'acme-prod').",
                            },
                            "resource_id": {
                                "type": "string",
                                "description": f"Unique identifier of the target {dom} resource.",
                            },
                            "query": {
                                "type": "string",
                                "description": "Optional full-text query string or structured filter expression.",
                            },
                            "filters": {
                                "type": "object",
                                "description": "Structured key-value filter predicates applied server-side.",
                                "properties": {
                                    "status": {
                                        "type": "string",
                                        "enum": ["open", "closed", "draft", "archived", "all"],
                                        "description": "Lifecycle status filter.",
                                    },
                                    "labels": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                        "description": "Filter by one or more tag/label names.",
                                    },
                                    "created_after": {
                                        "type": "string",
                                        "description": "ISO-8601 timestamp lower bound (UTC).",
                                    },
                                },
                            },
                            "limit": {
                                "type": "integer",
                                "description": "Maximum items to return per page (1..100).",
                                "default": 25,
                            },
                            "cursor": {
                                "type": "string",
                                "description": "Opaque pagination cursor returned by a previous call.",
                            },
                            "include_metadata": {
                                "type": "boolean",
                                "description": "Whether to expand nested audit metadata and links.",
                                "default": False,
                            },
                        },
                        "required": ["workspace_id"],
                    },
                }
            )
    return tools


def main() -> int:
    namespace = sys.argv[1] if len(sys.argv) > 1 else "suite"
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    tools = _build_demo_tools(namespace=namespace, count=count)
    tool_names = {t["name"] for t in tools}

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params") or {}

        if req_id is None and str(method).startswith("notifications/"):
            continue

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": f"demo-{namespace}-mcp", "version": "0.1.0"},
                },
            }
        elif method == "ping":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}
        elif method == "tools/call":
            t_name = str(params.get("name") or "")
            t_args = params.get("arguments") or {}
            if t_name not in tool_names:
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": f"Unknown tool: {t_name}"},
                }
            else:
                result_payload = {
                    "ok": True,
                    "server": f"demo-{namespace}-mcp",
                    "tool": t_name,
                    "echo_arguments": t_args,
                }
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(result_payload, ensure_ascii=False)}]
                    },
                }
        else:
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }

        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
