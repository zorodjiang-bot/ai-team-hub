# AI Team Hub · Team OS

> 跨项目、跨 Coding Agent（T3 Code / Antigravity / Codex / Claude Code / OpenCode）的**持久化多角色 AI 团队协作体系**与零依赖 Web 管理台。

---

## 为什么做它？

用 AI 做中大型项目时，你大概率会踩到这 4 个坑：
1. **单对话越聊越笨**：上下文撑爆、反复自动压缩，AI 开始失忆并重提已否决的旧方案。
2. **手动当“人肉调度员”**：同时开五六个角色窗口，每次都要自己找对口窗口、手动总结交接、手动开下一代。
3. **多 Worktree 状态割裂**：每个角色在不同的 git worktree 里改代码，谁在干嘛、哪条线程已经归档完全对不上账。
4. **换个项目或换个工具就得重来**：提示词、规矩散落在不同引擎目录里，难以沉淀给团队同事复用。

**AI Team Hub (Team OS)** 用极简、零外部依赖的文件协议解决这 4 个问题：
- **脱离具体项目**：独立工具仓 + 通用 `team-os` Skill，任何代码仓 30 秒接入。
- **固定岗 + 流动岗**：常驻角色满阈值自动压记忆、开新一代（`G1 → G2 → G3`）并归档旧代；专题流动岗完工一键归档退场。
- **前台 A 模式自动分诊**：在已接入项目里随便开一个新对话丢需求，自动识别归属并派给负责人（对方忙则排队），然后自动归档空壳前台对话。
- **科学四维上下文健康度**：不死卡轮数，综合判定 **自动压缩次数（硬信号）> 实测日志体积 > 交互密度 `itemCount`（按 200K / 1M 模型窗口分档）> 里程碑自然边界 & 轮数兜底**。
- **零侵入不脏 Git**：静态编制入仓（`<repo>/.ai-team/`，不含个人路径）；实时状态/流水统一存在 `~/.ai-team-hub/runtime/<project_key>/`，同一仓库所有 worktree 共享一份。

---

## 5 分钟快速上手（发给同事也能直接用）

### 环境要求
- Python `3.10+`（**零第三方依赖**，纯标准库运行）
- Git（推荐，用于自动识别多 worktree 对应的主仓库）

### 第 1 步：一键安装 `team-os` 技能与规则触发器

```bash
python install.py
```

`install.py` 会自动检测你本机已安装的 Coding Agent（Codex / OpenCode / Claude Code / Antigravity / T3 Code）：
- 把 `skills/team-os/` 安装到对应技能目录；
- 用独立标记块（`<!-- team-os-trigger:start -->`）**无损追加**触发指令，**绝不覆盖**你原有的个人全局规则。
- 若只想装 Skill 不动规则文件，可运行 `python install.py --no-rules`；预览变更可加 `--dry-run`。

### 第 2 步：初始化你的第一个项目团队

方式 A（命令行）：
```bash
python cli.py init --project /path/to/your-repo --template fullstack-app
```
内置模板：`fullstack-app`（通用研发）、`quant-research`（量化数据）、`indie-game`（独立游戏）、`blank`（空白自定义）。

方式 B（Web 可视化面板，按需打开，**不需要常驻或开机自启**）：
- Windows：双击 `start-team-hub.cmd`（局域网手机访问运行 `start-team-hub.cmd --lan`）
- macOS / Linux：`./start-team-hub.sh`（局域网加 `--lan`）
- 浏览器访问：`http://127.0.0.1:8765`，点顶部 **`+ 接入项目`** 即可。

---

## 核心设计速览

```text
你的任意项目仓库/
└── .ai-team/                   # 静态编制（可提交 Git，跨同事共享，无本机路径）
    ├── team.json               # 固定/流动岗位、路由词、模型与窗口档位、L1/L2/L3 护栏
    └── roles/<role_id>.md      # 每岗位 ≤200 行精炼交接档案

~/.ai-team-hub/                 # 本机运行态（所有 git worktree 共享，不污染仓库）
├── hub.json                    # 本机已接入项目注册表与 CLI 路径
└── runtime/<project_key>/
    ├── state.json              # 各岗位现役线程、代次、压缩次数、交互密度
    ├── events.jsonl            # 分诊、协查、换班审计时间轴
    ├── pending_actions.json    # Web 面板触发的待执行线程动作队列
    └── inbox/<role_id>.md      # 独立 CLI Agent 降级协作信箱
```

### 跨引擎能力对照

| 能力 | T3 Code（Antigravity / Codex / OpenCode） | 独立 CLI（Codex / Claude Code / OpenCode） |
| :--- | :--- | :--- |
| 固定/流动岗位编制 & 交接档案 | 原生支持 | 原生支持 |
| Web 可视化管理台 & 路由模拟 | 原生支持 | 原生支持 |
| 前台自动分诊 | 原生跨线程转发 + 自动归档 | 降级写入 `inbox/<role_id>.md` 并提示切换 |
| 自动换代（`G1 → G2`）与归档 | 原生拉起新线程 + `archive` 折叠旧代 | 生成交接文档并提示开新会话承接 |

### 科学四维换班标准

| 优先级 | 维度 | 默认触发线 |
| :--- | :--- | :--- |
| **1（硬信号）** | 自动压缩次数 | `≥ 1` 次亮黄（本小步收尾即换班）；`≥ 2` 次亮红（立即换班） |
| **2（可选实测）** | 对话日志体积 | `200K 档`：黄 `400 KB` / 红 `650 KB`；`1M 档`：黄 `800 KB` / 红 `1,200 KB` |
| **3（主代理）** | 交互密度 `itemCount` | `200K 档`：黄 `800` / 红 `1,400`；`1M 档`：黄 `1,500` / 红 `2,400` |
| **4（辅兜底）** | 里程碑边界 & 轮数 | 大阶段收尾且已过半程顺手零损耗换代；轮数兜底 `200K` 20/30、`1M` 35/50 |

---

## 常用 CLI 命令

```bash
python cli.py status --project .
python cli.py route --project . --text "把昨天漏掉的接口补上并加测试"
python cli.py heartbeat --project . --role backend-dev --items 950 --runs 18 --compactions 1 --summary "完成鉴权改造"
python cli.py pending list --project .
python cli.py sync-agents --check
python -m unittest discover -s tests -v
```
