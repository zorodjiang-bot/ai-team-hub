#!/usr/bin/env python3
"""Compaction & session recovery lifecycle hooks + multi-client config generator for AI Team Hub.

Designed to plug directly into Claude Code (`PreCompact` / `SessionStart`),
Codex CLI (`.codex/hooks.json`), OpenCode plugins, or standalone CLI workflows
so agents never suffer compaction amnesia.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import core
import tasks as task_engine


def _current_git_branch(cwd: Path) -> tuple[str, str]:
    try:
        b = subprocess.run(["git", "-C", str(cwd), "branch", "--show-current"], capture_output=True, text=True, timeout=2)
        h = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=2)
        return (b.stdout.strip() if b.returncode == 0 else ""), (h.stdout.strip() if h.returncode == 0 else "")
    except Exception:
        return "", ""


def infer_role_id(project_root: str | Path, explicit_role: str = "", cwd: str | Path | None = None) -> str:
    """Resolve role_id from explicit argument, runtime worktree path, or current git branch."""
    if explicit_role.strip():
        return explicit_role.strip()
    canonical = core.resolve_canonical_root(project_root)
    cfg = core.load_team_config(canonical)
    st = core.load_runtime_state(cfg["project_key"])
    roles = cfg.get("roles", [])
    rt_roles = st.get("roles", {})

    cur_dir = Path(cwd or project_root).expanduser().resolve()
    cur_norm = cur_dir.as_posix().lower()
    branch, _ = _current_git_branch(cur_dir)

    for r in roles:
        rid = r["role_id"]
        rt = rt_roles.get(rid, {})
        wt = rt.get("worktree", "")
        if wt:
            try:
                if Path(wt).expanduser().resolve().as_posix().lower() == cur_norm:
                    return rid
            except Exception:
                pass
    if branch:
        for r in roles:
            rid = r["role_id"]
            rt = rt_roles.get(rid, {})
            if rt.get("branch") == branch or r.get("branch_hint") == branch:
                return rid
        for r in roles:
            hint = r.get("branch_hint", "")
            if hint and hint.endswith(("/", "-")) and branch.startswith(hint):
                return r["role_id"]

    return cfg.get("triage", {}).get("fallback_role_id") or (roles[0]["role_id"] if roles else "tech-director")


def handle_pre_compact(
    project_root: str | Path,
    *,
    role_id: str = "",
    payload: dict[str, Any] | None = None,
    increment_compaction: bool = True,
) -> dict[str, Any]:
    """Flush compact structured checkpoint before compaction and increment compaction_count."""
    payload = payload or {}
    work_dir = Path(payload.get("cwd") or project_root).expanduser().resolve()
    canonical = core.resolve_canonical_root(work_dir)
    cfg = core.load_team_config(canonical)
    pkey = cfg["project_key"]
    rid = infer_role_id(canonical, explicit_role=role_id, cwd=work_dir)

    st = core.load_runtime_state(pkey)
    cur_rt = st.get("roles", {}).get(rid, {})
    prev_comp = int(cur_rt.get("compaction_count", 0) or 0)
    next_comp = prev_comp + 1 if increment_compaction else prev_comp

    # Auto-measure transcript size if Claude Code / Codex hook passed transcript_path
    transcript_file = str(payload.get("transcript_path") or "").strip()
    updated_rt = core.update_heartbeat(
        canonical,
        role_id=rid,
        compaction_count=next_comp,
        transcript_file=transcript_file,
        status=cur_rt.get("status") or "active",
    )

    branch, head_short = _current_git_branch(work_dir)
    t_all = task_engine.list_tasks(canonical, role_id=rid)["tasks"]
    in_prog = [{"id": t["id"], "title": t["title"]} for t in t_all if t["effective_status"] == "in_progress"][:5]
    ready = [{"id": t["id"], "title": t["title"]} for t in t_all if t["effective_status"] == "ready"][:5]
    blocked = [
        {"id": t["id"], "title": t["title"], "waiting_on": [b["id"] for b in t["unmet_blockers"]]}
        for t in t_all
        if t["effective_status"] == "blocked"
    ][:5]
    unread = core.load_inbox(pkey, rid, unread_only=True)

    bundle = core.load_project_bundle(canonical)
    role_view = next((r for r in bundle["roles"] if r["role_id"] == rid), None)
    health = role_view["health"] if role_view else {}

    # Strictly sanitized structured checkpoint (no env vars, no secrets, no raw transcript dump)
    checkpoint = {
        "version": 1,
        "saved_at": core.utc_now(),
        "project_key": pkey,
        "project_name": cfg.get("project_name", canonical.name),
        "role_id": rid,
        "display_name": role_view["display_name"] if role_view else rid,
        "generation": updated_rt.get("generation", 1),
        "branch": branch,
        "head_short": head_short,
        "compaction_count": updated_rt.get("compaction_count", next_comp),
        "transcript_kb": updated_rt.get("transcript_kb", 0),
        "health_level": health.get("level", "green"),
        "trigger_reasons": health.get("trigger_reasons", []),
        "in_progress_tasks": in_prog,
        "ready_tasks": ready,
        "blocked_tasks": blocked,
        "unread_inbox": [{"id": m["id"], "from": m["from_role"], "subject": m["subject"]} for m in unread[:5]],
        "role_doc": f".ai-team/roles/{rid}.md",
    }
    cp_path = core.checkpoints_dir(pkey) / f"{rid}.json"
    core.atomic_write_json(cp_path, checkpoint)
    core.append_event(
        pkey,
        kind="compaction" if increment_compaction else "checkpoint",
        source=rid,
        target=rid,
        summary=(
            f"PreCompact 检查点已落盘（累计压缩 {checkpoint['compaction_count']} 次，"
            f"在途 {len(in_prog)} / 就绪 {len(ready)} / 未读信箱 {len(unread)}）"
        ),
    )
    return {"ok": True, "checkpoint_path": cp_path.as_posix(), "checkpoint": checkpoint}


def handle_session_start(
    project_root: str | Path,
    *,
    role_id: str = "",
    source: str = "",
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Emit a concise (<=28 line) recovery block to prevent compaction amnesia."""
    payload = payload or {}
    work_dir = Path(payload.get("cwd") or project_root).expanduser().resolve()
    canonical = core.resolve_canonical_root(work_dir)
    cfg = core.load_team_config(canonical)
    pkey = cfg["project_key"]
    rid = infer_role_id(canonical, explicit_role=role_id, cwd=work_dir)
    bundle = core.load_project_bundle(canonical)
    role_view = next((r for r in bundle["roles"] if r["role_id"] == rid), None)
    if role_view is None:
        return {"ok": False, "role_id": rid, "recovery_text": ""}

    rt = role_view["runtime"]
    h = role_view["health"]
    t_role = task_engine.list_tasks(canonical, role_id=rid)["tasks"]
    in_prog = [t for t in t_role if t["effective_status"] == "in_progress"][:4]
    ready = [t for t in t_role if t["effective_status"] == "ready"][:4]
    unread = core.load_inbox(pkey, rid, unread_only=True)[:3]
    branch, head_short = _current_git_branch(work_dir)

    lines = [
        "<team-os-recovery>",
        f"Project: {bundle['project_name']} | Role: {rt['live_title']} (`{rid}`) | Branch: {branch or 'n/a'} ({head_short or 'n/a'})",
        f"Health: {h['level'].upper()} ({h['tier_label']}) | Compactions: {rt['compaction_count']} | Items: {rt['item_count']} | Runs: {rt['run_count']}",
    ]
    if h["trigger_reasons"]:
        lines.append(f"Handoff Alert: {' ; '.join(h['trigger_reasons'])}")
        lines.append("Action: Finish current micro-step, update handoff doc, and start next generation.")
    lines.append(f"Durable Memory Doc (read first if details were compacted): .ai-team/roles/{rid}.md")
    if in_prog:
        lines.append("In-Progress Tasks: " + " | ".join(f"{t['id']} {t['title']}" for t in in_prog))
    if ready:
        lines.append("Ready (Unblocked) Tasks: " + " | ".join(f"{t['id']} {t['title']}" for t in ready))
    if unread:
        lines.append("Unread Inbox: " + " | ".join(f"[{m['id']} from {m['from_role']}] {m['subject'] or m['body'][:50]}" for m in unread))
    if source:
        lines.append(f"Trigger Source: {source}")
    lines.append("</team-os-recovery>")
    text = "\n".join(lines)
    return {"ok": True, "role_id": rid, "health": h["level"], "recovery_text": text}


