# AI Team Hub · Team OS

> **English** | [简体中文](README.zh-CN.md)

![AI Team Hub — Zero-Dependency Multi-Agent Control Plane](docs/assets/cover-banner.png)

**A zero-dependency, engine-agnostic Operating System for persistent multi-role AI coding teams** — built for **Claude Code, OpenAI Codex, OpenCode, Cursor, Antigravity, and T3 Code**.

---

## Why AI Team Hub?

Running multiple AI coding agents on real repositories usually breaks in four predictable ways:

1. **Context Rot & Compaction Amnesia**: Long sessions silently compact and forget architectural decisions, guardrails, and rejected experiments.
2. **Parallel Worktree Blindness**: 4+ agents editing separate `git worktree` checkouts without visibility into dirty files or how far branches drifted behind `main`.
3. **Human-as-a-Router Tax**: Manually copy-pasting handoffs, reminding downstream agents when upstream blockers finish, and spawning fresh generations (`G1 → G2 → G3`).
4. **Tool Lock-In & Swarm Token Burn**: Single-vendor team tools don't work when teammates mix Claude Code, Codex, OpenCode, and T3 Code; unconstrained swarms burn tokens in infinite agent-to-agent loops.

**AI Team Hub** solves all four with **Python 3.10+ standard library only (zero third-party dependencies)**:

- **Standard `stdio` MCP Server (`team-hub-mcp`)**: 7 lean, low-token tools (`team_status`, `team_route`, `team_heartbeat`, `team_tasks`, `team_inbox`, `team_handoff`, `team_sync`) + read-only MCP Resources — preventing tool-schema context bloat.
- **Scientific 4-Dimension Context Health & Generation Handoff**: Tracks `Compaction Count (hard signal) > Measured Transcript Size > Interaction Density (auto-tiered 200K / 1M) > Milestone Boundary & Run Fallback`. Superseded generations archive cleanly without deletion.
- **Beads-Inspired Cross-Role Task DAG**: Collision-resistant hash IDs (`T-a3f8`), DFS cycle detection, and automatic downstream unblocking + role inbox delivery when upstream work completes.
- **Compaction Recovery Lifecycle Hooks**: Drop-in `PreCompact` & `SessionStart` hooks for Claude Code & Codex CLI — automatically saves sanitized checkpoints and re-injects a compact `<=25`-line `<team-os-recovery>` block (silent no-op outside Team OS repos).
- **Multi-Developer Per-Peer Sync, Director Digest & Async Tickets (Zero `main` Pollution)**:
  - **Conflict-Free Per-Peer Git Refs (`refs/ai-team/peers/<slug>`)**: Every developer pushes only to their own hidden ref (zero concurrent `non-fast-forward` push races, zero `main` or `feature` branch coupling), while a single `git fetch` pulls all teammates. Also supports **1-click LAN Peer HTTP sync**.
  - **Director Digest Diff & Tracked-File Collision Radar**: Ask your AI Director *"What has colleague X done since last time?"* to get an instant incremental diff (new commits, completed/in-progress DAG tasks, contract changes, and **tracked-file overlap warnings** before merge conflicts happen — zero waiting, zero colleague tokens, strictly ignores untracked/private files).
  - **Cross-Colleague Director Tickets**: Address colleagues by display name or `peer_slug` (no need to know their internal role names); tickets auto-route to their designated external AI Director proxy, enforce **L2 ≤ 2-round human escalation fuse**, and wrap external text in `<untrusted-peer-ticket>` prompt-injection safety boundaries.
  - **Sub-50ms Non-Blocking `SessionStart` Hook**: Reads local cached colleague tickets & collision warnings instantaneously and optionally refreshes remote peer refs in a detached non-interactive background process (`GIT_TERMINAL_PROMPT=0`), never freezing editor startup.
- **Read-Only Git Worktree Radar & Minimalist Web Cockpit**: Live branch/HEAD/dirty/`↑ahead ↓behind main` telemetry, visual DAG board, portable JSON template export/import, and 1-command interactive demo sandbox.

---

## 60-Second Quick Start

### Option A · Zero-Python Standalone Binary (Ideal for TS / Frontend / Java / Go Teammates)

