#!/usr/bin/env python3
"""Command-line interface for AI Team Hub (installable as `ai-team-hub` or callable via `python cli.py`)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from ai_team_hub import __version__, core, demo, hooks, model_dispatch, model_health, model_watch, sync_agent_configs, team_sync, worktree_radar
from ai_team_hub import tasks as task_engine


def _print_json(data: object) -> None:
    # Legacy Windows pipes may use an ANSI code page even in the frozen CLI.
    # Escaped JSON works for both the native reader and a UTF-8 MCP client.
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(json.dumps(data, ensure_ascii=encoding.lower() not in ("utf-8", "utf8"), indent=2))


def _read_optional_stdin_json() -> dict:
    try:
        if not sys.stdin.isatty():
            raw = sys.stdin.read().strip()
            if raw:
                return json.loads(raw)
    except Exception:
        pass
    return {}


def main(argv: list[str] | None = None) -> int:
    if sys.stdin is None:
        sys.stdin = open(os.devnull, "r", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    parser = argparse.ArgumentParser(prog="ai-team-hub", description="AI Team Hub (Team OS) CLI")
    parser.add_argument("--version", action="version", version=f"ai-team-hub {__version__}")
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

    models = sub.add_parser("models", help="Sync local T3 capabilities and resolve role models")
    model_commands = models.add_subparsers(dest="model_cmd", required=True)
    watch = model_commands.add_parser("watch", help="Observe registered T3 roles and cached limits")
    watch.add_argument("--project", default=".")
    control = watch.add_mutually_exclusive_group(required=True)
    for action in ("start", "stop", "once", "status"):
        control.add_argument(f"--{action}", action="store_true")
    control.add_argument("--worker", help=argparse.SUPPRESS)
    local = model_commands.add_parser("local", help="Set local model chains by role ID; null clears an override")
    local.add_argument("--project", default=".")
    local.add_argument("--file", required=True, help="Role-to-policy JSON file or - for stdin")
    for command in ("sync", "plan", "fail"):
        sp = model_commands.add_parser(command)
        sp.add_argument("--project", default=".")
        if command == "sync":
            sp.add_argument("--file", required=True, help="Capabilities JSON file or - for stdin")
        else:
            sp.add_argument("--role", required=True)
            sp.add_argument("--action-id", default="", required=command == "fail", help="Omit to preview only")
        if command == "fail":
            sp.add_argument("--attempt-id", required=True)
            sp.add_argument("--failure", required=True, choices=[*model_health.REJECTIONS, *model_dispatch.STOP_REASONS])
            sp.add_argument("--confirmed-not-started", action="store_true")
            sp.add_argument("--retry-after", type=int)

    p_hb = sub.add_parser("heartbeat", help="Update runtime heartbeat / active thread for a role")
    p_hb.add_argument("--project", default=".")
    p_hb.add_argument("--role", required=True)
    p_hb.add_argument("--thread-id", default="")
    p_hb.add_argument("--thread-link", default="")
    p_hb.add_argument("--generation", type=int, default=None)
    p_hb.add_argument("--runs", type=int, default=None)
    p_hb.add_argument("--items", type=int, default=None)
    p_hb.add_argument("--compactions", type=int, default=None)
    p_hb.add_argument("--transcript-kb", type=int, default=None)
    p_hb.add_argument("--transcript-file", default="")
    p_hb.add_argument("--milestone-ready", action="store_true")
    p_hb.add_argument("--status", default="active", choices=["active", "unassigned", "retired"])
    p_hb.add_argument("--summary", default="")
    p_hb.add_argument("--branch", default="")
    p_hb.add_argument("--worktree", default="")
    p_hb.add_argument("--archive-previous", action="store_true")
    p_hb.add_argument("--active-model", type=json.loads, help="Verified {provider,model,effort} as JSON")
    p_hb.add_argument("--executed-model", default="")
    p_hb.add_argument("--action-id", default="")
    p_hb.add_argument("--attempt-id", default="")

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

    # Cross-role DAG tasks
    p_tk = sub.add_parser("task", help="Manage cross-role dependency DAG tasks")
    tk_sub = p_tk.add_subparsers(dest="tk_cmd", required=True)
    tk_ls = tk_sub.add_parser("list")
    tk_ls.add_argument("--project", default=".")
    tk_ls.add_argument("--role", default=None)
    tk_ls.add_argument("--ready", action="store_true")
    tk_new = tk_sub.add_parser("create")
    tk_new.add_argument("--project", default=".")
    tk_new.add_argument("--title", required=True)
    tk_new.add_argument("--owner", required=True)
    tk_new.add_argument("--desc", default="")
    tk_new.add_argument("--priority", default="P1", choices=["P0", "P1", "P2"])
    tk_new.add_argument("--blocked-by", default="")
    tk_new.add_argument("--by", default="user")
    for act_name in ("claim", "complete", "block", "reopen", "cancel"):
        sp = tk_sub.add_parser(act_name)
        sp.add_argument("--project", default=".")
        sp.add_argument("--id", required=True)
        sp.add_argument("--actor", default="user")
        sp.add_argument("--evidence", default="")
        sp.add_argument("--note", default="")
    tk_del = tk_sub.add_parser("delete")
    tk_del.add_argument("--project", default=".")
    tk_del.add_argument("--id", required=True)
    tk_del.add_argument("--force", action="store_true")

    # Shared interface contracts
    p_ct = sub.add_parser("contract", help="Manage shared cross-role / cross-developer interface contracts")
    ct_sub = p_ct.add_subparsers(dest="ct_cmd", required=True)
    ct_ls = ct_sub.add_parser("list")
    ct_ls.add_argument("--project", default=".")
    ct_set = ct_sub.add_parser("set")
    ct_set.add_argument("--project", default=".")
    ct_set.add_argument("--name", required=True)
    ct_set.add_argument("--owner", required=True)
    ct_set.add_argument("--version", default="v1")
    ct_set.add_argument("--summary", default="")
    ct_set.add_argument("--schema", default="")
    ct_set.add_argument("--consumers", default="")
    watch = ct_set.add_mutually_exclusive_group()
    watch.add_argument("--watch", dest="watched_paths", action="append", help="Repo-relative path or glob (repeatable)")
    watch.add_argument("--clear-watches", dest="watched_paths", action="store_const", const=[])
    targets = ct_set.add_mutually_exclusive_group()
    targets.add_argument("--impact-role", dest="impacted_roles", action="append", help="Downstream role ID (repeatable)")
    targets.add_argument("--clear-impact-roles", dest="impacted_roles", action="store_const", const=[])
    ct_set.add_argument("--status", default="agreed", choices=["draft", "agreed", "deprecated"])
    ct_impact = ct_sub.add_parser("impact", help="Preview ownership and downstream review obligations (read-only)")
    ct_impact.add_argument("--project", default=".")
    source = ct_impact.add_mutually_exclusive_group()
    source.add_argument("--path", action="append", help="Changed repo-relative path (repeatable, bypasses Git diff)")
    source.add_argument("--base", help="Compare this commit to the worktree or --head")
    ct_impact.add_argument("--head", help="Second commit (requires --base)")

    # Multi-developer team sync (per-peer Git orphan refs, Director Digest, async tickets, LAN peer)
    p_sy = sub.add_parser("sync", help="Multi-developer per-peer sync (`refs/ai-team/peers/<slug>`), Director Digest, async tickets, or LAN peer")
    sy_sub = p_sy.add_subparsers(dest="sy_cmd", required=True)
    sy_st = sy_sub.add_parser("status")
    sy_st.add_argument("--project", default=".")
    sy_sn = sy_sub.add_parser("snapshot")
    sy_sn.add_argument("--project", default=".")
    sy_sn.add_argument("--note", default="")
    for cname in ("pull", "push"):
        sp = sy_sub.add_parser(cname)
        sp.add_argument("--project", default=".")
        sp.add_argument("--remote", default="origin")
        sp.add_argument("--note", default="")
    sy_peer = sy_sub.add_parser("peer")
    sy_peer.add_argument("--project", default=".")
    sy_peer.add_argument("--url", required=True, help="Colleague AI Team Hub URL, e.g. http://192.168.1.25:8765")
    sy_prof = sy_sub.add_parser("profile", help="View or configure local developer identity & external AI Director role")
    sy_prof.add_argument("--project", default=".")
    sy_prof.add_argument("--owner", default=None)
    sy_prof.add_argument("--slug", default=None)
    sy_prof.add_argument("--director", default=None)
    sy_dig = sy_sub.add_parser("digest", help="Compare colleague Director Digest since last check + tracked-file collision warning")
    sy_dig.add_argument("--project", default=".")
    sy_dig.add_argument("--peer", default="")
    sy_dig.add_argument("--fetch", action="store_true")
    sy_dig.add_argument("--remote", default="origin")
    sy_dig.add_argument("--no-mark-seen", action="store_true")
    sy_ask = sy_sub.add_parser("ask", help="Open a cross-colleague Director ticket")
    sy_ask.add_argument("--project", default=".")
    sy_ask.add_argument("--to", required=True, help="Colleague peer_slug, owner_name, or Director name")
    sy_ask.add_argument("--subject", default="")
    sy_ask.add_argument("--body", required=True)
    sy_ask.add_argument("--evidence", default="")
    sy_ask.add_argument("--push", action="store_true")
    sy_ask.add_argument("--remote", default="origin")
    sy_rep = sy_sub.add_parser("reply", help="Reply to an open cross-colleague ticket (enforces L2 round fuse)")
    sy_rep.add_argument("--project", default=".")
    sy_rep.add_argument("--id", required=True)
    sy_rep.add_argument("--body", required=True)
    sy_rep.add_argument("--evidence", default="")
    sy_rep.add_argument("--push", action="store_true")
    sy_rep.add_argument("--remote", default="origin")
    sy_cls = sy_sub.add_parser("close", help="Close a cross-colleague ticket")
    sy_cls.add_argument("--project", default=".")
    sy_cls.add_argument("--id", required=True)
    sy_cls.add_argument("--note", default="")
    sy_cls.add_argument("--push", action="store_true")
    sy_cls.add_argument("--remote", default="origin")
    sy_tks = sy_sub.add_parser("tickets", help="List cross-colleague Director tickets")
    sy_tks.add_argument("--project", default=".")
    sy_tks.add_argument("--all", action="store_true")

    # Cross-agent inbox
    p_in = sub.add_parser("inbox", help="Cross-agent inbox messages")
    in_sub = p_in.add_subparsers(dest="in_cmd", required=True)
    in_s = in_sub.add_parser("send")
    in_s.add_argument("--project", default=".")
    in_s.add_argument("--to", required=True)
    in_s.add_argument("--from", dest="src", default="user")
    in_s.add_argument("--subject", default="")
    in_s.add_argument("--body", required=True)
    in_s.add_argument("--evidence", default="")
    in_r = in_sub.add_parser("read")
    in_r.add_argument("--project", default=".")
    in_r.add_argument("--role", required=True)
    in_r.add_argument("--all", action="store_true")
    in_a = in_sub.add_parser("ack")
    in_a.add_argument("--project", default=".")
    in_a.add_argument("--role", required=True)
    in_a.add_argument("--id", required=True)

    # Git worktree radar
    p_wt = sub.add_parser("worktrees", help="Scan live read-only Git Worktree radar")
    p_wt.add_argument("--project", default=".")

    # Compaction / session hooks
    p_hk = sub.add_parser("hook", help="Compaction and session recovery lifecycle hooks")
    hk_sub = p_hk.add_subparsers(dest="hk_cmd", required=True)
    hk_pc = hk_sub.add_parser("pre-compact")
    hk_pc.add_argument("--project", default=".")
    hk_pc.add_argument("--role", default="")
    hk_pc.add_argument("--no-increment", action="store_true")
    hk_ss = hk_sub.add_parser("session-start")
    hk_ss.add_argument("--project", default=".")
    hk_ss.add_argument("--role", default="")
    hk_ss.add_argument("--source", default="")
    hk_ss.add_argument("--json", action="store_true")

    # Portable team templates
    p_tpl = sub.add_parser("template", help="Export or import portable team templates")
    tpl_sub = p_tpl.add_subparsers(dest="tpl_cmd", required=True)
    tpl_ex = tpl_sub.add_parser("export")
    tpl_ex.add_argument("--project", default=".")
    tpl_ex.add_argument("--out", default="")
    tpl_im = tpl_sub.add_parser("import")
    tpl_im.add_argument("--project", default=".")
    tpl_im.add_argument("--file", required=True)
    tpl_im.add_argument("--mode", default="merge", choices=["merge", "replace"])

    # Demo sandbox
    p_demo = sub.add_parser("demo", help="Create an interactive demo sandbox project (and optionally serve Web Cockpit)")
    p_demo.add_argument("--dir", default=None)
    p_demo.add_argument("--serve", action="store_true")
    p_demo.add_argument("--port", type=int, default=8765)

    # Installer wrapper
    p_inst = sub.add_parser("install", help="Install skills, rules, hooks, and MCP configs into detected Coding Agents")
    p_inst.add_argument("--all", action="store_true")
    p_inst.add_argument("--with-hooks", action="store_true")
    p_inst.add_argument("--with-mcp", action="store_true")
    p_inst.add_argument("--no-rules", action="store_true")
    p_inst.add_argument("--dry-run", action="store_true")

    sub.add_parser("configs", help="Print ready-to-use MCP & Hooks configs for Coding Agents")
    sub.add_parser("mcp", help="Run standard MCP JSON-RPC 2.0 stdio server")

    p_sync = sub.add_parser("sync-agents", help="Sync global rules & skills across Coding Agents")
    p_sync.add_argument("--check", action="store_true")

    p_srv = sub.add_parser("serve", help="Run AI Team Hub Web Cockpit server (or standalone desktop app)")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8765)
    p_srv.add_argument("--app", action="store_true", help="Launch as a standalone windowless desktop app window")
    p_srv.add_argument("--idle", type=int, default=3600, help="Idle auto-exit seconds in fallback mode")
    p_srv.add_argument("--install-desktop-shortcut", action="store_true", help="Install Windows Desktop shortcut with custom app icon")
    p_srv.add_argument("--desktop-dir", default=None, help="Optional target directory for desktop shortcut")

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
        bundle["tasks"] = task_engine.list_tasks(args.project)
        bundle["contracts"] = team_sync.load_contracts(bundle["project_key"])
        bundle["sync"] = team_sync.git_sync_status(args.project)
        bundle["worktree_radar"] = worktree_radar.scan_git_worktrees(
            args.project,
            roles=bundle["config"].get("roles", []),
            runtime_roles=core.load_runtime_state(bundle["project_key"]).get("roles", {}),
        )
        _print_json(bundle)
        return 0

    if args.cmd == "route":
        _print_json(core.route_request(args.project, args.text))
        return 0

    if args.cmd == "models":
        if args.model_cmd == "watch":
            if args.worker:
                model_watch.run(args.project, args.worker)
                return 0
            if args.start:
                result = model_watch.start(args.project)
            elif args.stop:
                result = model_watch.stop(args.project)
            elif args.once:
                result = model_watch.scan(args.project)
            else:
                result = model_watch.summary(core.load_team_config(args.project)["project_key"])
            _print_json(result)
            return 2 if result.get("status") in ("error", "stale") else 0
        if args.model_cmd in ("sync", "local"):
            raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8-sig")
            data = json.loads(raw)
            if args.model_cmd == "local":
                _print_json(model_dispatch.set_local_models(args.project, data))
                return 0
            providers = data.get("providers") if isinstance(data, dict) else data
            _print_json(model_dispatch.sync_models(core.load_team_config(args.project)["project_key"], providers))
            return 0
        result = model_dispatch.plan_model(
            args.project, args.role, action_id=args.action_id, attempt_id=getattr(args, "attempt_id", ""),
            failure=getattr(args, "failure", ""), retry_after=getattr(args, "retry_after", None),
            confirmed_not_started=getattr(args, "confirmed_not_started", False),
        )
        _print_json(result)
        return 0 if result["status"] == "ready" else 2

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
            active_model=args.active_model,
            executed_model=args.executed_model,
            action_id=args.action_id,
            attempt_id=args.attempt_id,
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
            item = core.enqueue_action(pkey, action_type=args.type, role_id=args.role, note=args.note, config=cfg)
            _print_json({"ok": True, "action": item})
            return 0
        if args.pa_cmd == "done":
            item = core.complete_action(pkey, args.action_id, status=args.status, note=args.note)
            _print_json({"ok": True, "action": item})
            return 0

    if args.cmd == "task":
        if args.tk_cmd == "list":
            _print_json(task_engine.list_tasks(args.project, role_id=args.role, only_ready=args.ready))
            return 0
        if args.tk_cmd == "create":
            deps = [x.strip() for x in args.blocked_by.split(",") if x.strip()]
            t = task_engine.create_task(
                args.project,
                title=args.title,
                owner_role=args.owner,
                description=args.desc,
                priority=args.priority,
                blocked_by=deps,
                created_by=args.by,
            )
            _print_json({"ok": True, "task": t})
            return 0
        if args.tk_cmd == "delete":
            ok = task_engine.delete_task(args.project, args.id, force=args.force)
            _print_json({"ok": ok, "deleted": args.id})
            return 0
        res = task_engine.transition_task(
            args.project,
            args.id,
            action=args.tk_cmd,
            actor=args.actor,
            evidence=args.evidence,
            note=args.note,
        )
        _print_json({"ok": True, **res})
        return 0

    if args.cmd == "contract":
        if args.ct_cmd == "list":
            cfg = core.load_team_config(args.project)
            _print_json({"contracts": team_sync.load_contracts(cfg["project_key"])})
            return 0
        if args.ct_cmd == "impact":
            try:
                _print_json(team_sync.contract_impact(
                    args.project, changed_paths=args.path, base=args.base, head=args.head,
                ))
            except (ValueError, FileNotFoundError) as exc:
                ct_impact.error(str(exc))
            return 0
        if args.ct_cmd == "set":
            try:
                c = team_sync.upsert_contract(
                    args.project,
                    name=args.name,
                    owner_role=args.owner,
                    version=args.version,
                    summary=args.summary,
                    schema_or_path=args.schema,
                    consumers=args.consumers,
                    watched_paths=args.watched_paths,
                    impacted_roles=args.impacted_roles,
                    status=args.status,
                )
            except (ValueError, FileNotFoundError) as exc:
                ct_set.error(str(exc))
            _print_json({"ok": True, "contract": c})
            return 0

    if args.cmd == "sync":
        if args.sy_cmd == "status":
            _print_json(team_sync.git_sync_status(args.project))
            return 0
        if args.sy_cmd == "snapshot":
            _print_json(team_sync.git_sync_snapshot(args.project, ai_note=args.note))
            return 0
        if args.sy_cmd == "pull":
            _print_json(team_sync.git_sync_remote(args.project, remote=args.remote, push=False))
            return 0
        if args.sy_cmd == "push":
            _print_json(team_sync.git_sync_remote(args.project, remote=args.remote, push=True, ai_note=args.note))
            return 0
        if args.sy_cmd == "peer":
            _print_json(team_sync.sync_with_peer_url(args.project, args.url))
            return 0
        if args.sy_cmd == "profile":
            if args.owner is not None or args.slug is not None or args.director is not None:
                _print_json(
                    team_sync.save_peer_profile(
                        args.project,
                        owner_name=args.owner,
                        peer_slug=args.slug,
                        director_role_id=args.director,
                    )
                )
            else:
                _print_json(team_sync.load_peer_profile(args.project))
            return 0
        if args.sy_cmd == "digest":
            _print_json(
                team_sync.compute_peer_digest_diff(
                    args.project,
                    peer_query=args.peer,
                    mark_seen=not args.no_mark_seen,
                    fetch_remote=args.fetch,
                    remote=args.remote,
                )
            )
            return 0
        if args.sy_cmd == "ask":
            tk = team_sync.create_ticket(
                args.project,
                to_peer=args.to,
                subject=args.subject,
                body=args.body,
                evidence=args.evidence,
            )
            out = {"ok": True, "ticket": tk}
            if args.push:
                out["push"] = team_sync.git_sync_remote(args.project, remote=args.remote, push=True)
            _print_json(out)
            return 0
        if args.sy_cmd == "reply":
            res = team_sync.reply_ticket(args.project, args.id, body=args.body, evidence=args.evidence)
            if args.push:
                res["push"] = team_sync.git_sync_remote(args.project, remote=args.remote, push=True)
            _print_json(res)
            return 0
        if args.sy_cmd == "close":
            res = team_sync.close_ticket(args.project, args.id, note=args.note)
            if args.push:
                res["push"] = team_sync.git_sync_remote(args.project, remote=args.remote, push=True)
            _print_json(res)
            return 0
        if args.sy_cmd == "tickets":
            _print_json(team_sync.list_tickets(args.project, include_closed=args.all))
            return 0

    if args.cmd == "inbox":
        if args.in_cmd == "send":
            msg = core.send_inbox_message(
                args.project,
                to_role=args.to,
                from_role=args.src,
                subject=args.subject,
                body=args.body,
                evidence=args.evidence,
            )
            _print_json({"ok": True, "message": msg})
            return 0
        if args.in_cmd == "read":
            cfg = core.load_team_config(args.project)
            msgs = core.load_inbox(cfg["project_key"], args.role, unread_only=not args.all)
            _print_json({"role_id": args.role, "count": len(msgs), "messages": msgs})
            return 0
        if args.in_cmd == "ack":
            msg = core.ack_inbox_message(args.project, role_id=args.role, message_id=args.id)
            _print_json({"ok": True, "message": msg})
            return 0

    if args.cmd == "worktrees":
        cfg = core.load_team_config(args.project)
        st = core.load_runtime_state(cfg["project_key"])
        _print_json(worktree_radar.scan_git_worktrees(args.project, roles=cfg.get("roles", []), runtime_roles=st.get("roles", {})))
        return 0

    if args.cmd == "hook":
        payload = _read_optional_stdin_json()
        if args.hk_cmd == "pre-compact":
            res = hooks.handle_pre_compact(
                args.project, role_id=args.role, payload=payload, increment_compaction=not args.no_increment
            )
            if not res.get("skipped"):
                _print_json(res)
            return 0
        if args.hk_cmd == "session-start":
            res = hooks.handle_session_start(args.project, role_id=args.role, source=args.source, payload=payload)
            if args.json:
                _print_json(res)
            elif res.get("recovery_text"):
                print(res["recovery_text"])
            return 0

    if args.cmd == "template":
        if args.tpl_cmd == "export":
            tpl = core.export_team_template(args.project)
            if args.out:
                core.atomic_write_json(Path(args.out), tpl)
                _print_json({"ok": True, "out": args.out, "roles": len(tpl["roles"])})
            else:
                _print_json(tpl)
            return 0
        if args.tpl_cmd == "import":
            tpl = json.loads(Path(args.file).read_text(encoding="utf-8"))
            bundle = core.import_team_template(args.project, tpl, mode=args.mode)
            _print_json({"ok": True, "roles": len(bundle["roles"])})
            return 0

    if args.cmd == "demo":
        b = demo.create_demo_sandbox(args.dir)
        _print_json({"ok": True, "project_key": b["project_key"], "project_name": b["project_name"], "project_root": b["project_root"]})
        if args.serve:
            from ai_team_hub import server

            server.run_server(host="127.0.0.1", port=args.port)
        return 0

    if args.cmd == "install":
        from ai_team_hub import install as installer

        return installer.install(
            with_rules=not args.no_rules,
            with_hooks=args.with_hooks or args.all,
            with_mcp=args.with_mcp or args.all,
            dry_run=args.dry_run,
        )

    if args.cmd == "configs":
        _print_json(hooks.render_client_configs())
        return 0

    if args.cmd == "mcp":
        from ai_team_hub import mcp_server

        return mcp_server.serve_stdio()

    if args.cmd == "sync-agents":
        return sync_agent_configs.sync_all(check_only=args.check)

    if args.cmd == "serve":
        if args.install_desktop_shortcut:
            from ai_team_hub import desktop_app

            _print_json(desktop_app.install_windows_desktop_shortcut(desktop_dir=args.desktop_dir, port=args.port))
            return 0
        if args.app:
            from ai_team_hub import desktop_app

            model_watch.resume_enabled()
            return desktop_app.launch_desktop_app(host=args.host, port=args.port, idle_seconds=max(60, int(args.idle or 3600)))
        from ai_team_hub import server

        server.run_server(host=args.host, port=args.port)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
