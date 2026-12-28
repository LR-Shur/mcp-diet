"""Read-only auto-discovery of local MCP server configurations across AI clients.

Supports:
  - Claude Desktop
  - Claude Code (global & project `.mcp.json`)
  - Cursor (global & project `.cursor/mcp.json`)
  - OpenAI Codex CLI (`~/.codex/config.toml`)
  - Antigravity (`~/.gemini/antigravity/mcp_config.json`)
  - Gemini CLI (`~/.gemini/settings.json`)
  - Windsurf (`~/.codeium/windsurf/mcp_config.json`)
  - VS Code / GitHub Copilot (`mcp.json`)
  - Cline & Roo Code
  - OpenClaw (`~/.openclaw/openclaw.json`, `~/.openclaw/mcp.json`)
  - Any user-specified `--config` JSON or TOML file

STRICT SAFETY:
  - 100% read-only; never modifies any configuration file.
  - By default (`keep_raw_env=False`), raw `env` and `headers` values are
    discarded immediately on parse and replaced with `[REDACTED]`.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .redactor import (
    REDACTED,
    redact_args,
    redact_env,
    redact_headers,
    redact_url,
)

try:  # Python 3.11+
    import tomllib  # type: ignore[import-not-found]
except ModuleNotFoundError:  # pragma: no cover - Python 3.9/3.10 fallback
    tomllib = None  # type: ignore[assignment]


@dataclass
class ServerConfig:
    """Normalized MCP server definition (redacted by default)."""

    name: str
    client: str
    source_path: str
    transport: str = "stdio"  # stdio | sse | http
    command: str = ""
    args: List[str] = field(default_factory=list)
    url: str = ""
    env: Dict[str, str] = field(default_factory=dict)  # ALWAYS [REDACTED] in scan mode
    headers: Dict[str, str] = field(default_factory=dict)  # ALWAYS [REDACTED] in scan mode
    disabled: bool = False
    disabled_tools: List[str] = field(default_factory=list)
    enabled_tools: List[str] = field(default_factory=list)
    cwd: str = ""
    had_inline_secret_in_args: bool = False
    had_inline_secret_in_url: bool = False
    # Only populated when explicitly needed by proxy/probe to spawn child processes.
    # NEVER serialized, printed, or returned in scan reports.
    _raw_env: Dict[str, str] = field(default_factory=dict, repr=False)
    _raw_args: List[str] = field(default_factory=list, repr=False)

    def to_safe_dict(self) -> Dict[str, Any]:
        """Return a strictly redacted JSON-safe representation."""
        return {
            "name": self.name,
            "client": self.client,
            "source_path": self.source_path,
            "transport": self.transport,
            "command": self.command,
            "args": list(self.args),
            "url": self.url,
            "env": {k: REDACTED for k in self.env.keys()},
            "headers": {k: REDACTED for k in self.headers.keys()},
            "disabled": self.disabled,
        }


@dataclass
class DiscoveryResult:
    """Aggregate result of read-only MCP config discovery."""

    servers: List[ServerConfig] = field(default_factory=list)
    scanned_files: List[Tuple[str, str]] = field(default_factory=list)  # (client, path)
    warnings: List[str] = field(default_factory=list)


def get_candidate_config_paths(cwd: Optional[Path] = None) -> List[Tuple[str, Path]]:
    """Return standard read-only MCP config file locations for this OS."""
    home = Path.home()
    work = Path(cwd) if cwd else Path.cwd()
    appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
    xdg = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))

    candidates: List[Tuple[str, Path]] = []

    # Claude Desktop
    if sys.platform == "win32":
        candidates.append(("Claude Desktop", appdata / "Claude" / "claude_desktop_config.json"))
    elif sys.platform == "darwin":
        candidates.append(
            (
                "Claude Desktop",
                home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json",
            )
        )
    else:
        candidates.append(("Claude Desktop", xdg / "Claude" / "claude_desktop_config.json"))

    # Claude Code
    candidates.extend(
        [
            ("Claude Code", home / ".claude.json"),
            ("Claude Code", home / ".claude" / "settings.json"),
            ("Claude Code (Project)", work / ".mcp.json"),
        ]
    )

    # Cursor
    candidates.extend(
        [
            ("Cursor", home / ".cursor" / "mcp.json"),
            ("Cursor (Project)", work / ".cursor" / "mcp.json"),
        ]
    )

    # OpenAI Codex CLI
    candidates.append(("Codex", home / ".codex" / "config.toml"))

    # Antigravity & Gemini CLI
    candidates.extend(
        [
            ("Antigravity", home / ".gemini" / "antigravity" / "mcp_config.json"),
            ("Gemini CLI", home / ".gemini" / "settings.json"),
        ]
    )

    # Windsurf
    candidates.append(("Windsurf", home / ".codeium" / "windsurf" / "mcp_config.json"))

    # OpenClaw
    candidates.extend(
        [
            ("OpenClaw", home / ".openclaw" / "openclaw.json"),
            ("OpenClaw", home / ".openclaw" / "mcp.json"),
        ]
    )

    # VS Code / GitHub Copilot & Cline / Roo Code
    if sys.platform == "win32":
        vscode_user = appdata / "Code" / "User"
    elif sys.platform == "darwin":
        vscode_user = home / "Library" / "Application Support" / "Code" / "User"
    else:
        vscode_user = xdg / "Code" / "User"

    candidates.extend(
        [
            ("VS Code", vscode_user / "mcp.json"),
            ("VS Code (Project)", work / ".vscode" / "mcp.json"),
            (
                "Cline",
                vscode_user
                / "globalStorage"
                / "saoudrizwan.claude-dev"
                / "settings"
                / "cline_mcp_settings.json",
            ),
            (
                "Roo Code",
                vscode_user
                / "globalStorage"
                / "rooveterinaryinc.roo-cline"
                / "settings"
                / "mcp_settings.json",
            ),
        ]
    )

    # Deduplicate by resolved path while preserving order
    seen: set[str] = set()
    unique: List[Tuple[str, Path]] = []
    for client, path in candidates:
        key = str(path).lower() if sys.platform == "win32" else str(path)
        if key not in seen:
            seen.add(key)
            unique.append((client, path))
    return unique


def _strip_jsonc(raw: str) -> str:
    """Strip // comments, /* */ comments, and trailing commas safely outside strings."""
    out: List[str] = []
    i = 0
    n = len(raw)
    in_str = False
    escape = False
    while i < n:
        ch = raw[i]
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            i += 1
            continue

        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and raw[i + 1] == "/":
            i += 2
            while i < n and raw[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and raw[i + 1] == "*":
            i += 2
            while i + 1 < n and not (raw[i] == "*" and raw[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1

    cleaned = "".join(out)
    # Remove trailing commas before } or ]
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
    return cleaned


def _parse_minimal_toml_mcp(raw: str) -> Dict[str, Any]:
    """Minimal pure-Python fallback parser for `[mcp_servers.*]` in Python 3.9/3.10."""
    result: Dict[str, Any] = {"mcp_servers": {}}
    current_server: Optional[str] = None
    current_subtable: Optional[str] = None

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = re.match(r"^\[([^\]]+)\]$", stripped)
        if m:
            section = m.group(1).strip()
            parts = [p.strip().strip('"').strip("'") for p in section.split(".")]
            if len(parts) >= 2 and parts[0] == "mcp_servers":
                current_server = parts[1]
                current_subtable = parts[2] if len(parts) >= 3 else None
                result["mcp_servers"].setdefault(current_server, {})
                if current_subtable:
                    result["mcp_servers"][current_server].setdefault(current_subtable, {})
            else:
                current_server = None
                current_subtable = None
            continue

        if current_server and "=" in stripped:
            k, v = stripped.split("=", 1)
            k = k.strip().strip('"').strip("'")
            v = v.strip()
            # Remove inline comments outside quotes
            if not v.startswith(('"', "'", "[")):
                v = v.split("#", 1)[0].strip()
            parsed_val: Any
            if v.startswith("[") and v.endswith("]"):
                inner = v[1:-1].strip()
                parsed_val = (
                    [item.strip().strip('"').strip("'") for item in inner.split(",") if item.strip()]
                    if inner
                    else []
                )
            elif (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
                parsed_val = v[1:-1]
            elif v.lower() in ("true", "false"):
                parsed_val = v.lower() == "true"
            else:
                parsed_val = v

            target = result["mcp_servers"][current_server]
            if current_subtable:
                target = target[current_subtable]
            target[k] = parsed_val
    return result


def _load_structured_file(path: Path) -> Dict[str, Any]:
    """Read JSON, JSONC, or TOML config file (read-only)."""
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if path.suffix.lower() == ".toml":
        if tomllib is not None:
            data = tomllib.loads(raw)
        else:
            data = _parse_minimal_toml_mcp(raw)
        return data if isinstance(data, dict) else {}

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = json.loads(_strip_jsonc(raw))
    return data if isinstance(data, dict) else {}


def _extract_server_blocks(data: Mapping[str, Any]) -> List[Tuple[str, Mapping[str, Any]]]:
    """Extract (server_name, config_dict) blocks from known MCP config layouts."""
    blocks: List[Tuple[str, Mapping[str, Any]]] = []
    seen_names: set[str] = set()

    def _collect(mapping: Any, prefix: str = "") -> None:
        if not isinstance(mapping, Mapping):
            return
        for name, cfg in mapping.items():
            if not isinstance(cfg, Mapping):
                continue
            full_name = f"{prefix}{name}"
            if full_name not in seen_names:
                seen_names.add(full_name)
                blocks.append((full_name, cfg))

    for key in ("mcpServers", "mcp_servers", "servers"):
        if key in data:
            _collect(data[key])

    # Nested `mcp.servers` (some OpenClaw / VS Code variants)
    mcp_nested = data.get("mcp")
    if isinstance(mcp_nested, Mapping):
        for key in ("servers", "mcpServers"):
            if key in mcp_nested:
                _collect(mcp_nested[key])

    # Claude Code per-project blocks inside ~/.claude.json
    projects = data.get("projects")
    if isinstance(projects, Mapping):
        for proj_path, proj_cfg in projects.items():
            if isinstance(proj_cfg, Mapping) and isinstance(proj_cfg.get("mcpServers"), Mapping):
                proj_name = Path(str(proj_path)).name or "project"
                _collect(proj_cfg["mcpServers"], prefix=f"{proj_name}/")

    return blocks


def _build_server_config(
    name: str,
    cfg: Mapping[str, Any],
    client: str,
    source_path: str,
    keep_raw_env: bool = False,
) -> ServerConfig:
    """Convert raw config mapping into a ServerConfig, immediately redacting secrets."""
    raw_url = str(cfg.get("url") or cfg.get("serverUrl") or cfg.get("endpoint") or "").strip()
    raw_cmd = str(cfg.get("command") or "").strip()
    raw_args_val = cfg.get("args", [])
    if isinstance(raw_args_val, str):
        raw_args_list = [raw_args_val]
    elif isinstance(raw_args_val, Sequence):
        raw_args_list = [str(a) for a in raw_args_val]
    else:
        raw_args_list = []

    # Determine transport
    explicit_type = str(cfg.get("type") or cfg.get("transport") or "").lower().strip()
    if explicit_type in ("sse", "http", "streamable-http", "streamablehttp"):
        transport = "sse" if explicit_type == "sse" else "http"
    elif raw_url and not raw_cmd:
        transport = "sse" if "sse" in raw_url.lower() else "http"
    else:
        transport = "stdio"

    safe_args, args_had_secret = redact_args(raw_args_list)
    safe_url, url_had_secret = redact_url(raw_url)

    raw_env_map = cfg.get("env") if isinstance(cfg.get("env"), Mapping) else {}
    safe_env = redact_env(raw_env_map)

    raw_headers_map = cfg.get("headers") if isinstance(cfg.get("headers"), Mapping) else {}
    safe_headers = redact_headers(raw_headers_map)

    disabled = bool(cfg.get("disabled", False)) or (cfg.get("enabled") is False)
    disabled_tools = [
        str(t) for t in (cfg.get("disabledTools") or cfg.get("disabled_tools") or []) if t
    ]
    enabled_tools = [
        str(t) for t in (cfg.get("enabledTools") or cfg.get("enabled_tools") or []) if t
    ]
    cwd = str(cfg.get("cwd") or "")

    # Only keep raw env/args in-memory when explicitly requested by proxy/probe
    kept_raw_env = (
        {str(k): str(v) for k, v in raw_env_map.items()} if keep_raw_env else {}
    )
    kept_raw_args = list(raw_args_list) if keep_raw_env else []

    return ServerConfig(
        name=name,
        client=client,
        source_path=source_path,
        transport=transport,
        command=raw_cmd,
        args=safe_args,
        url=safe_url,
        env=safe_env,
        headers=safe_headers,
        disabled=disabled,
        disabled_tools=disabled_tools,
        enabled_tools=enabled_tools,
        cwd=cwd,
        had_inline_secret_in_args=args_had_secret,
        had_inline_secret_in_url=url_had_secret,
        _raw_env=kept_raw_env,
        _raw_args=kept_raw_args,
    )


def parse_config_file(
    path: Path,
    client_label: Optional[str] = None,
    keep_raw_env: bool = False,
) -> Tuple[List[ServerConfig], Optional[str]]:
    """Parse a single MCP config file read-only. Returns (servers, warning_or_none)."""
    label = client_label or f"Config ({path.name})"
    try:
        data = _load_structured_file(path)
    except Exception as exc:
        return [], f"Skipped unreadable config {path}: {exc.__class__.__name__}"

    blocks = _extract_server_blocks(data)
    servers: List[ServerConfig] = []
    for name, cfg in blocks:
        servers.append(
            _build_server_config(
                name=name,
                cfg=cfg,
                client=label,
                source_path=str(path),
                keep_raw_env=keep_raw_env,
            )
        )
    return servers, None


def discover_mcp_configs(
    extra_configs: Sequence[str | Path] | None = None,
    autodiscover: bool = True,
    cwd: Optional[Path] = None,
    keep_raw_env: bool = False,
) -> DiscoveryResult:
    """Discover MCP servers across local AI clients and/or explicit config paths."""
    result = DiscoveryResult()
    targets: List[Tuple[str, Path]] = []

    if autodiscover:
        for client, path in get_candidate_config_paths(cwd=cwd):
            if path.is_file():
                targets.append((client, path))

    if extra_configs:
        for raw_path in extra_configs:
            p = Path(raw_path).expanduser()
            if not p.is_file():
                result.warnings.append(f"Config file not found: {p}")
                continue
            targets.append((f"Custom ({p.name})", p))

    seen_paths: set[str] = set()
    for client, path in targets:
        try:
            resolved = str(path.resolve())
        except OSError:
            resolved = str(path)
        norm = resolved.lower() if sys.platform == "win32" else resolved
        if norm in seen_paths:
            continue
        seen_paths.add(norm)

        result.scanned_files.append((client, str(path)))
        servers, warn = parse_config_file(path, client_label=client, keep_raw_env=keep_raw_env)
        if warn:
            result.warnings.append(warn)
        result.servers.extend(servers)

    return result
