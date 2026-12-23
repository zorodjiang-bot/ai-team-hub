#!/usr/bin/env python3
"""Beads-inspired cross-role dependency DAG task engine for AI Team Hub.

Stores shared task graphs in `~/.ai-team-hub/runtime/<project_key>/tasks.json`
so all git worktrees share one consistent, atomic, cycle-free dependency view.
Completing an upstream task automatically unlocks downstream dependent tasks
and delivers structured notifications to downstream role inboxes.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import core

VALID_PRIORITIES = ("P0", "P1", "P2")
VALID_RAW_STATUSES = ("open", "in_progress", "blocked", "done", "cancelled")


def load_tasks_store(project_key: str) -> dict[str, Any]:
    tp = core.tasks_path(project_key)
    if not tp.is_file():
        return {"version": 1, "project_key": project_key, "seq": 0, "tasks": [], "updated_at": core.utc_now()}
    data = json_load_safe(tp)
    data.setdefault("seq", len(data.get("tasks", [])))
    data.setdefault("tasks", [])
    return data


def json_load_safe(path: Path) -> dict[str, Any]:
    import json

    return json.loads(path.read_text(encoding="utf-8"))


def save_tasks_store(project_key: str, store: dict[str, Any]) -> None:
    store["updated_at"] = core.utc_now()
    core.atomic_write_json(core.tasks_path(project_key), store)


def _has_cycle(tasks_by_id: dict[str, dict[str, Any]], node_id: str, new_deps: list[str]) -> bool:
    """Return True if adding edges `node_id -> dep` introduces a cycle in the DAG."""
    if node_id in new_deps:
        return True
    visited: set[str] = set()
    stack = list(new_deps)
    while stack:
        cur = stack.pop()
        if cur == node_id:
            return True
        if cur in visited:
            continue
        visited.add(cur)
        t = tasks_by_id.get(cur)
        if t:
            stack.extend(t.get("blocked_by", []))
    return False


def enrich_tasks(raw_tasks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Compute derived effective_status (`ready`/`blocked`/etc.), unmet blockers, and reverse edges."""
    by_id = {t["id"]: t for t in raw_tasks}
    reverse_blocks: dict[str, list[str]] = {t["id"]: [] for t in raw_tasks}
    for t in raw_tasks:
        for dep in t.get("blocked_by", []):
            if dep in reverse_blocks:
                reverse_blocks[dep].append(t["id"])

    enriched: list[dict[str, Any]] = []
    counts = {"total": 0, "ready": 0, "in_progress": 0, "blocked": 0, "done": 0, "cancelled": 0}
    for t in raw_tasks:
        item = copy.deepcopy(t)
        raw_status = item.get("status", "open")
        deps = [d for d in item.get("blocked_by", []) if d in by_id]
        unmet = [
            {
                "id": d,
                "title": by_id[d].get("title", d),
                "owner_role": by_id[d].get("owner_role", ""),
                "status": by_id[d].get("status", "open"),
            }
            for d in deps
            if by_id[d].get("status") != "done"
        ]
        if raw_status == "done":
            eff = "done"
        elif raw_status == "cancelled":
            eff = "cancelled"
        elif raw_status == "in_progress":
            eff = "in_progress"
        elif raw_status == "blocked" or unmet:
            eff = "blocked"
        else:
            eff = "ready"

        item["effective_status"] = eff
        item["unmet_blockers"] = unmet
        item["blocks"] = reverse_blocks.get(t["id"], [])
        item["is_ready"] = eff == "ready"
        enriched.append(item)
        counts["total"] += 1
        counts[eff] = counts.get(eff, 0) + 1

    order = {"in_progress": 0, "ready": 1, "blocked": 2, "done": 3, "cancelled": 4}
    prio_order = {"P0": 0, "P1": 1, "P2": 2}
    enriched.sort(
        key=lambda x: (
            order.get(x["effective_status"], 9),
            prio_order.get(x.get("priority", "P1"), 9),
            x["id"],
        )
    )
    return enriched, counts


