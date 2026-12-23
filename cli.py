#!/usr/bin/env python3
"""Command-line interface for AI Team Hub (callable by any Coding Agent)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import core  # noqa: E402
import sync_agent_configs  # noqa: E402


def _print_json(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI Team Hub CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize .ai-team for a project")
    p_init.add_argument("--project", default=".", help="Project folder path")
    p_init.add_argument("--name", default=None, help="Display name")
    p_init.add_argument("--template", default="fullstack-app", choices=list(core.preset_templates().keys()))
    p_init.add_argument("--overwrite", action="store_true")

    p_reg = sub.add_parser("register", help="Register existing project with hub")
    p_reg.add_argument("--project", default=".")
    p_reg.add_argument("--name", default=None)

    p_st = sub.add_parser("status", help="Show full project team status JSON")
    p_st.add_argument("--project", default=".")

    p_rt = sub.add_parser("route", help="Simulate front-desk triage routing")
    p_rt.add_argument("--project", default=".")
    p_rt.add_argument("--text", required=True)

    p_hb = sub.add_parser("heartbeat", help="Update runtime heartbeat / active thread for a role")
    p_hb.add_argument("--project", default=".")
    p_hb.add_argument("--role", required=True)
    p_hb.add_argument("--thread-id", default="")
    p_hb.add_argument("--thread-link", default="")
    p_hb.add_argument("--generation", type=int, default=None)
    p_hb.add_argument("--runs", type=int, default=None)
    p_hb.add_argument("--items", type=int, default=None)
    p_hb.add_argument("--compactions", type=int, default=None, help="Observed auto-compaction count in current thread")
    p_hb.add_argument("--transcript-kb", type=int, default=None, help="Measured transcript size in KB (optional)")
    p_hb.add_argument("--transcript-file", default="", help="Path to transcript file to auto-measure KB (optional)")
    p_hb.add_argument("--milestone-ready", action="store_true", help="Flag that current phase/milestone just completed")
    p_hb.add_argument("--status", default="active", choices=["active", "unassigned", "retired"])
    p_hb.add_argument("--summary", default="")
    p_hb.add_argument("--branch", default="")
    p_hb.add_argument("--worktree", default="")
    p_hb.add_argument("--archive-previous", action="store_true")

    p_ev = sub.add_parser("log-event", help="Append collaboration event")
    p_ev.add_argument("--project", default=".")
    p_ev.add_argument("--kind", required=True)
    p_ev.add_argument("--from", dest="source", required=True)
    p_ev.add_argument("--to", dest="target", required=True)
    p_ev.add_argument("--summary", required=True)

    p_pa = sub.add_parser("pending", help="Inspect or manage UI pending actions")
    pa_sub = p_pa.add_subparsers(dest="pa_cmd", required=True)
    pa_ls = pa_sub.add_parser("list")
    pa_ls.add_argument("--project", default=".")
    pa_ls.add_argument("--all", action="store_true")
    pa_add = pa_sub.add_parser("add")
    pa_add.add_argument("--project", default=".")
    pa_add.add_argument("--type", required=True)
    pa_add.add_argument("--role", required=True)
    pa_add.add_argument("--note", default="")
    pa_done = pa_sub.add_parser("done")
    pa_done.add_argument("--project", default=".")
    pa_done.add_argument("--action-id", required=True)
    pa_done.add_argument("--status", default="done", choices=["done", "cancelled"])
    pa_done.add_argument("--note", default="")

    p_sync = sub.add_parser("sync-agents", help="Sync global rules & skills across Coding Agents")
    p_sync.add_argument("--check", action="store_true")

    p_srv = sub.add_parser("serve", help="Run AI Team Hub Web UI server")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)

    if args.cmd == "init":
        bundle = core.init_project_team(args.project, name=args.name, template=args.template, overwrite=args.overwrite)
        _print_json({"ok": True, "project_key": bundle["project_key"], "roles": [r["role_id"] for r in bundle["roles"]]})
        return 0

    if args.cmd == "register":
        entry = core.register_project(args.project, name=args.name)
        _print_json({"ok": True, "project": entry})
        return 0

    if args.cmd == "status":
        bundle = core.load_project_bundle(args.project)
        _print_json(bundle)
        return 0

    if args.cmd == "route":
        res = core.route_request(args.project, args.text)
        _print_json(res)
        return 0

    if args.cmd == "heartbeat":
        cur = core.update_heartbeat(
            args.project,
            role_id=args.role,
            thread_id=args.thread_id,
            thread_link=args.thread_link,
            generation=args.generation,
            run_count=args.runs,
            item_count=args.items,
            compaction_count=args.compactions,
            transcript_kb=args.transcript_kb,
            transcript_file=args.transcript_file,
            milestone_ready=True if args.milestone_ready else None,
            status=args.status,
            summary=args.summary,
            branch=args.branch,
            worktree=args.worktree,
            archive_previous=args.archive_previous,
        )
        _print_json({"ok": True, "role_id": args.role, "runtime": cur})
        return 0

    if args.cmd == "log-event":
        cfg = core.load_team_config(args.project)
        ev = core.append_event(cfg["project_key"], kind=args.kind, source=args.source, target=args.target, summary=args.summary)
        _print_json({"ok": True, "event": ev})
        return 0

    if args.cmd == "pending":
        cfg = core.load_team_config(args.project)
        pkey = cfg["project_key"]
        if args.pa_cmd == "list":
            items = core.load_pending_actions(pkey)
            if not args.all:
                items = [a for a in items if a.get("status") == "pending"]
            _print_json({"project_key": pkey, "actions": items})
            return 0
        if args.pa_cmd == "add":
            item = core.enqueue_action(pkey, action_type=args.type, role_id=args.role, note=args.note)
            _print_json({"ok": True, "action": item})
            return 0
        if args.pa_cmd == "done":
            item = core.complete_action(pkey, args.action_id, status=args.status, note=args.note)
            _print_json({"ok": True, "action": item})
            return 0

    if args.cmd == "sync-agents":
        return sync_agent_configs.sync_all(check_only=args.check)

    if args.cmd == "serve":
        import server  # noqa: E402

        server.run_server(host=args.host, port=args.port)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
