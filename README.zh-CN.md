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
- 更新 `team-os`，补齐缺失的 `ship-clean` 和 [text-debt](ai_team_hub/skills/text-debt/SKILL.md)。任一目标的同名可选技能有冲突时，所有目标跳过该技能并给出警告。[全局规则模板](ai_team_hub/global-constitution.md) 随包提供，需另行审核启用。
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

## 桌面驾驶舱

Windows 可以用桌面快捷方式或 `ai-team-hub serve --app` 打开独立窗口。也可以运行 `ai-team-hub serve`，用浏览器访问。

- **岗位**左侧对照模型、任务和上下文，右侧查看选中岗位。用 ↑、↓、Home、End 切换，点击任务依赖可直接定位负责人。申请换班后会显示等待处理。
- **任务**可以追溯上游、查看受影响的下游和完工证据。**模型**集中比较各岗主备顺序、存储范围与运行回执。
- **协同**并排查看同事进展和工单。**信箱**左侧选信、右侧读正文，另有「待执行」队列。**分诊**可以按已保存规则试算去向，预览不会转发消息。

维护界面时，参阅[桌面设计规范](docs/desktop-design.md)和[截图回归说明](docs/desktop-visual.md)。

## 给岗位设置默认模型和兜底顺序

1. 在「模型」页复制目录同步口令，发给目标项目的 T3 总监。同步后刷新，在目标岗位右侧点「编辑主备」。没有目录时仍可用预设或手填，候选会标明未经验证。
2. 为每一级选择服务商实例、模型和推理强度。拖动或用上下按钮排序，第一行是主模型。同一模型可以走不同实例。编辑已有岗位时可勾选「仅本机覆盖主备模型」将主备配置保存在本机。职责和换班阈值等其他改动仍写入项目。保存不会切换现役对话或改动定时任务。
3. 需要上岗或换班时，提交动作后点「复制同步口令」，将口令发给总监。总监按 [Team OS 选模流程](ai_team_hub/skills/team-os/SKILL.md#t3-岗位模型与故障处理) 执行 T3 操作。在「模型」页核对主备配置与最近回执，在「信箱 → 待执行」查看排队动作。

编制仍用 `model_binding`，新增有序的 `model_fallbacks`。旧岗位的备选默认为空。实例 ID 须与本机 T3 一致，`effort: "default"` 使用服务商默认选项。模型目录仅存本机项目运行目录，15 分钟后需重新同步。目录收录不保证额度或连通性。

升级后若旧 MCP 连接仍看不到本机覆盖，可重新连接 Hub。驾驶舱的同步口令也会指导总监通过 `ai-team-hub mcp` 新建连接核对，无需中断现役岗位。

选模会跳过冷却中或额度已耗尽的候选。若模型目录被截断且缺少候选，先补查目录。投递后只有明确的执行前拒绝才会顺延。同一项目的各岗共享实例的限流、额度耗尽和服务不可用记录，默认冷却 60、900、120 秒。模型不存在仅影响该实例的该模型，默认冷却 300 秒。优先采用服务商回报的等待时间。下次上岗或换班重新检查主模型。中断、超时或执行状态不明时暂停，由总监核查工作树和检查点，避免重复执行。

使用 CLI 验证时，先提供含 `providers` 的 T3 能力目录。第二条命令仅预览，不建线程或投递任务。

```bash
ai-team-hub models sync --project . --file capabilities.json
ai-team-hub models plan --project . --role tech-director
```

本机覆盖文件位于 `~/.ai-team-hub/runtime/<project_key>/local_models.json`。批量设置用 `ai-team-hub models local --project . --file roles.json`，输入为以岗位 ID 为键、包含 `model_binding` 与 `model_fallbacks` 的对象。传入 `{"tech-director": null}` 可恢复该岗的项目配置。在编辑器里取消勾选并保存会把当前主备写入项目。不要在模型配置或回执中填写密钥或对话正文。

### 后台监听和用量

需要本机已运行 T3，且能调用 `t3` 命令。每个项目单独启用，桌面应用再次启动时会恢复已启用的监听。

```bash
ai-team-hub models watch --project . --once
ai-team-hub models watch --project . --start
ai-team-hub models watch --project . --status
ai-team-hub models watch --project . --stop
```

监听器约每分钟读取在岗线程的最新状态与 T3 缓存用量。发现失败或中断时，同一轮只向总监的 Hub 收件箱发一次通知。两次检查之间已被后续轮次覆盖的故障可能漏报。监听器不会唤醒对话、重放任务或刷新模型目录。自动值班岗和退役岗不参与监听。

仅使用能明确归属、最近 15 分钟查过且尚未重置的用量窗口。余额不超过 10% 时提示，确认为零才跳过。无法归属或缺失的用量视为未知。总监执行上岗、换班或恢复前需同步目录，核对实际结果后回报。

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
双方启动 `start-team-hub.cmd --lan`（或 `./start-team-hub.sh --lan`），在「协同 → 名片与同步设置」输入对方地址（如 `http://192.168.1.25:8765`）点一下**局域网双向同步**即可：
```bash
ai-team-hub sync peer --project . --url http://192.168.1.25:8765
```

---

## 送审前查下游影响

以 `quant-research` 模板为例。数据岗先登记契约，之后即使只改了上游文件，预览也会提示策略岗和测试岗需要复核。

```sh
ai-team-hub contract set --project . --name "行情5m契约" --owner data-lead --version v2 --watch "data/" --watch "schemas/**/bar.json" --impact-role strategy-lead --impact-role qa-verifier
ai-team-hub contract impact --project . --path data/bars.py
ai-team-hub contract impact --project .
ai-team-hub contract impact --project . --base main --head HEAD
```

- 三种预览选一种。重复 `--path` 传完整文件清单。不指定时检查当前工作树的暂存、未暂存和未忽略的新文件。只传 `--base` 比较该提交与工作树最终内容，两个引用则直接比较两个提交，不含工作区修改。重命名检查新旧路径。预览不拉取远端、不发送通知，转发前排除本机私有文件名。
- 岗位 `owned_paths` 与契约 `watched_paths` 都从仓库根目录匹配，区分大小写。目录以 `/` 结尾，`*` 和 `?` 限一层，独立的 `**` 可跨零到多层。旧客户端省略新字段会保留原值，`--clear-watches` 和 `--clear-impact-roles` 可分别清空。旧 `consumers` 只作说明，不自动转成岗位。
- MCP 用 `team_sync(action="upsert_contract", name=..., role_id=..., watched_paths=[...], impacted_roles=[...])` 登记，用 `team_sync(action="impact", changed_paths=[...])` 预览，也可改传 `base` 和 `head`。显式空清单表示没有文件。仅已约定契约计入下游，命中草案会提示，已废弃契约不参与。
- 先看 `direct_roles` 和 `ownership` 确认改到谁的文件，再看 `contracts` 和 `impacted_roles` 查下游。逐一核查 `unowned_paths` 和 `warnings` 中的配置缺口。没有命中不代表没有影响。按 [ship-clean](ai_team_hub/skills/ship-clean/SKILL.md) 填写 `review` 中的契约、运行、测试、文档、回滚五项证据。

历史提交也按当前编制和本机岗位状态检查。禁用、已退役岗位不计入直接归属。下游名单保留契约声明，失效岗位会触发告警。若单独修改某个命中文件时，契约负责人既不直接负责该文件，也未列为下游，报告会提示缺口。手填路径大小写不符或目录缺少尾部斜杠时会给出相近规则提示，只有准确匹配才计入结果。

旧 MCP 连接若缺少 `impact`，可新建 `ai-team-hub mcp` 连接，用 `tools/list` 核对 `team_sync` 的动作列表。也可直接使用 CLI，无需中断在岗会话。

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
