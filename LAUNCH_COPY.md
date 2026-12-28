# Launch Copy Kit — `mcp-diet`

> Ready-to-post community launch drafts for Show HN, Reddit (`r/ClaudeCode`), V2EX, and Juejin.  
> Repo: https://github.com/LR-Shur/mcp-diet  
> Live Interactive Demo: https://lr-shur.github.io/mcp-diet/

---

## 1. Show HN (Hacker News)

**Title:**
```text
Show HN: mcp-diet – X-ray and cut MCP tool context by 98% via a 3-tool STDIO proxy
```

**Body / First Comment:**
```text
Hi HN,

I built `mcp-diet`, a zero-dependency Python CLI + STDIO proxy to measure and fix MCP (Model Context Protocol) context bloat.

The problem: every MCP server you attach to Claude Code, Cursor, Codex, or Windsurf injects every single tool's JSON schema into the system prompt on turn 0. Connecting just 6 common servers (GitHub, Supabase, Playwright, Filesystem, Postgres, Context7) easily burns 35,000–44,000 tokens (~18–22% of a 200k window) before you even type "hello".

What `mcp-diet` does (pure Python 3.9+ stdlib, 0 third-party dependencies):

1. `mcp-diet scan`: Read-only auto-discovery across Claude Code, Claude Desktop, Cursor, Codex (`config.toml`), Windsurf, VS Code, Cline/Roo Code, Antigravity, and OpenClaw. It ranks context whales (red/yellow/green), supports live `--probe` (`tools/list`), and runs a lightweight hygiene check (inline secrets in args, broad `/` FS mounts, unpinned `npx -y`, and `<IMPORTANT>` / zero-width Unicode tool-poisoning patterns). All `env` and `headers` values are unconditionally replaced with `[REDACTED]` immediately on parse.
2. `mcp-diet badge`: Exports a clean dark/light SVG diet card of your local stack.
3. `mcp-diet proxy`: A standard JSON-RPC 2.0 STDIO MCP aggregator that sits in front of your downstream STDIO servers and exposes only 3 meta-tools (`search_tools` using BM25, `describe_tool` for on-demand exact schemas, and `call_tool` for transparent forwarding). Cold-start tool schema overhead drops from 35,505 tokens to 558 tokens (-98.4%).

Interactive calculator (no install required): https://lr-shur.github.io/mcp-diet/
GitHub (MIT): https://github.com/LR-Shur/mcp-diet

Install & run read-only scan:
  pip install git+https://github.com/LR-Shur/mcp-diet.git
  mcp-diet scan

Would love feedback on the 3-meta-tool UX, BM25 ranking heuristics, and what other MCP clients or security checks are worth adding next!
```

---

## 2. Reddit (`r/ClaudeCode` / `r/mcp` / `r/cursor`)

**Title:**
```text
I built a zero-dependency CLI & 3-meta-tool STDIO proxy that cuts cold-start MCP context from 35,505 → 558 tokens (-98.4%)
```

**Body:**
```markdown
If you run GitHub + Supabase + Playwright + Filesystem + Notion/Postgres MCPs in Claude Code or Cursor, your model is quietly burning **35k–44k tokens (~18–22% of a 200k window) on turn 0** just from raw tool JSON schemas — before you type a single prompt.

I got tired of guessing which server was eating my context window, so I built **`mcp-diet`** (pure Python 3.9+ stdlib, zero external dependencies, MIT licensed):

### What it does
1. **`mcp-diet scan`** — 100% read-only X-ray across Claude Code (`~/.claude.json`, `.mcp.json`), Claude Desktop, Cursor, Codex TOML, Windsurf, VS Code, Cline, and Antigravity. Ranks your biggest token hogs and flags security issues (plaintext secrets in CLI args, broad `/` root mounts, unpinned `npx -y`, and MCP Tool Poisoning / zero-width Unicode). **All `env` & header values are unconditionally masked as `[REDACTED]` on parse.**
2. **`mcp-diet badge`** — Generates a shareable dark/light SVG report card of your MCP context tax.
3. **`mcp-diet proxy`** — A real JSON-RPC 2.0 STDIO proxy that wraps all your downstream STDIO MCP servers behind **3 tiny meta-tools**:
   - `search_tools` (BM25 search across all servers)
   - `describe_tool` (fetch exact `inputSchema` strictly on demand)
   - `call_tool` (transparent execution forwarding)

**Measured result on a typical 6-server / 128-tool stack:** `35,505 → 558` cold-start tokens (**`-98.4%`**).

### Try it in 10 seconds
- **Interactive web calculator (zero install):** https://lr-shur.github.io/mcp-diet/
- **GitHub repo:** https://github.com/LR-Shur/mcp-diet

```bash
pip install git+https://github.com/LR-Shur/mcp-diet.git
mcp-diet scan
```

Happy to hear what your biggest MCP token whale turned out to be — drop your numbers below!
```

---

## 3. V2EX (`/go/create` 或 `/go/programmer`)

**标题：**
```text
开源了一个零依赖的 MCP 上下文 X 光体检与瘦身代理 mcp-diet：把冷启动 35,505 Token 压到 558 Token (-98.4%)
```

