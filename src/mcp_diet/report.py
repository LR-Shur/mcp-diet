"""Rich ANSI terminal renderer and strictly-redacted JSON report builder."""

from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Sequence

from . import __version__
from .discovery import DiscoveryResult
from .redactor import REDACTED
from .schema_probe import ServerProfile
from .security import SecurityFinding, compute_security_grade
from .tokens import DEFAULT_CONTEXT_WINDOW, DietProjection, calculate_diet_projection, format_tokens

# Health thresholds for Red / Yellow / Green traffic light ranking
RED_TOKEN_THRESHOLD = 5_000
YELLOW_TOKEN_THRESHOLD = 2_000
RED_TOOL_THRESHOLD = 25
YELLOW_TOOL_THRESHOLD = 10


class _Ansi:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    GRAY = "\033[90m"


def _enable_windows_ansi() -> None:
    """Best-effort enable ANSI escape processing on Windows consoles."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_ulong()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


def _supports_unicode() -> bool:
    enc = (getattr(sys.stdout, "encoding", None) or "utf-8").lower()
    return "utf" in enc


def server_health_tier(profile: ServerProfile) -> str:
    """Classify server context obesity into RED, YELLOW, or GREEN."""
    if profile.server.disabled:
        return "GRAY"
    if profile.estimated_tokens >= RED_TOKEN_THRESHOLD or profile.tool_count >= RED_TOOL_THRESHOLD:
        return "RED"
    if profile.estimated_tokens >= YELLOW_TOKEN_THRESHOLD or profile.tool_count >= YELLOW_TOOL_THRESHOLD:
        return "YELLOW"
    return "GREEN"


def build_scan_payload(
    discovery: DiscoveryResult,
    profiles: Sequence[ServerProfile],
    findings: Sequence[SecurityFinding],
    context_window: int = DEFAULT_CONTEXT_WINDOW,
) -> Dict[str, Any]:
    """Build a strictly redacted JSON-serializable scan report dictionary."""
    sorted_profiles = sorted(profiles, key=lambda p: p.estimated_tokens, reverse=True)
    active_profiles = [p for p in sorted_profiles if not p.server.disabled]
    total_tokens = sum(p.estimated_tokens for p in active_profiles)
    total_tools = sum(p.tool_count for p in active_profiles)
    projection = calculate_diet_projection(total_tokens, total_tools, context_window=context_window)
    grade = compute_security_grade(findings)

    finding_counts: Dict[str, int] = {}
    for f in findings:
        finding_counts[f.server_name] = finding_counts.get(f.server_name, 0) + 1

    return {
        "version": __version__,
        "redaction_policy": f"All env/header/inline secret values redacted as {REDACTED}",
        "summary": {
            "clients_detected": sorted({p.server.client for p in sorted_profiles}),
            "config_files_scanned": len(discovery.scanned_files),
            "servers_total": len(sorted_profiles),
            "servers_active": len(active_profiles),
            "tools_total": total_tools,
            "estimated_tokens_total": total_tokens,
            "context_window": projection.context_window,
            "raw_context_pct": projection.raw_context_pct,
            "proxy_meta_tokens": projection.meta_tool_tokens,
            "proxy_active_working_tokens": projection.active_working_tokens,
            "cold_start_saved_tokens": projection.cold_start_saved_tokens,
            "cold_start_saved_pct": projection.cold_start_saved_pct,
            "working_saved_tokens": projection.working_saved_tokens,
            "working_saved_pct": projection.working_saved_pct,
            "security_grade": grade,
            "security_findings_count": len(findings),
        },
        "scanned_files": [
            {"client": client, "path": path} for client, path in discovery.scanned_files
        ],
        "servers": [
            {
                **p.server.to_safe_dict(),
                "health": server_health_tier(p),
                "source": p.source,
                "matched_catalog": p.matched_catalog,
                "tool_count": p.tool_count,
                "estimated_tokens": p.estimated_tokens,
                "security_alerts": finding_counts.get(p.server.name, 0),
                "probe_error": p.probe_error or None,
            }
            for p in sorted_profiles
        ],
        "security_findings": [
            {
                "server": f.server_name,
                "severity": f.severity,
                "code": f.code,
                "title": f.title,
                "detail": f.detail,
            }
            for f in findings
        ],
        "warnings": list(discovery.warnings),
    }


def render_terminal_report(
    discovery: DiscoveryResult,
    profiles: Sequence[ServerProfile],
    findings: Sequence[SecurityFinding],
    context_window: int = DEFAULT_CONTEXT_WINDOW,
    use_color: bool = True,
) -> str:
    """Render colorful Red/Yellow/Green terminal leaderboard and security report."""
    if use_color and os.environ.get("NO_COLOR") is None:
        _enable_windows_ansi()
        color_on = True
    else:
        color_on = False

    def c(code: str, text: str) -> str:
        return f"{code}{text}{_Ansi.RESET}" if color_on else text

    uni = _supports_unicode()
    bar_full = "█" if uni else "#"
    bar_empty = "░" if uni else "-"
    dot_red = "●" if uni else "R"
    dot_yel = "●" if uni else "Y"
    dot_grn = "●" if uni else "G"
    dot_gry = "○" if uni else "-"
    sep_ch = "─" if uni else "-"

    sorted_profiles = sorted(profiles, key=lambda p: p.estimated_tokens, reverse=True)
    active_profiles = [p for p in sorted_profiles if not p.server.disabled]
    total_tokens = sum(p.estimated_tokens for p in active_profiles)
    total_tools = sum(p.tool_count for p in active_profiles)
    proj: DietProjection = calculate_diet_projection(
        total_tokens, total_tools, context_window=context_window
    )
    grade = compute_security_grade(findings)

    lines: List[str] = []
    width = 86
    rule = sep_ch * width

    # Header
    lines.append("")
    lines.append(
        c(_Ansi.BOLD + _Ansi.CYAN, f"mcp-diet v{__version__}")
        + c(_Ansi.GRAY, "  |  Local MCP Context Token X-Ray & Diet Report")
    )
    lines.append(c(_Ansi.GRAY, f"Read-only scan  |  All env & secret values strictly masked as {REDACTED}"))
    lines.append(c(_Ansi.GRAY, rule))

    if not sorted_profiles:
        lines.append(c(_Ansi.YELLOW, "No local MCP server configurations were found."))
        lines.append(
            c(
                _Ansi.GRAY,
                "Tip: Pass --config path/to/mcp_config.json or try `mcp-diet badge --demo`.",
            )
        )
        lines.append("")
        return "\n".join(lines)

    # KPI Summary Strip
    grade_color = _Ansi.GREEN if grade in ("A+", "A") else (_Ansi.YELLOW if grade in ("B", "C") else _Ansi.RED)
    ctx_color = (
        _Ansi.RED if proj.raw_context_pct >= 15 else (_Ansi.YELLOW if proj.raw_context_pct >= 6 else _Ansi.GREEN)
    )
    clients_count = len({p.server.client for p in sorted_profiles})

    lines.append(
        f"  {c(_Ansi.BOLD, 'Clients:')} {clients_count}   "
        f"{c(_Ansi.BOLD, 'Active Servers:')} {len(active_profiles)}/{len(sorted_profiles)}   "
        f"{c(_Ansi.BOLD, 'Exposed Tools:')} {c(_Ansi.BOLD + _Ansi.WHITE, str(total_tools))}   "
        f"{c(_Ansi.BOLD, 'Security Grade:')} {c(_Ansi.BOLD + grade_color, grade)}"
    )
    lines.append(
        f"  {c(_Ansi.BOLD, 'Cold-Start Tax:')} "
        f"{c(_Ansi.BOLD + ctx_color, format_tokens(total_tokens) + ' tokens')} "
        f"({c(ctx_color, f'{proj.raw_context_pct:.1f}%')} of {context_window // 1000}k window)"
    )
    lines.append(
        f"  {c(_Ansi.BOLD, 'With mcp-diet: ')} "
        f"{c(_Ansi.BOLD + _Ansi.GREEN, format_tokens(proj.meta_tool_tokens) + ' cold-start')} "
        f"({c(_Ansi.GREEN, f'~{format_tokens(proj.active_working_tokens)} active')})  ->  "
        f"{c(_Ansi.BOLD + _Ansi.GREEN, f'SAVE {proj.cold_start_saved_pct:.1f}%')} "
        f"({c(_Ansi.GREEN, '-' + format_tokens(proj.cold_start_saved_tokens) + ' tokens')})"
    )
    lines.append(c(_Ansi.GRAY, rule))

    # Leaderboard Table
    lines.append(
        c(
            _Ansi.BOLD,
            f"  {'ST':<3} {'SERVER':<22} {'CLIENT':<15} {'SRC':<6} {'TOOLS':>5} {'TOKENS':>9}  {'CONTEXT FOOTPRINT':<16} {'SEC'}",
        )
    )
    lines.append(c(_Ansi.GRAY, rule))

    finding_by_server: Dict[str, List[SecurityFinding]] = {}
    for f in findings:
        finding_by_server.setdefault(f.server_name, []).append(f)

    max_tok = max((p.estimated_tokens for p in sorted_profiles), default=1) or 1
    bar_width = 14

    for prof in sorted_profiles:
        tier = server_health_tier(prof)
        if tier == "RED":
            dot = c(_Ansi.RED, dot_red)
            tok_color = _Ansi.RED
        elif tier == "YELLOW":
            dot = c(_Ansi.YELLOW, dot_yel)
            tok_color = _Ansi.YELLOW
        elif tier == "GREEN":
            dot = c(_Ansi.GREEN, dot_grn)
            tok_color = _Ansi.GREEN
        else:
            dot = c(_Ansi.GRAY, dot_gry)
            tok_color = _Ansi.GRAY

        filled = int(round((prof.estimated_tokens / max_tok) * bar_width)) if prof.estimated_tokens > 0 else 0
        filled = min(bar_width, max(1 if prof.estimated_tokens > 0 else 0, filled))
        bar = c(tok_color, bar_full * filled) + c(_Ansi.GRAY, bar_empty * (bar_width - filled))

        srv_findings = finding_by_server.get(prof.server.name, [])
        if prof.server.disabled:
            sec_col = c(_Ansi.GRAY, "OFF")
        elif any(f.severity == "HIGH" for f in srv_findings):
            sec_col = c(_Ansi.RED + _Ansi.BOLD, f"!{len(srv_findings)}H")
        elif any(f.severity == "MEDIUM" for f in srv_findings):
            sec_col = c(_Ansi.YELLOW, f"!{len(srv_findings)}M")
        elif srv_findings:
            sec_col = c(_Ansi.CYAN, f"{len(srv_findings)}L")
        else:
            sec_col = c(_Ansi.GREEN, "OK")

        name_trunc = (prof.server.name[:20] + "..") if len(prof.server.name) > 22 else prof.server.name
        client_trunc = (prof.server.client[:13] + "..") if len(prof.server.client) > 15 else prof.server.client
        src_col = c(_Ansi.CYAN if prof.source == "EXACT" else (_Ansi.BLUE if prof.source == "CACHE" else _Ansi.GRAY), f"{prof.source:<6}")

        lines.append(
            f"  {dot}   {name_trunc:<22} {client_trunc:<15} {src_col} "
            f"{prof.tool_count:>5} {c(tok_color, f'{format_tokens(prof.estimated_tokens):>9}')}  "
            f"{bar}  {sec_col}"
        )

    lines.append(c(_Ansi.GRAY, rule))
    lines.append(
        c(_Ansi.GRAY, "  Legend: ")
        + c(_Ansi.RED, f"{dot_red} Bloat (>=5k tok / >=25 tools)  ")
        + c(_Ansi.YELLOW, f"{dot_yel} Watch (2k-5k)  ")
        + c(_Ansi.GREEN, f"{dot_grn} Lean (<2k)  ")
        + c(_Ansi.GRAY, "| SRC: EXACT=probed CACHE=local EST=fingerprint")
    )

    # Security Findings Section
    lines.append("")
    if findings:
        lines.append(c(_Ansi.BOLD + _Ansi.WHITE, f"  Security & Hygiene Audit ({len(findings)} findings):"))
        for f in findings[:10]:
            sev_color = _Ansi.RED if f.severity == "HIGH" else (_Ansi.YELLOW if f.severity == "MEDIUM" else _Ansi.CYAN)
            lines.append(
                f"    {c(_Ansi.BOLD + sev_color, f'[{f.severity:<6}]')} "
                f"{c(_Ansi.BOLD, f.server_name)} · {f.title}"
            )
            lines.append(f"             {c(_Ansi.GRAY, f.detail)}")
        if len(findings) > 10:
            lines.append(c(_Ansi.GRAY, f"    ... and {len(findings) - 10} more (use --json to inspect all)."))
    else:
        lines.append(c(_Ansi.GREEN, "  Security & Hygiene Audit: Clean! No high-risk patterns detected."))

    # Env Redaction Notice
    redacted_env_count = sum(len(p.server.env) + len(p.server.headers) for p in sorted_profiles)
    if redacted_env_count > 0:
        lines.append(
            c(
                _Ansi.GRAY,
                f"  Privacy Shield: {redacted_env_count} env/header keys detected — all values masked as {REDACTED}.",
            )
        )

    # Actionable next commands
    lines.append("")
    lines.append(c(_Ansi.BOLD + _Ansi.CYAN, "  Next Steps:"))
    lines.append(
        f"    1. Share SVG diet card:  {c(_Ansi.WHITE, 'mcp-diet badge -o mcp-diet-card.svg')}"
    )
    lines.append(
        f"    2. Collapse to 3 tools:  {c(_Ansi.WHITE, 'mcp-diet proxy --config <your-mcp-config.json>')}"
    )
    lines.append("")
    return "\n".join(lines)
