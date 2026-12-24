# AI Team Hub · Team OS（跨项目多角色 AI 研发团队操作系统）

> [English](README.md) | **简体中文**

![AI Team Hub — 跨引擎多角色 AI 团队状态控制面](docs/assets/cover-banner.png)

**零第三方依赖、跨 Coding Agent 引擎（T3 Code / Claude Code / Codex / OpenCode / Cursor / Antigravity）的持久化多角色 AI 团队协作体系与研发驾驶舱。**

---

## 核心解决什么问题？

1. **长会话上下文腐烂与压缩失忆**：采用**科学四维健康度**（自动压缩次数 > 实测日志体积 > 按 200K/1M 窗口分档的交互密度 > 里程碑边界 & 轮数兜底）+ **`PreCompact` / `SessionStart` 自动压缩钩子**，彻底根治压缩失忆。
2. **多 Worktree 并行盲飞**：内置并发只读 **Git Worktree 实时雷达**，一眼看穿每个岗位的分支、脏文件数和落后 `main` 的提交数。
3. **跨岗位依赖全靠人肉传话**：内置借鉴 Beads 的 **DAG 依赖任务图**（抗碰撞短哈希 ID `T-xxxx`、DFS 防环校验、上游完工自动解锁下游并推送信箱）。
4. **多人多机协同 & 发给同事零门槛**：
   - **每人独占 Git 隐藏通道（`refs/ai-team/peers/<slug>`）**：每人只推自己的通道，**数学上 0 并发推送冲突、绝不碰 `main` 或 `feature` 分支**；同时支持局域网点对点双向互同步；
   - **总监增量简报（Director Digest）+ 文件撞车预警**：直接问你的 AI 总监“同事小李相对上次干了啥？”，立刻基于已读游标返回增量提交、任务完工、接口契约变更以及**已跟踪文件修改碰撞预警**（0 等待、0 消耗对方 Token、严格不扫描未跟踪隐私文件）；
   - **跨同事总监异步工单（Tickets）**：无需记对方内部岗位名，按同事称呼/`peer_slug` 提问自动投递到对方在前端驾驶舱指定的“对外 AI 总监代理”，内置 **L2 最多 2 轮熔断**与 `<untrusted-peer-ticket>` 防注入安全包裹；
   - **亚 50ms 非阻塞 `SessionStart` 钩子**：本地快读缓存绝不卡死编辑器启动，可选脱离主进程后台静默拉取（`GIT_TERMINAL_PROMPT=0`）；
   - 支持单文件零 Python 可执行程序 / `pip` 安装 / **5 秒演示沙箱（`ai-team-hub demo --serve`）** 与 **7 工具低 Token 标准 `stdio` MCP Server**。

---

## 系统全景图

```mermaid
flowchart LR
    A["任意 Coding Agent (T3 / Claude / Codex / OpenCode)"] <-->|"MCP stdio (7个低Token工具)"| M["mcp_server.py"]
    A -->|"PreCompact / SessionStart"| H["hooks.py"]
    U["项目负责人"] --> W["Web 研发驾驶舱 :8765"]
    M & H & W --> R["~/.ai-team-hub/runtime/project_key (四维健康 · DAG · 契约 · 信箱)"]
    R <-->|"每人独占隐藏 Ref refs/ai-team/peers/* (0 冲突 · 零污染 main)"| G["Git 远端"]
    R <-->|"局域网 HTTP 双向 CRDT"| P["同事驾驶舱"]
```

### 跨同事总监协作时序图（不碰 `main`，不影响 `feature` 分支）

```mermaid
sequenceDiagram
    autonumber
    participant ColAI as 同事AI总监(feat/b)
    participant RefB as refs/ai-team/peers/lisi
    participant RefA as refs/ai-team/peers/zhangsan
    participant MyAI as 我的AI总监(feat/a)
    participant Me as 我

    ColAI->>RefB: 推送轻量 Digest + 已跟踪改动文件(0冲突、不碰main)
    Me->>MyAI: "帮我看看李四相对上次干了啥？"
    MyAI->>RefB: 一条 fetch 拉取全部队友通道(工作区代码0变动)
    MyAI-->>Me: 秒回相对上次增量 + 文件撞车预警(0等待、0对方Token)
    Me->>MyAI: "帮我问下李四删掉 tier 字段会不会影响计费？"
    MyAI->>RefA: 写入工单 Q-xxxx 并推送自己的通道 refs/ai-team/peers/zhangsan
    Note over ColAI,RefA: 李四下次启动(SessionStart亚50ms读缓存+后台静默拉)自动路由给其对外总监代理，标记为只读防注入数据，最多2轮L2熔断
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

### 方式 A · 每人独占 Git 隐藏通道（推荐 · 0 推送冲突 · 绝不碰 `main`）
```bash
ai-team-hub sync profile --project . --owner "张三" --slug zhangsan --director tech-director
ai-team-hub sync pull --project . --remote origin                       # 一次拉取全部队友通道 refs/ai-team/peers/*
ai-team-hub sync push --project . --remote origin --note "完成计费契约"   # 仅推自己的 refs/ai-team/peers/zhangsan
ai-team-hub sync digest --project . --peer 李四 --fetch                  # 查同事相对上次增量 + 文件修改撞车预警
ai-team-hub sync ask --project . --to 李四 --subject "接口核查" --body "tier 字段还保留吗？" --push
ai-team-hub sync reply --project . --id Q-xxxx --body "保留默认值 starter" --push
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