**正文：**
```text
平时重度用 Claude Code / Cursor / Codex，装了五六个常用 MCP（GitHub、Supabase、Playwright、Filesystem、Postgres 等），后来算了下账才发现：**还没发第一句话，光工具定义的 JSON Schema 就吃掉了 3.5w ~ 4.4w Token**，直接烧掉 200k 窗口的 18%–22%。

干脆用纯 Python 3.9+ 标准库（零第三方依赖）撸了一个工具 **`mcp-diet`**，今天 MIT 开源出来：

- GitHub：https://github.com/LR-Shur/mcp-diet
- 在线交互计算器（免安装先测算）：https://lr-shur.github.io/mcp-diet/

核心就 3 条命令：
1. `mcp-diet scan`：只读自动发现本机 Claude Code / Claude Desktop / Cursor / Codex (`config.toml`) / Windsurf / VS Code / Cline / Antigravity 的 MCP 配置，输出红黄绿 Token 肥胖榜，顺带做轻量安全体检（检测内联密钥、根目录挂载、未锁版本 `npx -y`、`<IMPORTANT>` / 零宽字符 Tool Poisoning）。**所有 `env` 和 `headers` 值在解析瞬间强制脱敏为 `[REDACTED]`，绝不落盘或打印。**
2. `mcp-diet badge`：一键生成中英双语、暗色/亮色 SVG 减肥战报卡片。
3. `mcp-diet proxy`：标准 MCP JSON-RPC 2.0 STDIO 聚合瘦身代理，把下游上百个工具收口为 `search_tools`（BM25 检索）+ `describe_tool`（按需拉取完整 Schema）+ `call_tool`（透明转发）3 个轻量元工具，冷启动开销直接从 `35,505` 压到 `558` Token（`-98.4%`）。

一行试用（100% 只读）：
  pip install git+https://github.com/LR-Shur/mcp-diet.git
  mcp-diet scan

欢迎 V 友拍砖、提 PR，也好奇大家本机跑完 `mcp-diet scan` 最大的吃 Token 大户是哪个 MCP？
```

---

## 4. 掘金 (Juejin)

**标题：**
```text
还没发第一句 Hello，MCP 已吃掉你 20% 上下文？开源零依赖工具 mcp-diet，一键瘦身 98.4%
```

**正文结构与首屏文案：**
```markdown
> 在线体验 MCP 上下文瘦身计算器：https://lr-shur.github.io/mcp-diet/  
> GitHub 开源仓库（MIT · 零外部依赖）：https://github.com/LR-Shur/mcp-diet

### 一、被忽视的「MCP 冷启动 Token 税」

用上 Claude Code、Cursor、Codex 之后，我们习惯性把 GitHub、Supabase、Playwright、Notion、Filesystem 全部接进 MCP 配置。

但 MCP 协议默认会在会话初始化阶段把**所有下游 Server 的完整工具 `inputSchema`** 全量注入 System Prompt：
- GitHub MCP（42 tools）≈ `13,840 tokens`
- Supabase MCP（32 tools）≈ `9,425 tokens`
- Playwright MCP（26 tools）≈ `6,890 tokens`
- 加上 Filesystem + Postgres + Context7 → **6 个服务、128 个工具、冷启动直奔 `35,505 tokens`！**

每一轮对话都在为「这次根本用不到的 125 个工具定义」重复付钱，还会明显稀释模型注意力、降低工具选择准确率。

### 二、核心解法：3 元工具按需加载（STDIO Proxy）

`mcp-diet` 用纯 Python 3.9+ 标准库实现了一个完整的 **MCP JSON-RPC 2.0 STDIO 聚合瘦身代理**，只向客户端暴露 3 个总计仅 `558 tokens` 的元工具：

1. **`search_tools`**：本地 BM25 + 字段加权检索，毫秒级从上百个下游工具中定位候选列表；
2. **`describe_tool`**：按需拉取目标 1~5 个工具的完整 JSON Schema；
3. **`call_tool`**：透明转发调用到对应下游 STDIO 子进程并返回原始结果。

实测 6 服务 128 工具组合：冷启动从 **`35,505 → 558 tokens`（暴省 `-98.4%`）**，即使算上单轮按需工作集也仅 `~1,112 tokens`。

### 三、3 步上手 & 隐私零泄漏设计

```bash
# 1. 安装（纯标准库，零重型依赖）
pip install git+https://github.com/LR-Shur/mcp-diet.git

# 2. 只读扫描本机所有 AI 客户端（所有 env/header 值强制 [REDACTED] 脱敏）
mcp-diet scan

# 3. 导出高清 SVG 战报卡片，或直接启用瘦身代理
mcp-diet badge --lang zh -o mcp-diet-zh.svg
mcp-diet proxy --config your_mcp.json --dry-run
```

同时内置轻量 MCP 安全体检，自动排查明文内联密钥、`curl | sh`、根目录挂载、未锁版本 `npx -y` 及 Tool Poisoning（`<IMPORTANT>` 与不可见零宽 Unicode 注入）。

欢迎 Star & 试用反馈：https://github.com/LR-Shur/mcp-diet
```