def render_client_configs(hub_dir: Path | None = None) -> dict[str, Any]:
    """Generate ready-to-use MCP & Hooks configuration snippets for every major Coding Agent."""
    hdir = (hub_dir or Path(__file__).resolve().parent).resolve()
    mcp_script = (hdir / "mcp_server.py").as_posix()
    cli_script = (hdir / "cli.py").as_posix()

    claude_mcp = {
        "mcpServers": {
            "ai-team-hub": {
                "command": "python",
                "args": [mcp_script],
            }
        }
    }
    codex_toml = (
        "[mcp_servers.ai-team-hub]\n"
        'command = "python"\n'
        f'args = ["{mcp_script}"]\n'
    )
    opencode_json = {
        "mcp": {
            "ai-team-hub": {
                "type": "local",
                "command": ["python", mcp_script],
                "enabled": True,
            }
        }
    }
    claude_hooks = {
        "hooks": {
            "PreCompact": [
                {
                    "matcher": "*",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'python "{cli_script}" hook pre-compact --project .',
                        }
                    ],
                }
            ],
            "SessionStart": [
                {
                    "matcher": "compact|resume",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'python "{cli_script}" hook session-start --project . --source compact',
                        }
                    ],
                }
            ],
        }
    }
    codex_hooks = {
        "hooks": {
            "SessionStart": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'python "{cli_script}" hook session-start --project . --source codex',
                        }
                    ]
                }
            ]
        }
    }
    return {
        "mcp_script": mcp_script,
        "cli_script": cli_script,
        "claude_mcp_json": json.dumps(claude_mcp, ensure_ascii=False, indent=2),
        "claude_cli_cmd": f'claude mcp add ai-team-hub -- python "{mcp_script}"',
        "codex_toml": codex_toml,
        "opencode_json": json.dumps(opencode_json, ensure_ascii=False, indent=2),
        "claude_hooks_json": json.dumps(claude_hooks, ensure_ascii=False, indent=2),
        "codex_hooks_json": json.dumps(codex_hooks, ensure_ascii=False, indent=2),
    }
