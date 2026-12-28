"""Zero-dependency BPE-calibrated token estimator for MCP tool schemas."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

# Splits into: CJK chars, camelCase/word pieces, numbers, whitespace, punctuation runs
_TOKEN_CHUNK_RE = re.compile(
    r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]"
    r"|[A-Z]?[a-z]+"
    r"|[A-Z]+(?=[A-Z][a-z]|\b)"
    r"|[0-9]{1,3}"
    r"|[^\s\w]{1,2}"
    r"|\s+",
    re.UNICODE,
)

# Typical per-tool framing overhead added by LLM tool-calling wire formats
TOOL_WRAPPER_OVERHEAD_TOKENS = 18

# Default LLM context window for percentage calculations (200k = Claude / Codex era)
DEFAULT_CONTEXT_WINDOW = 200_000


def estimate_text_tokens(text: str) -> int:
    """Estimate LLM BPE token count (calibrated to cl100k/o200k/Claude) with zero deps."""
    if not text:
        return 0

    total = 0.0
    for match in _TOKEN_CHUNK_RE.finditer(text):
        piece = match.group(0)
        ch = piece[0]
        code = ord(ch)

        # CJK characters typically map to ~1.5 tokens in English-centric BPEs
        if 0x4E00 <= code <= 0x9FFF or 0x3040 <= code <= 0x30FF or 0xAC00 <= code <= 0xD7AF:
            total += 1.5
        elif piece.isspace():
            # Single spaces usually merge into the following word token
            if len(piece) > 1 or "\n" in piece:
                total += max(0.5, len(piece) / 4.0)
        elif piece.isalnum():
            # Short common words/identifiers are 1 token; long identifiers split every ~6 chars
            if len(piece) <= 7:
                total += 1.0
            else:
                total += math.ceil(len(piece) / 5.5)
        else:
            # JSON punctuation runs like `{"`, `":`, `},` average ~0.75-1.0 tokens
            total += 0.85

    # Floor sanity bound: very dense strings rarely beat 1 token per 4.5 chars
    char_floor = len(text) / 4.5
    return max(1, int(round(max(total, char_floor))))


def estimate_json_tokens(obj: Any) -> int:
    """Estimate tokens for an arbitrary JSON-serializable object."""
    try:
        serialized = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        serialized = str(obj)
    return estimate_text_tokens(serialized)


def estimate_tool_schema_tokens(tool: Mapping[str, Any]) -> int:
    """Estimate exact cold-start prompt tokens for a single MCP tool definition."""
    # Only count fields actually injected into LLM tool definitions
    payload = {
        "name": tool.get("name", ""),
        "description": tool.get("description", ""),
        "inputSchema": tool.get("inputSchema", tool.get("parameters", {})),
    }
    return estimate_json_tokens(payload) + TOOL_WRAPPER_OVERHEAD_TOKENS


def estimate_tool_list_tokens(tools: Sequence[Mapping[str, Any]]) -> int:
    """Estimate total cold-start context tokens for a list of MCP tool schemas."""
    if not tools:
        return 0
    return sum(estimate_tool_schema_tokens(t) for t in tools)


@dataclass(frozen=True)
class DietProjection:
    """Comparison between raw MCP context usage and mcp-diet proxy usage."""

    raw_tokens: int
    raw_tools: int
    meta_tool_tokens: int
    active_working_tokens: int
    proxy_tools: int
    cold_start_saved_tokens: int
    cold_start_saved_pct: float
    working_saved_tokens: int
    working_saved_pct: float
    context_window: int
    raw_context_pct: float
    diet_context_pct: float


# Compact canonical schemas of the 3 mcp-diet proxy meta-tools (kept in sync with proxy.py)
PROXY_META_TOOL_SCHEMAS = [
    {
        "name": "search_tools",
        "description": (
            "Search available downstream MCP tools across all proxied servers by keyword, "
            "capability, or server name. Returns concise matches without loading full schemas."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search keywords (e.g. 'github issue', 'sql query'). Leave empty to list servers.",
                },
                "server": {
                    "type": "string",
                    "description": "Optional downstream server name filter.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results to return (default 8, max 25).",
                    "default": 8,
                },
            },
        },
    },
    {
        "name": "describe_tool",
        "description": (
            "Fetch the exact inputSchema and full documentation for one or more tools "
            "found via search_tools before invoking call_tool."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool": {
                    "type": "string",
                    "description": "Tool identifier in 'server::tool_name' or unique 'tool_name' form.",
                },
                "tools": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional batch of up to 5 tool identifiers to inspect at once.",
                },
            },
        },
    },
    {
        "name": "call_tool",
        "description": (
            "Invoke any downstream MCP tool by name with validated JSON arguments and return its result."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool": {
                    "type": "string",
                    "description": "Tool identifier in 'server::tool_name' or unique 'tool_name' form.",
                },
                "arguments": {
                    "type": "object",
                    "description": "JSON object matching the tool's inputSchema.",
                    "default": {},
                },
            },
            "required": ["tool"],
        },
    },
]

# Base proxy instructions (~140 tokens) + 3 meta-tool schemas (~340 tokens) ≈ 480 cold-start tokens
PROXY_INSTRUCTIONS_OVERHEAD = 140


def get_proxy_meta_tokens() -> int:
    """Exact token footprint of mcp-diet proxy's 3 meta-tools + compact instructions."""
    return estimate_tool_list_tokens(PROXY_META_TOOL_SCHEMAS) + PROXY_INSTRUCTIONS_OVERHEAD


def calculate_diet_projection(
    raw_tokens: int,
    raw_tools: int,
    context_window: int = DEFAULT_CONTEXT_WINDOW,
) -> DietProjection:
    """Compute realistic cold-start & active-turn token savings via mcp-diet proxy."""
    meta_tokens = get_proxy_meta_tokens()
    # Realistic working set: 3 meta-tools + ~2 on-demand described tool schemas (~450 tokens each)
    avg_tool_tokens = (raw_tokens / raw_tools) if raw_tools > 0 else 280
    on_demand_budget = int(min(1000, max(350, avg_tool_tokens * 2)))
    active_working = meta_tokens + (on_demand_budget if raw_tools > 3 else 0)

    # Never claim negative savings if user only has 1 tiny server with <= 3 tools
    effective_meta = min(raw_tokens, meta_tokens) if raw_tokens > 0 else 0
    effective_working = min(raw_tokens, active_working) if raw_tokens > 0 else 0

    cold_saved = max(0, raw_tokens - effective_meta)
    cold_pct = (cold_saved / raw_tokens * 100.0) if raw_tokens > 0 else 0.0

    work_saved = max(0, raw_tokens - effective_working)
    work_pct = (work_saved / raw_tokens * 100.0) if raw_tokens > 0 else 0.0

    ctx = max(1, context_window)
    return DietProjection(
        raw_tokens=raw_tokens,
        raw_tools=raw_tools,
        meta_tool_tokens=meta_tokens,
        active_working_tokens=active_working if raw_tools > 3 else effective_meta,
        proxy_tools=3,
        cold_start_saved_tokens=cold_saved,
        cold_start_saved_pct=round(cold_pct, 1),
        working_saved_tokens=work_saved,
        working_saved_pct=round(work_pct, 1),
        context_window=ctx,
        raw_context_pct=round(raw_tokens / ctx * 100.0, 2),
        diet_context_pct=round((effective_meta / ctx) * 100.0, 2),
    )


def format_tokens(n: int) -> str:
    """Format integer token counts cleanly (e.g. 34,820)."""
    return f"{int(n):,}"
