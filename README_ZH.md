<div align="center">

# 🩻 mcp-diet

**给吃掉你 20% 上下文窗口的 MCP 工具做一次 X 光体检，然后一键暴瘦 98%。**  
*零依赖本机 MCP Token X 光体检器 · 高颜值 SVG 减肥战报卡片 · 标准 3 元工具 STDIO 瘦身代理*

[![在线交互计算器](https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%20Demo-%E7%98%A6%E8%BA%AB%E8%AE%A1%E7%AE%97%E5%99%A8-10b981?style=flat-square&logo=githubpages&logoColor=white)](https://lr-shur.github.io/mcp-diet/)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776ab?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![零外部依赖](https://img.shields.io/badge/%E4%BE%9D%E8%B5%96-0%20(%E7%BA%AF%E6%A0%87%E5%87%86%E5%BA%93)-0ea5e9?style=flat-square)](#3-步极速上手)
[![只读与严格脱敏](https://img.shields.io/badge/%E9%9A%90%E7%A7%81-%E5%8F%AA%E8%AF%BB%E6%89%AB%E6%8F%8F%20%2B%20%5BREDACTED%5D-38bdf8?style=flat-square)](#安全与零泄漏承诺)
[![License: MIT](https://img.shields.io/badge/license-MIT-f59e0b?style=flat-square)](LICENSE)

[**English**](README.md) · [**简体中文**](README_ZH.md) · [**在线交互式计算器 Demo ↗**](https://lr-shur.github.io/mcp-diet/)

<br />

<img src="docs/assets/terminal-demo.svg" alt="mcp-diet 终端 X 光扫描实效：35,505 → 558 tokens (-98.4%)" width="820" />

<br />

<img src="examples/sample_badge.svg" alt="mcp-diet SVG 减肥战报卡片" width="760" />

</div>

---

## 为什么需要 `mcp-diet`？

重度使用 **Claude Code / Cursor / Codex / Antigravity / Windsurf / Cline / OpenClaw** 的开发者，往往会在本机挂上五六个 MCP Server。但你很可能没意识到：

- 只要连上 GitHub + Supabase + Playwright + Filesystem + Postgres + Context7，**128+ 个工具的完整 JSON Schema 会直接灌进 System Prompt**；
- **你连第一句 `Hello` 还没发出去，冷启动就已经白白烧掉 `35,505` Token（加上 Notion/Figma 更是高达 `44,000+` Token，占 200k 窗口的 18%–22%）！**
- 后果：首字延迟变慢、工具调用准确率下降、每一轮对话都在为“根本没用到的工具定义”重复买单。

`mcp-diet` 用 **零外部依赖的纯 Python 3.9+ 标准库**，3 条命令彻底治好 MCP 上下文肥胖症：

| 命令 | 核心能力 |
| --- | --- |
| **`mcp-diet scan`** | 只读扫描本机所有主流 AI 客户端的 MCP 配置，所有密钥自动脱敏为 `[REDACTED]`，输出彩色终端 🔴/🟡/🟢 Token 肥胖排行榜（`35,505 → 558 tokens`，暴省 `-98.4%`）与轻量安全体检（含 Tool Poisoning 投毒检测）。 |
| **`mcp-diet badge`** | 一键生成极客风 **SVG 减肥战报卡片**（暗黑/亮色、中英双语），直接贴到 GitHub README、V2EX、掘金、Reddit 或 HN。 |
| **`mcp-diet proxy`** | 真正可用的标准 **MCP STDIO 聚合瘦身代理**（JSON-RPC 2.0 over stdio），将下游上百个工具折叠为 `search_tools` + `describe_tool` + `call_tool` **3 个轻量元工具**，冷启动上下文直降至 **`558` Token**！ |

> **不想先装命令行？** 直接打开在线交互计算器体验并导出自定义 SVG 卡片：[**lr-shur.github.io/mcp-diet**](https://lr-shur.github.io/mcp-diet/)

---

## 3 步极速上手

### 第 1 步 · 一行安装（零第三方依赖）

```bash
pip install git+https://github.com/LR-Shur/mcp-diet.git
```

<details>
<summary>或从源码本地运行</summary>

```bash
git clone https://github.com/LR-Shur/mcp-diet.git
cd mcp-diet
pip install -e .
# 免安装直接运行：
PYTHONPATH=src python -m mcp_diet --help
```

</details>

### 第 2 步 · 本机只读 X 光体检 + 导出 SVG 战报卡片

```bash
# 自动发现 Claude Desktop / Claude Code / Cursor / Codex / Antigravity / Windsurf / VS Code / Cline / OpenClaw
mcp-diet scan

# 可选：主动连接 STDIO Server 拉取精确的 tools/list Schema 计算精准 Token
mcp-diet scan --probe

# 一键生成中文暗黑风 SVG 减肥战报卡片
mcp-diet badge --lang zh -o mcp-diet-zh.svg
```

### 第 3 步 · 开启 `mcp-diet proxy` 极速瘦身代理

在 Claude Code / Cursor / Antigravity 中直接接入 `mcp-diet proxy`，把下游 6~10 个膨胀 MCP 收口成 3 个元工具（总计仅 `558` 冷启动 Token）：

```json
{
  "mcpServers": {
    "mcp-diet": {
      "command": "mcp-diet",
      "args": ["proxy", "--config", "/你的路径/downstream_mcp.json"]
    }
  }
}
```

2 秒实测你的真实配置压缩比：

```bash
mcp-diet proxy --config your_servers.json --dry-run
```

---

## 3 元工具瘦身代理原理

`mcp-diet proxy` 完整实现标准 **MCP JSON-RPC 2.0 over STDIO** 协议（兼容换行分隔 JSON 与 LSP `Content-Length` 帧格式）：

1. **`search_tools`**：基于 BM25 / 关键词在所有下游 Server 中毫秒级检索候选工具，仅返回轻量摘要；
2. **`describe_tool`**：按需拉取目标工具（1~5 个）的完整 `inputSchema`；
3. **`call_tool`**：将真实调用透明转发到下游 MCP Server 并原样返回执行结果。

| 场景组合 | 瘦身前（原始 MCP） | 瘦身后（`mcp-diet proxy`） | 冷启动暴省 |
| --- | --- | --- | --- |
| 典型 6 服务开发栈（`128 tools`） | `35,505 tokens` | `558 tokens`（工作集 `~1,112`） | **`-98.4%`**（省 `34,947 tok`） |
| 示例配置组合（`140 tools`） | `44,380 tokens` | `558 tokens`（工作集 `~1,192`） | **`-98.7%`**（省 `43,822 tok`） |
| 端到端集成测试套件（`60 tools`） | `~14,500 tokens` | `558 tokens` | **`-96.1%`** |

---

## 安全与零泄漏承诺

1. **100% 只读扫描**：`scan` 与 `badge` 绝不修改你本机任何客户端配置文件。
2. **全量 `[REDACTED]` 强制脱敏**：扫描阶段读取配置时，所有 `env` 与 `headers` 的值会在解析瞬间被替换为 `[REDACTED]`，绝不进入报告、终端输出、JSON 或 SVG。
3. **命令行参数与 URL 清洗**：自动识别并脱敏 `sk-` / `ghp_` / `github_pat_` / `Bearer` / `--api-key=` / `user:pass@host` 等内联密钥，并标红告警建议迁入 `env`。
4. **轻量 MCP 安全体检**：自动标记 `curl | sh`、`sudo`、`rm -rf`、全盘根目录挂载（`/` 或 `C:\`）、明文非本机 `http://`、未锁版本 `npx -y`，以及工具描述中的 **MCP Tool Poisoning**（`<IMPORTANT>` 提示词注入与零宽隐藏 Unicode 字符）。

---

## 本地开发与测试

```bash
pip install -e ".[dev]"
pytest -v
```

## 开源协议

[MIT License](LICENSE)
