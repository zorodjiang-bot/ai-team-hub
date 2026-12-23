---
name: team-os
description: 跨项目、跨 Coding Agent 的持久化多角色 AI 团队协作协议：涵盖固定/流动岗位编制、前台 A 模式自动分诊、科学四维上下文自感知换代与归档、L1/L2/L3 分级跨岗位协作及 Web 管理台双向联动。
---

# Team OS · 跨项目多角色 AI 团队协作协议

本技能适用于任何已初始化 `.ai-team/team.json` 的项目，支持在 **T3 Code**（Antigravity / Codex / OpenCode）内原生运行，并在独立 **Codex / Claude Code / OpenCode / Gemini CLI** 中自动降级为文件信箱协作模式。

## 一、四层文件结构（静态入仓、运行态本机共享不脏 Git）

1. **项目静态编制（随 Git 跟踪，可跨同事共享，严禁写入个人本机绝对路径）**：
   - `<repo>/.ai-team/team.json`：岗位编制（固定岗 `permanent` / 流动岗 `ephemeral`）、岗位类型、负责目录、路由关键词、偏好模型、上下文档位与通信护栏。
   - `<repo>/.ai-team/roles/<role_id>.md`：各岗位精炼交接档案（硬限 200 行内：基线提交、已定案决策、在途/阻塞、用户硬偏好、复验命令、历代归档链接）。
2. **本机跨工作树共享运行态（位于 `~/.ai-team-hub/runtime/<project_key>/`，同一仓库的所有 git worktree 共用同一份，绝不污染 `git status`）**：
   - `state.json`：各岗位当前在岗 `thread_id` / `thread_link`、代次 `generation`、实时 `item_count` / `run_count` / `compaction_count` / `transcript_kb`、状态与一句话进展。
   - `events.jsonl`：前台分诊、L2 协查、换班归档等协作事件流水。
   - `pending_actions.json`：用户在 `AI Team Hub` Web 面板触发的待执行线程动作队列（拉起上岗 / 换班 / 退场归档 / 改名）。
   - `inbox/<role_id>.md`：无 T3 MCP 环境（独立 CLI Agent）下的降级协作信箱。

### 定位并调用统一 CLI（跨机器免硬编码）

`hub_code_dir` 记录在 `~/.ai-team-hub/hub.json` 中；设 `<HUB>` 为该目录（若未配置则退回本机 `ai-team-hub` 目录）：

```bash
python <HUB>/cli.py status --project .
python <HUB>/cli.py route --project . --text "用户需求文本"
python <HUB>/cli.py heartbeat --project . --role <role_id> --thread-id <tid> --thread-link "<link>" --generation <n> --items <i> --runs <r> --compactions <c> --transcript-file "<path>" --status active --summary "当前进展一句话"
python <HUB>/cli.py log-event --project . --kind triage|consult|handoff|retire|sync --from <src> --to <dst> --summary "事件摘要"
python <HUB>/cli.py pending list --project .
python <HUB>/cli.py pending done --project . --action-id <id> --note "完成说明"
```

---

## 二、标准命名规范（短、固定前缀、侧边栏一眼找到）

统一格式：**`[岗位简称] 核心模块 · G<代次>`**（总长尽量 ≤ 15 字），例如：
- `[总监] 全局总控 · G1`（常驻置顶 `pin`）
- `[数据] 数据与调度 · G1`
- `[策略] 核心模型 · G3`
- `[测试] 复现与验收 · G2`

流动岗位遵循同样格式（如 `[前端] 作战台改造 · G1`），交付完成后自动归档退场，不强行续代。

---

## 三、前台自动分诊协议（A 模式 · 自动转发）

当**新对话**在带有 `.ai-team/team.json` 的项目中收到用户第一条需求时：

1. **先认身份（防死循环）**：运行 `cli.py status --project .` 并核对当前对话 ID。
   - 若当前对话**已是** `state.json` 中登记的在岗角色本人：**直接按本岗位职责推进，严禁二次转派**。
2. **逃生门检查**：若用户明确说了“别转 / 原地聊 / 就在这聊”，或只是纯概念闲聊、与所有岗位均无关的一次性小活，则**原地直接回复**。
3. **匹配目标岗位**：运行 `cli.py route --project . --text "<需求>"` 并结合语义判断：
   - 明确命中某个固定/流动岗位 → 目标为该岗位；
   - 跨 2 个及以上模块、或涉及全局排期/合入冲突/归属不清 → 目标为 `fallback_role_id`（默认 `tech-director`）；
   - 均未命中 → 原地直接处理。
4. **执行自动转派（T3 Code 原生环境）**：
   - 先用 `t3_thread_read` 核对目标线程当前状态（`status`、`itemCount`、`runCount`）。
   - 若目标线程处于 `running` / `queued`，调用 `t3_thread_send(..., mode: "queue")` 排队投递（绝不打断在途任务）；若空闲则用 `mode: "auto"` 投递。完整保留用户原意、背景和期望动作。
   - 若目标岗位尚未上岗（无有效 `thread_id`），按 `team.json` 中的模型与工作区配置，用 `t3_thread_launch` 拉起它并更新 `state.json`。
   - 调用 `cli.py log-event --kind triage ...` 记入协作流水。
   - 回复用户：**已自动转交给目标岗位的 verbatim 线程链接**（若目标正在忙则注明“已排队”），并调用 `t3_thread_organize(action: "archive")` 将本临时前台对话归档隐藏。
