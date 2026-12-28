#!/usr/bin/env python3
"""Zero-dependency standard Model Context Protocol (MCP) stdio server for AI Team Hub.

Implements newline-delimited JSON-RPC 2.0 over stdio strictly per MCP specification:
- Never writes non-protocol text to stdout (diagnostics go strictly to stderr).
- Exposes 7 lean, low-token tools + read-only MCP resources.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from ai_team_hub import __version__, core, hooks, model_dispatch, model_health, schedule_radar
from ai_team_hub import tasks as task_engine
from ai_team_hub import team_sync, worktree_radar

SERVER_NAME = "ai-team-hub"
SERVER_VERSION = __version__
SUPPORTED_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


TOOLS: list[dict[str, Any]] = [
    {
        "name": "team_status",
        "description": "Get project Team OS status: roles, 4-dim context health, ready DAG tasks, contracts, pending UI actions, and optional git worktree radar.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "Project path (defaults to current working dir)."},
                "include_worktrees": {"type": "boolean", "description": "Include live read-only git worktree status (default true)."},
            },
        },
    },
    {
        "name": "team_route",
        "description": "MANDATORY first-turn front-desk triage for any human-opened unassigned conversation in a Team OS project (SKIP for automated scheduled_task/cron/webhook runs — execute those in place; also skip if user states an escape phrase). Deterministically routes even brief openers and returns target & fallback Director thread links.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "text": {"type": "string", "description": "User request text to route."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "team_heartbeat",
        "description": "Update a role's live runtime state (thread, generation, item/run counts, compaction count, transcript KB/file, milestone flag, summary).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "role_id": {"type": "string"},
                "thread_id": {"type": "string"},
                "thread_link": {"type": "string"},
                "generation": {"type": "integer"},
                "items": {"type": "integer"},
                "runs": {"type": "integer"},
                "compactions": {"type": "integer"},
                "transcript_kb": {"type": "integer"},
                "transcript_file": {"type": "string"},
                "milestone_ready": {"type": "boolean"},
                "status": {"type": "string", "enum": ["active", "unassigned", "retired"]},
                "summary": {"type": "string"},
                "branch": {"type": "string"},
                "worktree": {"type": "string"},
                "archive_previous": {"type": "boolean"},
                "active_model": {
                    "type": "object", "description": "Verified provider instance and model binding, not a planned model.",
                    "properties": {"provider": {"type": "string"}, "model": {"type": "string"}, "effort": {"type": "string"}},
                    "required": ["provider", "model"],
                },
                "executed_model": {"type": "string", "description": "Actual T3 recentRuns.executedModel if reported."},
                "action_id": {"type": "string", "description": "Confirm a planned launch/handoff with its attempt_id and active_model."},
                "attempt_id": {"type": "string"},
            },
            "required": ["role_id"],
        },
    },
    {
        "name": "team_tasks",
        "description": "Manage cross-role dependency DAG tasks (`list`, `ready`, `create`, `claim`, `complete`, `block`, `reopen`, `cancel`). Completing a task auto-unlocks dependents.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "action": {
                    "type": "string",
                    "enum": ["list", "ready", "create", "claim", "complete", "block", "reopen", "cancel"],
                },
                "task_id": {"type": "string"},
                "role_id": {"type": "string", "description": "Owner role for create or filter for list/ready."},
                "title": {"type": "string"},
                "description": {"type": "string"},
                "priority": {"type": "string", "enum": ["P0", "P1", "P2"]},
                "blocked_by": {"type": "array", "items": {"type": "string"}},
                "actor": {
                    "type": "string",
                    "description": "On create, pass your role_id to receive completion and block receipts in your inbox.",
                },
                "evidence": {"type": "string"},
                "note": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "team_inbox",
        "description": "Cross-agent role inbox for non-T3/CLI handoffs and unblock notices (`send`, `read`, `ack`).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "action": {"type": "string", "enum": ["send", "read", "ack"]},
                "role_id": {"type": "string", "description": "Target role_id (to_role for send; owner for read/ack)."},
                "from_role": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
                "evidence": {"type": "string"},
                "message_id": {"type": "string"},
                "unread_only": {"type": "boolean"},
            },
            "required": ["action", "role_id"],
        },
    },
    {
        "name": "team_handoff",
        "description": "Handoff docs, checkpoints and role actions. Before launch/handoff sync_models from T3 providers, then model_plan(action_id). Only use ready modelSelection/clientRequestId. Report rejections via model_failure or confirm via team_heartbeat. No prompts are sent by Hub.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "action": {"type": "string", "enum": ["read_doc", "write_doc", "checkpoint", "queue_action",
                                                       "sync_models", "model_plan", "model_failure"]},
                "role_id": {"type": "string", "description": "Required except for sync_models."},
                "providers": {"type": "array", "items": {"type": "object"}, "description": "Combined T3 orchestrator_capabilities.providers for this project. Replaces the local snapshot."},
                "action_id": {"type": "string", "description": "Pending action ID. Omit for a read-only model_plan preview."},
                "attempt_id": {"type": "string", "description": "For model_failure on a pending action. Never invent one."},
                "thread_id": {"type": "string", "description": "For a live model_failure, supply the registered thread, failed run and confirmed model instead of action/attempt IDs."},
                "run_id": {"type": "string"},
                "failed_model": {"type": "object", "description": "Verified active binding {provider,model,effort} for that run."},
                "failure": {"type": "string", "enum": list(model_health.REJECTIONS) + list(model_dispatch.STOP_REASONS)},
                "confirmed_not_started": {"type": "boolean", "description": "True only on definite pre-execution rejection; never after a tool call or unknown delivery."},
                "retry_after": {"type": "integer", "minimum": 1, "description": "Provider retry delay in seconds."},
                "content": {"type": "string", "description": "Markdown content for write_doc (keep <=200 lines)."},
                "action_type": {"type": "string", "description": "For queue_action: launch_role|handoff_role|retire_role|rename_role."},
                "note": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "team_sync",
        "description": "Per-peer sync (`refs/ai-team/peers/<slug>`), Director Digest, tracked-file collisions, tickets and shared contracts. Use impact for a read-only ownership and downstream review of changed_paths, local commits or the worktree.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "action": {
                    "type": "string",
                    "enum": [
                        "status",
                        "snapshot",
                        "pull",
                        "push",
                        "peer",
                        "profile",
                        "digest",
                        "ask",
                        "reply",
                        "close",
                        "tickets",
                        "list_contracts",
                        "upsert_contract",
                        "impact",
                    ],
                },
                "remote": {"type": "string", "description": "Git remote name for pull/push/digest (default origin)."},
                "peer_url": {"type": "string", "description": "Colleague LAN Web Cockpit URL for peer sync."},
                "peer": {"type": "string", "description": "Colleague peer_slug, owner_name, or Director name for digest/ask."},
                "ai_note": {"type": "string", "description": "Optional 1-2 line Director note included in snapshot/push digest."},
                "owner_name": {"type": "string", "description": "Human display name for profile update."},
                "peer_slug": {"type": "string", "description": "Personal Git ref slug for profile update."},
                "director_role_id": {"type": "string", "description": "Local role_id acting as external AI Director proxy."},
                "auto_fetch_on_session_start": {"type": "boolean"},
                "auto_push_on_commit": {"type": "boolean"},
                "fetch_remote": {"type": "boolean", "description": "For digest: pull remote refs/ai-team/peers/* before diffing (default true)."},
                "mark_seen": {"type": "boolean", "description": "For digest: advance local last-seen cursor (default true)."},
                "ticket_id": {"type": "string", "description": "Ticket ID (Q-xxxx) for reply/close."},
                "subject": {"type": "string", "description": "Ticket subject for ask."},
                "body": {"type": "string", "description": "Question or answer text for ask/reply."},
                "evidence": {"type": "string", "description": "Optional commit/file evidence for ask/reply."},
                "note": {"type": "string", "description": "Optional closing note."},
                "include_closed": {"type": "boolean", "description": "For tickets: include closed tickets."},
                "auto_push": {"type": "boolean", "description": "For ask/reply/close: immediately push personal peer ref to remote."},
                "name": {"type": "string", "description": "Contract name for upsert_contract."},
                "role_id": {"type": "string", "description": "Contract owner role."},
                "version": {"type": "string"},
                "summary": {"type": "string"},
                "schema_or_path": {"type": "string"},
                "consumers": {"type": "array", "items": {"type": "string"}},
                "watched_paths": {"type": "array", "items": {"type": "string"}, "description": "Repo-relative paths or globs for upsert_contract. [] clears."},
                "impacted_roles": {"type": "array", "items": {"type": "string"}, "description": "Downstream role IDs for upsert_contract. [] clears."},
                "changed_paths": {"type": "array", "items": {"type": "string"}, "description": "Explicit file list for impact. Excludes base/head."},
                "base": {"type": "string", "description": "Local commit to compare with worktree or head."},
                "head": {"type": "string", "description": "Second local commit. Requires base."},
                "status": {"type": "string", "enum": ["draft", "agreed", "deprecated"]},
            },
            "required": ["action"],
        },
    },
]


def _compact_status(project: str, include_worktrees: bool = True) -> dict[str, Any]:
    bundle = core.load_project_bundle(project)
    pkey = bundle["project_key"]
    tinfo = task_engine.list_tasks(project)
    contracts = team_sync.load_contracts(pkey)
    sync_st = team_sync.git_sync_status(project)
    roles_brief = []
    for r in bundle["roles"]:
        rt = r["runtime"]
        h = r["health"]
        roles_brief.append(
            {
                "role_id": r["role_id"],
                "live_title": rt["live_title"],
                "tenure": r["tenure"],
                "status": rt["status"],
                "health": h["level"],
                "tier": h["resolved_tier"],
                "model_binding": r["model_binding"],
                "model_scope": r["model_scope"],
                "model_fallbacks": r["model_fallbacks"],
                "active_model": rt["active_model"],
                "executed_model": rt["executed_model"],
                "model_event": rt["model_event"],
                "items": rt["item_count"],
                "runs": rt["run_count"],
                "compactions": rt["compaction_count"],
                "trigger_reasons": h["trigger_reasons"],
                "thread_id": rt["thread_id"],
                "thread_link": rt["thread_link"],
                "summary": rt["summary"],
            }
        )
    sched = schedule_radar.scan_t3_scheduled_tasks(project, roles=bundle["config"].get("roles", []))
    out: dict[str, Any] = {
        "project_key": pkey,
        "project_name": bundle["project_name"],
        "project_root": bundle["project_root"],
        "triage_mode": bundle["config"].get("triage", {}).get("mode", "auto_forward"),
        "summary": bundle["summary"],
        "model_health": bundle["model_health"],
        "model_watch": bundle["model_watch"],
        "task_summary": tinfo["summary"],
        "schedule_summary": sched["summary"],
        "contract_count": len(contracts),
        "peer_sync": {
            "local_peer": sync_st["local_peer"],
            "local_ref": sync_st["local_ref"],
            "peer_count": len(sync_st["peers"]),
            "ticket_summary": sync_st["ticket_summary"],
            "file_collisions": sync_st["file_collisions"],
        },
        "pending_actions": [a for a in bundle["pending_actions"] if a.get("status") == "pending"],
        "roles": roles_brief,
        "scheduled_tasks": [
            {
                "task_id": t["task_id"],
                "title": t["title"],
                "enabled": t["enabled"],
                "schedule_label": t["schedule_label"],
                "thread_id": t["thread_id"],
                "fresh_session": t["fresh_session"],
                "last_run_status": t["last_run_status"],
                "owner_role_id": t["owner_role_id"],
            }
            for t in sched["tasks"]
        ],
    }
    if include_worktrees:
        out["worktrees"] = worktree_radar.scan_git_worktrees(
            project, roles=bundle["config"].get("roles", []), runtime_roles=core.load_runtime_state(pkey).get("roles", {})
        )
    return out


def dispatch_tool(name: str, args: dict[str, Any]) -> Any:
    project = str(args.get("project") or ".")

    if name == "team_status":
        return _compact_status(project, include_worktrees=bool(args.get("include_worktrees", True)))

    if name == "team_route":
        return core.route_request(project, str(args.get("text", "")))

    if name == "team_heartbeat":
        cur = core.update_heartbeat(
            project,
            role_id=str(args["role_id"]),
            thread_id=str(args.get("thread_id", "")),
            thread_link=str(args.get("thread_link", "")),
            generation=args.get("generation"),
            run_count=args.get("runs"),
            item_count=args.get("items"),
            compaction_count=args.get("compactions"),
            transcript_kb=args.get("transcript_kb"),
            transcript_file=str(args.get("transcript_file", "")),
            milestone_ready=args.get("milestone_ready"),
            status=str(args.get("status", "active")),
            summary=str(args.get("summary", "")),
            branch=str(args.get("branch", "")),
            worktree=str(args.get("worktree", "")),
            archive_previous=bool(args.get("archive_previous", False)),
            active_model=args.get("active_model"),
            executed_model=args.get("executed_model", ""),
            action_id=args.get("action_id", ""),
            attempt_id=args.get("attempt_id", ""),
        )
        bundle = core.load_project_bundle(project)
        role_view = next((r for r in bundle["roles"] if r["role_id"] == args["role_id"]), None)
        return {"ok": True, "runtime": cur, "health": role_view["health"] if role_view else None}

    if name == "team_tasks":
        act = str(args["action"]).lower()
        if act in ("list", "ready"):
            return task_engine.list_tasks(project, role_id=args.get("role_id") or None, only_ready=(act == "ready"))
        if act == "create":
            t = task_engine.create_task(
                project,
                title=str(args.get("title", "")),
                owner_role=str(args.get("role_id", "")),
                description=str(args.get("description", "")),
                priority=str(args.get("priority", "P1")),
                blocked_by=args.get("blocked_by") or [],
                created_by=str(args.get("actor", "agent")),
            )
            return {"ok": True, "task": t}
        return task_engine.transition_task(
            project,
            str(args.get("task_id", "")),
            action=act,
            actor=str(args.get("actor", "agent")),
            evidence=str(args.get("evidence", "")),
            note=str(args.get("note", "")),
            blocked_by=args.get("blocked_by"),
        )

    if name == "team_inbox":
        act = str(args["action"]).lower()
        rid = str(args["role_id"])
        cfg = core.load_team_config(project)
        pkey = cfg["project_key"]
        if act == "read":
            msgs = core.load_inbox(pkey, rid, unread_only=bool(args.get("unread_only", True)))
            return {"role_id": rid, "count": len(msgs), "messages": msgs}
        if act == "send":
            msg = core.send_inbox_message(
                project,
                to_role=rid,
                from_role=str(args.get("from_role", "agent")),
                subject=str(args.get("subject", "")),
                body=str(args.get("body", "")),
                evidence=str(args.get("evidence", "")),
            )
            return {"ok": True, "message": msg}
        if act == "ack":
            msg = core.ack_inbox_message(project, role_id=rid, message_id=str(args.get("message_id", "")))
            return {"ok": True, "message": msg}
        raise ValueError(f"Unknown inbox action: {act}")

    if name == "team_handoff":
        act = str(args["action"]).lower()
        canonical = core.resolve_canonical_root(project)
        cfg = core.load_team_config(canonical)
        if act == "sync_models":
            return model_dispatch.sync_models(cfg["project_key"], args.get("providers"))
        rid = str(args["role_id"])
        if act == "model_plan":
            return model_dispatch.plan_model(canonical, rid, action_id=args.get("action_id", ""))
        if act == "model_failure":
            if not args.get("failure") or (args.get("action_id") and not args.get("attempt_id")):
                raise ValueError("model_failure requires failure and either an action/attempt or a live thread/run.")
            return model_dispatch.plan_model(
                canonical, rid, action_id=args.get("action_id", ""), attempt_id=args.get("attempt_id", ""),
                thread_id=args.get("thread_id", ""), run_id=args.get("run_id", ""), failed_model=args.get("failed_model"),
                failure=args["failure"], confirmed_not_started=args.get("confirmed_not_started", False),
                retry_after=args.get("retry_after"),
            )
        if act == "read_doc":
            doc_p = core.role_doc_path(canonical, rid)
            return {"role_id": rid, "path": doc_p.as_posix(), "content": doc_p.read_text(encoding="utf-8") if doc_p.is_file() else ""}
        if act == "write_doc":
            content = str(args.get("content", ""))
            lines = content.splitlines()
            if len(lines) > 220:
                raise ValueError(f"Handoff doc too long ({len(lines)} lines); keep <=200 lines to prevent context bloat.")
            doc_p = core.role_doc_path(canonical, rid)
            core.atomic_write_text(doc_p, content)
            core.append_event(cfg["project_key"], kind="doc", source=rid, target=rid, summary=f"更新交接记忆档案 ({len(lines)} 行)")
            return {"ok": True, "path": doc_p.as_posix(), "lines": len(lines)}
        if act == "checkpoint":
            return hooks.handle_pre_compact(canonical, role_id=rid, increment_compaction=False)
        if act == "queue_action":
            item = core.enqueue_action(
                cfg["project_key"],
                config=cfg,
                action_type=str(args.get("action_type", "handoff_role")),
                role_id=rid,
                note=str(args.get("note", "")),
            )
            return {"ok": True, "action": item}
        raise ValueError(f"Unknown handoff action: {act}")

    if name == "team_sync":
        act = str(args["action"]).lower()
        remote = str(args.get("remote") or "origin")
        if act == "status":
            return team_sync.git_sync_status(project)
        if act == "snapshot":
            return team_sync.git_sync_snapshot(project, ai_note=str(args.get("ai_note") or ""))
        if act == "pull":
            return team_sync.git_sync_remote(project, remote=remote, push=False)
        if act == "push":
            return team_sync.git_sync_remote(project, remote=remote, push=True, ai_note=str(args.get("ai_note") or ""))
        if act == "peer":
            return team_sync.sync_with_peer_url(project, str(args.get("peer_url") or ""))
        if act == "profile":
            if any(k in args for k in ("owner_name", "peer_slug", "director_role_id", "auto_fetch_on_session_start", "auto_push_on_commit")):
                return {
                    "ok": True,
                    "profile": team_sync.save_peer_profile(
                        project,
                        owner_name=args.get("owner_name"),
                        peer_slug=args.get("peer_slug"),
                        director_role_id=args.get("director_role_id"),
                        auto_fetch_on_session_start=args.get("auto_fetch_on_session_start"),
                        auto_push_on_commit=args.get("auto_push_on_commit"),
                    ),
                }
            return {"ok": True, "profile": team_sync.load_peer_profile(project)}
        if act == "digest":
            return team_sync.compute_peer_digest_diff(
                project,
                peer_query=str(args.get("peer") or ""),
                mark_seen=bool(args.get("mark_seen", True)),
                fetch_remote=bool(args.get("fetch_remote", True)),
                remote=remote,
            )
        if act == "ask":
            tk = team_sync.create_ticket(
                project,
                to_peer=str(args.get("peer") or ""),
                subject=str(args.get("subject") or ""),
                body=str(args.get("body") or ""),
                evidence=str(args.get("evidence") or ""),
            )
            push_res = None
            if args.get("auto_push"):
                push_res = team_sync.git_sync_remote(project, remote=remote, push=True)
            return {"ok": True, "ticket": tk, "push": push_res}
        if act == "reply":
            res = team_sync.reply_ticket(
                project,
                str(args.get("ticket_id") or ""),
                body=str(args.get("body") or ""),
                evidence=str(args.get("evidence") or ""),
            )
            if args.get("auto_push"):
                res["push"] = team_sync.git_sync_remote(project, remote=remote, push=True)
            return res
        if act == "close":
            res = team_sync.close_ticket(project, str(args.get("ticket_id") or ""), note=str(args.get("note") or ""))
            if args.get("auto_push"):
                res["push"] = team_sync.git_sync_remote(project, remote=remote, push=True)
            return res
        if act == "tickets":
            return team_sync.list_tickets(project, include_closed=bool(args.get("include_closed", False)))
        if act == "list_contracts":
            cfg = core.load_team_config(project)
            return {"contracts": team_sync.load_contracts(cfg["project_key"])}
        if act == "impact":
            return team_sync.contract_impact(
                project, changed_paths=args.get("changed_paths"), base=args.get("base"), head=args.get("head"),
            )
        if act == "upsert_contract":
            c = team_sync.upsert_contract(
                project,
                name=str(args.get("name") or ""),
                owner_role=str(args.get("role_id") or ""),
                version=str(args.get("version") or "v1"),
                summary=str(args.get("summary") or ""),
                schema_or_path=str(args.get("schema_or_path") or ""),
                consumers=args.get("consumers") or [],
                watched_paths=args.get("watched_paths"),
                impacted_roles=args.get("impacted_roles"),
                status=str(args.get("status") or "agreed"),
            )
            return {"ok": True, "contract": c}
        raise ValueError(f"Unknown sync action: {act}")

    raise KeyError(f"Unknown tool: {name}")


def _list_resources() -> list[dict[str, Any]]:
    reg = core.load_registry()
    res = [
        {
            "uri": "team://projects",
            "name": "Registered AI Team Hub Projects",
            "mimeType": "application/json",
            "description": "All local projects registered with AI Team Hub.",
        }
    ]
    for pkey, meta in reg.get("projects", {}).items():
        res.append(
            {
                "uri": f"team://project/{pkey}/status",
                "name": f"{meta.get('name', pkey)} · Team Status",
                "mimeType": "application/json",
                "description": "Compact status, 4-dim health, and ready tasks for this project.",
            }
        )
        res.append(
            {
                "uri": f"team://project/{pkey}/tasks",
                "name": f"{meta.get('name', pkey)} · Task DAG",
                "mimeType": "application/json",
                "description": "Cross-role dependency task graph.",
            }
        )
        res.append(
            {
                "uri": f"team://project/{pkey}/contracts",
                "name": f"{meta.get('name', pkey)} · Interface Contracts",
                "mimeType": "application/json",
                "description": "Shared cross-role & cross-developer interface contracts.",
            }
        )
        res.append(
            {
                "uri": f"team://project/{pkey}/digest",
                "name": f"{meta.get('name', pkey)} · Colleague Director Digest",
                "mimeType": "application/json",
                "description": "Incremental colleague progress diff & tracked-file collision radar (local cache).",
            }
        )
        res.append(
            {
                "uri": f"team://project/{pkey}/tickets",
                "name": f"{meta.get('name', pkey)} · Cross-Colleague Tickets",
                "mimeType": "application/json",
                "description": "Async cross-colleague Director Q&A tickets with L2 fuse.",
            }
        )
    return res


def _read_resource(uri: str) -> dict[str, Any]:
    if uri == "team://projects":
        return {"uri": uri, "mimeType": "application/json", "text": json.dumps(core.load_registry(), ensure_ascii=False, indent=2)}

    parts = uri.replace("team://", "", 1).split("/")
    if len(parts) >= 3 and parts[0] == "project":
        pkey = parts[1]
        reg = core.load_registry()
        entry = reg.get("projects", {}).get(pkey)
        if not entry:
            raise KeyError(f"Unknown project_key in resource URI: {pkey}")
        root = entry["root"]
        if parts[2] == "status":
            data = _compact_status(root, include_worktrees=False)
            return {"uri": uri, "mimeType": "application/json", "text": json.dumps(data, ensure_ascii=False, indent=2)}
        if parts[2] == "tasks":
            data = task_engine.list_tasks(root)
            return {"uri": uri, "mimeType": "application/json", "text": json.dumps(data, ensure_ascii=False, indent=2)}
        if parts[2] == "contracts":
            data = {"contracts": team_sync.load_contracts(pkey)}
            return {"uri": uri, "mimeType": "application/json", "text": json.dumps(data, ensure_ascii=False, indent=2)}
        if parts[2] == "digest":
            data = team_sync.compute_peer_digest_diff(root, mark_seen=False, fetch_remote=False)
            return {"uri": uri, "mimeType": "application/json", "text": json.dumps(data, ensure_ascii=False, indent=2)}
        if parts[2] == "tickets":
            data = team_sync.list_tickets(root, include_closed=False)
            return {"uri": uri, "mimeType": "application/json", "text": json.dumps(data, ensure_ascii=False, indent=2)}
        if len(parts) >= 5 and parts[2] == "role" and parts[4] == "doc":
            rid = parts[3]
            doc_p = core.role_doc_path(Path(root), rid)
            text = doc_p.read_text(encoding="utf-8") if doc_p.is_file() else ""
            return {"uri": uri, "mimeType": "text/markdown", "text": text}
    raise KeyError(f"Unknown resource URI: {uri}")


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if req_id is None:
        return None

    try:
        if method == "initialize":
            client_ver = str(params.get("protocolVersion") or SUPPORTED_PROTOCOL_VERSIONS[0])
            ver = client_ver if client_ver in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": ver,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

        if method == "tools/call":
            tname = str(params.get("name") or "")
            targs = params.get("arguments") or {}
            try:
                result = dispatch_tool(tname, targs)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}],
                        "isError": True,
                    },
                }

        if method == "resources/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": _list_resources()}}

        if method == "resources/templates/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "resourceTemplates": [
                        {
                            "uriTemplate": "team://project/{project_key}/role/{role_id}/doc",
                            "name": "Role Handoff Document",
                            "mimeType": "text/markdown",
                        }
                    ]
                },
            }

        if method == "resources/read":
            uri = str(params.get("uri") or "")
            item = _read_resource(uri)
            return {"jsonrpc": "2.0", "id": req_id, "result": {"contents": [item]}}

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32603, "message": str(exc)},
        }


def serve_stdio() -> int:
    try:
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except Exception:
        pass

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            sys.stdout.write(json.dumps(err, ensure_ascii=False, separators=(",", ":")) + "\n")
            sys.stdout.flush()
            continue

        resp = handle_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False, separators=(",", ":")) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(serve_stdio())
