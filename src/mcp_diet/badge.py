"""High-craft geeky SVG Diet Report Card generator (`mcp-diet badge`)."""

from __future__ import annotations

from typing import List, Sequence
from xml.sax.saxutils import escape

from . import __version__
from .discovery import ServerConfig
from .redactor import REDACTED
from .schema_probe import ServerProfile
from .security import SecurityFinding, compute_security_grade
from .tokens import DEFAULT_CONTEXT_WINDOW, calculate_diet_projection, format_tokens


def build_demo_profiles() -> tuple[List[ServerProfile], List[SecurityFinding]]:
    """Create a realistic showcase MCP stack for `mcp-diet badge --demo`."""
    demo_specs = [
        ("github", "Claude Code", 42, 14_280, "CACHE"),
        ("playwright", "Cursor", 26, 7_540, "CACHE"),
        ("supabase", "Claude Code", 32, 10_560, "EST"),
        ("notion", "Antigravity", 24, 8_160, "EST"),
        ("filesystem", "Cursor", 14, 3_220, "EST"),
        ("context7", "Claude Code", 2, 620, "EXACT"),
    ]
    profiles: List[ServerProfile] = []
    for name, client, tools, tokens, src in demo_specs:
        srv = ServerConfig(
            name=name,
            client=client,
            source_path="demo://mcp.json",
            command="npx",
            args=["-y", f"@modelcontextprotocol/server-{name}"],
            env={"API_TOKEN": REDACTED},
        )
        profiles.append(
            ServerProfile(
                server=srv,
                source=src,
                tool_count=tools,
                estimated_tokens=tokens,
                matched_catalog=f"{name} MCP",
            )
        )
    findings = [
        SecurityFinding(
            server_name="github",
            severity="MEDIUM",
            code="EXCESSIVE_TOOL_SURFACE",
            title="Oversized tool surface (42 tools)",
            detail="Wrap with mcp-diet proxy.",
        ),
        SecurityFinding(
            server_name="playwright",
            severity="LOW",
            code="UNPINNED_PACKAGE",
            title="Unpinned npx package",
            detail="Pin explicit @version.",
        ),
    ]
    return profiles, findings


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_svg_badge(
    profiles: Sequence[ServerProfile],
    findings: Sequence[SecurityFinding],
    context_window: int = DEFAULT_CONTEXT_WINDOW,
    theme: str = "dark",
    lang: str = "en",
    title: str | None = None,
) -> str:
    """Render an 840x440 shareable geek-style SVG MCP Diet Report Card."""
    active = sorted(
        [p for p in profiles if not p.server.disabled],
        key=lambda p: p.estimated_tokens,
        reverse=True,
    )
    total_tokens = sum(p.estimated_tokens for p in active)
    total_tools = sum(p.tool_count for p in active)
    proj = calculate_diet_projection(total_tokens, total_tools, context_window=context_window)
    grade = compute_security_grade(findings)

    is_dark = theme.lower() != "light"
    is_zh = lang.lower().startswith("zh")

    # Palette
    if is_dark:
        bg_top = "#090d1a"
        bg_bot = "#111827"
        panel_bg = "#131c31"
        panel_stroke = "#24324d"
        grid_stroke = "#1d2942"
        text_primary = "#f8fafc"
        text_secondary = "#94a3b8"
        text_muted = "#64748b"
        track_bg = "#1e293b"
        accent_green = "#10b981"
        accent_green_hi = "#34d399"
        accent_cyan = "#38bdf8"
        accent_red = "#f43f5e"
        accent_amber = "#f59e0b"
    else:
        bg_top = "#f8fafc"
        bg_bot = "#eef2ff"
        panel_bg = "#ffffff"
        panel_stroke = "#cbd5e1"
        grid_stroke = "#e2e8f0"
        text_primary = "#0f172a"
        text_secondary = "#475569"
        text_muted = "#64748b"
        track_bg = "#e2e8f0"
        accent_green = "#059669"
        accent_green_hi = "#10b981"
        accent_cyan = "#0284c7"
        accent_red = "#e11d48"
        accent_amber = "#d97706"

    grade_color = accent_green if grade in ("A+", "A") else (accent_amber if grade in ("B", "C") else accent_red)

    # Localized labels
    header_title = title or ("mcp-diet // MCP 上下文瘦身战报" if is_zh else "mcp-diet // CONTEXT X-RAY REPORT")
    hero_label = "冷启动上下文暴省" if is_zh else "COLD-START CONTEXT SAVED"
    before_lbl = "瘦身前 · 原始 MCP" if is_zh else "BEFORE · RAW MCP STACK"
    after_lbl = "瘦身后 · mcp-diet 3 元工具" if is_zh else "AFTER · mcp-diet 3 META-TOOLS"
    top_lbl = "TOP 吃 Token 大户排行榜" if is_zh else "HEAVIEST MCP SERVERS (TOKEN X-RAY)"
    sec_pill_text = f"安全评级 {grade}" if is_zh else f"SECURITY {grade}"
    footer_left = (
        f"只读体检 · 密钥已自动脱敏为 {REDACTED}"
        if is_zh
        else f"Read-only X-Ray · Secrets masked as {REDACTED}"
    )
    footer_right = f"mcp-diet v{__version__} · github.com/LR-Shur/mcp-diet"

    # Comparison bar geometry (right hero box)
    comp_max_w = 348
    before_bar_w = comp_max_w if total_tokens > 0 else 12
    after_ratio = (proj.meta_tool_tokens / total_tokens) if total_tokens > 0 else 0.0
    after_bar_w = max(14, min(comp_max_w, int(round(comp_max_w * after_ratio))))

    # Top 4 servers breakdown rows
    top_servers = active[:4]
    max_srv_tok = max((p.estimated_tokens for p in top_servers), default=1) or 1
    srv_rows_svg: List[str] = []
    start_y = 266
    row_gap = 32
    bar_x = 276
    bar_max_w = 352

    for idx, prof in enumerate(top_servers):
        y = start_y + idx * row_gap
        ratio = prof.estimated_tokens / max_srv_tok if max_srv_tok > 0 else 0.0
        bw = max(12, int(round(bar_max_w * ratio)))
        if prof.estimated_tokens >= 5000:
            bcol = accent_red
        elif prof.estimated_tokens >= 2000:
            bcol = accent_amber
        else:
            bcol = accent_green

        srv_name = escape(_truncate(prof.server.name, 15))
        client_tag = escape(_truncate(prof.server.client, 12))
        tok_txt = escape(f"{format_tokens(prof.estimated_tokens)} tok")
        tools_txt = escape(f"{prof.tool_count} tools")

        srv_rows_svg.append(
            f"""
  <g transform="translate(0, {y})">
    <circle cx="48" cy="7" r="4.5" fill="{bcol}"/>
    <text x="62" y="11" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13" font-weight="600" fill="{text_primary}">{srv_name}</text>
    <text x="188" y="11" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" font-size="11" fill="{text_muted}">{client_tag}</text>
    <rect x="{bar_x}" y="0" width="{bar_max_w}" height="14" rx="7" fill="{track_bg}"/>
    <rect x="{bar_x}" y="0" width="{bw}" height="14" rx="7" fill="{bcol}" opacity="0.92"/>
    <text x="724" y="11" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" font-weight="600" fill="{text_primary}">{tok_txt}</text>
    <text x="792" y="11" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" fill="{text_secondary}">{tools_txt}</text>
  </g>"""
        )

    if not top_servers:
        empty_msg = "未检测到活跃 MCP 服务，可尝试 --demo 预览" if is_zh else "No active MCP servers found — try `mcp-diet badge --demo`"
        srv_rows_svg.append(
            f'  <text x="48" y="295" font-family="ui-monospace, Menlo, monospace" font-size="13" fill="{text_secondary}">{escape(empty_msg)}</text>'
        )

    saved_pct_str = f"-{proj.cold_start_saved_pct:.1f}%"
    sub_stats = (
        f"{format_tokens(total_tokens)} → {format_tokens(proj.meta_tool_tokens)} tok  ·  "
        f"{total_tools} → 3 tools"
    )
    active_note = (
        f"按需工作集 ~{format_tokens(proj.active_working_tokens)} tok（释放 {proj.raw_context_pct:.1f}% 窗口）"
        if is_zh
        else f"Active working set ~{format_tokens(proj.active_working_tokens)} tok · Reclaims {proj.raw_context_pct:.1f}% of {context_window // 1000}k ctx"
    )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="840" height="440" viewBox="0 0 840 440" role="img" aria-label="{escape(header_title)}">
  <defs>
    <linearGradient id="bgGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{bg_top}"/>
      <stop offset="100%" stop-color="{bg_bot}"/>
    </linearGradient>
    <linearGradient id="heroGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{accent_green_hi}"/>
      <stop offset="100%" stop-color="{accent_cyan}"/>
    </linearGradient>
    <linearGradient id="redBarGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{accent_amber}"/>
      <stop offset="100%" stop-color="{accent_red}"/>
    </linearGradient>
    <linearGradient id="greenBarGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{accent_green}"/>
      <stop offset="100%" stop-color="{accent_cyan}"/>
    </linearGradient>
    <pattern id="grid" width="28" height="28" patternUnits="userSpaceOnUse">
      <path d="M 28 0 L 0 0 0 28" fill="none" stroke="{grid_stroke}" stroke-width="0.7" opacity="0.55"/>
    </pattern>
  </defs>

  <!-- Outer Card -->
  <rect x="0.5" y="0.5" width="839" height="439" rx="18" fill="url(#bgGrad)" stroke="{panel_stroke}"/>
  <rect x="1" y="1" width="838" height="438" rx="18" fill="url(#grid)"/>

  <!-- Top Terminal Bar -->
  <circle cx="32" cy="30" r="5.5" fill="#fb7185"/>
  <circle cx="50" cy="30" r="5.5" fill="#fbbf24"/>
  <circle cx="68" cy="30" r="5.5" fill="#34d399"/>
  <text x="90" y="34" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13" font-weight="700" letter-spacing="0.6" fill="{text_primary}">{escape(header_title)}</text>

  <!-- Security Grade Pill -->
  <rect x="688" y="16" width="124" height="26" rx="13" fill="{panel_bg}" stroke="{grade_color}" stroke-width="1.2"/>
  <circle cx="705" cy="29" r="4" fill="{grade_color}"/>
  <text x="716" y="33" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="700" fill="{grade_color}">{escape(sec_pill_text)}</text>

  <!-- Hero Panel -->
  <rect x="28" y="56" width="784" height="144" rx="14" fill="{panel_bg}" stroke="{panel_stroke}" opacity="0.95"/>

  <!-- Hero Left: Giant % Saved -->
  <text x="50" y="84" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" font-size="11.5" font-weight="700" letter-spacing="1.1" fill="{text_secondary}">{escape(hero_label)}</text>
  <text x="48" y="144" font-family="ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, sans-serif" font-size="56" font-weight="800" fill="url(#heroGrad)">{escape(saved_pct_str)}</text>
  <text x="50" y="170" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12.5" font-weight="600" fill="{text_primary}">{escape(sub_stats)}</text>
  <text x="50" y="188" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" font-size="11" fill="{text_muted}">{escape(active_note)}</text>

  <!-- Divider -->
  <line x1="416" y1="74" x2="416" y2="184" stroke="{panel_stroke}" stroke-width="1"/>

  <!-- Hero Right: Before vs After Bars -->
  <text x="440" y="86" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="700" fill="{text_secondary}">{escape(before_lbl)}</text>
  <text x="788" y="86" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" font-weight="700" fill="{accent_red}">{escape(format_tokens(total_tokens))} tok</text>
  <rect x="440" y="96" width="{comp_max_w}" height="18" rx="9" fill="{track_bg}"/>
  <rect x="440" y="96" width="{before_bar_w}" height="18" rx="9" fill="url(#redBarGrad)"/>

  <text x="440" y="144" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="700" fill="{text_secondary}">{escape(after_lbl)}</text>
  <text x="788" y="144" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" font-weight="700" fill="{accent_green_hi}">{escape(format_tokens(proj.meta_tool_tokens))} tok</text>
  <rect x="440" y="154" width="{comp_max_w}" height="18" rx="9" fill="{track_bg}"/>
  <rect x="440" y="154" width="{after_bar_w}" height="18" rx="9" fill="url(#greenBarGrad)"/>

  <!-- Middle Panel: Heaviest Servers -->
  <rect x="28" y="216" width="784" height="178" rx="14" fill="{panel_bg}" stroke="{panel_stroke}" opacity="0.95"/>
  <text x="48" y="242" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" font-size="11.5" font-weight="700" letter-spacing="1.0" fill="{text_secondary}">{escape(top_lbl)}</text>
  <text x="792" y="242" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" fill="{text_muted}">{f'{len(active)} 个活跃服务' if is_zh else f'{len(active)} active servers'}</text>
{"".join(srv_rows_svg)}

  <!-- Footer -->
  <text x="32" y="420" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" fill="{text_muted}">{escape(footer_left)}</text>
  <text x="808" y="420" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="600" fill="{accent_cyan}">{escape(footer_right)}</text>
</svg>
"""
    return svg