Download `ai-team-hub-windows-x64.exe`, `ai-team-hub-macos-arm64`, or `ai-team-hub-linux-x64` from **GitHub Releases** (automatically built by `.github/workflows/release.yml` on every `v*.*.*` tag):

```bash
./ai-team-hub install --all
./ai-team-hub demo --serve
```

### Option B · Install via `pip` / `pipx` / `uvx`

```bash
# Editable or standard install (zero external dependencies)
pip install -e .
# Or via pipx:
pipx install .
# Or run directly without installing:
python cli.py --help
```

### One-Command Setup for All Local Coding Agents

```bash
# Installs Team OS, review skills, rule triggers, Claude/Codex hooks and Codex/OpenCode MCP
team-hub-install --all
# (or from source: python install.py --all)
```

> Safe by design: uses marker-bounded blocks and JSON deep-merges. Never overwrites your existing `AGENTS.md`, `CLAUDE.md`, `config.toml`, or `settings.json`. Preview anytime with `--dry-run`.

### Try the Interactive Demo Sandbox in 5 Seconds

```bash
ai-team-hub demo --serve
# Opens Web Cockpit at http://127.0.0.1:8765 with a pre-built Git repo, 2 worktrees, live DAG, and agreed contract
```

---

## Desktop cockpit

Open `ai-team-hub serve --app` on Windows, or run `ai-team-hub serve` for the browser. The top bar switches between roles, tasks, models, collaboration, inbox and triage.

- **Roles (岗位)** keeps the roster beside the selected role. Use ↑, ↓, Home and End to switch rows. Select a dependency to inspect its owner. A submitted handoff remains pending until the director handles it.
- **Tasks (任务)** links upstream and downstream work to its evidence. **Models (模型)** separates primary and fallback settings, storage scope and execution receipts.
- **Collaboration (协同)** keeps tickets beside peer progress. **Inbox (信箱)** keeps the message list beside the reader, with pending actions on a separate tab. **Triage (分诊)** previews saved routing rules without sending a message.

See the [desktop layout and interaction guide](docs/desktop-design.md) and [local visual checks](docs/desktop-visual.md) for the six views, both themes and three desktop sizes.

## Per-role model selection

Open **Models → Edit chain (模型 → 编辑主备)** to select a provider instance, model and reasoning effort for the primary and each ordered fallback. Drag a row or use the arrow buttons to change priority. The existing `model_binding` remains the primary. Older roles have an empty `model_fallbacks` list. Saving a preference leaves current threads and scheduled jobs alone.

Use the catalog-only command in the editor to have your T3 director sync the target project's provider capabilities. Refresh the cockpit and reopen the editor. The local snapshot expires after 15 minutes. A catalog entry does not guarantee capacity or quota.

```bash
ai-team-hub models sync --project . --file capabilities.json
ai-team-hub models plan --project . --role tech-director
```

The file contains a T3 `providers` array. Refresh the local catalog before dispatch. It expires after 15 minutes. If a truncated catalog omits a candidate, look it up and merge the results before syncing again. The second command previews a selection without creating a thread.

For an existing role, choose local storage in the editor or run `ai-team-hub models local --project . --file roles.json`. Map role IDs to objects containing `model_binding` and `model_fallbacks`. Use `{"tech-director": null}` to restore the project default. The override lives in `~/.ai-team-hub/runtime/<project_key>/local_models.json`. Unchecking local storage and saving publishes the displayed chain to the project file. Other edits such as role duties still go to the project.

