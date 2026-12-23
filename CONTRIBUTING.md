# Contributing to AI Team Hub

We welcome issues, templates, client adapters, and PRs!

## Core Engineering Guardrails

1. **Zero third-party runtime dependencies**: Keep `ai_team_hub` strictly on Python 3.10+ standard library so colleagues can run or install it anywhere without dependency hell.
2. **Never dirty user project Git trees**: Static team definitions live in `<project>/.ai-team/` (no personal local paths); all dynamic state lives under `~/.ai-team-hub/runtime/<project_key>/` or orphan Git ref `refs/ai-team/sync`.
3. **Strict MCP `stdio` hygiene**: Never write logs or prints to `stdout` inside `ai_team_hub/mcp_server.py`. Every protocol message must be a single line terminated by `\n`; diagnostics go strictly to `stderr`.
4. **Silent no-op hooks outside Team OS projects**: Lifecycle hooks (`PreCompact`, `SessionStart`) must exit `0` with empty `stdout`/`stderr` when invoked in a directory without `.ai-team/team.json`.
5. **Anti-token-bloat discipline**: Keep MCP tool schemas lean and `SessionStart` recovery output under 25 lines.

## Local Development & Testing

```bash
git clone <repo-url>
cd ai-team-hub
python -m unittest discover -s tests -v
pip install -e .
ai-team-hub demo --serve
```

All PRs must pass the full `unittest` suite (including `test_no_personal_or_private_leaks`) on Linux, macOS, and Windows.
