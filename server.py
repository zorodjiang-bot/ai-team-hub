#!/usr/bin/env python3
"""Zero-dependency HTTP server and REST API for AI Team Hub Web UI."""

from __future__ import annotations

import json
import mimetypes
import socket
import sys
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
UI_DIR = HERE / "ui"
sys.path.insert(0, str(HERE))

import core  # noqa: E402
import sync_agent_configs  # noqa: E402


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


class TeamHubHandler(BaseHTTPRequestHandler):
    server_version = "AITeamHub/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep console output concise
        if args and str(args[1]).startswith(("4", "5")):
            super().log_message(fmt, *args)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        body = self.rfile.read(length).decode("utf-8")
        return json.loads(body) if body.strip() else {}

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (UI_DIR / clean).resolve()
        if not target.is_relative_to(UI_DIR.resolve()) or not target.is_file():
            self._send_json({"error": "Not found"}, status=404)
            return
        ctype, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/api/health":
                self._send_json({"ok": True, "time": core.utc_now(), "lan_ip": _lan_ip()})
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
                        "projects": projects,
                        "templates": core.preset_templates(),
                        "categories": core.ROLE_CATEGORIES,
                        "context_tiers": core.CONTEXT_TIERS,
                        "default_models": core.DEFAULT_MODELS,
                        "lan_ip": _lan_ip(),
                    }
                )
                return

            m_proj = _match(path, r"^/api/projects/([^/]+)$")
            if m_proj:
                root = _resolve_project_by_key(m_proj[0])
                self._send_json(core.load_project_bundle(root))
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
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json()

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
                if body.get("queue_launch", True):
                    queued = core.enqueue_action(
                        pkey,
                        action_type="launch_role",
                        role_id=role["role_id"],
                        payload={"display_name": role["display_name"], "model_binding": role["model_binding"]},
                        note=f"UI 新增岗位 {role['display_name']}，待总监拉起上岗",
                    )
                core.append_event(pkey, kind="config", source="ui", target=role["role_id"], summary=f"新增岗位 {role['display_name']}")
                self._send_json({"ok": True, "role": role, "queued_action": queued}, status=201)
                return

            m_act = _match(path, r"^/api/projects/([^/]+)/actions$")
            if m_act:
                pkey = m_act[0]
                _resolve_project_by_key(pkey)
                item = core.enqueue_action(
                    pkey,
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

            m_role = _match(path, r"^/api/projects/([^/]+)/roles/([^/]+)$")
            if m_role:
                pkey, rid = m_role
                root = _resolve_project_by_key(pkey)
                payload = dict(body.get("role") or body)
                payload["role_id"] = rid
                old_cfg = core.load_team_config(root)
                old_role = next((r for r in old_cfg.get("roles", []) if r["role_id"] == rid), None)
                role = core.upsert_role(root, payload, is_new=False)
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


def run_server(*, host: str = "127.0.0.1", port: int = 8765) -> None:
    httpd = ThreadingHTTPServer((host, port), TeamHubHandler)
    print(f"AI Team Hub Web UI running at http://{host}:{port}")
    if host == "0.0.0.0":
        print(f"LAN access URL: http://{_lan_ip()}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped AI Team Hub.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    run_server(host=a.host, port=a.port)
