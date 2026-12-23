# AI Team Hub · Team OS（跨项目多角色 AI 研发团队操作系统）

> [English](README.md) | **简体中文**

**零第三方依赖、跨 Coding Agent 引擎（T3 Code / Claude Code / Codex / OpenCode / Cursor / Antigravity）的持久化多角色 AI 团队协作体系与研发驾驶舱。**

---

## 核心解决什么问题？

1. **长会话上下文腐烂与压缩失忆**：采用**科学四维健康度**（自动压缩次数 > 实测日志体积 > 按 200K/1M 窗口分档的交互密度 > 里程碑边界 & 轮数兜底）+ **`PreCompact` / `SessionStart` 自动压缩钩子**，彻底根治压缩失忆。
2. **多 Worktree 并行盲飞**：内置并发只读 **Git Worktree 实时雷达**，一眼看穿每个岗位的分支、脏文件数和落后 `main` 的提交数。
3. **跨岗位依赖全靠人肉传话**：内置借鉴 Beads 的 **DAG 依赖任务图**（抗碰撞短哈希 ID `T-xxxx`、DFS 防环校验、上游完工自动解锁下游并推送信箱）。
4. **多人多机协同 & 发给同事零门槛**：
   - 支持 **Git 孤儿引用同步（`refs/ai-team/sync`）** 与 **局域网点对点互同步**，多人共享任务图、**接口契约（Contracts）** 与队友在线分支雷达，**绝不污染 `main` 分支历史**；
   - 支持 `pip / pipx / uvx` 标准安装与 **5 秒交互演示沙箱（`ai-team-hub demo --serve`）**；
   - 配套 **7 工具极简低 Token 标准 `stdio` MCP Server**，避免工具定义撑爆模型上下文。

---

## 系统全景图

```mermaid
flowchart LR
    A["任意 Coding Agent\n(T3 / Claude / Codex / OpenCode)"] <-->|"MCP stdio (7个低Token工具)"| M["mcp_server.py"]
    A -->|"PreCompact / SessionStart"| H["hooks.py"]
    U["项目负责人"] --> W["Web 研发驾驶舱 :8765"]
    M & H & W --> R["~/.ai-team-hub/runtime/<project>\n(四维健康 · DAG · 契约 · 信箱)"]
    R <-->|"Git 孤儿引用 refs/ai-team/sync\n(零污染 main)"| G["Git 远端"]
    R <-->|"局域网 HTTP 双向 CRDT"| P["同事驾驶舱"]
```

## 60 秒快速上手

### 1. 获取工具（零门槛任选一种）

- **方式 A（推荐给前端 / TS / Java / Go 同事 · 零 Python 环境）**：从 GitHub Releases 直接下载对应系统的单文件可执行程序（`ai-team-hub-windows-x64.exe` / `macos-arm64` / `linux-x64`，由 `.github/workflows/release.yml` 自动构建），直接运行 `./ai-team-hub install --all` 与 `./ai-team-hub demo --serve`；
- **方式 B（源码 / Python 3.10+）**：

```bash
pip install -e .
# 或者不安装直接运行源码：python cli.py --help
```

### 2. 一键接入本机所有 Coding Agent（无损，不覆盖同事原有配置）

```bash
team-hub-install --all
# 或源码目录运行：python install.py --all
```

会自动完成：
- 安装 `team-os` Skill 到所有已检测到的客户端；
- 用独立标记块无损追加入口规则（绝不覆盖同事已有规则）；
- 自动把 `PreCompact` + `SessionStart` 压缩钩子安全合并到 `~/.claude/settings.json` / `~/.codex/hooks.json`（在非 Team OS 项目下静默无操作）；
- 自动把 `ai-team-hub` MCP Server 无损注册到 `~/.codex/config.toml` / `~/.config/opencode/opencode.json`。

### 3. 一条命令体验完整演示沙箱

```bash
ai-team-hub demo --serve
# 浏览器打开 http://127.0.0.1:8765，立刻体验完整 2 工作树雷达 + 3 级 DAG 依赖 + 共享接口契约
```

### 4. 接入你的真实项目

```bash
ai-team-hub init --project /path/to/your-repo --template fullstack-app
# 按需打开驾驶舱（不需要常驻或开机自启）：
ai-team-hub serve                  # 本机访问 http://127.0.0.1:8765
ai-team-hub serve --host 0.0.0.0   # 局域网手机/同事互同步访问
```

---

## 多人 / 多机协同怎么用？（零污染 `main`）

### 方式 A · Git 孤儿引用同步（适合有 GitHub / GitLab 远端）
```bash
ai-team-hub sync snapshot --project .                # 本地打包至 refs/ai-team/sync（不产生工作区脏文件、不进 main）
ai-team-hub sync pull --project . --remote origin    # 拉取同事最新 DAG/契约并无冲突 CRDT 合并
ai-team-hub sync push --project . --remote origin    # 仅推送 refs/ai-team/sync（绝不触碰代码分支）
```

### 方式 B · 局域网一键互同步（无需任何 Git 远端）
双方启动 `start-team-hub.cmd --lan`（或 `./start-team-hub.sh --lan`），在驾驶舱第 3 页输入对方地址（如 `http://192.168.1.25:8765`）点一下**双向同步**即可：
```bash
ai-team-hub sync peer --project . --url http://192.168.1.25:8765
```

---

## 常用命令与验证

```bash
ai-team-hub status --project .
ai-team-hub worktrees --project .
ai-team-hub task list --project . --ready
ai-team-hub contract set --project . --name "行情5m契约" --owner data-lead --version v2 --consumers strategy-lead,qa-verifier
ai-team-hub configs
python -m unittest discover -s tests -v
```

完整调研与架构决策见 [docs/RESEARCH-AND-ARCHITECTURE.md](docs/RESEARCH-AND-ARCHITECTURE.md)。