def list_tasks(
    project_root: str | Path,
    *,
    role_id: str | None = None,
    only_ready: bool = False,
) -> dict[str, Any]:
    cfg = core.load_team_config(project_root)
    pkey = cfg["project_key"]
    store = load_tasks_store(pkey)
    enriched, counts = enrich_tasks(store.get("tasks", []))
    if role_id:
        enriched = [t for t in enriched if t.get("owner_role") == role_id]
    if only_ready:
        enriched = [t for t in enriched if t["effective_status"] == "ready"]
    return {"project_key": pkey, "summary": counts, "tasks": enriched}


def create_task(
    project_root: str | Path,
    *,
    title: str,
    owner_role: str,
    description: str = "",
    priority: str = "P1",
    blocked_by: list[str] | None = None,
    created_by: str = "user",
    deliverable: str = "",
) -> dict[str, Any]:
    clean_title = str(title or "").strip()
    if not clean_title:
        raise ValueError("Task title is required.")
    clean_owner = str(owner_role or "").strip()
    if not clean_owner:
        raise ValueError("owner_role is required.")
    prio = str(priority or "P1").strip().upper()
    if prio not in VALID_PRIORITIES:
        prio = "P1"

    cfg = core.load_team_config(project_root)
    pkey = cfg["project_key"]
    known_roles = {r["role_id"] for r in cfg.get("roles", [])}
    if clean_owner != "unassigned" and clean_owner not in known_roles:
        raise ValueError(f"Unknown owner_role '{clean_owner}'. Valid roles: {sorted(known_roles)}")

    store = load_tasks_store(pkey)
    tasks_by_id = {t["id"]: t for t in store["tasks"]}
    deps = []
    for raw_dep in blocked_by or []:
        dep = str(raw_dep).strip().upper()
        if not dep:
            continue
        if dep not in tasks_by_id:
            raise ValueError(f"Upstream dependency task not found: {dep}")
        if dep not in deps:
            deps.append(dep)

    seq = int(store.get("seq", 0)) + 1
    task_id = f"T-{seq:03d}"
    if _has_cycle(tasks_by_id, task_id, deps):
        raise ValueError(f"Dependency cycle detected for {task_id}")

    now = core.utc_now()
    task = {
        "id": task_id,
        "title": clean_title,
        "description": str(description or "").strip(),
        "owner_role": clean_owner,
        "created_by": str(created_by or "user").strip(),
        "priority": prio,
        "status": "open",
        "blocked_by": deps,
        "deliverable": str(deliverable or "").strip(),
        "evidence": "",
        "note": "",
        "created_at": now,
        "updated_at": now,
        "completed_at": "",
    }
    store["seq"] = seq
    store["tasks"].append(task)
    save_tasks_store(pkey, store)

    dep_note = f"（等待 {', '.join(deps)}）" if deps else "（已就绪）"
    core.append_event(
        pkey,
        kind="task",
        source=task["created_by"],
        target=clean_owner,
        summary=f"新建任务 {task_id}：{clean_title} {dep_note}",
    )
    enriched, _ = enrich_tasks(store["tasks"])
    return next(t for t in enriched if t["id"] == task_id)


