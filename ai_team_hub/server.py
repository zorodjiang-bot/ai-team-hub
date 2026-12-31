#!/usr/bin/env python3
"""Zero-dependency HTTP server and REST API for AI Team Hub Web Cockpit."""

from __future__ import annotations

import json
import mimetypes
import os
import socket
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ai_team_hub import __version__, core, demo, hooks, model_dispatch, schedule_radar, sync_agent_configs, team_sync, worktree_radar
from ai_team_hub import tasks as task_engine

UI_DIR = core.resource_path("ui")


def _resolve_project_by_key(project_key: str) -> Path:
    reg = core.load_registry()
    entry = reg.get("projects", {}).get(project_key)
    if not entry:
        raise KeyError(f"Unknown project_key: {project_key}")
    return Path(entry["root"])


def _lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def _build_full_project_view(root: Path) -> dict[str, Any]:
    bundle = core.load_project_bundle(root)
    pkey = bundle["project_key"]
    rt_roles = core.load_runtime_state(pkey).get("roles", {})
    wt = worktree_radar.scan_git_worktrees(root, roles=bundle["config"].get("roles", []), runtime_roles=rt_roles)
    sched = schedule_radar.scan_t3_scheduled_tasks(root, roles=bundle["config"].get("roles", []))
    t_info = task_engine.list_tasks(root)
    inboxes = core.list_all_inboxes(pkey, unread_only=False)
    unread_count = sum(1 for m in inboxes if not m.get("acked"))
    contracts = team_sync.load_contracts(pkey)
    sync_status = team_sync.git_sync_status(root)
    sync_tickets = team_sync.list_tickets(root, include_closed=False)

    for r in bundle["roles"]:
        r["worktree_status"] = wt["by_role"].get(r["role_id"])

    bundle["worktree_radar"] = wt
    bundle["schedule_radar"] = sched
    bundle["tasks"] = t_info["tasks"]
    bundle["task_summary"] = t_info["summary"]
    bundle["contracts"] = contracts
    bundle["sync_status"] = sync_status
    bundle["peer_profile"] = sync_status.get("profile", {})
    bundle["sync_tickets"] = sync_tickets.get("tickets", [])
    bundle["sync_ticket_summary"] = sync_tickets.get("summary", {})
    bundle["inboxes"] = inboxes[:40]
    bundle["summary"]["ready_task_count"] = t_info["summary"].get("ready", 0)
    bundle["summary"]["blocked_task_count"] = t_info["summary"].get("blocked", 0)
    bundle["summary"]["unread_inbox_count"] = unread_count
    bundle["summary"]["worktree_count"] = wt["summary"].get("total", 0)
    bundle["summary"]["dirty_worktree_count"] = wt["summary"].get("dirty_worktrees", 0)
    bundle["summary"]["scheduled_task_count"] = sched["summary"].get("total", 0)
    bundle["summary"]["enabled_schedule_count"] = sched["summary"].get("enabled", 0)
    bundle["summary"]["contract_count"] = len(contracts)
    bundle["summary"]["open_peer_tickets"] = sync_tickets.get("summary", {}).get("open_for_me", 0)
    bundle["summary"]["file_collision_count"] = len(sync_status.get("file_collisions") or [])
    bundle["client_configs"] = hooks.render_client_configs()
    return bundle


MAIN_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"
)


