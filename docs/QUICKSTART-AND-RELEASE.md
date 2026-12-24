# AI Team Hub · 实操演示、同事推广与 GitHub 发布清单

---

## 一、系统全景架构图

```mermaid
flowchart TB
    User["开发者 / 团队成员"] --> Cockpit["Web 研发驾驶舱 (localhost:8765)"]
    User --> Agents["任意 Coding Agent (T3 Code / Claude Code / Codex / OpenCode / Cursor)"]

    Agents -->|"MCP stdio (7个低Token工具)"| MCP["ai_team_hub.mcp_server"]
    Agents -->|"PreCompact / SessionStart"| Hooks["ai_team_hub.hooks (防压缩失忆检查点)"]
    Agents -->|"按需加载协议"| Skill["team-os SKILL.md"]

    MCP --> Core["共享运行时内核 (~/.ai-team-hub/runtime/project_key/)"]
    Hooks --> Core
    Cockpit --> Core

    Core --> State["四维上下文健康度 & 岗位状态"]
    Core --> DAG["跨岗位 DAG 任务依赖图 (哈希ID · 防环 · 自动解锁)"]
    Core --> Contracts["共享接口契约 (Contracts)"]
    Core --> Radar["只读 Git Worktree 雷达"]

    Core <-->|"通道A: 每人独占 Git 孤儿引用 refs/ai-team/peers/* (零污染 main)"| GitRemote["Git 远端 (GitHub / GitLab)"]
    Core <-->|"通道B: 局域网 HTTP 双向 CRDT"| Peer["同事局域网驾驶舱"]
```

---

## 二、5 分钟实操演示脚本（适合内部分享 / 录屏）

```bash
# 1. 一行安装（零第三方依赖）
pip install -e .

# 2. 一键接入本机所有 Coding Agent（无损，不覆盖个人规则）
team-hub-install --all

# 3. 5 秒启动完整交互演示沙箱（自动建演示 Git 仓 + 2 工作树 + 3 级 DAG + 接口契约）
ai-team-hub demo --serve
# 浏览器打开 http://127.0.0.1:8765 即可演示：
# - Tab 1: 岗位卡片上的四维健康度（含压缩次数/日志体积）+ Git Worktree 脏文件与偏移雷达
# - Tab 2: 点 T-xxxx「标记完工」观察下游任务自动从 Blocked 跳到 Ready + 自动投递信箱 + 共享契约
# - Tab 3: 测试实时前台分诊、导出无路径泄漏模板 JSON、生成 refs/ai-team/sync 快照、一键复制各端 MCP/Hooks 配置
# - Tab 4: 查看跨岗位未读信箱与全量协作审计时间轴
```

---

## 三、发给同事的 3 行极简转发话术

> 给大家安利一套我自己整理并实测跑通的跨工具 AI 团队协作工具 **`AI Team Hub (Team OS)`**（支持 T3 Code / Claude Code / Codex / OpenCode / Cursor，零第三方依赖，不污染项目 `main` 分支）：
> 1. 拉下仓库后运行 `pip install -e .` 与 `team-hub-install --all`（无损安装，不覆盖你原有规则与配置）；
> 2. 运行 `ai-team-hub demo --serve` 打开 `http://127.0.0.1:8765` 5 秒体验全部功能（固定/流动岗位、四维防降智换班、跨岗位 DAG 自动解锁、Worktree 雷达与局域网同步）；
> 3. 正式接入项目只需 `ai-team-hub init --project .`，详细说明见 `README.zh-CN.md`。

---

## 四、GitHub 公开首发 Checklist

- [x] **零硬编码与脱敏门禁**：自动化单测 `test_no_personal_or_private_leaks` 全仓扫描，确保无个人路径、姓名、私有业务词或真实密钥。
- [x] **跨平台 CI 就绪**：`.github/workflows/ci.yml` 覆盖 Ubuntu / macOS / Windows × Python 3.10–3.12。
- [x] **规范开源元信息**：MIT `LICENSE`、`pyproject.toml`、`CHANGELOG.md`、`CONTRIBUTING.md`、中英双语 README。
- [x] **本地首发标签**：`v2.1.0` 已准备就绪。
- [ ] **（推送前人工核对）Git Author 邮箱**：如希望公开仓库不暴露私人邮箱，推送前可在本地用 GitHub noreply 邮箱重新配置 `git config user.email`（或新建干净首提交），再执行：
  ```bash
  git remote add origin https://github.com/<your-handle>/ai-team-hub.git
  git push -u origin main --tags
  ```