def transition_task(
    project_root: str | Path,
    task_id: str,
    *,
    action: str,
    actor: str = "user",
    evidence: str = "",
    note: str = "",
    blocked_by: list[str] | None = None,
) -> dict[str, Any]:
    """Transition task state (`claim`, `complete`, `block`, `reopen`, `cancel`, `update_deps`)."""
    tid = str(task_id or "").strip().upper()
    act = str(action or "").strip().lower()
    if act not in ("claim", "complete", "block", "reopen", "cancel", "update_deps"):
        raise ValueError(f"Unsupported task action: {act}")

    cfg = core.load_team_config(project_root)
    pkey = cfg["project_key"]
    store = load_tasks_store(pkey)
    tasks_by_id = {t["id"]: t for t in store["tasks"]}
    if tid not in tasks_by_id:
        raise KeyError(f"Task not found: {tid}")

    before_views, _ = enrich_tasks(store["tasks"])
    before_eff = {t["id"]: t["effective_status"] for t in before_views}
    target = tasks_by_id[tid]

    if blocked_by is not None:
        new_deps = []
        for raw_dep in blocked_by:
            dep = str(raw_dep).strip().upper()
            if not dep:
                continue
            if dep not in tasks_by_id:
                raise ValueError(f"Upstream dependency task not found: {dep}")
            if dep not in new_deps:
                new_deps.append(dep)
        if _has_cycle(tasks_by_id, tid, new_deps):
            raise ValueError(f"Cycle detected when setting blocked_by={new_deps} on {tid}")
        target["blocked_by"] = new_deps

    if act == "claim":
        unmet = [d for d in target.get("blocked_by", []) if tasks_by_id.get(d, {}).get("status") != "done"]
        if unmet:
            raise ValueError(f"Cannot claim {tid}: still blocked by {', '.join(unmet)}")
        target["status"] = "in_progress"
    elif act == "complete":
        target["status"] = "done"
        target["completed_at"] = core.utc_now()
    elif act == "block":
        target["status"] = "blocked"
    elif act == "reopen":
        target["status"] = "open"
        target["completed_at"] = ""
    elif act == "cancel":
        target["status"] = "cancelled"

    if evidence:
        target["evidence"] = str(evidence).strip()
    if note:
        target["note"] = str(note).strip()
    target["updated_at"] = core.utc_now()
    save_tasks_store(pkey, store)

    after_views, _ = enrich_tasks(store["tasks"])
    after_by_id = {t["id"]: t for t in after_views}

    core.append_event(
        pkey,
        kind="task",
        source=actor or target["owner_role"],
        target=target["owner_role"],
        summary=f"任务 {tid} [{act}]：{target['title']}" + (f"（证据：{target['evidence']}）" if target["evidence"] else ""),
    )

    newly_unblocked: list[dict[str, Any]] = []
    if act == "complete":
        for t in after_views:
            if t["id"] == tid:
                continue
            if before_eff.get(t["id"]) == "blocked" and t["effective_status"] == "ready":
                newly_unblocked.append(t)
                core.append_event(
                    pkey,
                    kind="unblock",
                    source=target["owner_role"],
                    target=t["owner_role"],
                    summary=f"前置 {tid} 已完工，下游任务 {t['id']}（{t['title']}）已自动解锁",
                )
                core.send_inbox_message(
                    project_root,
                    to_role=t["owner_role"],
                    from_role=target["owner_role"],
                    kind="task_unblocked",
                    subject=f"下游任务已解锁：{t['id']} {t['title']}",
                    body=f"上游前置任务 {tid}（{target['title']}）已完成，现在可以直接认领并推进 {t['id']}。",
                    evidence=target.get("evidence", ""),
                )

    return {"task": after_by_id[tid], "newly_unblocked": newly_unblocked}


def delete_task(project_root: str | Path, task_id: str, *, force: bool = False) -> bool:
    tid = str(task_id or "").strip().upper()
    cfg = core.load_team_config(project_root)
    pkey = cfg["project_key"]
    store = load_tasks_store(pkey)
    dependents = [t["id"] for t in store["tasks"] if tid in t.get("blocked_by", [])]
    if dependents and not force:
        raise ValueError(f"Task {tid} is referenced by downstream tasks: {', '.join(dependents)}")
    before = len(store["tasks"])
    store["tasks"] = [t for t in store["tasks"] if t["id"] != tid]
    if len(store["tasks"]) == before:
        return False
    if force:
        for t in store["tasks"]:
            t["blocked_by"] = [d for d in t.get("blocked_by", []) if d != tid]
    save_tasks_store(pkey, store)
    return True