class TeamHubHandler(BaseHTTPRequestHandler):
    server_version = f"AITeamHub/{__version__}"

    def log_message(self, fmt: str, *args: Any) -> None:
        if args and str(args[1]).startswith(("4", "5")):
            super().log_message(fmt, *args)

    def _send_security_headers(self) -> None:
        self.send_header("Content-Security-Policy", MAIN_CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        body = self.rfile.read(length).decode("utf-8")
        return json.loads(body) if body.strip() else {}

    def _serve_static(self, rel_path: str) -> None:
        aliases = {
            "favicon.ico": ("app_icon.ico", "image/x-icon"),
            "app-icon.png": ("app_icon.png", "image/png"),
            "app-icon.svg": ("app_icon.svg", "image/svg+xml"),
            "manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
        }
        clean = rel_path.lstrip("/") or "index.html"
        override_ctype: str | None = None
        if clean in aliases:
            clean, override_ctype = aliases[clean]
        target = (UI_DIR / clean).resolve()
        if not target.is_relative_to(UI_DIR.resolve()) or not target.is_file():
            if rel_path.lstrip("/") == "favicon.ico":
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Cache-Control", "no-store")
                self._send_security_headers()
                self.end_headers()
                return
            self._send_json({"error": "Not found"}, status=404)
            return
        guessed, _ = mimetypes.guess_type(str(target))
        ctype = override_ctype or guessed or "application/octet-stream"
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        ct_header = ctype if ctype.startswith("image/") else f"{ctype}; charset=utf-8"
        self.send_header("Content-Type", ct_header)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        self.server.last_active = time.monotonic()  # type: ignore[attr-defined]
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/api/health":
                self._send_json({"ok": True, "app": "ai-team-hub", "version": __version__, "time": core.utc_now(), "lan_ip": _lan_ip()})
                return

            if path == "/api/configs":
                self._send_json(hooks.render_client_configs())
                return

            if path == "/api/hub":
                reg = core.load_registry()
                projects = []
                for pkey, meta in reg.get("projects", {}).items():
                    root = Path(meta["root"])
                    has_team = core.team_config_path(root).is_file()
                    item = dict(meta)
                    item["initialized"] = has_team
                    if has_team:
                        try:
                            b = core.load_project_bundle(root)
                            item["summary"] = b["summary"]
                            item["project_name"] = b["project_name"]
                        except Exception as exc:
                            item["error"] = str(exc)
                    projects.append(item)
                projects.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
                self._send_json(
                    {
                        "version": __version__,
                        "projects": projects,
                        "templates": core.preset_templates(),
                        "categories": core.ROLE_CATEGORIES,
                        "context_tiers": core.CONTEXT_TIERS,
                        "default_models": core.DEFAULT_MODELS,
                        "client_configs": hooks.render_client_configs(),
                        "lan_ip": _lan_ip(),
                    }
                )
                return

            m_proj = _match(path, r"^/api/projects/([^/]+)$")
            if m_proj:
                root = _resolve_project_by_key(m_proj[0])
                self._send_json(_build_full_project_view(root))
                return

            m_wt = _match(path, r"^/api/projects/([^/]+)/worktrees$")
            if m_wt:
                root = _resolve_project_by_key(m_wt[0])
                cfg = core.load_team_config(root)
                st = core.load_runtime_state(cfg["project_key"])
                self._send_json(worktree_radar.scan_git_worktrees(root, roles=cfg.get("roles", []), runtime_roles=st.get("roles", {})))
                return

            m_sched = _match(path, r"^/api/projects/([^/]+)/schedules$")
            if m_sched:
                root = _resolve_project_by_key(m_sched[0])
                cfg = core.load_team_config(root)
                self._send_json(schedule_radar.scan_t3_scheduled_tasks(root, roles=cfg.get("roles", [])))
                return

            m_tasks = _match(path, r"^/api/projects/([^/]+)/tasks$")
            if m_tasks:
                root = _resolve_project_by_key(m_tasks[0])
                role_id = (qs.get("role_id") or [None])[0]
                only_ready = ((qs.get("ready") or [""])[0]).lower() in ("1", "true", "yes")
                self._send_json(task_engine.list_tasks(root, role_id=role_id, only_ready=only_ready))
                return

            m_ct = _match(path, r"^/api/projects/([^/]+)/contracts$")
            if m_ct:
                pkey = m_ct[0]
                _resolve_project_by_key(pkey)
                self._send_json({"contracts": team_sync.load_contracts(pkey)})
                return

            m_sync = _match(path, r"^/api/projects/([^/]+)/sync/status$")
            if m_sync:
                root = _resolve_project_by_key(m_sync[0])
                self._send_json(team_sync.git_sync_status(root))
                return

            m_sprof = _match(path, r"^/api/projects/([^/]+)/sync/profile$")
            if m_sprof:
                root = _resolve_project_by_key(m_sprof[0])
                self._send_json(team_sync.load_peer_profile(root))
                return

            m_sdig = _match(path, r"^/api/projects/([^/]+)/sync/digest$")
            if m_sdig:
                root = _resolve_project_by_key(m_sdig[0])
                peer_q = (qs.get("peer") or [""])[0]
                fetch_flag = ((qs.get("fetch") or [""])[0]).lower() in ("1", "true", "yes")
                mark_flag = ((qs.get("mark_seen") or ["1"])[0]).lower() not in ("0", "false", "no")
                self._send_json(
                    team_sync.compute_peer_digest_diff(
                        root, peer_query=peer_q, mark_seen=mark_flag, fetch_remote=fetch_flag
                    )
                )
                return

            m_stks = _match(path, r"^/api/projects/([^/]+)/sync/tickets$")
            if m_stks:
                root = _resolve_project_by_key(m_stks[0])
                inc_closed = ((qs.get("all") or [""])[0]).lower() in ("1", "true", "yes")
                self._send_json(team_sync.list_tickets(root, include_closed=inc_closed))
                return

            m_inbox = _match(path, r"^/api/projects/([^/]+)/inbox$")
            if m_inbox:
                pkey = m_inbox[0]
                _resolve_project_by_key(pkey)
                unread_only = ((qs.get("unread") or [""])[0]).lower() in ("1", "true", "yes")
                self._send_json({"messages": core.list_all_inboxes(pkey, unread_only=unread_only)})
                return

            m_tpl_ex = _match(path, r"^/api/projects/([^/]+)/template/export$")
            if m_tpl_ex:
                root = _resolve_project_by_key(m_tpl_ex[0])
                self._send_json(core.export_team_template(root))
                return

            m_route = _match(path, r"^/api/projects/([^/]+)/route$")
            if m_route:
                root = _resolve_project_by_key(m_route[0])
                text = (qs.get("text") or [""])[0]
                self._send_json(core.route_request(root, text))
                return

            m_doc = _match(path, r"^/api/projects/([^/]+)/roles/([^/]+)/doc$")
            if m_doc:
                root = _resolve_project_by_key(m_doc[0])
                doc_p = core.role_doc_path(root, m_doc[1])
                content = doc_p.read_text(encoding="utf-8") if doc_p.is_file() else ""
                self._send_json({"role_id": m_doc[1], "path": doc_p.as_posix(), "content": content})
                return

            if not path.startswith("/api/"):
                self._serve_static(path)
                return

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)
        except KeyError as exc:
            self._send_json({"error": str(exc)}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=400)

    def do_POST(self) -> None:  # noqa: N802
        self.server.last_active = time.monotonic()  # type: ignore[attr-defined]
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json()

            if path == "/api/demo/init":
                b = demo.create_demo_sandbox(body.get("dir") or None)
                self._send_json({"ok": True, "project_key": b["project_key"], "project_name": b["project_name"]}, status=201)
                return

            if path == "/api/projects/init":
                root_str = str(body.get("root") or "").strip()
                if not root_str:
                    raise ValueError("Project path (root) is required.")
                bundle = core.init_project_team(
                    root_str,
                    name=body.get("name") or None,
                    template=body.get("template") or "fullstack-app",
                    overwrite=bool(body.get("overwrite", False)),
                )
                self._send_json(bundle, status=201)
                return

            if path == "/api/sync-agents":
                check_only = bool(body.get("check", False))
                code = sync_agent_configs.sync_all(check_only=check_only)
                self._send_json({"ok": code == 0, "exit_code": code, "check_only": check_only})
                return

            m_roles = _match(path, r"^/api/projects/([^/]+)/roles$")
            if m_roles:
                pkey = m_roles[0]
                root = _resolve_project_by_key(pkey)
                role = core.upsert_role(root, body.get("role") or body, is_new=True)
                queued = None
                if body.get("queue_launch", True) and role["tenure"] != "automation" and role["enabled"]:
                    queued = core.enqueue_action(
                        pkey,
                        action_type="launch_role",
                        role_id=role["role_id"],
                        config={"project_key": pkey, "roles": [role]},
                        note=f"UI 新增岗位 {role['display_name']}，待总监拉起上岗",
                    )
                core.append_event(pkey, kind="config", source="ui", target=role["role_id"], summary=f"新增岗位 {role['display_name']}")
                self._send_json({"ok": True, "role": role, "queued_action": queued}, status=201)
                return

            m_tasks = _match(path, r"^/api/projects/([^/]+)/tasks$")
            if m_tasks:
                root = _resolve_project_by_key(m_tasks[0])
                raw_deps = body.get("blocked_by") or []
                if isinstance(raw_deps, str):
                    raw_deps = [x.strip() for x in raw_deps.replace("，", ",").split(",") if x.strip()]
                t = task_engine.create_task(
                    root,
                    title=str(body.get("title") or ""),
                    owner_role=str(body.get("owner_role") or ""),
                    description=str(body.get("description") or ""),
                    priority=str(body.get("priority") or "P1"),
                    blocked_by=raw_deps,
                    created_by=str(body.get("created_by") or "ui"),
                    deliverable=str(body.get("deliverable") or ""),
                )
                self._send_json({"ok": True, "task": t}, status=201)
                return

            m_ttrans = _match(path, r"^/api/projects/([^/]+)/tasks/([^/]+)/transition$")
            if m_ttrans:
                root = _resolve_project_by_key(m_ttrans[0])
                res = task_engine.transition_task(
                    root,
                    m_ttrans[1],
                    action=str(body.get("action") or ""),
                    actor=str(body.get("actor") or "ui"),
                    evidence=str(body.get("evidence") or ""),
                    note=str(body.get("note") or ""),
                    blocked_by=body.get("blocked_by"),
                )
                self._send_json({"ok": True, **res})
                return

            m_ct = _match(path, r"^/api/projects/([^/]+)/contracts$")
            if m_ct:
                root = _resolve_project_by_key(m_ct[0])
                c = team_sync.upsert_contract(
                    root,
                    name=str(body.get("name") or ""),
                    owner_role=str(body.get("owner_role") or ""),
                    version=str(body.get("version") or "v1"),
                    summary=str(body.get("summary") or ""),
                    schema_or_path=str(body.get("schema_or_path") or ""),
                    consumers=body.get("consumers") or [],
                    watched_paths=body.get("watched_paths"),
                    impacted_roles=body.get("impacted_roles"),
                    status=str(body.get("status") or "agreed"),
                    contract_id=str(body.get("contract_id") or ""),
                )
                self._send_json({"ok": True, "contract": c}, status=201)
                return

            m_snap = _match(path, r"^/api/projects/([^/]+)/sync/snapshot$")
            if m_snap:
                root = _resolve_project_by_key(m_snap[0])
                self._send_json(team_sync.git_sync_snapshot(root, ai_note=str(body.get("ai_note") or "")))
                return

            m_spull = _match(path, r"^/api/projects/([^/]+)/sync/pull$")
            if m_spull:
                root = _resolve_project_by_key(m_spull[0])
                self._send_json(team_sync.git_sync_remote(root, remote=str(body.get("remote") or "origin"), push=False))
                return

            m_spush = _match(path, r"^/api/projects/([^/]+)/sync/push$")
            if m_spush:
                root = _resolve_project_by_key(m_spush[0])
                self._send_json(
                    team_sync.git_sync_remote(
                        root,
                        remote=str(body.get("remote") or "origin"),
                        push=True,
                        ai_note=str(body.get("ai_note") or ""),
                    )
                )
                return

            m_stks_new = _match(path, r"^/api/projects/([^/]+)/sync/tickets$")
            if m_stks_new:
                root = _resolve_project_by_key(m_stks_new[0])
                tk = team_sync.create_ticket(
                    root,
                    to_peer=str(body.get("to_peer") or ""),
                    subject=str(body.get("subject") or ""),
                    body=str(body.get("body") or ""),
                    evidence=str(body.get("evidence") or ""),
                )
                push_res = None
                if body.get("auto_push"):
                    push_res = team_sync.git_sync_remote(root, remote=str(body.get("remote") or "origin"), push=True)
                self._send_json({"ok": True, "ticket": tk, "push": push_res}, status=201)
                return

            m_stks_rep = _match(path, r"^/api/projects/([^/]+)/sync/tickets/([^/]+)/reply$")
            if m_stks_rep:
                root = _resolve_project_by_key(m_stks_rep[0])
                res = team_sync.reply_ticket(
                    root,
                    m_stks_rep[1],
                    body=str(body.get("body") or ""),
                    evidence=str(body.get("evidence") or ""),
                )
                if body.get("auto_push"):
                    res["push"] = team_sync.git_sync_remote(root, remote=str(body.get("remote") or "origin"), push=True)
                self._send_json(res)
                return

            m_stks_cls = _match(path, r"^/api/projects/([^/]+)/sync/tickets/([^/]+)/close$")
            if m_stks_cls:
                root = _resolve_project_by_key(m_stks_cls[0])
                res = team_sync.close_ticket(root, m_stks_cls[1], note=str(body.get("note") or ""))
                if body.get("auto_push"):
                    res["push"] = team_sync.git_sync_remote(root, remote=str(body.get("remote") or "origin"), push=True)
                self._send_json(res)
                return

            m_exch = _match(path, r"^/api/projects/([^/]+)/sync/exchange$")
            if m_exch:
                root = _resolve_project_by_key(m_exch[0])
                merge_res = team_sync.merge_sync_bundle(root, body)
                local_bundle = team_sync.build_local_sync_bundle(root)
                self._send_json({"ok": True, "merge": merge_res, "bundle": local_bundle})
                return

            m_peer = _match(path, r"^/api/projects/([^/]+)/sync/peer$")
            if m_peer:
                root = _resolve_project_by_key(m_peer[0])
                res = team_sync.sync_with_peer_url(root, str(body.get("peer_url") or ""))
                self._send_json(res)
                return

            m_inbox = _match(path, r"^/api/projects/([^/]+)/inbox$")
            if m_inbox:
                root = _resolve_project_by_key(m_inbox[0])
                msg = core.send_inbox_message(
                    root,
                    to_role=str(body.get("to_role") or ""),
                    from_role=str(body.get("from_role") or "ui"),
                    subject=str(body.get("subject") or ""),
                    body=str(body.get("body") or ""),
                    evidence=str(body.get("evidence") or ""),
                )
                self._send_json({"ok": True, "message": msg}, status=201)
                return

            m_ack = _match(path, r"^/api/projects/([^/]+)/inbox/([^/]+)/([^/]+)/ack$")
            if m_ack:
                root = _resolve_project_by_key(m_ack[0])
                msg = core.ack_inbox_message(root, role_id=m_ack[1], message_id=m_ack[2])
                self._send_json({"ok": True, "message": msg})
                return

            m_ack_all = _match(path, r"^/api/projects/([^/]+)/inbox/ack-all$")
            if m_ack_all:
                root = _resolve_project_by_key(m_ack_all[0])
                rid = str(body.get("role_id") or "").strip() or None
                acked = core.ack_all_inbox_messages(root, role_id=rid)
                self._send_json({"ok": True, "acked_count": acked})
                return

            m_star = _match(path, r"^/api/projects/([^/]+)/roles/([^/]+)/star$")
            if m_star:
                root = _resolve_project_by_key(m_star[0])
                res = core.set_role_starred(root, role_id=m_star[1], starred=bool(body.get("starred")))
                self._send_json({"ok": True, **res})
                return

            m_tpl_im = _match(path, r"^/api/projects/([^/]+)/template/import$")
            if m_tpl_im:
                root = _resolve_project_by_key(m_tpl_im[0])
                tpl = body.get("template") or body
                mode = str(body.get("mode") or "merge")
                bundle = core.import_team_template(root, tpl, mode=mode)
                self._send_json({"ok": True, "roles_count": len(bundle["roles"])})
                return

            m_act = _match(path, r"^/api/projects/([^/]+)/actions$")
            if m_act:
                pkey = m_act[0]
                root = _resolve_project_by_key(pkey)
                item = core.enqueue_action(
                    pkey,
                    config=core.load_team_config(root),
                    action_type=str(body.get("type") or "").strip(),
                    role_id=str(body.get("role_id") or "").strip(),
                    payload=body.get("payload") or {},
                    note=str(body.get("note") or "").strip(),
                )
                core.append_event(
                    pkey,
                    kind="queue",
                    source="ui",
                    target=item["role_id"],
                    summary=f"加入待执行动作：{item['type']}（{item['note'] or item['role_id']}）",
                )
                self._send_json({"ok": True, "action": item}, status=201)
                return

            m_act_done = _match(path, r"^/api/projects/([^/]+)/actions/([^/]+)/done$")
            if m_act_done:
                pkey, aid = m_act_done
                _resolve_project_by_key(pkey)
                item = core.complete_action(
                    pkey,
                    aid,
                    status=str(body.get("status") or "done"),
                    note=str(body.get("note") or ""),
                )
                self._send_json({"ok": True, "action": item})
                return

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)
        except KeyError as exc:
            self._send_json({"error": str(exc)}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=400)

    def do_PUT(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json()

            m_triage = _match(path, r"^/api/projects/([^/]+)/settings$")
            if m_triage:
                pkey = m_triage[0]
                root = _resolve_project_by_key(pkey)
                cfg = core.load_team_config(root)
                if "triage" in body:
                    cfg["triage"].update(body["triage"])
                if "communication" in body:
                    cfg["communication"].update(body["communication"])
                if "project_name" in body and str(body["project_name"]).strip():
                    cfg["project_name"] = str(body["project_name"]).strip()
                    core.register_project(root, name=cfg["project_name"])
                core.save_team_config(root, cfg)
                core.append_event(pkey, kind="config", source="ui", target="team", summary="更新前台分诊与团队协作规则")
                self._send_json({"ok": True, "config": cfg})
                return

            m_sprof = _match(path, r"^/api/projects/([^/]+)/sync/profile$")
            if m_sprof:
                root = _resolve_project_by_key(m_sprof[0])
                prof = team_sync.save_peer_profile(
                    root,
                    owner_name=body.get("owner_name"),
                    peer_slug=body.get("peer_slug"),
                    director_role_id=body.get("director_role_id"),
                    auto_fetch_on_session_start=body.get("auto_fetch_on_session_start"),
                    auto_push_on_commit=body.get("auto_push_on_commit"),
                )
                self._send_json({"ok": True, "profile": prof})
                return

            m_role = _match(path, r"^/api/projects/([^/]+)/roles/([^/]+)$")
            if m_role:
                pkey, rid = m_role
                root = _resolve_project_by_key(pkey)
                payload = dict(body.get("role") or body)
                payload["role_id"] = rid
                old_cfg = core.load_team_config(root)
                old_role = next((r for r in old_cfg.get("roles", []) if r["role_id"] == rid), None)
                role = model_dispatch.save_role(root, payload, scope=body.get("model_scope"))
                queued = None
                if old_role and old_role.get("display_name") != role["display_name"]:
                    rt = core.load_runtime_state(pkey).get("roles", {}).get(rid, {})
                    if rt.get("thread_id"):
                        queued = core.enqueue_action(
                            pkey,
                            action_type="rename_role",
                            role_id=rid,
                            payload={"new_title": f"{role['display_name']} · G{rt.get('generation', 1)}"},
                            note=f"岗位更名为 {role['display_name']}",
                        )
                core.append_event(pkey, kind="config", source="ui", target=rid, summary=f"更新岗位配置 {role['display_name']}")
                self._send_json({"ok": True, "role": role, "queued_action": queued})
                return

            m_doc = _match(path, r"^/api/projects/([^/]+)/roles/([^/]+)/doc$")
            if m_doc:
                pkey, rid = m_doc
                root = _resolve_project_by_key(pkey)
                content = str(body.get("content", ""))
                doc_p = core.role_doc_path(root, rid)
                core.atomic_write_text(doc_p, content)
                core.append_event(pkey, kind="doc", source="ui", target=rid, summary=f"编辑岗位交接记忆文档 ({rid})")
                self._send_json({"ok": True, "path": doc_p.as_posix()})
                return

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)
        except KeyError as exc:
            self._send_json({"error": str(exc)}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=400)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            m_role = _match(path, r"^/api/projects/([^/]+)/roles/([^/]+)$")
            if m_role:
                pkey, rid = m_role
                root = _resolve_project_by_key(pkey)
                rt = core.load_runtime_state(pkey).get("roles", {}).get(rid, {})
                deleted = core.delete_role(root, rid)
                if not deleted:
                    raise KeyError(f"Role not found: {rid}")
                queued = None
                if rt.get("thread_id") and rt.get("status") != "retired":
                    queued = core.enqueue_action(
                        pkey,
                        action_type="retire_role",
                        role_id=rid,
                        payload={"thread_id": rt.get("thread_id")},
                        note=f"删除岗位 {rid}，待归档原值班对话",
                    )
                core.append_event(pkey, kind="config", source="ui", target=rid, summary=f"删除岗位 {rid}")
                self._send_json({"ok": True, "deleted": rid, "queued_action": queued})
                return

            m_task = _match(path, r"^/api/projects/([^/]+)/tasks/([^/]+)$")
            if m_task:
                root = _resolve_project_by_key(m_task[0])
                qs = urllib.parse.parse_qs(parsed.query)
                force = ((qs.get("force") or [""])[0]).lower() in ("1", "true", "yes")
                ok = task_engine.delete_task(root, m_task[1], force=force)
                if not ok:
                    raise KeyError(f"Task not found: {m_task[1]}")
                self._send_json({"ok": True, "deleted": m_task[1]})
                return

            m_ct = _match(path, r"^/api/projects/([^/]+)/contracts/([^/]+)$")
            if m_ct:
                root = _resolve_project_by_key(m_ct[0])
                ok = team_sync.delete_contract(root, m_ct[1])
                if not ok:
                    raise KeyError(f"Contract not found: {m_ct[1]}")
                self._send_json({"ok": True, "deleted": m_ct[1]})
                return

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)
        except KeyError as exc:
            self._send_json({"error": str(exc)}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=400)


def _match(path: str, pattern: str) -> list[str] | None:
    import re

    m = re.match(pattern, path)
    if not m:
        return None
    return [urllib.parse.unquote(g) for g in m.groups()]


class _HubHTTPServer(ThreadingHTTPServer):
    # Prevent Windows SO_REUSEADDR from silently double-binding an already-listening port.
    allow_reuse_address = os.name != "nt"
    # Prevent Windows listen(5) connection drops on concurrent desktop asset bursts.
    request_queue_size = 128
    daemon_threads = True


def build_server(*, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    httpd = _HubHTTPServer((host, port), TeamHubHandler)
    httpd.last_active = time.monotonic()  # type: ignore[attr-defined]
    return httpd


def run_server(*, host: str = "127.0.0.1", port: int = 8765) -> None:
    httpd = build_server(host=host, port=port)
    print(f"AI Team Hub Web Cockpit v{__version__} running at http://{host}:{httpd.server_port}")
    if host == "0.0.0.0":
        print(f"LAN access URL: http://{_lan_ip()}:{httpd.server_port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped AI Team Hub.")
    finally:
        httpd.server_close()
