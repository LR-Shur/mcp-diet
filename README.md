<div align="center">

# 🩻 mcp-diet

**Put your bloated MCP servers on a diet — cut cold-start context by up to 98%.**  
*Zero-Dependency MCP Token X-Ray Scanner · Shareable SVG Diet Card · 3-Meta-Tool STDIO Slimming Proxy*

[![Live Calculator Demo](https://img.shields.io/badge/live%20demo-calculator-10b981?style=flat-square&logo=githubpages&logoColor=white)](https://lr-shur.github.io/mcp-diet/)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776ab?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-0%20(pure%20stdlib)-0ea5e9?style=flat-square)](#3-step-quick-start)
[![Read-Only & Redacted](https://img.shields.io/badge/privacy-read--only%20%26%20%5BREDACTED%5D-38bdf8?style=flat-square)](#security--zero-leak-pledge)
[![License: MIT](https://img.shields.io/badge/license-MIT-f59e0b?style=flat-square)](LICENSE)

[**English**](README.md) · [**简体中文**](README_ZH.md) · [**Interactive Calculator Demo ↗**](https://lr-shur.github.io/mcp-diet/)

<br />

<img src="docs/assets/terminal-demo.svg" alt="mcp-diet terminal scan: 35,505 to 558 tokens (-98.4%)" width="820" />

<br />

<img src="examples/sample_badge.svg" alt="mcp-diet SVG Diet Report Card" width="760" />

</div>

---

## Why `mcp-diet`?

Every MCP server connected to **Claude Code, Cursor, Codex, Antigravity, Windsurf, Cline, or OpenClaw** dumps all of its tool JSON schemas straight into your LLM's system prompt **before you type your first word**:

- Connect GitHub + Supabase + Playwright + Filesystem + Postgres + Context7 → **128+ tools = ~35,505 cold-start tokens** (or **44,000+ tokens** with Notion/Figma/AWS added).
- That burns **18%–22% of a 200k context window on turn 0** — slower TTFT, worse tool selection accuracy, and higher API cost on every single turn.

`mcp-diet` fixes this in three commands with **zero external dependencies** and **zero mutations to your local configs**:

| Command | What it does |
| --- | --- |
| **`mcp-diet scan`** | Read-only X-ray across all local AI client MCP configs. Ranks context whales (🔴/🟡/🟢), projects exact savings (`35,505 → 558 tokens`, `-98.4%`), and runs a lightweight security & tool-poisoning audit. |
| **`mcp-diet badge`** | Generates a crisp geek-style **SVG Diet Report Card** (`dark`/`light`, `en`/`zh`) ready for GitHub READMEs, Show HN, Reddit, or V2EX. |
| **`mcp-diet proxy`** | Production **MCP STDIO Aggregator & Slimming Proxy** (JSON-RPC 2.0) that collapses 100+ downstream tools into **3 tiny meta-tools** (`search_tools`, `describe_tool`, `call_tool`), shrinking cold-start context from **35,000+ tokens down to 558 tokens**. |

> **Try it in your browser first:** Toggle your MCP stack and export a custom SVG card at [**lr-shur.github.io/mcp-diet**](https://lr-shur.github.io/mcp-diet/).

---

## 3-Step Quick Start

### Step 1 · Install (pure Python 3.9+ stdlib, 0 third-party deps)

```bash
pip install git+https://github.com/LR-Shur/mcp-diet.git
```

<details>
<summary>Or run locally from source</summary>

```bash
git clone https://github.com/LR-Shur/mcp-diet.git
cd mcp-diet
pip install -e .
# Or without installing:
PYTHONPATH=src python -m mcp_diet --help
```

</details>

### Step 2 · X-Ray your local MCP stack & export your SVG card

```bash
# Read-only auto-discovery across Claude Code, Cursor, Codex, Claude Desktop, Antigravity, Windsurf, VS Code, Cline, OpenClaw
mcp-diet scan

# Optional: live-probe STDIO servers for exact `tools/list` token counts
mcp-diet scan --probe

# Export your shareable SVG Diet Report Card (dark/light, en/zh)
mcp-diet badge -o mcp-diet-card.svg
```

### Step 3 · Put your MCP stack on a 98% diet (`mcp-diet proxy`)

Point your AI client at `mcp-diet proxy` instead of loading 6+ bloated MCP servers directly:

```json
{
  "mcpServers": {
    "mcp-diet": {
      "command": "mcp-diet",
      "args": ["proxy", "--config", "/path/to/your/downstream_mcp.json"]
    }
  }
}
```

Benchmark real live compression on any config in 2 seconds:

```bash
mcp-diet proxy --config your_servers.json --dry-run
```

---

## How the 3-Meta-Tool Proxy Works

`mcp-diet proxy` speaks standard **MCP JSON-RPC 2.0 over STDIO** (supporting both newline-delimited JSON and LSP `Content-Length` framing) and exposes only **3 compact meta-tools (`558` cold-start tokens total)**:

```mermaid
flowchart LR
    Client["AI Client<br/>(Claude Code / Cursor / Codex / Antigravity)"]
    Proxy["mcp-diet proxy<br/>3 meta-tools (558 cold-start tok)<br/>1. search_tools (BM25)<br/>2. describe_tool (on-demand schema)<br/>3. call_tool (transparent forward)"]
    S1["GitHub MCP<br/>(42 tools · ~14k tok)"]
    S2["Supabase MCP<br/>(32 tools · ~10k tok)"]
    S3["Playwright MCP<br/>(26 tools · ~7.5k tok)"]
    S4["Filesystem / Postgres / Local MCPs<br/>(30+ tools · ~6k+ tok)"]

    Client <-->|"JSON-RPC 2.0 / STDIO<br/>-98.4% cold-start tokens"| Proxy
    Proxy <--> S1
    Proxy <--> S2
    Proxy <--> S3
    Proxy <--> S4
```

Example real benchmark against two 30-tool STDIO servers (`60 tools` total) or a 6-server dev stack (`128 tools` total):

| Stack | Before (Raw MCP) | After (`mcp-diet proxy`) | Cold-Start Saved |
| --- | --- | --- | --- |
| Typical 6-server stack (`128 tools`) | `35,505 tokens` | `558 tokens` (`~1,112` active) | **`-98.4%`** (`-34,947 tok`) |
| Sample showcase config (`140 tools`) | `44,380 tokens` | `558 tokens` (`~1,192` active) | **`-98.7%`** (`-43,822 tok`) |
| End-to-end pytest STDIO suite (`60 tools`) | `~14,500 tokens` | `558 tokens` | **`-96.1%`** |

---

## Supported Clients (Auto-Discovery)

| Client | Auto-Discovered Config Paths |
| --- | --- |
| **Claude Desktop** | `%APPDATA%/Claude/claude_desktop_config.json`, `~/Library/Application Support/Claude/...`, `~/.config/Claude/...` |
| **Claude Code** | `~/.claude.json` (global + per-project), `~/.claude/settings.json`, `./.mcp.json` |
| **Cursor** | `~/.cursor/mcp.json`, `./.cursor/mcp.json` |
| **OpenAI Codex CLI** | `~/.codex/config.toml` (`[mcp_servers.*]`) |
| **Antigravity / Gemini CLI** | `~/.gemini/antigravity/mcp_config.json`, `~/.gemini/settings.json` (+ passive schema cache) |
| **Windsurf** | `~/.codeium/windsurf/mcp_config.json` |
| **VS Code / Copilot** | User `mcp.json`, `./.vscode/mcp.json` |
| **Cline & Roo Code** | VS Code `globalStorage/.../cline_mcp_settings.json` & `mcp_settings.json` |
| **OpenClaw** | `~/.openclaw/openclaw.json`, `~/.openclaw/mcp.json` |

### Useful CLI Options

```bash
# Scan a single config file only (CI / isolated mode)
mcp-diet scan --no-autodiscover --config examples/sample_mcp_config.json

# Machine-readable JSON report (strictly redacted)
mcp-diet scan --json

# Generate Chinese / light / demo SVG cards
mcp-diet badge --demo --lang en -o examples/sample_badge.svg
mcp-diet badge --demo --lang zh --theme dark -o mcp-diet-zh.svg
```

---

## Security & Zero-Leak Pledge

`mcp-diet` is engineered for security-conscious teams:

1. **100% Read-Only Scan:** `mcp-diet scan` and `mcp-diet badge` NEVER modify any local AI client configuration file.
2. **Unconditional `[REDACTED]` Masking:** Every `env` value and HTTP `headers` value is replaced with `[REDACTED]` immediately on parse during scans — raw secrets never enter scan objects, terminal output, JSON reports, or SVG badges.
3. **Inline Argument & URL Scrubbing:** API keys (`sk-`, `ghp_`, `github_pat_`, `xoxb-`, `AIza`, `AKIA`, JWTs), `Bearer` headers, `--api-key=...`, and `user:pass@host` URLs are automatically scrubbed to `[REDACTED]` and flagged as a `HIGH` security finding.
4. **Lightweight MCP Hygiene & Tool Poisoning Audit:** Detects dangerous shell pipes (`curl | sh`, `sudo`, `rm -rf`), broad filesystem root exposure (`/` or `C:\`), unencrypted remote `http://` endpoints, unpinned `npx -y` supply-chain drift, and **MCP Tool Poisoning** (`<IMPORTANT>`, hidden prompt-injection phrases, and invisible zero-width Unicode characters in tool descriptions).

---

## Development & Tests

```bash
pip install -e ".[dev]"
pytest -v
```

## License

[MIT](LICENSE)