For queued actions, the director uses `team_handoff` to get a plan, applies it in T3 and returns a verified `team_heartbeat`. After dispatch, only a confirmed rejection before execution can advance the chain. Ambiguous delivery or interrupted work pauses for reconciliation. See the [director protocol](ai_team_hub/skills/team-os/SKILL.md#t3-岗位模型与故障处理).

After an upgrade, an existing MCP connection may still expose the old tool schema. Reconnect Hub or use the cockpit's sync instructions to open a fresh `ai-team-hub mcp` connection without interrupting active roles.

### Optional background monitoring

With T3 running and its CLI on PATH, run `ai-team-hub models watch --project . --start`. Use `--status`, `--once` or `--stop` to inspect, scan once or disable it. The desktop app resumes enabled projects when it starts. Every minute the observer checks the latest run of each active, non-automation role and reads cached usage limits. It sends one Hub inbox notice per observed failed or interrupted run to the director. A later run between polls can hide an earlier failure. It never wakes threads, replays work or refreshes the model catalog.

Roles in a project share provider cooldowns. Model lookup failures affect only that model on that instance. Only unambiguous, unexpired quota windows checked within 15 minutes are imported. A low balance (10% or less) warns, zero skips the candidate, and missing evidence stays unknown. Keep credentials and conversation content out of all inputs.

## Architecture Overview

```mermaid
flowchart LR
    A["Coding Agents (Claude / Codex / OpenCode / T3)"] <-->|"MCP stdio (7 lean tools)"| M["mcp_server.py"]
    A -->|"PreCompact / SessionStart"| H["hooks.py"]
    U["Human Lead"] --> W["Web Cockpit :8765"]
    M & H & W --> R["~/.ai-team-hub/runtime/project_key (4-Dim Health · DAG · Contracts · Inbox)"]
    R <-->|"Per-peer refs/ai-team/peers/* (zero conflict, zero main pollution)"| G["Git Remote"]
    R <-->|"LAN HTTP CRDT"| P["Teammate Cockpit"]
```

### Cross-Colleague Collaboration Flow (No `main` or `feature` Branch Coupling)

```mermaid
sequenceDiagram
    autonumber
    participant ColAI as Colleague Director (feat/b)
    participant RefB as refs/ai-team/peers/bob
    participant RefA as refs/ai-team/peers/alice
    participant MyAI as My Director (feat/a)
    participant Me as Me

    ColAI->>RefB: Push lightweight Digest + tracked files (0 conflict, 0 main commits)
    Me->>MyAI: "What did Bob do since last check?"
    MyAI->>RefB: git fetch origin "+refs/ai-team/peers/*:refs/ai-team/remote-peers/*"
    MyAI-->>Me: Instant incremental diff + tracked-file collision alert (0 wait, 0 Bob tokens)
    Me->>MyAI: "Ask Bob if removing field tier breaks billing"
    MyAI->>RefA: Write Q-xxxx ticket & push own ref refs/ai-team/peers/alice
    RefA-->>ColAI: Bob's SessionStart (sub-50ms local read + detached bg fetch)
    Note over ColAI,RefA: Surfaces Q-xxxx inside untrusted-peer-ticket read-only sandbox (L2 max 2 rounds fuse)
```

```text
your-project/
└── .ai-team/                         # Tracked in Git (portable, zero personal paths)
    ├── team.json                     # Permanent & ephemeral roles, routing, tiers, L1/L2/L3 guardrails
    └── roles/<role_id>.md            # <=200-line distilled handoff memory per role

~/.ai-team-hub/                       # Local machine runtime (shared across all git worktrees; never dirties Git)
├── hub.json                          # Project registry
└── runtime/<project_key>/
    ├── state.json                    # Active thread, generation, items/runs/compactions
    ├── tasks.json                    # Cross-role DAG tasks (hash IDs + rev)
    ├── contracts.json                # Shared API / data interface contracts
    ├── peers.json                    # Synced colleague presence
    ├── inbox/<role_id>.json|.md      # Structured cross-agent inbox
    ├── checkpoints/<role_id>.json    # PreCompact sanitized recovery checkpoints
    └── events.jsonl                  # Audit timeline

refs/ai-team/peers/<slug>             # Per-peer Git orphan refs for conflict-free multi-dev sync (zero main commits)
```

---

## Check downstream impact before review

In a project initialized with `fullstack-app`, register the exact downstream role IDs once. A backend-only edit will then remind the reviewer to check the frontend and QA.

```sh
ai-team-hub contract set --project . --name "Billing API" --owner backend-dev --version v2 --watch "api/billing/" --watch "schemas/**/invoice.json" --impact-role frontend-dev --impact-role qa-verifier
ai-team-hub contract impact --project . --path api/billing/checkout.py
ai-team-hub contract impact --project .
ai-team-hub contract impact --project . --base main --head HEAD
```

- Pick one input. Repeat `--path` for an explicit list. With no paths or commits, inspect staged, unstaged and non-ignored untracked files in the specified checkout. A lone `--base` compares the final worktree to that commit. Two refs compare the exact endpoints, excluding local edits. Renames include both paths. No fetch or notification is sent. Keep private filenames out of shared reports.
- Use case-sensitive, repository-relative paths. A trailing slash watches a directory tree, `*` and `?` match within a component, and `**` spans zero or more directories. Both role `owned_paths` and contract `watched_paths` follow these rules. Omitted watch or role lists survive edits. To clear them, use `--clear-watches` or `--clear-impact-roles`. Existing `consumers` are descriptive only.
- MCP exposes `team_sync(action="upsert_contract", name=..., role_id=..., watched_paths=[...], impacted_roles=[...])` and `team_sync(action="impact", changed_paths=[...])` or `base` / `head`. An explicit empty path list means no files. Only agreed contracts contribute downstream roles. Matching drafts produce warnings and deprecated records are ignored.
- Review `direct_roles` and `ownership`, then `contracts` and `impacted_roles`. Investigate `unowned_paths` and `warnings`, including missing mappings. An empty match is not clearance. Complete the five fields in `review` with evidence for contracts, runtime, tests, docs and rollback. See [ship-clean](ai_team_hub/skills/ship-clean/SKILL.md).

Ownership uses the current roster and local role status, even for historical commits. Disabled and retired roles cannot cover a file. The report preserves declared downstream IDs and flags inactive roles. It also warns if a contract owner would miss a matched file when reviewed on its own. For explicit file lists, a near miss in case or a missing directory slash can produce a hint. Only exact rule matches count.

If an existing MCP connection omits `impact`, start a fresh `ai-team-hub mcp` connection and check the `team_sync` actions in `tools/list`. The CLI works independently of the older connection.

The installer updates `team-os` and adds missing `ship-clean` and [text-debt](ai_team_hub/skills/text-debt/SKILL.md) skills. If any target has a conflicting copy of either optional skill, that skill is skipped everywhere with a warning. The [global rules template](ai_team_hub/global-constitution.md) is bundled for manual review only.

## Essential Commands

```bash
# Initialize a real project (templates: fullstack-app | quant-research | indie-game | blank)
ai-team-hub init --project /path/to/repo --template fullstack-app

# Launch Web Cockpit on demand (no background daemon or auto-start required; add --host 0.0.0.0 for LAN/mobile)
ai-team-hub serve

# Cross-role DAG tasks & Interface Contracts
ai-team-hub task create --project . --owner backend-dev --title "Ship Billing v2 API" --priority P0
ai-team-hub task create --project . --owner frontend-dev --title "Wire Checkout UI" --blocked-by T-xxxx
ai-team-hub task complete --project . --id T-xxxx --evidence "commit abc1234"
ai-team-hub contract set --project . --name "Billing API" --owner backend-dev --version v2 --consumers frontend-dev,qa-verifier

# Multi-developer per-peer sync, Director Digest & cross-colleague tickets (zero main pollution)
ai-team-hub sync profile --project . --owner "Alice" --slug alice --director tech-director
ai-team-hub sync pull --project . --remote origin
ai-team-hub sync push --project . --remote origin --note "Finished billing v2 schema"
ai-team-hub sync digest --project . --peer bob --fetch
ai-team-hub sync ask --project . --to bob --subject "Billing tier" --body "Does removing tier break checkout?" --push
ai-team-hub sync reply --project . --id Q-xxxx --body "Kept optional default=starter" --push
ai-team-hub sync peer --project . --url http://192.168.1.25:8765

# Live Git Worktree Radar & MCP/Hooks config snippets
ai-team-hub worktrees --project .
ai-team-hub configs

# Run full E2E test suite (MCP stdio subprocess, DAG, Hooks, Worktree Radar, CRDT Sync, HTTP API)
python -m unittest discover -s tests -v
```

See [docs/RESEARCH-AND-ARCHITECTURE.md](docs/RESEARCH-AND-ARCHITECTURE.md) for cross-community research benchmarks and architectural trade-offs.

## License

MIT © AI Team Hub Contributors
