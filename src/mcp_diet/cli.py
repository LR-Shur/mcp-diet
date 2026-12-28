"""Command-line interface for mcp-diet (`scan`, `badge`, `proxy`, `version`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from . import __version__
from .badge import build_demo_profiles, render_svg_badge
from .discovery import DiscoveryResult, ServerConfig, discover_mcp_configs
from .proxy import McpDietProxy
from .report import build_scan_payload, render_terminal_report
from .schema_probe import ServerProfile, profile_server
from .security import audit_all
from .tokens import DEFAULT_CONTEXT_WINDOW, format_tokens


def _filter_servers(
    servers: Sequence[ServerConfig],
    include: Optional[str] = None,
    exclude: Optional[str] = None,
) -> List[ServerConfig]:
    inc_set = {s.strip().lower() for s in include.split(",") if s.strip()} if include else set()
    exc_set = {s.strip().lower() for s in exclude.split(",") if s.strip()} if exclude else set()
    out: List[ServerConfig] = []
    for srv in servers:
        lname = srv.name.lower()
        if inc_set and lname not in inc_set:
            continue
        if exc_set and lname in exc_set:
            continue
        out.append(srv)
    return out


def _run_scan(args: argparse.Namespace) -> int:
    autodiscover = not args.no_autodiscover
    # Only keep raw env in memory if user explicitly requested live `--probe`
    discovery: DiscoveryResult = discover_mcp_configs(
        extra_configs=args.config,
        autodiscover=autodiscover,
        keep_raw_env=bool(args.probe),
    )
    servers = _filter_servers(discovery.servers, include=args.include, exclude=args.exclude)
    schema_dirs = [Path(args.schemas_dir)] if args.schemas_dir else None

    profiles: List[ServerProfile] = [
        profile_server(
            srv,
            probe=bool(args.probe),
            timeout=float(args.timeout),
            schema_dirs=schema_dirs,
        )
        for srv in servers
    ]
    findings = audit_all(profiles)

    if args.json:
        payload = build_scan_payload(
            discovery=discovery,
            profiles=profiles,
            findings=findings,
            context_window=int(args.context_window),
        )
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    output = render_terminal_report(
        discovery=discovery,
        profiles=profiles,
        findings=findings,
        context_window=int(args.context_window),
        use_color=not args.no_color,
    )
    print(output)
    return 0


def _run_badge(args: argparse.Namespace) -> int:
    if args.demo:
        profiles, findings = build_demo_profiles()
    else:
        autodiscover = not args.no_autodiscover
        discovery = discover_mcp_configs(
            extra_configs=args.config,
            autodiscover=autodiscover,
            keep_raw_env=bool(args.probe),
        )
        servers = _filter_servers(discovery.servers, include=args.include, exclude=args.exclude)
        schema_dirs = [Path(args.schemas_dir)] if args.schemas_dir else None
        profiles = [
            profile_server(
                srv,
                probe=bool(args.probe),
                timeout=float(args.timeout),
                schema_dirs=schema_dirs,
            )
            for srv in servers
        ]
        findings = audit_all(profiles)

    svg = render_svg_badge(
        profiles=profiles,
        findings=findings,
        context_window=int(args.context_window),
        theme=args.theme,
        lang=args.lang,
        title=args.title,
    )

    if args.output == "-":
        sys.stdout.write(svg)
        return 0

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    print(f"Generated SVG diet card -> {out_path.resolve()}")
    return 0


def _run_proxy(args: argparse.Namespace) -> int:
    # Proxy requires an explicit config or autodiscovered local configs to aggregate
    autodiscover = not args.no_autodiscover if not args.config else bool(args.autodiscover)
    discovery = discover_mcp_configs(
        extra_configs=args.config,
        autodiscover=autodiscover,
        keep_raw_env=True,  # Strictly in-memory for Popen child env; never logged!
    )
    servers = _filter_servers(discovery.servers, include=args.include, exclude=args.exclude)
    proxy = McpDietProxy(servers=servers, timeout=float(args.timeout))

    if args.dry_run:
        stats = proxy.warm_catalog()
        proxy.shutdown()
        if args.json:
            print(json.dumps(stats, indent=2, ensure_ascii=False))
        else:
            print(
                f"mcp-diet proxy dry-run benchmark:\n"
                f"  Downstream servers : {stats['servers_connected']}/{stats['servers_configured']} connected\n"
                f"  Tools collapsed    : {stats['raw_tools']} -> {stats['proxy_tools']} meta-tools\n"
                f"  Cold-start context : {format_tokens(stats['raw_tokens'])} -> {format_tokens(stats['proxy_meta_tokens'])} tokens\n"
                f"  Measured savings   : -{stats['saved_pct']:.1f}% (-{format_tokens(stats['saved_tokens'])} tokens)"
            )
        return 0

    return proxy.serve_stdio(eager_warm=bool(args.eager))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-diet",
        description="Local MCP context token X-ray scanner, SVG diet card generator, and 3-meta-tool STDIO proxy.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"mcp-diet {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    # --- scan ---
    p_scan = sub.add_parser(
        "scan",
        help="Read-only X-ray scan of local MCP configs, context token bloat, and security risks.",
    )
    p_scan.add_argument("-c", "--config", action="append", default=[], help="Additional MCP config JSON/TOML path (repeatable).")
    p_scan.add_argument("--no-autodiscover", action="store_true", help="Only scan --config files; skip auto-discovering local AI clients.")
    p_scan.add_argument("--probe", action="store_true", help="Actively spawn STDIO servers to query exact `tools/list` schemas.")
    p_scan.add_argument("--timeout", type=float, default=8.0, help="Per-server probe timeout in seconds (default: 8).")
    p_scan.add_argument("--schemas-dir", help="Optional local directory containing cached MCP tool schema JSONs.")
    p_scan.add_argument("--context-window", type=int, default=DEFAULT_CONTEXT_WINDOW, help="Target LLM context window size (default: 200000).")
    p_scan.add_argument("--include", help="Comma-separated server names to include.")
    p_scan.add_argument("--exclude", help="Comma-separated server names to exclude.")
    p_scan.add_argument("--json", action="store_true", help="Emit strictly-redacted machine-readable JSON.")
    p_scan.add_argument("--no-color", action="store_true", help="Disable ANSI terminal colors.")
    p_scan.set_defaults(func=_run_scan)

    # --- badge ---
    p_badge = sub.add_parser(
        "badge",
        help="Generate a shareable geeky SVG MCP Diet Report Card.",
    )
    p_badge.add_argument("-o", "--output", default="mcp-diet-card.svg", help="Output SVG path (or '-' for stdout).")
    p_badge.add_argument("-c", "--config", action="append", default=[], help="Additional MCP config JSON/TOML path.")
    p_badge.add_argument("--no-autodiscover", action="store_true", help="Only scan --config files.")
    p_badge.add_argument("--probe", action="store_true", help="Live-probe STDIO servers for exact token counts.")
    p_badge.add_argument("--timeout", type=float, default=8.0, help="Per-server probe timeout in seconds.")
    p_badge.add_argument("--schemas-dir", help="Optional local cached schemas directory.")
    p_badge.add_argument("--context-window", type=int, default=DEFAULT_CONTEXT_WINDOW, help="Context window size (default: 200000).")
    p_badge.add_argument("--include", help="Comma-separated server names to include.")
    p_badge.add_argument("--exclude", help="Comma-separated server names to exclude.")
    p_badge.add_argument("--theme", choices=["dark", "light"], default="dark", help="Card visual theme (default: dark).")
    p_badge.add_argument("--lang", choices=["en", "zh"], default="en", help="Card language (en or zh).")
    p_badge.add_argument("--title", help="Custom header title on the SVG card.")
    p_badge.add_argument("--demo", action="store_true", help="Generate a showcase card with sample MCP stack data.")
    p_badge.set_defaults(func=_run_badge)

    # --- proxy ---
    p_proxy = sub.add_parser(
        "proxy",
        help="Run the standard MCP STDIO slimming proxy (collapses all tools into 3 meta-tools).",
    )
    p_proxy.add_argument("-c", "--config", action="append", default=[], help="Downstream MCP config JSON/TOML file(s).")
    p_proxy.add_argument("--autodiscover", action="store_true", help="Also include auto-discovered local client servers when --config is given.")
    p_proxy.add_argument("--no-autodiscover", action="store_true", help="Disable auto-discovery.")
    p_proxy.add_argument("--include", help="Comma-separated server names to proxy.")
    p_proxy.add_argument("--exclude", help="Comma-separated server names to exclude.")
    p_proxy.add_argument("--timeout", type=float, default=25.0, help="Downstream request timeout in seconds (default: 25).")
    p_proxy.add_argument("--eager", action="store_true", help="Warm downstream servers in background immediately on startup.")
    p_proxy.add_argument("--dry-run", action="store_true", help="Connect downstream servers, print exact measured token savings, and exit.")
    p_proxy.add_argument("--json", action="store_true", help="Emit JSON output (for --dry-run).")
    p_proxy.set_defaults(func=_run_proxy)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