5. **独立 CLI Agent 降级（Codex / Claude Code / OpenCode）**：无 T3 MCP 工具时，将任务单写入 `~/.ai-team-hub/runtime/<project_key>/inbox/<role_id>.md`，并在回复中明确告知归属岗位与信箱路径。

---

## 四、科学四维上下文自感知、自动换班与归档协议

**不以死板轮数一刀切**，而是按以下 4 个科学维度综合判定（优先级从高到低）：

| 维度 | 触发规则 | 说明 |
| :--- | :--- | :--- |
| **1. 压缩 / 失忆硬信号（最高）** | 首次收到系统自动压缩（`<CONTEXT_SUMMARY>`）→ 亮黄灯，**本小步收尾即换班**；自动压缩 ≥ 2 次，或出现复述废弃方案/忘红线 → **红灯立刻换班** | 自动压缩属于有损摘要，原始细节已不可逆流失 |
| **2. 实测日志体积（可选精确值）** | 若当前环境可读取本会话 `transcript_full.jsonl`（如 Antigravity），按模型档位判定：`200K 档` 黄 `400 KB` / 红 `650 KB`；`1M 档` 黄 `800 KB` / 红 `1,200 KB` | 中文+代码约 3~4 字节 ≈ 1 token，可近似还原真实上下文体积 |
| **3. 交互密度 `itemCount`（主量化指标）** | 通过 `t3_thread_read` 核查，按模型档位判定：<br>• **200K 级模型**：黄 `800` / 红 `1,400` 条<br>• **400K–1M 级模型**：黄 `1,500` / 红 `2,400` 条 | Coding Agent 每次工具调用消耗数千 token，`itemCount` 远比轮数接近真实负载 |
| **4. 里程碑自然边界 + 轮数兜底** | 完成独立阶段/合入 `main` 且已过半程（如 `items ≥ 半数预警`）→ **顺手零损耗换代**；`runCount` 仅作兜底（`200K 档` 20/30、`1M 档` 35/50） | 阶段收尾时交接单最短，同时彻底清空废弃试错带来的语义污染 |

### 换班 5 步标准流水线（固定岗 `G(n) → G(n+1)`）
1. **压缩记忆**：将最新事实压入 `.ai-team/roles/<role_id>.md`（≤200 行，含当前 commit/分支、已定案规则、在途/待办、用户硬偏好、复验命令、前任归档链接）。**绝不搬运几千条旧日志与已作废试错。**
2. **拉起新一代**：按 `team.json` 中预设的 `model_binding` 与工作区策略，调用 `t3_thread_launch` 创建 `[岗位简称] 核心模块 · G(n+1)`。首条交接提示词只喂：身份定位 + 读取 `.ai-team/team.json` + 读取 `.ai-team/roles/<role_id>.md` + 核对当前代码/状态后接岗。
3. **更新共享运行态**：调用 `cli.py heartbeat --archive-previous` 将 `state.json` 更新为 `G(n+1)`，把旧代链接记入 `archived_threads`；用 `cli.py log-event --kind handoff` 留痕。
4. **通知必要队友**：仅当有未完结的跨组协查时，向相关在途队友发一条只读同步（其余队友查 `state.json` 自动无感找到新接班人）。
5. **旧代归档退场**：在老对话最后回复贴出新一代直达链接，调用 `t3_thread_organize(action: "archive")` 自动折叠隐藏（绝不删除，保留审计底账）。

- 若是**流动岗位（`ephemeral`）**且交付目标已完成：**不续代**，直接总结归档至 `roles/<role_id>.md`、更新 `state.json` 为 `retired`、调用 `t3_thread_organize(action: "archive")` 退场。

---

## 五、L1 / L2 / L3 跨岗位通信防失控护栏

| 级别 | 范围 | 权限与防失控规则 |
| :--- | :--- | :--- |
| **L1 只读查岗** | 读 `team.json`、`state.json`、`roles/*.md` 或调用 `t3_thread_read` 查队友进度 | **全自动、免审批**，零打扰队友。 |
| **L2 结构化协查** | 按 `team.json` 路由向对应负责人发协查单/故障核实/接口对齐（`t3_thread_send`） | 必须写明**现象、证据路径、期望动作、是否只读**；**同一议题点对点最多来回 2 轮**，超限未收敛必须升级给 `[总监]` 或呈报用户二选一，严禁无限互发烧额度。 |
| **L3 变更生产** | 合入 `main`、推送 `origin`、改定时任务、切正式指针、启动耗时数小时重任务 | 必须通过项目验收门禁 + 用户明确授权，严禁越权改他人 `owned_paths`。 |

---

## 六、响应 Web 管理台待执行动作（`pending_actions.json`）

当用户说“同步团队变更”或 `[总监]` 巡检发现 `cli.py pending list` 非空时，依次执行：
- `launch_role`：按 `team.json` 拉起新岗位线程并更新 `state.json`（若 `pinned: true` 则同时 `pin`）；
- `handoff_role`：向目标岗位发换班指令触发 5 步流水线；
- `retire_role`：归档流动岗位线程（`archive`）并标记 `retired`；
- `rename_role`：调用 `t3_thread_update(action: "rename")` 同步新短名；
完成后逐条调用 `cli.py pending done` 核销。
