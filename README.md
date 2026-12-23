# AI Team Hub · Team OS v2

> 跨项目、跨 Coding Agent（T3 Code / Claude Code / Codex / OpenCode / Cursor / Antigravity）的**持久化多角色 AI 研发团队操作系统**：集 **标准 MCP Server、跨岗位 DAG 任务图、防压缩失忆钩子、Git Worktree 实时雷达与零依赖 Web 研发驾驶舱** 于一体。

---

## 为什么做它？

中大型工程用多 AI 协作时，社区最痛的 4 个根因：
1. **上下文腐烂与压缩失忆**：长会话反复自动压缩后，AI 忘掉前置决策与红线，甚至把早否决的方案重新写回来。
2. **多 Agent 并发互踩 & 盲飞**：多个 git worktree 并行开发，不知道谁改脏了文件、谁落后 `main` 几个提交。
3. **跨岗位依赖全靠人肉传话**：上游数据没补齐，下游策略干等或误跑；完工后还要人工挨个窗口通知。
4. **绑定单一工具难推广**：团队里有人用 Claude Code、有人用 Codex、有人用 OpenCode 或 T3 Code，规则和协作流无法复用。

**AI Team Hub v2** 用零第三方依赖的 Python 3.10+ 架构一次性打通：
- **标准 `stdio` MCP Server (`mcp_server.py`)**：6 个低 Token 粗粒度工具（`team_status`、`team_route`、`team_heartbeat`、`team_tasks`、`team_inbox`、`team_handoff`）+ 只读 MCP Resources，防止工具定义撑爆上下文。
- **跨岗位 DAG 任务依赖图 (`tasks.py`)**：借鉴 Beads 思想，支持 `blocked_by` 依赖与 DFS 防环检测；上游标记完工时，下游自动解锁并向责任岗位信箱推送通知。
- **防压缩失忆生命周期钩子 (`hooks.py`)**：内置 `PreCompact`（压缩前累加压缩计数 + 落盘脱敏结构化检查点）与 `SessionStart`（压缩/恢复后注入 ≤28 行 `<team-os-recovery>` 精炼状态），直连 Claude Code / Codex Hooks。
- **科学四维上下文健康度 (`core.py`)**：`自动压缩次数 > 实测日志 KB > 交互密度 itemCount（200K/1M 分档）> 里程碑边界 & 轮数兜底`。
- **只读 Git Worktree 雷达 (`worktree_radar.py`) + Web 研发驾驶舱**：并发扫描所有 worktree 的分支、HEAD、脏文件数与 `↑ahead / ↓behind main`，支持无本机路径泄漏的**团队模板 JSON 导出/导入**。

---

## 5 分钟快速上手（发给同事可直接用）

### 环境要求
- Python `3.10+`（**零第三方依赖**，纯标准库运行）
- Git（推荐，用于自动识别多 worktree 与实时雷达）

### 第 1 步：一键安装 Skill 与触发规则（无损，不覆盖同事原有规则）

```bash
python install.py
```

- 自动识别本机已装的 Codex / OpenCode / Claude Code / Antigravity / T3 Code；
- 用独立标记块（`<!-- team-os-trigger:start -->`）无损追加入口，绝不破坏同事原有个人配置；
- 查看 MCP Server 与 Hooks 各端现成配置片段：
  ```bash
  python cli.py configs
  ```

### 第 2 步：接入你的第一个项目

```bash
python cli.py init --project /path/to/your-repo --template fullstack-app
```
内置模板：`fullstack-app`、`quant-research`、`indie-game`、`blank`。

### 第 3 步：按需打开 Web 研发驾驶舱（不需要常驻或开机自启）
- Windows：双击 `start-team-hub.cmd`（手机局域网访问：`start-team-hub.cmd --lan`）
- macOS / Linux：`./start-team-hub.sh`（局域网加 `--lan`）
- 浏览器访问：`http://127.0.0.1:8765`

---

## 常用命令速查

```bash
# 1. 启动标准 MCP stdio Server（供 Claude Code / Codex / OpenCode / Cursor 挂载）
python mcp_server.py

# 2. 跨岗位 DAG 任务依赖图（上游完工自动解锁下游）
python cli.py task create --project . --owner data-lead --title "补齐 5 分钟行情" --priority P0
python cli.py task create --project . --owner strategy-lead --title "启动多周期验证" --blocked-by T-001
python cli.py task list --project . --ready
python cli.py task complete --project . --id T-001 --evidence "commit abc1234"

# 3. Git Worktree 实时雷达 & 模板导入导出
python cli.py worktrees --project .
python cli.py template export --project . --out team-blueprint.json
python cli.py template import --project . --file team-blueprint.json --mode merge

# 4. 生命周期压缩钩子自测
python cli.py hook pre-compact --project . --role backend-dev
python cli.py hook session-start --project . --role backend-dev --source compact

# 5. 运行全套自动化测试
python -m unittest discover -s tests -v
```

详细的前沿社区调研与架构设计取舍见 [docs/RESEARCH-AND-ARCHITECTURE.md](docs/RESEARCH-AND-ARCHITECTURE.md)。
