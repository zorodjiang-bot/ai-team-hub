# 我给 Claude Code / Codex / OpenCode / T3 Code 写了一套零依赖的“多角色 AI 团队操作系统”：个人单兵与多人协作都能用

> 仓库地址：[github.com/zorodjiang-bot/ai-team-hub](https://github.com/zorodjiang-bot/ai-team-hub)（MIT 开源，纯 Python 3.10+ 标准库零第三方依赖，附 Windows / macOS / Linux 免 Python 独立二进制）

如果你平时只用一个对话窗口让 AI 写个小脚本，这篇文章大概率用不上。

但只要你开始用 Claude Code、Codex、OpenCode、Cursor 或 T3 Code 维护一个稍微复杂点的真实仓库，并且同时开了三四个窗口分工干活，下面这四件事几乎躲不掉：

1. **长对话默默“失忆”**：聊到第 40 轮，客户端自动做了上下文压缩（Compaction），AI 把你一小时前拍板的接口约定和废弃方案全忘了，转头又把你刚否掉的写法重新写了一遍。
2. **多 Worktree 互相盲人摸象**：你在 3 个 `git worktree` 里分别跑后端、前端、测试，过半天自己都记不清哪个工作树留了未提交改动、哪个分支已经落后 `main` 十几个提交。
3. **人肉当路由器**：后端 AI 刚改完接口，你得手动复制 commit 摘要粘给前端 AI，再去催测试 AI 跑回归；每天顺手新开一个空白对话提需求，又把上下文越拆越碎，甚至定时任务也时不时弹出孤儿对话。
4. **多人用 AI 协作的“同步悖论”**：团队里有人用 Claude Code、有人用 Codex、有人用 OpenCode。想让彼此的 AI 知道对方在干嘛，把状态文件直接提交到 `main`？马上满屏无意义 commit 外加合并冲突；上重型云端平台？配置繁琐，代码和上下文还得过第三方服务器。

为了解决这四个具体问题，我写了 **AI Team Hub（Team OS）**。下面以一个标准的**全栈 SaaS 订阅计费升级项目（ACME SaaS · Billing v2）**为例，把它的设计思路、个人单兵用法和多人协作机制摊开讲清楚。

---

## 一、整体架构：为什么分成“三层存储”？

很多多 Agent 方案难维护，根源在于把**岗位配置、本机运行态、跨人同步数据**全揉进同一个地方。AI Team Hub 把数据硬拆成三层：

```mermaid
flowchart LR
    subgraph Clients["多引擎 Coding Agent（同一套协议）"]
        A1["Claude Code / Codex"]
        A2["OpenCode / Cursor"]
        A3["Antigravity / T3 Code"]
    end

    Clients <-->|"MCP stdio（7 个精简低 Token 工具）"| MCP["mcp_server.py"]
    Clients -->|"PreCompact / SessionStart 钩子"| HK["hooks.py"]
    Human["研发负责人 / 开发者"] --> UI["本地 Web 驾驶舱 :8765"]

    subgraph LocalState["本机共享运行态 ~/.ai-team-hub/runtime/"]
        RT["state.json（四维健康度与代次）\ntasks.json（DAG 依赖图）\ncontracts.json（接口契约）\ninbox/（跨岗信箱）\ncheckpoints/（防失忆快照）"]
    end

    subgraph Repo["项目仓库 .ai-team/（随 Git 跟踪）"]
        CFG["team.json（纯静态编制，零本机路径）\nroles/*.md（≤200 行精炼交接记忆）"]
    end

    MCP & HK & UI --> LocalState
    MCP & UI --> Repo
    LocalState <-->|"每人独占隐藏 Ref: refs/ai-team/peers/{slug}\n零污染 main / feature 分支"| GitRemote[("Git 远端仓库")]
    LocalState <-->|"无远端时：局域网 HTTP CRDT"| PeerUI["同事本地驾驶舱"]
```

这样拆分带来三个直接收益：
- **零脏文件**：所有动态状态（运行轮数、任务进度、压缩快照、信箱）统一放在 `~/.ai-team-hub/runtime/<project_key>/`，同一仓库下的所有 `git worktree` 共享同一份运行态，绝不污染 `git status`。
- **可移植的团队蓝图**：进 Git 的 `.ai-team/team.json` 和 `roles/*.md` 不包含任何本机绝对路径或临时线程 ID，克隆仓库或导出 JSON 模板，同事 10 秒就能拉起同款编制。
- **跨引擎中立**：底层是标准 `stdio` MCP Server，只暴露 **7 个精简工具**（`team_status`、`team_route`、`team_heartbeat`、`team_tasks`、`team_inbox`、`team_handoff`、`team_sync`），避免几十个冗余 tool schema 白白吃掉模型上下文窗口。

---

## 二、个人单兵怎么用：一个人稳带 4 个常驻 AI 岗位

假设你独自推进 **ACME SaaS 的 Billing v2（幂等扣款 + 结账页改版）**，你可以把项目拆成 4 个固定岗位：

- **`[总监] 技术总监`**：只读常驻主仓，负责架构把关、接口契约和合入顺序；
- **`[后端] 服务与存储`**：绑定独立 worktree（`feat/billing-v2`），写扣款 API 和数据库迁移；
- **`[前端] 界面与交互`**：绑定独立 worktree，等后端契约敲定后改收银台 UI；
- **`[测试] 质量与回归`**：负责端到端并发压测与合入前验收。

平时如果临时冒出个一次性专题（比如“写个临时数据迁移脚本”），再按需拉一个**流动岗位（Ephemeral）**，干完一键归档退场，不长期占编制。

![AI Team Hub 总览与四维健康度驾驶舱](assets/cockpit-overview-dark.png)

### 1. 不靠肉眼猜换班：四维上下文健康度 + 防压缩失忆钩子

在真实项目里，最危险的不是对话超长报错，而是客户端在后台悄悄触发了上下文压缩，AI 嘴上答应得好好的，其实已经把约束忘了。

AI Team Hub 按优先级监控四个维度，并根据模型窗口（`200K 档` vs `1M 档`）自动分档阈值：

```mermaid
stateDiagram-v2
    [*] --> 绿灯健康: 新一代上岗 G(n)
    绿灯健康 --> 黄灯预警: 自动压缩 ≥ 1 次\n或日志 ≥ 800KB / 交互 ≥ 1500 条 (1M档)
    黄灯预警 --> 红灯强制换班: 自动压缩 ≥ 2 次\n或日志 ≥ 1200KB / 交互 ≥ 2400 条 (1M档)
    黄灯预警 --> 里程碑顺手换班: 当前阶段刚好收尾
    红灯强制换班 --> 换班流水线
    里程碑顺手换班 --> 换班流水线

    state 换班流水线 {
        [*] --> 压实记忆: 最新真相写入 roles/role.md（硬限 200 行）
        压实记忆 --> 拉起新代: 启动 G(n+1)（仅喂编制 + 交接档案 + Ready 任务）
        拉起新代 --> 归档旧代: team_heartbeat 更新并折叠归档 G(n)（绝不删除）
    }
    换班流水线 --> 绿灯健康: 零损耗无缝交接
```

如果你用的是 **Claude Code** 或 **Codex CLI**，执行 `ai-team-hub install --with-hooks` 还会无损挂载 `PreCompact` 和 `SessionStart` 钩子：
- **压缩前（`PreCompact`）**：自动保存脱敏检查点并递增压缩计数；
- **恢复后（`SessionStart`）**：自动注入一段 `≤25` 行的 `<team-os-recovery>` 紧凑恢复块（当前岗位、健康度、未读信箱、就绪任务），避免压缩完直接失忆；非 Team OS 仓库自动静默跳过，零打扰。

### 2. 跨岗位任务 DAG + 接口契约：告别“人肉传话”

过去后端改完接口，你得手动去前端窗口说一声“接口好了你可以开工了”。在 AI Team Hub 里，跨岗位依赖直接建进内置的 **DAG 任务依赖图**（带抗冲突短哈希 ID 如 `T-5d7c` 和 DFS 环路检测）：

1. 后端认领 `T-5d7c`（实现 Billing v2 幂等扣款 API），并把接口约定发布为共享契约 `C-704c`（`POST /api/v2/checkout` 必带 `Idempotency-Key` 头）；
2. 前端 `T-7747` 声明 `--blocked-by T-5d7c`，测试 `T-56b4` 声明 `--blocked-by T-7747`；
3. 一旦后端执行 `team_tasks(action="complete", task_id="T-5d7c", evidence="commit a8c2f19")`，系统**自动把 `T-7747` 从阻塞态解锁为就绪态，并往前端岗位信箱投递一条带证据的解锁通知**。

![跨岗位 DAG 看板与接口契约](assets/cockpit-dag-dark.png)

### 3. 前台自动分诊 + 自动定时作业双层豁免

手机上或赶时间的时候，你不一定想先翻半天侧边栏去找 `[后端]` 对话再打字。开启 **A 模式自动前台分诊** 后，随手新开一个空白对话直接说话就行：

```mermaid
flowchart TD
    In(["收到首条消息"]) --> CheckSelf{"是已登记在岗本人\n或定时/Cron自动作业?"}
    CheckSelf -->|"是（最高优先级豁免）"| RunLocal["直接原地执行\n严禁转派或归档"]
    CheckSelf -->|"否（人类新开临时对话）"| CheckEsc{"包含逃生口令?\n如：别转 / 原地聊"}
    CheckEsc -->|"是"| RunLocal
    CheckEsc -->|"否"| Route["首轮强制调用 team_route\n（禁止模型脑补跳过）"]
    Route --> HasDetail{"消息含具体任务\n还是仅开场白?"}
    HasDetail -->|"已含具体诉求"| Forward["转派命中岗位 / 总监兜底\n贴直达链接并归档空壳临时对话"]
    HasDetail -->|"仅开场白（如：有个前端需求）"| Guide["严禁临时对话抢活\n直接贴出负责人与总监直达链接\n（红灯满载顺带提醒换班）"]
```

这里有两个踩过真实坑后才打磨出来的细节：
- **禁止“半截开场白”抢活**：以前发一句“我有个后端需求”，大模型常会觉得“需求太模糊先不转派”，转头在临时对话里说“你说清楚我直接帮你改”。v2.4 改成首轮强制走 `team_route`，开场白一律指路到专岗，彻底杜绝野生对话写歪代码。
- **定时作业双层豁免 + 只读雷达**：如果你用 T3 的 `scheduled_task` 跑每日巡检/回归，这类自动触发会话既在规则层豁免，也在 `route_request()` 代码层短路放行，绝不会误转派给研发岗位；Web 驾驶舱里还自带只读「自动定时作业雷达」和「Git Worktree 实时雷达」，所有分支偏移、脏文件、定时成败一屏看清。

![前台分诊规则与便携模板](assets/cockpit-triage-dark.png)

---

## 三、多人团队怎么用：零污染 `main` 的跨同事总监协作

个人用顺手之后，团队里 3–5 个人同时开发 **ACME SaaS** 时，真正的硬骨头才出现：
- **Alice**（Tech Lead，本地在用 Claude Code / T3 Code）正在统筹发版和前端联调；
- **Bob**（后端工程师，本地在用 Codex / OpenCode）正在 `feat/billing-v2` 分支改数据库和扣款接口。

传统团队协作要么靠飞书/Slack 互相打断问“你那个字段改完没”，要么把状态 JSON 塞进仓库导致天天冲突。AI Team Hub 的解法是：**用 Git 原生隐藏引用 `refs/ai-team/peers/<slug>` 建一条完全独立于代码分支的“元数据走廊”**。

```mermaid
sequenceDiagram
    autonumber
    participant BobAI as Bob 本地 AI (feat/billing-v2)
    participant RefB as refs/ai-team/peers/bob
    participant RefA as refs/ai-team/peers/alice
    participant AliceAI as Alice 的 AI 总监 (main)
    participant Alice as Alice

    BobAI->>RefB: 推送轻量摘要 + 已跟踪改动文件（0 冲突，0 条 main 提交）
    Alice->>AliceAI: 帮我看看 Bob 相对上次干了啥？
    AliceAI->>RefB: git fetch origin "+refs/ai-team/peers/*:refs/ai-team/remote-peers/*"
    AliceAI-->>Alice: 秒出增量简报（新增提交 / 任务 / 契约）+ 文件撞车预警（0 等待、0 消耗对方 Token）

    Alice->>AliceAI: 帮我问下 Bob，v2 里 tier 字段还兼容吗？
    AliceAI->>RefA: 写入工单 Q-96ab 并推送至 refs/ai-team/peers/alice
    Note over BobAI,RefA: Bob 下次开会话（SessionStart 亚 50ms 读缓存 + 后台拉取）自动路由给对外总监代理；外部文本强制隔离为只读不可信数据；同一工单超 2 轮触发 L2 熔断升级人类拍板
```

这套机制在实际团队里非常顺手，核心原因有四条：

1. **每人独占一条 Ref，数学上零推送冲突、零污染 `main`**：Alice 只推 `refs/ai-team/peers/alice`，Bob 只推 `refs/ai-team/peers/bob`。仓库的 `main` 和任何 `feature` 分支都不会多出哪怕一条同步 commit，也不会出现多人并发 `non-fast-forward` 推送报错。
2. **90% 的“查队友进度”零等待、零打扰**：Alice 问自己的 AI 总监“Bob 相对上次干了啥”，本地基于已读游标做增量 diff，立刻就能看到 Bob 新推的提交、任务和接口变化；如果两人同时改了同一个**已跟踪源码文件**（严格排除未跟踪的私有/临时文件），在提 PR 之前就提前报撞车预警。
3. **跨同事提问不记内部角色名 + 内置防注入与防死循环**：Alice 只需要按称呼“Bob”提问，系统自动路由到 Bob 在驾驶舱指定的对外 AI 总监代理；为了防止恶意或误操作文本诱导对方 AI 跑命令，所有跨同事工单在恢复钩子里都被显式标记为**只读不可信数据（`<untrusted-peer-ticket>`）**，只允许只读核查代码并起草答复；同一工单默认最多自动来回 **2 轮（L2 熔断）**，防止两个 AI 互相客套烧光额度。
4. **没配 Git 远端 / 跨技术栈队友零门槛**：内网无 Git 远端时，Web 驾驶舱自带局域网 HTTP CRDT 双向互同步；非 Python 栈（前端/Go/Java）同事直接从 GitHub Releases 下载免 Python 独立二进制即可使用，还能一键导入团队静态模板 JSON。

![跨同事协同、总监简报与工单面板](assets/cockpit-sync-dark.png)

---

## 四、和其他常见用法的客观对比

| 维度 | 单窗口从头聊到尾 | 多窗口手动复制粘贴 | 全自动 Agent Swarm | **AI Team Hub (Team OS)** |
| :--- | :--- | :--- | :--- | :--- |
| **长任务防失忆** | 压缩后极易丢约束 | 靠人脑记进度 | 上下文碎片化 | 四维健康度预警 + `PreCompact`/`SessionStart` 钩子 + ≤200 行交接档案 |
| **多 Worktree 可见性** | 无 | 手动切目录 `git status` | 较弱 | 只读 Worktree 雷达（分支、脏文件、落后 `main` 计数） |
| **跨岗位联动** | 无分工 | 人工复制粘贴 | 容易互相死循环烧 Token | 哈希 ID 任务 DAG（完工自动解锁 + 投递信箱）+ L2 轮数熔断 |
| **跨引擎混编** | 绑定单一工具 | 勉强人工拼 | 通常绑定单一厂商 | 跨 Claude Code / Codex / OpenCode / Cursor / T3 统一协议 |
| **多人团队协作** | 各自为战 | 靠聊天软件传话 | 极少覆盖 | 独占隐藏 Git Ref（零污染 `main`）+ 撞车雷达 + 跨同事总监工单 |
| **部署依赖** | 无 | 无 | 通常依赖重型框架/API 网关 | **零第三方依赖**（纯 Python 标准库 / 独立单文件二进制） |

---

## 五、我们刻意“不做什么”（工程边界）

技术项目不能光吹优点，把不做的事说清楚同样重要：

- **不做失控的全自动 Swarm 聊天室**：不让十几个 Agent 在后台无休止地互相发消息空转烧 Token。协作严格分层——L1 只读查岗全自动、L2 跨岗/跨同事协查最多 2 轮熔断、L3 生产变更（合入 `main`/推远端/改定时）必须人类授权。
- **不替你托管云端服务器**：没有账号注册、不上传你的代码或对话到任何 SaaS；一切都在你本机与你自己的 Git 仓库 / 局域网内闭环。
- **不侵入篡改你的全局配置**：安装器对 `AGENTS.md`、`CLAUDE.md`、`config.toml`、`settings.json` 全部采用带边界标记块的无损追加或 JSON 深度合并，随时可 `--dry-run` 预览。

---

## 六、60 秒试跑（含 5 秒交互式 Demo 沙盒）

不想先动自己正式仓库的话，直接跑一遍内置的 **ACME SaaS Demo 沙盒**（会自动在临时目录建一个带 2 个 Worktree、DAG 任务和接口契约的演示项目）：

### 方式 A · 免 Python 独立二进制（适合前端 / Go / Java 同学）

去 [GitHub Releases](https://github.com/zorodjiang-bot/ai-team-hub/releases) 下载对应平台的可执行文件（`windows-x64.exe` / `macos-arm64` / `linux-x64`）：

```bash
# 1. 一键无损挂载 team-os Skill、规则触发器、防压缩钩子与 MCP
./ai-team-hub install --all

# 2. 5 秒拉起交互式演示驾驶舱（浏览器打开 http://127.0.0.1:8765）
./ai-team-hub demo --serve
```

### 方式 B · Python 3.10+ 源码安装（零第三方依赖）

```bash
git clone https://github.com/zorodjiang-bot/ai-team-hub.git
cd ai-team-hub
pip install -e .

# 无损挂载到本机已检测到的 Claude Code / Codex / OpenCode / Antigravity / T3
team-hub-install --all

# 5 秒跑起 Demo 沙盒体验完整驾驶舱
ai-team-hub demo --serve
```

### 接入你自己的真实项目

```bash
# 初始化岗位编制（内置 fullstack-app / quant-research / indie-game / blank 四套模板）
ai-team-hub init --project /path/to/your-repo --template fullstack-app

# 按需打开本地驾驶舱（平时不用常驻后台进程，关掉也不影响 MCP 工作）
ai-team-hub serve

# 多人协同时配置自己的对外名片，并推送到个人隐藏通道（零污染 main）
ai-team-hub sync profile --project /path/to/your-repo --owner "Alice" --slug alice --director tech-director
ai-team-hub sync push --project /path/to/your-repo --remote origin --note "完成 Billing v2 接口契约"
```

---

欢迎在评论区聊聊你平时同时开几个 AI Coding 窗口、遇到过哪些上下文失忆或多人协作踩坑；如果对架构设计、MCP 工具裁剪或 Git 隐藏通道同步有改进建议，也欢迎直接提 Issue / PR：[github.com/zorodjiang-bot/ai-team-hub](https://github.com/zorodjiang-bot/ai-team-hub)。
