"""Strict secret redaction utilities for mcp-diet.

Guarantee: During scanning, reporting, badge generation, and error logging,
NO environment variable value, API key, bearer token, password, or secret
credential is ever stored in reports or emitted to stdout/stderr/files.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Sequence, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

REDACTED = "[REDACTED]"

_SENSITIVE_KEY_RE = re.compile(
    r"(?:key|token|secret|pass|pwd|auth|bearer|cred|cookie|session|jwt|pat|dsn|"
    r"conn|connection|private|signing|webhook|cert|client_secret|access|api)",
    re.IGNORECASE,
)

# Common credential / secret token formats
_TOKEN_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bglpat-[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\b(?:npm|pypi)-[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\b(?:sbp|sb_secret|sb_publishable)_[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9_\-\.=+/]{8,}"),
    re.compile(r"(?i)\bBasic\s+[A-Za-z0-9=+/]{8,}"),
    re.compile(r"://[^/\s:@]+:[^/\s@]+@"),
)

_SENSITIVE_FLAG_NAMES = {
    "--api-key",
    "--apikey",
    "--token",
    "--access-token",
    "--auth-token",
    "--secret",
    "--password",
    "--passwd",
    "--pwd",
    "--auth",
    "--bearer",
    "--pat",
    "--cookie",
    "--header",
    "-H",
    "--dsn",
    "--connection-string",
    "--database-url",
}


def is_sensitive_key(name: str) -> bool:
    """Return True if a key/flag name likely holds a secret."""
    return bool(_SENSITIVE_KEY_RE.search(name or ""))


def looks_like_secret_value(value: str) -> bool:
    """Return True if a string matches known API token / secret patterns."""
    if not value or value == REDACTED:
        return False
    for pattern in _TOKEN_PATTERNS:
        if pattern.search(value):
            return True
    return False


def redact_env(env: Mapping[str, Any] | None) -> Dict[str, str]:
    """Unconditionally redact ALL environment variable values to `[REDACTED]`.

    Keeping key names allows auditing which env vars are configured without
    ever reading, retaining, or displaying any secret values.
    """
    if not env or not isinstance(env, Mapping):
        return {}
    return {str(k): REDACTED for k in env.keys()}


def redact_headers(headers: Mapping[str, Any] | None) -> Dict[str, str]:
    """Unconditionally redact ALL HTTP header values to `[REDACTED]`."""
    if not headers or not isinstance(headers, Mapping):
        return {}
    return {str(k): REDACTED for k in headers.keys()}


def redact_url(url: str) -> Tuple[str, bool]:
    """Redact userinfo credentials and sensitive query params in a URL.

    Returns (redacted_url, had_secret).
    """
    if not url:
        return "", False

    had_secret = False
    try:
        parts = urlsplit(url)
    except ValueError:
        cleaned = redact_text(url)
        return cleaned, cleaned != url

    netloc = parts.netloc
    if "@" in netloc:
        _, host_part = netloc.rsplit("@", 1)
        netloc = f"{REDACTED}@{host_part}"
        had_secret = True

    query = parts.query
    if query:
        pairs = parse_qsl(query, keep_blank_values=True)
        new_pairs: List[Tuple[str, str]] = []
        for k, v in pairs:
            if is_sensitive_key(k) or looks_like_secret_value(v):
                new_pairs.append((k, REDACTED))
                had_secret = True
            else:
                new_pairs.append((k, v))
        query = urlencode(new_pairs, safe="[]")

    rebuilt = urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment))
    final = redact_text(rebuilt)
    if final != rebuilt:
        had_secret = True
    return final, had_secret


def redact_text(text: str) -> str:
    """Scrub inline credential patterns from arbitrary text/logs."""
    if not text:
        return text
    out = text
    # URL user:pass@
    out = re.sub(r"(://)([^/\s:@]+):([^/\s@]+)(@)", rf"\1{REDACTED}\4", out)
    # Bearer / Basic tokens
    out = re.sub(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9_\-\.=+/]{8,}", rf"\1 {REDACTED}", out)
    # Key=Value inline secrets (stop before query/header delimiters like `&`)
    out = re.sub(
        r"(?i)\b([A-Za-z0-9_\-]*?(?:api_?key|token|secret|pass(?:word)?|auth|pat|dsn|cookie)[A-Za-z0-9_\-]*)\s*([=:])\s*([^\s'\"`,;}{&]+)",
        rf"\1\2{REDACTED}",
        out,
    )
    for pattern in _TOKEN_PATTERNS[:-3]:
        out = pattern.sub(REDACTED, out)
    return out


def redact_args(args: Sequence[Any] | None) -> Tuple[List[str], bool]:
    """Sanitize CLI arguments and report whether inline secrets were detected."""
    if not args:
        return [], False

    cleaned: List[str] = []
    had_secret = False
    expect_secret_next = False

    for raw in args:
        arg = str(raw)
        if expect_secret_next:
            expect_secret_next = False
            if arg and arg != REDACTED:
                had_secret = True
            cleaned.append(REDACTED)
            continue

        lower = arg.lower()
        if arg in _SENSITIVE_FLAG_NAMES or lower in _SENSITIVE_FLAG_NAMES:
            cleaned.append(arg)
            expect_secret_next = True
            continue

        # Handle --flag=value or -k=value
        if "=" in arg and arg.startswith("-"):
            flag, val = arg.split("=", 1)
            if is_sensitive_key(flag) or looks_like_secret_value(val):
                cleaned.append(f"{flag}={REDACTED}")
                if val and val != REDACTED:
                    had_secret = True
                continue

        # Handle header value like "Authorization: Bearer xyz"
        if ":" in arg and not arg.startswith(("http://", "https://", "file://", "ws://", "wss://")):
            h_key, h_val = arg.split(":", 1)
            if h_key.strip() and is_sensitive_key(h_key.strip()) and h_val.strip():
                cleaned.append(f"{h_key}: {REDACTED}")
                had_secret = True
                continue

        # Handle URLs with credentials or sensitive query params
        if "://" in arg:
            red_url, url_secret = redact_url(arg)
            cleaned.append(red_url)
            if url_secret:
                had_secret = True
            continue

        # Handle bare secret tokens
        if looks_like_secret_value(arg):
            cleaned.append(REDACTED)
            had_secret = True
            continue

        scrubbed = redact_text(arg)
        if scrubbed != arg:
            had_secret = True
        cleaned.append(scrubbed)

    return cleaned, had_secret
