# AI Team Hub · Team OS

> **English** | [简体中文](README.zh-CN.md)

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
- **Multi-Developer Sync Without Polluting `main`**: CRDT-lite LWW merge of shared DAG tasks, **Interface Contracts**, and teammate presence over either **pure Git orphan ref (`refs/ai-team/sync`, zero working-tree changes)** or **1-click LAN Peer HTTP sync**.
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

### Option B · One-Command Setup for All Local Coding Agents

```bash
# Non-destructively installs `team-os` skill + rule triggers + Claude/Codex hooks + Codex/OpenCode MCP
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

## Architecture Overview

```mermaid
flowchart LR
    A["Coding Agents\n(Claude / Codex / OpenCode / T3)"] <-->|"MCP stdio (7 lean tools)"| M["mcp_server.py"]
    A -->|"PreCompact / SessionStart"| H["hooks.py"]
    U["Human Lead"] --> W["Web Cockpit :8765"]
    M & H & W --> R["~/.ai-team-hub/runtime/<project>\n(4-Dim Health · DAG · Contracts · Inbox)"]
    R <-->|"Orphan ref: refs/ai-team/sync\n(Zero main pollution)"| G["Git Remote"]
    R <-->|"LAN HTTP CRDT"| P["Teammate Cockpit"]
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

refs/ai-team/sync                     # Optional pure Git orphan ref for multi-developer CRDT sync (zero main commits)
```

---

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

# Multi-developer sync (zero main pollution)
ai-team-hub sync snapshot --project .
ai-team-hub sync pull --project . --remote origin
ai-team-hub sync push --project . --remote origin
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
