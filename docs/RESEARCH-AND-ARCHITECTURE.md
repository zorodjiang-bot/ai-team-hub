# AI Team Hub (Team OS) · 前沿生态调研与 v2 架构决策

> 汇总自中英文开发者社区（GitHub、Hacker News、Reddit、Anthropic/OpenAI/MCP 官方规范、Linux.do、V2EX、掘金、知乎）在多 Agent 编程编排、Worktree 隔离、上下文压缩恢复与 MCP/Skills 标准化方面的实战经验与踩坑总结。

---

## 一、行业格局与标准收敛

当前 Coding Agent 生态已稳定收束为**三层正交开放标准**：

| 层级 | 开放标准 | 职责边界（防指令污染） |
| :--- | :--- | :--- |
| **静态上下文层** | `AGENTS.md` / `CLAUDE.md` / `GEMINI.md` | 极简项目地图与核心铁律（会话启动必读，严格控体积） |
| **流程技能层** | **Agent Skills (`SKILL.md`)** | 按需加载的多步骤团队协作协议（分诊、换班、L1/L2/L3 护栏） |
| **运行时工具层** | **MCP (Model Context Protocol)** + **Hooks** | 确定性读写共享状态、任务 DAG、信箱、压缩前后自动检查点 |

---

## 二、同类代表项目横向对标

| 项目 / 路线 | 代表能力 | 社区实战痛点 / 生态空白 |
| :--- | :--- | :--- |
| **Vibe Kanban / Conductor / Multica** | Git Worktree 并行隔离 + 可视化看板 + Diff 审阅 | 偏“一次性任务卡片”，**缺乏长期持久化岗位编制、代际交接（G1→G2→G3）与上下文腐烂治理** |
| **Claude Code Agent Teams** | 官方原生子团队拆分与并行 | **强绑定单一模型与客户端**，多工具协作团队（Codex/OpenCode/Antigravity 混用）无法复用 |
| **Gastown / 无约束 Swarm** | 高度自治的 Agent-to-Agent 自由协作 | 社区普遍反馈**复杂度高、容易无限互聊烧爆 Token、难以审计追责** |
| **Beads (Steve Yegge)** | Git 友好依赖图（DAG）+ `ready/claim/close` 断点续传 | 解决任务状态失忆极佳，但**不管团队组织、角色权限边界、前台分诊与可视化管理台** |
| **Superpowers + Oh-My-OpenCode** | 严苛 Spec-First + TDD 工程闭环 | 社区血泪教训：多层规则叠加极易产生**指令污染（Instruction Pollution）**，不同层职责必须正交 |

---

## 三、AI Team Hub v2 核心架构升级决策

基于上述调研，v2 聚焦 3 项高杠杆能力，继续坚持 **Python 3.10+ 零第三方依赖、跨平台（Windows/macOS/Linux）、不脏项目 Git** 的工程铁律：

1. **标准 `stdio` MCP Server (`mcp_server.py`)**
   - 严格遵守 MCP 规范：**单行换行分隔 JSON-RPC 2.0**、UTF-8 编码、零非协议 `stdout` 输出（诊断全走 `stderr`），兼容 `2024-11-05` / `2025-03-26` / `2025-06-18` / `2025-11-25` 协议协商。
   - **防 Tool Token 膨胀设计**：合并为 **6 个高密度粗粒度工具**（`team_status`、`team_route`、`team_heartbeat`、`team_tasks`、`team_inbox`、`team_handoff`），并同步暴露只读 **MCP Resources**（`team://...`），避免把冗长文档塞进每次工具定义。
2. **Beads 启发的跨岗位任务依赖图（DAG）+ 压缩生命周期钩子（`hooks.py`）**
   - 共享任务图保存在 `~/.ai-team-hub/runtime/<project_key>/tasks.json`（所有 worktree 共享、原子替换落盘），内置 **DFS 环路检测**、**上游完工自动解锁下游**、**自动写入下游岗位信箱与协作事件流**。
   - 借鉴 Claude Code / Codex / OpenCode 最强防失忆模式：**`PreCompact` 钩子**（压缩前自动累加 `compaction_count`、落盘精炼脱敏快照）+ **`SessionStart` 钩子**（压缩/恢复后输出 `<team-os-recovery>` 短注入，≤30 行防反向膨胀）。
