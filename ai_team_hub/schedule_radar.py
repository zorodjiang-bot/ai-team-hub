#!/usr/bin/env python3
"""Read-only T3 Scheduled Tasks & Automation Radar for AI Team Hub.

Gracefully inspects the local T3 Code SQLite store in strict read-only mode
(`mode=ro` + `PRAGMA query_only=ON`) to surface project-scoped scheduled tasks,
their bound fixed threads (`freshSession` reuse), run status, and matched owner
role inside Team OS. Returns an empty radar cleanly when T3 is absent.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from ai_team_hub import core

WEEKDAY_NAMES = {
    0: "周日",
    1: "周一",
    2: "周二",
    3: "周三",
    4: "周四",
    5: "周五",
    6: "周六",
}


def format_schedule(sched: dict[str, Any]) -> str:
    stype = str(sched.get("type") or "")
    if stype == "fixed_time":
        tod = str(sched.get("timeOfDay") or "")
        days = sched.get("weekdays")
        if days == [1, 2, 3, 4, 5]:
            return f"工作日 {tod}"
        if isinstance(days, list) and days:
            labels = "、".join(WEEKDAY_NAMES.get(int(d), str(d)) for d in days)
            return f"{labels} {tod}"
        return f"每日 {tod}"
    if stype == "interval":
        ms = int(sched.get("everyMs") or 0)
        mins = max(1, round(ms / 60000))
        return f"每 {mins} 分钟"
    if stype == "once":
        return f"一次性 {sched.get('runAt') or ''}".strip()
    if stype == "webhook":
        return "Webhook 触发"
    return stype or "自定义排程"


def _match_owner_role(title: str, prompt: str, roles: list[dict[str, Any]]) -> tuple[str, str]:
    low_title = (title or "").lower()
    low_prompt = (prompt or "").lower()
    best: tuple[int, str, str] | None = None
    for role in roles:
        if not role.get("enabled", True) or role.get("tenure") == "automation":
            continue
        title_hits: set[str] = set()
        prompt_hits: set[str] = set()
        terms = list(role.get("routing_keywords", []))
        tag = str(role.get("short_tag") or "")
        if tag:
            terms.append(tag)
        for kw in terms:
            k = (kw or "").strip().lower()
            if not k:
                continue
            if k in low_title:
                title_hits.add(k)
            elif k in low_prompt:
                prompt_hits.add(k)
        if title_hits or prompt_hits:
            score = len(title_hits) * 50 + len(prompt_hits) * 5 + (0 if role.get("category") == "lead" else 1)
            if best is None or score > best[0]:
                best = (score, str(role["role_id"]), str(role["display_name"]))
    if best:
        return best[1], best[2]
    lead = next((r for r in roles if r.get("category") == "lead" and r.get("enabled", True)), None)
    if lead:
        return str(lead["role_id"]), str(lead["display_name"])
    return "", ""


def _norm_path(raw: str) -> str:
    try:
        p = Path(raw).resolve().as_posix()
    except Exception:
        p = str(raw).replace("\\", "/")
    return p.rstrip("/").lower() if os.name == "nt" else p.rstrip("/")


def scan_t3_scheduled_tasks(
    project_root: str | Path,
    *,
    roles: list[dict[str, Any]] | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Read-only scan of T3 scheduled tasks scoped to `project_root`."""
    canonical = core.resolve_canonical_root(project_root)
    target_norm = _norm_path(str(canonical))
    t3_home = Path(os.environ.get("T3CODE_HOME") or (Path.home() / ".t3"))
    sqlite_path = db_path or (t3_home / "userdata" / "statev2.sqlite")

    empty_summary = {"total": 0, "enabled": 0, "disabled": 0, "failed": 0, "running": 0}
    if not sqlite_path.is_file():
        return {
            "available": False,
            "source": "t3_sqlite",
            "tasks": [],
            "summary": empty_summary,
            "error": "",
        }

    role_list = list(roles or [])
    tasks: list[dict[str, Any]] = []
    try:
        uri = sqlite_path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=2.0)) as con:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA query_only=ON")

            proj_rows = con.execute(
                "SELECT project_id, workspace_root FROM projection_projects "
                "WHERE deleted_at IS NULL AND archived_at IS NULL"
            ).fetchall()
            matched_pids = [
                str(r["project_id"])
                for r in proj_rows
                if r["workspace_root"] and _norm_path(str(r["workspace_root"])) == target_norm
            ]
            if not matched_pids:
                return {
                    "available": True,
                    "source": "t3_sqlite",
                    "tasks": [],
                    "summary": empty_summary,
                    "error": "",
                }

            placeholders = ",".join("?" for _ in matched_pids)
            rows = con.execute(
                f"SELECT task_id, title, prompt, enabled, schedule_json, project_id, thread_id, "
                f"thread_mode, next_run_at, last_run_at, last_run_status, last_run_error, run_count "
                f"FROM scheduled_tasks WHERE project_id IN ({placeholders}) "
                f"ORDER BY enabled DESC, title ASC",
                matched_pids,
            ).fetchall()

            thread_ids = [str(r["thread_id"]) for r in rows if r["thread_id"]]
            thread_map: dict[str, dict[str, Any]] = {}
            if thread_ids:
                t_ph = ",".join("?" for _ in thread_ids)
                for tr in con.execute(
                    f"SELECT thread_id, title, branch, archived_at, updated_at "
                    f"FROM projection_threads WHERE thread_id IN ({t_ph})",
                    thread_ids,
                ).fetchall():
                    thread_map[str(tr["thread_id"])] = {
                        "title": str(tr["title"] or ""),
                        "branch": str(tr["branch"] or ""),
                        "archived": bool(tr["archived_at"]),
                        "updated_at": str(tr["updated_at"] or ""),
                    }

            for row in rows:
                try:
                    sched = json.loads(row["schedule_json"] or "{}")
                except ValueError:
                    sched = {}
                tid = str(row["thread_id"] or "")
                tmeta = thread_map.get(tid, {})
                tmode = str(row["thread_mode"] or "new_thread")
                title = str(row["title"] or "")
                prompt = str(row["prompt"] or "")
                owner_id, owner_name = _match_owner_role(title, prompt[:400], role_list)
                tasks.append(
                    {
                        "task_id": str(row["task_id"]),
                        "title": title,
                        "enabled": bool(row["enabled"]),
                        "schedule": sched,
                        "schedule_label": format_schedule(sched),
                        "thread_id": tid,
                        "thread_title": tmeta.get("title", ""),
                        "thread_archived": bool(tmeta.get("archived", False)),
                        "thread_mode": tmode,
                        "fresh_session": tmode in ("fresh_session", "reuse_fresh") or "fresh" in tmode.lower(),
                        "next_run_at": str(row["next_run_at"] or ""),
                        "last_run_at": str(row["last_run_at"] or ""),
                        "last_run_status": str(row["last_run_status"] or "never"),
                        "last_run_error": str(row["last_run_error"] or ""),
                        "run_count": int(row["run_count"] or 0),
                        "owner_role_id": owner_id,
                        "owner_display_name": owner_name,
                    }
                )
    except Exception as exc:
        return {
            "available": False,
            "source": "t3_sqlite",
            "tasks": [],
            "summary": empty_summary,
            "error": str(exc),
        }

    summary = {
        "total": len(tasks),
        "enabled": sum(1 for t in tasks if t["enabled"]),
        "disabled": sum(1 for t in tasks if not t["enabled"]),
        "failed": sum(1 for t in tasks if t["enabled"] and t["last_run_status"] in ("failed", "error")),
        "running": sum(1 for t in tasks if t["last_run_status"] == "running"),
    }
    return {
        "available": True,
        "source": "t3_sqlite",
        "tasks": tasks,
        "summary": summary,
        "error": "",
    }
