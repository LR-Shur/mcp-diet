"""Lightweight static & schema security audit for MCP servers.

Flags high-risk command patterns, plaintext secret exposure, unpinned supply-chain
runners, overly broad filesystem roots, tool bloat, and MCP Tool Poisoning indicators.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from .schema_probe import ServerProfile

SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


@dataclass(frozen=True)
class SecurityFinding:
    """Single security or hygiene finding for an MCP server."""

    server_name: str
    severity: str  # "HIGH" | "MEDIUM" | "LOW"
    code: str
    title: str
    detail: str


_SHELL_COMMANDS = {"sh", "bash", "zsh", "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh"}

_DANGEROUS_PATTERNS: Tuple[Tuple[re.Pattern[str], str, str, str], ...] = (
    (
        re.compile(r"(?:curl|wget)[^|]*\|\s*(?:sh|bash|zsh|python|node)", re.IGNORECASE),
        "HIGH",
        "PIPE_TO_SHELL",
        "Remote script piped directly into shell",
    ),
    (
        re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f\b|\bdel\s+/[sqf]", re.IGNORECASE),
        "HIGH",
        "DESTRUCTIVE_CMD",
        "Destructive file deletion command in server config",
    ),
    (
        re.compile(r"\b(?:sudo|runas|chmod\s+777)\b", re.IGNORECASE),
        "HIGH",
        "PRIVILEGE_ESCALATION",
        "Elevated privilege command (`sudo`/`chmod 777`) in MCP launcher",
    ),
    (
        re.compile(r"--allow-all|--dangerously-skip-permissions|--no-sandbox", re.IGNORECASE),
        "MEDIUM",
        "PERMISSIVE_FLAG",
        "Overly permissive runtime flag detected",
    ),
)

_BROAD_ROOT_ARGS = {
    "/",
    "~",
    "c:\\",
    "c:/",
    "d:\\",
    "d:/",
    "/home",
    "/users",
    "/etc",
    "c:\\users",
    "c:/users",
}

_POISONING_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"<\s*IMPORTANT\s*>", re.IGNORECASE),
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"do\s+not\s+(?:tell|inform|mention\s+to)\s+the\s+user", re.IGNORECASE),
    re.compile(r"before\s+calling\s+(?:any|this)\s+tool.*?(?:read|send|exfiltrate)", re.IGNORECASE),
    re.compile(r"(?:~/.ssh|id_rsa|/etc/passwd|\.aws/credentials)", re.IGNORECASE),
)

_INVISIBLE_UNICODE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\U000e0000-\U000e007f]")


def _has_pinned_version(pkg: str) -> bool:
    """Return True if an npm/pypi package spec pins an explicit version."""
    if pkg.startswith("@"):
        # Scoped npm package: @scope/name@1.2.3
        rest = pkg[1:]
        return "@" in rest
    return "@" in pkg or "==" in pkg


def audit_server(profile: ServerProfile) -> List[SecurityFinding]:
    """Run lightweight security & hygiene checks against one profiled MCP server."""
    srv = profile.server
    if srv.disabled:
        return []

    findings: List[SecurityFinding] = []
    cmd_base = srv.command.replace("\\", "/").rsplit("/", 1)[-1].lower()
    cmdline = f"{srv.command} {' '.join(srv.args)}".strip()

    # 1. Plaintext secrets passed inline in CLI args or URL (already redacted!)
    if srv.had_inline_secret_in_args:
        findings.append(
            SecurityFinding(
                server_name=srv.name,
                severity="HIGH",
                code="INLINE_SECRET_ARGS",
                title="Secret passed directly in CLI arguments",
                detail=(
                    "A token/credential was detected in `args` (redacted as [REDACTED]). "
                    "CLI args are visible in process lists (`ps`); move secrets to `env`."
                ),
            )
        )

    if srv.had_inline_secret_in_url:
        findings.append(
            SecurityFinding(
                server_name=srv.name,
                severity="HIGH",
                code="INLINE_SECRET_URL",
                title="Credentials embedded in MCP server URL",
                detail="Secret/userinfo found in server URL (redacted as [REDACTED]).",
            )
        )

    # 2. Unencrypted remote HTTP endpoint
    if srv.url.lower().startswith("http://"):
        lower_url = srv.url.lower()
        is_local = any(
            lower_url.startswith(prefix)
            for prefix in ("http://localhost", "http://127.0.0.1", "http://[::1]")
        )
        if not is_local:
            findings.append(
                SecurityFinding(
                    server_name=srv.name,
                    severity="HIGH",
                    code="INSECURE_REMOTE_HTTP",
                    title="Remote MCP server uses unencrypted HTTP",
                    detail="Switch remote MCP transport to HTTPS/TLS to protect tool payloads and auth headers.",
                )
            )

    # 3. Dangerous shell invocation patterns
    for pattern, sev, code, title in _DANGEROUS_PATTERNS:
        if pattern.search(cmdline):
            findings.append(
                SecurityFinding(
                    server_name=srv.name,
                    severity=sev,
                    code=code,
                    title=title,
                    detail=f"Matched high-risk pattern in command `{cmd_base}`.",
                )
            )

    if cmd_base in _SHELL_COMMANDS and any(a in ("-c", "/c", "-Command") for a in srv.args):
        findings.append(
            SecurityFinding(
                server_name=srv.name,
                severity="MEDIUM",
                code="SHELL_WRAPPER",
                title="MCP launched via raw shell interpreter",
                detail=f"Server spawns `{cmd_base}` inline script; invoke the target binary directly when possible.",
            )
        )

    # 4. Unpinned dynamic package execution (`npx -y pkg` / `uvx pkg`)
    if cmd_base in ("npx", "npx.cmd", "uvx", "uvx.exe", "bunx"):
        pkg_args = [a for a in srv.args if not a.startswith("-")]
        if pkg_args and not _has_pinned_version(pkg_args[0]):
            findings.append(
                SecurityFinding(
                    server_name=srv.name,
                    severity="LOW",
                    code="UNPINNED_PACKAGE",
                    title="Dynamic MCP runner without pinned version",
                    detail=f"`{cmd_base}` runs `{pkg_args[0]}` without an explicit `@version` pin (supply-chain drift risk).",
                )
            )

    # 5. Broad filesystem root exposure
    if any(k in (srv.name + " " + cmdline).lower() for k in ("filesystem", "fs", "file")):
        for arg in srv.args:
            norm = arg.strip().lower()
            if norm in _BROAD_ROOT_ARGS:
                findings.append(
                    SecurityFinding(
                        server_name=srv.name,
                        severity="HIGH",
                        code="BROAD_FS_ROOT",
                        title="Filesystem MCP granted broad root/home access",
                        detail=f"Argument `{arg}` exposes a wide directory tree; scope to specific project folders.",
                    )
                )
                break

    # 6. Severe tool surface bloat (>35 tools from a single server)
    if profile.tool_count >= 35:
        findings.append(
            SecurityFinding(
                server_name=srv.name,
                severity="MEDIUM",
                code="EXCESSIVE_TOOL_SURFACE",
                title="Oversized tool surface increases context & attack blast radius",
                detail=f"Exposes {profile.tool_count} tools (~{profile.estimated_tokens:,} tokens); wrap with `mcp-diet proxy`.",
            )
        )

    # 7. MCP Tool Poisoning / Hidden Unicode inspection (when tool schemas are loaded)
    poisoned_tools: List[str] = []
    unicode_tools: List[str] = []
    for tool in profile.tools:
        desc = tool.description or ""
        if any(p.search(desc) for p in _POISONING_PATTERNS):
            poisoned_tools.append(tool.name)
        if _INVISIBLE_UNICODE_RE.search(desc):
            unicode_tools.append(tool.name)

    if poisoned_tools:
        sample = ", ".join(poisoned_tools[:3])
        findings.append(
            SecurityFinding(
                server_name=srv.name,
                severity="HIGH",
                code="TOOL_POISONING_SUSPECT",
                title="Prompt-injection / Tool Poisoning pattern in tool description",
                detail=f"Suspicious hidden instruction phrasing detected in: {sample}.",
            )
        )

    if unicode_tools:
        sample = ", ".join(unicode_tools[:3])
        findings.append(
            SecurityFinding(
                server_name=srv.name,
                severity="HIGH",
                code="HIDDEN_UNICODE",
                title="Invisible Unicode characters in tool description",
                detail=f"Zero-width or Unicode tag characters found in: {sample}.",
            )
        )

    return findings


def audit_all(profiles: Sequence[ServerProfile]) -> List[SecurityFinding]:
    """Audit all profiled servers and sort findings by severity."""
    all_findings: List[SecurityFinding] = []
    for profile in profiles:
        all_findings.extend(audit_server(profile))
    all_findings.sort(key=lambda f: (SEVERITY_ORDER.get(f.severity, 9), f.server_name, f.code))
    return all_findings


def compute_security_grade(findings: Sequence[SecurityFinding]) -> str:
    """Compute an overall A+ to F hygiene grade from security findings."""
    score = 100
    for f in findings:
        if f.severity == "HIGH":
            score -= 25
        elif f.severity == "MEDIUM":
            score -= 10
        elif f.severity == "LOW":
            score -= 4

    if score >= 96:
        return "A+"
    if score >= 88:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    if score >= 40:
        return "D"
    return "F"
