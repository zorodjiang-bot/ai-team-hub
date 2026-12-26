# Changelog

All notable changes to **AI Team Hub (Team OS)** are documented in this file.

## [3.0.0] - 2026-12-26

- Rebuilt the desktop cockpit around a keyboard-navigable roster, an adjacent inspector and task dependencies linked to owners. Handoff requests now stay visibly pending until processed.
- Added a dedicated models view for comparing priority, local overrides, provider health and execution evidence. Model selection and storage semantics are unchanged.
- Reworked task and contract navigation, peer comparisons, tickets, triage and the inbox. Older messages are loaded on demand and a failed history request blocks bulk marking.
- Added optional browser interaction tests and a local 36-image visual check covering six desktop views, three viewport sizes and two themes. Runtime dependencies remain unchanged.

## [2.6.0] - 2026-12-26

- Added ordered fallback models per role, with project defaults and optional machine-local overrides.
- Added T3 catalog validation, project-wide provider cooldowns, quota checks, and separate receipts for configured and executed models.
- Added an opt-in background observer for failed or interrupted runs. The director receives a deduplicated inbox notice and can reconcile uncertain work before retrying.
- Updated the role editor, channel status panel and Team OS protocol. The desktop launcher checks the running cockpit version before reusing a port.

## [2.3.0] - 2026-12-24

### Changed
- **Web Cockpit v2.3 Full UI/UX Redesign (Linear × Vercel Geist × shadcn/ui)**:
  - Replaced cramped horizontal tabs with a **persistent 240px sidebar navigation rail** (mobile collapsible drawer) splitting the workspace into 5 crisp, single-purpose views: `Overview & Roles`, `Task DAG & Contracts`, `Cross-Colleague Sync`, `Front-Desk Triage & Templates`, and `Activity, Inbox & MCP Setup`.
  - Fixed root CSS Grid layout-shift bug (`1fr` -> `minmax(0, 1fr)` + `min-width: 0` on all grid/flex containers + internal scroll on `.code-box`), guaranteeing **0px horizontal column squeezing or layout jump** when switching long CLI commands vs JSON snippets.
  - Upgraded to calibrated neutral monochrome surfaces, 1px hairline borders, `tabular-nums` metrics, dark/light theme persistence, and replaced browser `window.prompt()` popups with native design-system modals (`Ask Colleague`, `Reply Ticket`, `Complete Task`).

## [2.2.2] - 2026-12-24

### Fixed
- **Resilient Cross-Platform Release Pipeline**: Switched macOS runner to `macos-14` and decoupled `build-macos` from mandatory `build-core` (Linux/Windows) in `.github/workflows/release.yml` so GitHub hosted macOS runner outages never block publishing verified standalone binaries.

## [2.2.1] - 2026-12-24

### Fixed
- **Same-Second CRDT Peer Merge Race on Fast Linux Runners**: Added monotonic per-peer `rev` counters, strict authoritative-owner precedence (secondhand cached peer records can never overwrite an authoritative peer on equal timestamps), and causal `seq` ordering for cross-colleague ticket messages. Added frozen-clock regression test `test_v22_same_second_crdt_peer_merge_no_stale_clobber`.

## [2.2.0] - 2026-12-24

### Added
- **Per-Peer Conflict-Free Git Refs (`refs/ai-team/peers/<slug>`)**: Every developer pushes exclusively to their own hidden ref (eliminating concurrent `non-fast-forward` push contention while still keeping `main` and `feature/*` branches 100% untouched); single `git fetch` pulls all teammates and remains backward-compatible with legacy `refs/ai-team/sync`.
- **Director Digest & Incremental Diff (`team_sync` `digest` / `ai-team-hub sync digest`)**: Automatically extracts recent commits, DAG task completions, contract changes, and **tracked-only modified file lists** (`--untracked-files=no` privacy guard) for instant "what changed since last check" answers and **cross-colleague file-collision warnings** with zero colleague wait or token burn.
- **Per-Developer External Director Profile (`peer_profile.json`)**: Configure your display name (`owner_name`), channel slug (`peer_slug`), and which local role serves as your external AI Director proxy right in the Web Cockpit UI or via MCP/CLI — colleagues can address you by name/slug without knowing your internal role IDs.
- **Cross-Colleague Async Director Tickets (`ask` / `reply` / `close` / `tickets`)**: CRDT append-only message union, automatic delivery into the target colleague's designated Director inbox, **L2 ≤ 2-round automatic human escalation fuse**, and `<untrusted-peer-ticket>` prompt-injection safety boundary.
- **Sub-50ms Non-Blocking `SessionStart` Hook**: Reads cached colleague tickets and file-collision alerts strictly from local storage and optionally launches a detached, non-interactive background fetch (`GIT_TERMINAL_PROMPT=0`, `BatchMode=yes`).

### Fixed
- Cross-platform PowerShell CLI smoke test in `.github/workflows/ci.yml` and macOS runner concurrency optimization in CI/Release workflows.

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