3. **研发驾驶舱升级（Git Worktree 实时雷达 + DAG 看板 + 模板导入导出 + 一键配置中心）**
   - 只读并发扫描 `git worktree list --porcelain`，精确展示每个 worktree 的当前分支、HEAD 短 SHA、脏文件数、相对默认主线的 `↑ahead / ↓behind` 偏移量，并自动挂载到对应岗位卡片；
   - 新增可视化 **任务依赖图（DAG）看板**、**无路径泄漏的团队模板 JSON 导入/导出**，以及 **MCP / Hooks 跨端配置一键复制中心**。
4. **多人多机协同与标准分发（v2.1 新增）**
   - **抗碰撞短哈希任务 ID（`T-xxxx`）+ LWW-CRDT 无冲突合并**：多名同事离线并发建任务不撞号，合并时自动执行环路防死锁与下游任务自动解锁。
   - **双通道同步（零污染 `main` 分支）**：
     - **通道 A · 纯 Git 孤儿引用 (`refs/ai-team/sync`)**：直接调用底层 Git plumbing（`hash-object` / `mktree` / `commit-tree` / `update-ref`），每次远程拉取合并自动保留双亲（local + remote）实现严格 Fast-Forward 推送，**零工作区脏文件、零 `main` 提交污染**；
     - **通道 B · 局域网点对点 HTTP 双向同步**：无需 Git 远端，同事间通过局域网地址一次请求完成双向 CRDT 合并（任务图、共享接口契约 `Contracts` 与在线分支雷达）。
   - **标准 Python 命名空间包（`ai_team_hub`）**：`pyproject.toml` 规范打包，暴露 `ai-team-hub` / `team-hub-mcp` / `team-hub-install` 三个命令入口，绝不污染用户 `site-packages` 顶层命名空间，并内置 5 秒交互演示沙箱（`ai-team-hub demo --serve`）。
5. **跨同事“个人总监代理”闭环（v2.2 新增 · 对标 `mcp_agent_mail` / `Entire` / `Beads` 踩坑复盘）**
   - **每人独占 Git 隐藏通道 (`refs/ai-team/peers/<slug>`)**：借鉴 `Entire`（`refs/entire/checkpoints/*`）并规避单 Ref 并发推送 `non-fast-forward` 冲突以及 `Beads` 隐藏 worktree / Dolt 服务器过重问题；每人只推自己的通道，拉取时单条 `git fetch` 拉全队状态（向下兼容读取旧 `refs/ai-team/sync`），绝不触碰 `main` 或 `feature/*` 分支。
   - **总监增量简报（Director Digest）+ 已跟踪文件撞车预警**：借鉴 `mcp_agent_mail` 文件租约预警思路，但严格限定 `--untracked-files=no`（仅扫描 Git 已跟踪改动路径，绝不泄露个人未跟踪隐私文件）；支持本地已读游标 `last_seen_cursor` 增量对比，实现“查同事相对上次干了啥”0 等待、0 对方 Token。
   - **对外身份 & 总监代理映射（`peer_profile.json`）+ 跨同事异步问答工单（Tickets）**：每位成员在 Web Cockpit 指定自己的对外称呼、`peer_slug` 和对外总监代理岗位；队友只需按称呼/`peer_slug` 提问即可自动投递到对方指定总监信箱（无需记住对方内部岗位名）。内置 **L2 ≤ 2 轮自动升级人类熔断**与 `<untrusted-peer-ticket>` 防 Prompt 注入包裹。
   - **亚 50ms 非阻塞 `SessionStart`**：启动钩子严禁同步阻塞网络拉取，仅本地快读缓存并可选脱离主进程后台 `git fetch`（强制 `GIT_TERMINAL_PROMPT=0` + 非交互 SSH）。
