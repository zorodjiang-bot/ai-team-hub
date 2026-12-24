# AI Team Hub（Team OS）架构设计：面向多 Coding Agent 与多人协作的零依赖状态控制面

![AI Team Hub — 面向多 Coding Agent 与多人协作的零依赖状态控制面](assets/cover-banner.png)

> 项目仓库：[github.com/zorodjiang-bot/ai-team-hub](https://github.com/zorodjiang-bot/ai-team-hub) ｜ 协议：MIT ｜ 运行时：Python 3.10+ 标准库（零第三方依赖，提供 Windows / macOS / Linux 免 Python 独立二进制）

随着 Claude Code、OpenAI Codex、OpenCode、Cursor 与 T3 Code 进入日常工程交付，单仓库同时运行多个 Coding Agent 已成为常态。当并发会话数超过 3 个、开发周期跨越多天、或团队多名工程师混用不同 Agent 客户端并行开发时，瓶颈往往不再是单次代码生成质量，而是**状态管理、上下文衰减与跨节点同步**。

本文围绕开源项目 **AI Team Hub（Team OS）**，以一个标准的跨端全栈项目（**ACME SaaS · Billing v2 订阅计费升级**，含架构总控、后端、前端、测试四类职责及多开发者并行分支）为例，系统拆解其三层状态隔离、四维上下文换代、任务 DAG、确定性路由，以及基于 Git 隐藏孤儿引用的多人无锁协作协议。

---

## 1. 问题定义：多 Agent 工程协作的四个系统性失效模式

在实际多窗口、多 Worktree 研发中，缺乏独立控制面通常会暴露出四类确定性缺陷：

1. **有损压缩导致的不变量遗忘（Compaction Amnesia）**
   长会话触发客户端自动上下文压缩时，摘要模型倾向于保留近期对话细节而静默丢弃早期确立的架构红线、否定约束与已证伪方案，导致 Agent 在后续轮次重复引入已被否决的实现。
2. **多 Git Worktree 控制面盲区**
   多个 Agent 分别在独立 `git worktree` 中修改代码时，缺乏统一视图追踪各工作树的脏文件数、分支与 `main` 的超前/落后偏移，以及定时自动作业的执行状态。
3. **跨角色同步成本与入口熵增**
   上游接口变更后依赖人工跨窗口搬运结论；临时开启的新对话缺乏统一路由约束，容易绕过专责上下文直接修改代码，或与无人值守的定时任务相互干扰。
4. **多人并发协作的 Git 耦合悖论**
   若将多 Agent 协作状态直接提交到业务分支，会产生大量元数据噪声与合并冲突；若引入集中式 SaaS 服务，则破坏本地优先（Local-First）与数据边界，且难以兼容混用不同 Coding Agent 客户端的团队成员。

---

## 2. 系统架构：三层存储隔离与瘦 MCP 控制面

AI Team Hub 将“静态组织拓扑”“本机动态运行态”与“跨节点同步数据”严格解耦为三层，避免控制面状态污染业务代码仓库：

```mermaid
flowchart LR
    subgraph Agents["异构 Coding Agent 客户端"]
        C1["Claude Code / Codex"]
        C2["OpenCode / Cursor"]
        C3["Antigravity / T3 Code"]
    end

    Agents <-->|"MCP stdio（7 工具 + Resources）"| MCP["mcp_server.py"]
    Agents -->|"PreCompact / SessionStart 钩子"| Hooks["hooks.py"]
    Dev["开发者 / 研发负责人"] --> Cockpit["本地 Web 驾驶舱 (:8765)"]

    subgraph Repo[".ai-team/（Git 跟踪，零本机路径）"]
        StaticCfg["team.json（编制 / 路由词 / 护栏）"]
        StaticDoc["roles/*.md（≤200 行交接档案）"]
    end

    subgraph Runtime["~/.ai-team-hub/runtime/project_key/（跨 Worktree 共享）"]
        RtState["state.json（四维健康度 / 代次）"]
        RtDag["tasks.json & contracts.json（DAG / 契约）"]
        RtMail["inbox/ & checkpoints/（信箱 / 快照）"]
    end

    MCP --> Runtime
    Hooks --> Runtime
    Cockpit --> Runtime
    MCP --> Repo
    Cockpit --> Repo
    Runtime <-->|"Per-Peer Git Orphan Refs"| Remote[("Git 远端 refs/ai-team/peers/*")]
    Runtime <-->|"局域网 HTTP CRDT 回退"| Peer["同事本地驾驶舱"]
```

### 关键架构决策

- **三层路径边界**：
  - `.ai-team/` 入仓跟踪，仅存放跨机器可移植的静态编制与精炼交接文档，严禁写入本机绝对路径或临时会话 ID；
  - `~/.ai-team-hub/runtime/<project_key>/` 按主仓库规范路径哈希隔离，同一仓库下的全部 `git worktree` 共享一份控制面数据，始终保持业务工作区 `git status` 干净；
  - 跨开发者同步层完全独立于业务分支，通过 Git 底层对象命令写入隐藏引用空间。
- **瘦 MCP 工具面（7 Tools）**：
  MCP Server 仅暴露 `team_status`、`team_route`、`team_heartbeat`、`team_tasks`、`team_inbox`、`team_handoff`、`team_sync` 七个聚合工具。将工具数量收敛在个位数，可将每次请求的 Tool Schema 上下文占用控制在极低水平，避免控制面工具自身挤占代码推理窗口。

---

## 3. 单人多角色研发：把离散对话收敛为确定性工作流

### 3.1 个人使用能带来什么直接好处？

单人同时用多个 AI 窗口写一个稍具规模的项目时，最大的消耗不是写代码本身，而是反复解释上下文、来回复制粘贴和人工盯分支。接入 AI Team Hub 后的变化非常直观：

| 日常开发痛点 | 传统多窗口手搓 | 接入 AI Team Hub 之后 |
| :--- | :--- | :--- |
| **长会话聊着聊着变傻、忘规矩** | 聊半天触发自动压缩，前面定好的架构红线和踩过的坑全丢，AI 反复把否决过的方案再写一遍 | 像汽车仪表盘一样盯着压缩次数、对话体积和调用密度；快超限时自动把核心事实压进 ≤200 行交接档案，拉起满血新窗口无缝接班，省去重新科普半小时 |
| **多分支 / 多 Worktree 并行盲飞** | 开 3~5 个窗口写不同模块，切来切去忘了哪个目录有脏文件、哪个分支落后 `main`、定时任务昨晚有没有挂 | 驾驶舱一屏看全每个岗位的分支、脏文件数、主线偏差和定时作业状态，不用挨个目录敲 `git status` |
| **跨模块接力全靠人肉传话** | 后端改完接口要手动把字段粘给前端窗口，前端改完再手动切测试窗口催回归 | 任务按前置依赖串成流水线，后端提交代码并点完工后，前端阻塞任务自动解锁并把最新接口契约送进信箱，切窗口直接开工 |
| **碎片时间随手提需求容易乱套** | 临时想到个 Bug，要么翻半天找旧窗口，要么新开空白窗口导致不懂背景的 AI 瞎改一通 | 随便新开窗口发一句话（甚至语音转文字），前台自动按职责派给对应专责窗口排队处理，顺手归档空壳临时会话 |

### 3.2 个人开发的四个典型实战场景

以 **ACME SaaS · Billing v2** 个人全栈开发为例，单名开发者可将工程拆分为 4 个固定岗位（`tech-director` 全局总控、`backend-dev` 服务端、`frontend-dev` 前端、`qa-verifier` 回归测试），临时专题按需拉起流动岗位（`ephemeral`），后台定时巡检纳管为自动化类（`automation`）：

1. **场景一 · 碎片时间随手提需求，自动派单不留垃圾窗口**
   开发者在通勤或看文档时想起“结账接口并发重试缺少幂等键校验”，无需在十几个历史会话里翻找后端窗口，直接新建空白会话丢出这句话。前台路由 `team_route` 自动命中 `backend-dev`：若后端 AI 正在跑测试则自动排进队列，若空闲则直接唤醒处理，同时把这条空壳临时会话自动折叠归档。
2. **场景二 · 前后端与测试自动接力，告别跨窗口复制粘贴**
   开发计费 v2 时，总控一次性建好三级依赖链（后端实现 `POST /api/v2/checkout` → 前端对接结账页 → QA 回归验证）。当 `backend-dev` 写完代码、登记接口契约 `C-704c` 并附带 commit 标记完工后，系统自动将 `frontend-dev` 的阻塞任务解锁为 `Ready` 并投递信箱。开发者切进前端窗口只需让 AI 拉取就绪任务，AI 自动读取最新契约和提交记录开工，全程零人工转述。
3. **场景三 · 连续攻坚数小时后的无痛换班，不降智、不复发旧坑**
   `backend-dev` 连续处理复杂计费逻辑 3 小时，触发自动压缩且日志体积亮起黄灯。系统在当前子任务收口时触发代际换班：`G1` 将已落地的表结构、关键约束和待办压实进 ≤200 行的交接档案，`G2` 以全新满血上下文接棒继续写单测，`G1` 归档留底。换班过程不到一分钟，旧坑不复发，推理精度恢复初始水平。
4. **场景四 · 一次性插队专题用完即走，不污染主线上下文**
   上线前临时需要编写一次性历史订单清洗脚本。若直接塞进 `backend-dev` 会把大量脏数据细节混入主研发上下文；此时拉起流动岗位 `data-migration` 在独立 Worktree 跑完校验，合入后直接退场归档，主研发岗位的上下文与工作区始终保持干净。

![ACME SaaS 演示项目总览、四维健康度与 Worktree 状态](assets/cockpit-overview-dark.png)

### 3.3 底层机制：四维上下文健康度状态机与生命周期钩子

相比仅凭对话轮数或主观体感判断何时重开会话，AI Team Hub 采用按信号可靠性排序的四维状态机，并按模型上下文窗口（`200K 档` / `1M 档`）自动分档：

| 优先级 | 监控维度 | 1M 档黄灯 / 红灯阈值 | 200K 档黄灯 / 红灯阈值 | 设计依据 |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **自动压缩次数（`compactions`）** | `≥ 1` / `≥ 2` | `≥ 1` / `≥ 2` | 硬信号：发生即意味着原始约束已被有损摘要 |
| **2** | **实测日志体积（`transcript_kb`）** | `800 KB` / `1200 KB` | `400 KB` / `650 KB` | 反映实际 Token 负载，不受单轮工具调用长短干扰 |
| **3** | **交互密度（`itemCount`）** | `1500` / `2400` | `800` / `1400` | 覆盖工具调用密集型会话的注意力稀释 |
| **4** | **里程碑边界与轮数兜底（`runs`）** | `35` / `50` | `20` / `30` | 阶段收尾时零损耗换代，轮数作最终兜底 |

```mermaid
stateDiagram-v2
    [*] --> Green: 新代次上岗 Gn
    Green --> Yellow: 触发任一黄灯阈值（压缩≥1 或日志/密度达预警线）
    Yellow --> Red: 触发任一红灯阈值（压缩≥2 或达强制上限）
    Yellow --> Handoff: 当前子任务到达里程碑边界
    Red --> Handoff: 立即执行代际换班

    state Handoff {
        [*] --> Distill: 压实最新事实至 roles/role_id.md（硬限 ≤200 行）
        Distill --> Spawn: 拉起 Gn+1（仅注入静态编制 + 交接档案 + Ready 任务）
        Spawn --> Archive: team_heartbeat 切主并归档折叠 Gn（保留审计底账）
    }
    Handoff --> Green: 恢复满血上下文
```

针对 **Claude Code** 与 **Codex CLI**，内置安装器可无损挂载两类生命周期钩子（对非 Team OS 仓库静默空操作）：
- **`PreCompact`**：在客户端压缩前落盘脱敏检查点至 `checkpoints/<role_id>.json` 并递增压缩计数；
- **`SessionStart`**：在压缩恢复或会话重启时，以亚 50ms 延迟从本地状态合成一段 `≤25` 行的 `<team-os-recovery>` 紧凑恢复块（包含当前岗位、分支/HEAD、四维健康告警、未读信箱、就绪任务），避免失忆后偏航。

### 3.4 底层机制：跨岗位任务 DAG 与接口契约（Contracts）

跨岗位前置依赖通过有向无环图（DAG）维护，节点采用抗冲突短哈希 ID（如 `T-5d7c`），创建与更新时内置 DFS 环路检测：

- `backend-dev` 执行 `T-5d7c`（Billing v2 幂等扣款 API）并登记状态为 `agreed` 的接口契约 `C-704c`（约定 `POST /api/v2/checkout` 请求头与返回结构）；
- `frontend-dev` 的 `T-7747` 声明 `blocked_by: ["T-5d7c"]`，`qa-verifier` 的 `T-56b4` 声明 `blocked_by: ["T-7747"]`；
- 当上游调用 `team_tasks(action="complete", evidence="<commit>")` 时，引擎自动将下游阻塞节点流转为 `ready`，并向对应岗位信箱写入带提交证据的解锁通知，消除人工跨窗口催办。

![跨岗位 DAG 任务依赖看板与共享接口契约](assets/cockpit-dag-dark.png)

### 3.5 底层机制：确定性前台分诊与自动定时作业豁免

当开发者在任意新建临时会话中输入诉求时，系统通过确定性路由引擎 `team_route` 收敛入口，同时对定时自动作业实施规则与代码双层豁免：

```mermaid
flowchart TD
    Msg(["会话收到首条输入"]) --> RoleCheck{"已登记现役岗位 或 定时/Cron/Webhook 自动作业?"}
    RoleCheck -->|"是（最高优先级豁免）"| ExecLocal["原地执行，严禁转派或归档"]
    RoleCheck -->|"否（人类新建临时会话）"| EscCheck{"命中逃生口令（如：别转 / 原地聊）?"}
    EscCheck -->|"是"| ExecLocal
    EscCheck -->|"否"| RouteCall["首轮强制调用 team_route（禁止主观跳过）"]
    RouteCall --> AutoGuard{"代码层正则检测到自动定时作业特征?"}
    AutoGuard -->|"是（短路兜底）"| ExecLocal
    AutoGuard -->|"否"| Intent{"输入是否包含具体可执行诉求?"}
    Intent -->|"具体任务（单岗命中 / 跨岗归总监）"| Forward["转发目标会话（运行中 queue / 空闲 auto）并归档临时空壳"]
    Intent -->|"仅简短开场白（尚无细节）"| Guide["禁止临时会话越权承接，返回目标岗位与总监直达链接"]
```

在 Web 驾驶舱的总览页，只读 **Git Worktree 实时雷达** 与 **自动定时作业雷达（Scheduled Jobs）** 同屏呈现各工作树脏文件数、主线偏移及项目内定时作业的排程、固定线程复用模式（`freshSession`）、上次执行状态与归口负责岗位。

![前台分诊配置、路由模拟器与便携团队蓝图](assets/cockpit-triage-dark.png)

---

## 4. 多人多引擎团队协作：Per-Peer Git Orphan Refs 与无锁同步

### 4.1 团队使用能带来什么直接好处？

多人并行用 AI 开发同一个代码仓库时，真正拖慢交付的往往不是写代码速度，而是**信息不对齐、合并撞车、工具不统一**。接入 AI Team Hub 的团队协作层后，日常协同获得五项直接收益：

| 团队协作痛点 | 传统协作方式 | 接入 AI Team Hub 之后 |
| :--- | :--- | :--- |
| **查队友进度靠群里 @ 人或人工翻 commit** | 打断对方写代码等回复，或者自己切分支看几十条提交记录 | 本地 AI 总监一键拉取队友隐藏通道，几秒内输出“相对上次检查的新增提交、完工任务与接口变化”，**零打扰、零等待、零消耗队友 Token** |
| **改了同一个文件，提 PR 才发现大面积冲突** | 各自埋头写三天，合代码时满屏红字冲突返工 | 自动比对各人已受 Git 跟踪的改动源码路径（绝不扫描未跟踪隐私文件），动手阶段就亮撞车预警，提前划清边界 |
| **跨分支问接口细节，来回贴代码截屏** | 聊天软件问一句等半天，对方还得翻代码、复制粘贴解释 | 按同事名字直接发异步工单，对方 AI 总监在只读安全沙盒里查完本地代码，自动起草带文件路径和行号证据的答复，对方确认即回传 |
| **队员工具和习惯不统一，推不动统一规范** | 强推单一付费 IDE 阻力大，有人用 Claude Code、有人用 Codex/Cursor | 跨引擎完全互通，各人内部怎么拆岗位互不干涉，只需在驾驶舱指定一个对外总监角色和称呼即可联通 |
| **怕协作元数据弄脏 `main` 或增加运维负担** | 提交元数据进业务分支易起冲突；自建协同后端又多一套服务要维护 | 零中心服务器，走每人独占的 Git 隐藏引用通道（`refs/ai-team/peers/<slug>`），`main` 与业务分支零污染、并发推送零冲突；非 Python 队员下载单文件二进制 2 分钟接入 |

### 4.2 团队协作的四个典型实战场景

以 **Alice**（使用 Claude Code / T3 Code 负责前端与契约）和 **Bob**（使用 Codex / OpenCode 在 `feat/billing-v2` 负责后端）共建 **ACME SaaS · Billing v2** 为例：

1. **场景一 · 上午开工先看队友增量进展，省去早会逐条对齐**
   Alice 早上准备对接前端结账页，不确定 Bob 昨晚是否已定稿后端字段。Alice 无需发即时消息打扰可能还没开机的 Bob，直接让本地 AI 总监查询 Bob 的增量简报：AI 自动拉取 `refs/ai-team/peers/bob`，按本地已读游标只列出相对昨天的新增 commit、已签字的接口契约 `C-704c` 与请求体变化，Alice 直接基于最新契约开写。
2. **场景二 · 两人改到同一公共模块，写代码阶段提前避撞**
   Bob 在 `feat/billing-v2` 顺手重构了公共校验文件 `billing/validators.py`，而 Alice 在另一条分支也正准备修改同一文件。Alice 本地同步后立刻触发文件撞车预警，清楚标出碰撞路径与 Bob 的修改摘要，双方在真正大改之前花 1 分钟划清职责，避开提 PR 后的高成本解冲突。
3. **场景三 · 跨同事异步技术核查，AI 代读代码带证据答复**
   Alice 写页面时不确定“移除旧版 `tier` 字段会不会破坏后台账单导出”，直接让本地总监给 Bob 发起工单 `Q-96ab`。Bob 下次打开终端或编辑器时，启动钩子在 50ms 内提示收到来自 Alice 的只读核查工单；Bob 的对外 AI 总监在只读防注入边界内检索 `feat/billing-v2` 代码库，定位到导出脚本引用位置并起草带路径证据的答复（需保留默认值 `starter`），Bob 看一眼确认即可回传，不打断深度编码节奏。
4. **场景四 · 非 Python 队员与异构客户端零门槛入队**
   团队新加入的 Go / 前端工程师本机未安装 Python，也习惯使用 Cursor 或 OpenCode。直接下载对应系统的单文件可执行程序，运行 `ai-team-hub install --all` 并在驾驶舱填好个人称呼与对外总监角色，即可立刻融入现有团队的任务 DAG、共享契约与隐藏同步通道，个人原有的规则与插件配置零破坏。

### 4.3 底层机制：无工作区 Git Plumbing 与每节点独占引用

当团队中多名工程师并行开发同一仓库时，底层核心难题在于：**如何在不污染 `main` 分支、不产生合并冲突、且不依赖中心服务器的前提下，让彼此的 AI 具备全局态势感知？**

早期方案常尝试将所有人的协作状态写入同一条分支或同一个共享引用（如单一 `refs/ai-team/sync`），但在并发推送时仍会触发 `non-fast-forward` 竞争。

AI Team Hub 采用 **Per-Peer Orphan Refs** 模型：每名开发者拥有独立的隐藏引用命名空间 `refs/ai-team/peers/<peer_slug>`。写入过程完全绕过 Git 工作区与暂存区（Index），直接通过底层 Plumbing 命令构造孤儿提交：

1. `git hash-object -w --stdin`：以原始 UTF-8 字节流写入 JSON 快照 Blob（避免 Windows LF/CRLF 转换破坏对象哈希）；
2. `git mktree`：构造仅包含该快照的单层树对象；
3. `git commit-tree`：生成无工作区副作用的提交对象；
4. `git update-ref refs/ai-team/peers/<slug> <commit>`：原子更新本机专属引用。

同步阶段，推送仅涉及个人独占引用（`git push origin refs/ai-team/peers/alice`），数学上不存在跨人推送冲突；拉取则通过单条通配符 Refspec 汇聚全队状态：

```bash
git fetch origin "+refs/ai-team/peers/*:refs/ai-team/remote-peers/*"
```

业务分支 `main` 与所有 `feature/*` 的提交历史保持零增量、零污染。对于无 Git 远端的局域网环境，内置 HTTP CRDT 端点（`POST /api/projects/<key>/sync/exchange`）提供同等语义的双向状态合并。

### 4.4 底层机制：Authoritative-Owner CRDT 合并与因果序防覆盖

在多节点中继转发（例如节点 C 转发其缓存的节点 B 旧状态）或高速 CI 同秒写入场景下，单纯基于时间戳的 Last-Write-Wins（LWW）会导致陈旧二手缓存覆盖权威属主数据。合并算法实施三项硬约束：

- **单调递增版本号（`rev`）**：每个 Peer 对自身记录维护严格递增的 `rev`，仅当 `incoming.rev > local.rev` 时覆盖；
- **权威属主优先（Authoritative-Owner）**：当 `rev` 相等且时间戳落入同一秒内时，直接来自 `sender_peer == record.peer_slug` 的记录永远优于第三方中继缓存；
- **工单消息因果序（`seq`）**：跨同事工单消息按严格递增 `seq` 排序去重，确保同秒连续追问不乱序。

### 4.5 底层机制：总监增量简报、撞车雷达与跨同事工单安全边界

基于独占隐藏通道，团队日常协作被拆分为两类路径：

```mermaid
sequenceDiagram
    autonumber
    participant BobAI as Bob 本地环境 (feat/billing-v2)
    participant RefB as refs/ai-team/peers/bob
    participant RefA as refs/ai-team/peers/alice
    participant AliceAI as Alice 的 AI 总监 (main)
    participant Alice as Alice

    BobAI->>RefB: 推送快照（最近提交 / DAG 任务 / 契约 / tracked 改动文件）
    Alice->>AliceAI: 查询 Bob 相对上次检查的增量进展
    AliceAI->>RefB: git fetch 全部队友 peers/* 隐藏引用
    AliceAI-->>Alice: 输出已读游标增量 Diff 与跟踪文件撞车预警（0 消耗 Bob Token）

    Alice->>AliceAI: 发起跨同事核查：v2 checkout schema 中 tier 字段是否保持可选？
    AliceAI->>RefA: 创建工单 Q-96ab 并推送至个人独占引用 refs/ai-team/peers/alice
    RefA-->>BobAI: SessionStart 亚 50ms 读本地缓存 + detached 后台静默 fetch
    BobAI->>BobAI: 路由至对外总监代理，包裹在 untrusted-peer-ticket 只读沙盒边界防注入
    BobAI-->>RefB: 起草带代码证据答复并推送（L2 往返达 2 轮上限自动熔断升级人类）
```

- **高频进度核查（Director Digest + 撞车雷达）**：通过本地持久化游标比对增量提交、完工任务与接口契约变化；同时仅交叉比对各节点 `git tracked` 的已修改源码路径（严格排除未跟踪的本地私有文件），在提交 Pull Request 之前提前暴露并行修改同一文件的合并冲突风险。
- **跨同事异步工单（安全边界与防死循环）**：提问方无需知晓对方内部岗位划分，直接按同事称呼或 `peer_slug` 投递至对方在驾驶舱指定的对外总监代理。接收端强制执行两项安全护栏：
  1. **防间接提示词注入（Indirect Prompt Injection）**：外部同事工单文本在钩子与信箱中统一包裹在 `<untrusted-peer-ticket>` 只读沙盒标记内，明确声明为不可信数据，仅允许只读核查本地代码并起草答复，禁止自动执行命令或写入代码；
  2. **L2 熔断器与非阻塞启动**：同一工单自动往返超过 2 轮即自动置为 `escalated_to_humans`；`SessionStart` 后台拉取通过 `DETACHED_PROCESS | CREATE_NO_WINDOW`（POSIX 为 `start_new_session=True`）及 `GIT_TERMINAL_PROMPT=0` 执行，绝不阻塞编辑器或 CLI 启动。

![跨同事同步通道、总监增量简报与跨人问答工单](assets/cockpit-sync-dark.png)

---

## 5. 架构对比与工程取舍

| 评估维度 | 单会话长对话 | 多窗口人工协调 | 全自动 Agent Swarm | AI Team Hub (Team OS) |
| :--- | :--- | :--- | :--- | :--- |
| **长周期上下文一致性** | 压缩后约束易丢失 | 依赖人工复制记忆 | 角色状态碎片化 | 四维健康度状态机 + 生命周期钩子 + ≤200 行交接文档 |
| **并行 Worktree 可观测性** | 无 | 需逐目录执行 `git status` | 较弱 | 只读 Worktree 雷达 + T3 定时作业雷达 |
| **跨角色任务编排** | 无 | 人工轮询与转述 | 无界交互易空转烧 Token | 哈希 ID 任务 DAG（自动解锁 + 信箱）+ L2 轮数熔断 |
| **多引擎兼容能力** | 绑定单一客户端 | 无统一协议 | 多绑定单一厂商 SDK | 跨 Claude / Codex / OpenCode / Cursor / T3 统一协议 |
| **多人协作与代码库洁净度** | 无 | 依赖即时通讯工具 | 覆盖较少 | Per-Peer 隐藏 Git Ref（零 `main` 污染）+ CRDT + 撞车预警 |
| **运行时与安全边界** | 轻 | 轻 | 依赖重型编排框架与远程服务 | 零第三方依赖 / 独立二进制；本地优先 + 防注入只读边界 |

### 显式非目标（Non-Goals）

为控制复杂度并保证生产可控性，系统在设计阶段明确排除以下特性：
1. **不做无界全自动多 Agent 自治循环**：所有协作严格遵守权限分级——L1 只读查询全自动、L2 跨岗/跨人协查受 2 轮熔断约束、L3 生产变更（合入 `main`、推送远端、修改定时任务）必须经门禁校验与人工授权。
2. **不引入中心化云服务**：零账号体系、零第三方服务器中转，全部状态驻留本地磁盘与团队自有 Git 仓库或局域网。
3. **不破坏宿主 Agent 原有配置**：对 `AGENTS.md`、`CLAUDE.md`、`config.toml`、`settings.json` 均采用带边界标记块的幂等更新或 JSON 深度合并，支持 `--dry-run` 预演。

---

## 6. 快速验证与部署

系统内置无侵入交互式演示沙盒（`demo --serve`），可在隔离临时目录中自动构造含双 Worktree、DAG 依赖与已达成契约的标准全栈项目，用于在不接触业务仓库的前提下完整验证全部特性。

### 方式 A：免 Python 独立二进制（适合前端 / Go / Java / Rust 团队成员）

从 [GitHub Releases](https://github.com/zorodjiang-bot/ai-team-hub/releases) 获取对应平台单文件可执行程序（`windows-x64.exe` / `macos-arm64` / `linux-x64`）：

```bash
# 无损挂载 team-os Skill、全局规则触发器、PreCompact/SessionStart 钩子与 MCP 配置
./ai-team-hub install --all

# 在隔离临时目录拉起 ACME SaaS 演示项目与本地 Web 驾驶舱 (http://127.0.0.1:8765)
./ai-team-hub demo --serve
```

### 方式 B：Python 3.10+ 源码安装（零第三方依赖）

```bash
git clone https://github.com/zorodjiang-bot/ai-team-hub.git
cd ai-team-hub
pip install -e .

ai-team-hub install --all
ai-team-hub demo --serve
```

### 接入生产仓库与开启多人同步

```bash
# 1. 初始化项目静态编制（内置 fullstack-app / quant-research / indie-game / blank 模板）
ai-team-hub init --project /path/to/repo --template fullstack-app

# 2. 按需启动本地 Web 驾驶舱（无常驻后台守护进程，关闭不影响 MCP 与钩子）
ai-team-hub serve

# 3. 多人协作：登记对外名片并推送至个人独占隐藏引用（零污染 main）
ai-team-hub sync profile --project /path/to/repo --owner "Alice" --slug alice --director tech-director
ai-team-hub sync push --project /path/to/repo --remote origin --note "Freeze Billing v2 OpenAPI contract"

# 4. 增量查询队友进展与发起跨同事总监工单
ai-team-hub sync digest --project /path/to/repo --peer bob --fetch
ai-team-hub sync ask --project /path/to/repo --to bob --subject "Billing v2 tier field" --body "Confirm backward compatibility for checkout UI" --push
```

---

项目源码、架构测试套件与三平台独立二进制构建脚本均开源于 [github.com/zorodjiang-bot/ai-team-hub](https://github.com/zorodjiang-bot/ai-team-hub)，欢迎就上下文健康度阈值、Git Orphan Ref 同步协议与 MCP 工具裁剪提出技术讨论与 PR。
