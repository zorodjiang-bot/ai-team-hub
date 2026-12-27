#!/usr/bin/env python3
"""Beads-inspired cross-role dependency DAG task engine with collision-resistant hash IDs.

Stores shared task graphs in `~/.ai-team-hub/runtime/<project_key>/tasks.json`
so all git worktrees share one consistent, atomic, cycle-free dependency view.
Uses collision-resistant hash IDs (`T-a3f8`) for multi-developer CRDT sync safety,
while remaining 100% backwards-compatible with legacy sequential IDs (`T-001`).
"""

from __future__ import annotations

import copy
import getpass
import hashlib
import json
import socket
import subprocess
import uuid
from pathlib import Path
from typing import Any

from ai_team_hub import core

VALID_PRIORITIES = ("P0", "P1", "P2")
VALID_RAW_STATUSES = ("open", "in_progress", "blocked", "done", "cancelled")


def current_author(project_root: str | Path | None = None) -> str:
    """Resolve stable human/machine identifier for multi-developer task attribution."""
    if project_root:
        try:
            cp = subprocess.run(
                ["git", "-C", str(project_root), "config", "user.name"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if cp.returncode == 0 and cp.stdout.strip():
                return cp.stdout.strip()
        except Exception:
            pass
    try:
        return f"{getpass.getuser()}@{socket.gethostname()}"
    except Exception:
        return "local-user"


def load_tasks_store(project_key: str) -> dict[str, Any]:
    tp = core.tasks_path(project_key)
    if not tp.is_file():
        return {"version": 2, "project_key": project_key, "seq": 0, "tasks": [], "updated_at": core.utc_now()}
    data = json.loads(tp.read_text(encoding="utf-8"))
    data.setdefault("seq", len(data.get("tasks", [])))
    data.setdefault("tasks", [])
    return data


def save_tasks_store(project_key: str, store: dict[str, Any]) -> None:
    store["version"] = 2
    store["updated_at"] = core.utc_now()
    core.atomic_write_json(core.tasks_path(project_key), store)


def _generate_hash_task_id(existing_ids: set[str], title: str, owner: str) -> str:
    """Generate a short collision-resistant task ID (`T-xxxx`) safe across offline colleagues."""
    for _ in range(32):
        seed = f"{title}|{owner}|{uuid.uuid4().hex}".encode("utf-8")
        cand = f"T-{hashlib.sha1(seed).hexdigest()[:4]}"
        if cand not in existing_ids:
            return cand
    return f"T-{uuid.uuid4().hex[:6]}"


def has_cycle(tasks_by_id: dict[str, dict[str, Any]], node_id: str, new_deps: list[str]) -> bool:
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


def _normalize_tid(raw: str) -> str:
    s = str(raw or "").strip()
    if s.lower().startswith("t-"):
        suffix = s[2:]
        # Preserve legacy T-001 uppercase; hash IDs lowercase hex after T-
        return f"T-{suffix.lower()}" if any(c in "abcdefABCDEF" for c in suffix) else f"T-{suffix}"
    return s


def _resolve_existing_tid(tasks_by_id: dict[str, dict[str, Any]], raw: str) -> str:
    clean = str(raw or "").strip()
    if clean in tasks_by_id:
        return clean
    low = clean.lower()
    for k in tasks_by_id:
        if k.lower() == low:
            return k
    return _normalize_tid(clean)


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
        item.setdefault("rev", 1)
        item.setdefault("author", "")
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

    canonical = core.resolve_canonical_root(project_root)
    cfg = core.load_team_config(canonical)
    pkey = cfg["project_key"]
    known_roles = {r["role_id"] for r in cfg.get("roles", [])}
    if clean_owner != "unassigned" and clean_owner not in known_roles:
        raise ValueError(f"Unknown owner_role '{clean_owner}'. Valid roles: {sorted(known_roles)}")

    store = load_tasks_store(pkey)
    tasks_by_id = {t["id"]: t for t in store["tasks"]}
    deps = []
    for raw_dep in blocked_by or []:
        dep = _resolve_existing_tid(tasks_by_id, raw_dep)
        if not dep:
            continue
        if dep not in tasks_by_id:
            raise ValueError(f"Upstream dependency task not found: {dep}")
        if dep not in deps:
            deps.append(dep)

    task_id = _generate_hash_task_id(set(tasks_by_id.keys()), clean_title, clean_owner)
    if has_cycle(tasks_by_id, task_id, deps):
        raise ValueError(f"Dependency cycle detected for {task_id}")

    now = core.utc_now()
    task = {
        "id": task_id,
        "title": clean_title,
        "description": str(description or "").strip(),
        "owner_role": clean_owner,
        "created_by": str(created_by or "user").strip(),
        "author": current_author(canonical),
        "priority": prio,
        "status": "open",
        "blocked_by": deps,
        "deliverable": str(deliverable or "").strip(),
        "evidence": "",
        "note": "",
        "rev": 1,
        "created_at": now,
        "updated_at": now,
        "completed_at": "",
    }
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
    act = str(action or "").strip().lower()
    if act not in ("claim", "complete", "block", "reopen", "cancel", "update_deps"):
        raise ValueError(f"Unsupported task action: {act}")

    cfg = core.load_team_config(project_root)
    pkey = cfg["project_key"]
    store = load_tasks_store(pkey)
    tasks_by_id = {t["id"]: t for t in store["tasks"]}
    tid = _resolve_existing_tid(tasks_by_id, task_id)
    if tid not in tasks_by_id:
        raise KeyError(f"Task not found: {task_id}")

    before_views, _ = enrich_tasks(store["tasks"])
    before_eff = {t["id"]: t["effective_status"] for t in before_views}
    target = tasks_by_id[tid]

    if blocked_by is not None:
        new_deps = []
        for raw_dep in blocked_by:
            dep = _resolve_existing_tid(tasks_by_id, raw_dep)
            if not dep:
                continue
            if dep not in tasks_by_id:
                raise ValueError(f"Upstream dependency task not found: {dep}")
            if dep not in new_deps:
                new_deps.append(dep)
        if has_cycle(tasks_by_id, tid, new_deps):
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
    target["rev"] = int(target.get("rev", 1)) + 1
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

    # Requester receipts and downstream unlocks describe different tasks, even for the same role.
    notify_requester = None
    requester = target.get("created_by")
    if (
        act in ("complete", "block")
        and requester
        and requester != target["owner_role"]
        and any(role["role_id"] == requester for role in cfg.get("roles", []))
    ):
        label = "已完成" if act == "complete" else "已阻塞"
        # Reopened tasks retain earlier notes and evidence. Report only this transition's inputs.
        message = core.send_inbox_message(
            project_root,
            to_role=requester,
            from_role=target["owner_role"],
            kind="task_completed" if act == "complete" else "task_blocked",
            subject=f"任务{label}：{tid} {target['title']}",
            body=f"状态：{label}（{target['status']}）\n说明：{str(note or '').strip() or '本次未提供'}",
            evidence=evidence,
        )
        warning = ""
        try:
            runtime = core.load_runtime_state(pkey)["roles"].get(requester, {})
            if runtime.get("status") != "active":
                runtime = {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            # The task and inbox are already persisted. A broken binding must not invite a retry.
            runtime = {}
            warning = f"任务和站内信已保存，state.json 读取失败（{type(exc).__name__}），请核实线程，勿重复提交。"
        notify_requester = {
            "role_id": requester,
            "thread_id": runtime.get("thread_id") or "",
            "thread_link": runtime.get("thread_link") or "",
            "inbox_message_id": message["id"],
            "action_required": warning + (
                "如对方通过 T3 线程派单且未明示免回传，请先用 t3_thread_read 核态，"
                "再用 t3_thread_send（空闲 auto，运行中 queue）唤醒对方，首行标注 [回执/无需回复]。"
            ),
        }

    return {"task": after_by_id[tid], "newly_unblocked": newly_unblocked, "notify_requester": notify_requester}


def delete_task(project_root: str | Path, task_id: str, *, force: bool = False) -> bool:
    cfg = core.load_team_config(project_root)
    pkey = cfg["project_key"]
    store = load_tasks_store(pkey)
    tasks_by_id = {t["id"]: t for t in store["tasks"]}
    tid = _resolve_existing_tid(tasks_by_id, task_id)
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
