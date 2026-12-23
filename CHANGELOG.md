# Changelog

All notable changes to **AI Team Hub (Team OS)** are documented in this file.

## [2.1.0] - 2026-12-24

### Added
- **Namespaced PEP 621 Python Package (`ai_team_hub`)**: Clean `pyproject.toml` packaging exposing `ai-team-hub`, `team-hub-mcp`, and `team-hub-install` console entrypoints with zero top-level `site-packages` pollution and zero third-party dependencies.
- **Multi-Developer CRDT Sync (`team_sync.py`)**:
  - Collision-resistant hash task IDs (`T-xxxx`) for conflict-free offline multi-developer creation.
  - Shared **Interface Contracts** (`contracts.json`) for cross-role & cross-developer API/schema agreements.
  - **Pure Git Orphan Ref Transport (`refs/ai-team/sync`)**: plumbing-only commits with dual-parent fast-forward merges that never touch working trees or `main`.
  - **LAN Peer HTTP Bidirectional Sync** (`/api/projects/<key>/sync/exchange` & `ai-team-hub sync peer`).
- **One-Command Interactive Demo Sandbox (`ai-team-hub demo --serve`)**: Generates a realistic Git repo with 2 worktrees, 3-step DAG chain, agreed contract, and pre-seeded telemetry.
- **Full-Engine Non-Destructive Installer (`team-hub-install --all`)**: Safely installs skills, rule triggers, Claude Code / Codex compaction hooks (silent no-op outside Team OS repos), and Codex / OpenCode MCP configs.
- **GitHub Release Pack**: MIT License, bilingual README (`README.md` / `README.zh-CN.md`), Mermaid architecture diagrams, `CONTRIBUTING.md`, GitHub Actions cross-OS CI matrix, and automated privacy/leak guard tests.

## [2.0.0] - 2026-12-24

### Added
- **Standard `stdio` MCP Server**: Strict newline-delimited JSON-RPC 2.0 with lean, low-token tools + read-only MCP Resources.
- **Beads-Inspired Cross-Role DAG Task Engine**: Cycle-checked `blocked_by` dependencies with automatic downstream unlocking and structured role inbox notifications.
- **Compaction Recovery Lifecycle Hooks**: `PreCompact` sanitized checkpoints + `SessionStart` `<=25`-line `<team-os-recovery>` injection.
- **Concurrent Read-Only Git Worktree Radar**: Live branch, HEAD, dirty file count, and `↑ahead / ↓behind main` telemetry bound to role cards.
- **Web Cockpit v2**: Visual 4-column DAG board, portable JSON template export/import, and MCP/Hooks config generator.

## [1.0.0] - 2026-12-24

### Added
- Initial **Team OS** static/runtime split architecture (`.ai-team/` vs `~/.ai-team-hub/runtime/<project_key>/`), permanent/ephemeral role taxonomy, Mode A front-desk auto-triage, scientific 4-dimension context health, and minimalist zero-dependency Web UI.
