"""Director-driven model selection. Never send a prompt or replay an uncertain run."""
from __future__ import annotations

import json
import os
import time
import uuid
from contextlib import contextmanager
from typing import Any

from ai_team_hub import core, model_health, model_policy

MODEL_ACTIONS = ("launch_role", "handoff_role")
STOP_REASONS = {"cancelled": "用户已停止", "timeout": "响应超时，执行状态不明",
                "task_failed": "任务本身失败", "interrupted": "执行中断", "unknown": "执行状态不明"}


@contextmanager
def runtime_lock(key: str):
    """Serialize local UI, CLI and MCP read/modify/write cycles across processes."""
    path = core.runtime_dir(key) / "dispatch.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def load_catalog(key: str) -> dict:
    path = core.runtime_dir(key) / "model_catalog.json"
    if not path.exists():
        return {"updated_at": "", "models": [], "partial": []}
    return json.loads(path.read_text(encoding="utf-8"))


def local_models(key: str) -> dict:
    path = core.runtime_dir(key) / "local_models.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))["roles"]


def set_local_models(project, overrides: dict) -> dict:
    """Save model bindings only. Never copy project metadata or credentials into overrides."""
    cfg = core.load_team_config(project)
    key = cfg["project_key"]
    roles = {r["role_id"] for r in cfg["roles"]}
    if not isinstance(overrides, dict) or not overrides or not set(overrides) <= roles:
        raise ValueError("请按已登记的岗位 ID 提供本机模型配置。")
    with runtime_lock(key):
        local = local_models(key)
        for rid, raw in overrides.items():
            if raw is None:
                local.pop(rid, None)
            else:
                if not isinstance(raw, dict) or "model_binding" not in raw:
                    raise ValueError(f"{rid} 缺少主模型。")
                primary, *backups = model_policy.normalize_chain(raw)
                local[rid] = {"model_binding": primary, "model_fallbacks": backups}
        core.atomic_write_json(core.runtime_dir(key) / "local_models.json", {"version": 1, "roles": local})
    return local


def effective_role(role: dict, overrides: dict) -> dict:
    local = overrides.get(role["role_id"])
    if not local:
        return {**role, "model_scope": "project"}
    primary, *backups = model_policy.normalize_chain(local)
    return {**role, "model_binding": primary, "model_fallbacks": backups, "model_scope": "local",
            "project_model_binding": role.get("model_binding")}


def save_role(project, data: dict, *, scope: str | None) -> dict:
    """A local-only edit must not rewrite even a legacy team.json."""
    cfg = core.load_team_config(project)
    rid = data["role_id"]
    old = next((r for r in cfg["roles"] if r["role_id"] == rid), None)
    if old is None:
        raise KeyError(f"Unknown role: {rid}")
    if scope is None:
        scope = "local" if rid in local_models(cfg["project_key"]) else "project"
    if scope not in ("local", "project"):
        raise ValueError("model_scope 必须为 local 或 project。")
    project_data = {**old, **data}
    if scope == "local":
        model_policy.normalize_chain(data)
        for k in ("model_binding", "model_fallbacks"):
            if k in old:
                project_data[k] = old[k]
            else:
                project_data.pop(k, None)
    if core.normalize_role(project_data) != core.normalize_role(old):
        old = core.upsert_role(project, project_data)
    local = local_models(cfg["project_key"])
    if scope == "local" or rid in local:
        local = set_local_models(project, {rid: data if scope == "local" else None})
    return effective_role(old, local)


def sync_models(key: str, providers: list) -> dict:
    """Replace one project's local snapshot with a sanitized capabilities response."""
    models = model_policy.normalize_catalog(providers)
    partial = model_policy.partial_providers(providers)
    catalog = {"updated_at": core.utc_now(), "synced_at": time.time(), "models": models, "partial": partial}
    with runtime_lock(key):
        core.atomic_write_json(core.runtime_dir(key) / "model_catalog.json", catalog)
    return {"ok": True, "updated_at": catalog["updated_at"], "count": len(models), "partial": partial}


def role_config(cfg: dict, rid: str) -> dict:
    role = next((r for r in cfg["roles"] if r["role_id"] == rid), None)
    if role is None:
        raise ValueError(f"未知岗位 {rid}")
    if not role.get("enabled", True) or role.get("tenure") == "automation":
        raise ValueError("停用岗或自动值班岗不能通过上岗、换班队列启动。")
    return effective_role(role, local_models(cfg["project_key"]))


def _stop(reason: str) -> dict:
    return {"status": "blocked", "index": None, "binding": None, "modelSelection": None,
            "reason": reason, "skipped": []}


def _select(key: str, role: dict, start: int = 0) -> dict:
    catalog = load_catalog(key)
    if not catalog["updated_at"] or time.time() - catalog["synced_at"] > 900:
        return _stop("T3 目录未同步或已超过 15 分钟，请先 sync_models。")
    chain = model_policy.normalize_chain(role)
    unavailable = model_health.unavailable(key, chain)
    result = model_policy.select_model(role, catalog["models"], unavailable=unavailable, start_index=start)
    known = {(m["provider"], m["model"]) for m in catalog["models"]}
    for skip in result["skipped"]:
        m = chain[skip["index"]]
        pair = m["provider"], m["model"]
        if m["provider"] in catalog["partial"] and pair not in known and pair not in unavailable:
            return _stop(f"{m['provider']} 目录不完整，请按 {m['model']} 补查后合并同步。")
    if result["skipped"]:
        result["reason"] = "，".join(s["reason"] for s in result["skipped"]) + "；" + result["reason"]
    return result


def _pending(actions: list, rid: str, action_id: str) -> dict:
    job = next((a for a in actions if a["id"] == action_id and a["role_id"] == rid), None)
    if not job or job["type"] not in (*MODEL_ACTIONS, "recover_role") or job["status"] != "pending":
        raise ValueError("找不到此岗位待执行的上岗或换班动作。")
    return job


def _validate(job: dict, role: dict, rt: dict, attempt_id: str) -> dict:
    plan = job.get("model_plan", {})
    if not attempt_id or plan.get("status") != "ready" or plan.get("attempt_id") != attempt_id:
        raise ValueError("本次选模已失效，禁止重复投递。")
    if (job["model_chain"] != model_policy.normalize_chain(role)
            or job["previous_thread_id"] != rt.get("thread_id", "")
            or job["previous_generation"] != rt.get("generation", 1)
            or job["previous_status"] != rt.get("status")
            or (job["type"] == "recover_role" and rt.get("active_model") != job["failed_model"])):
        raise ValueError("岗位编制或现役线程已变化，请核查投递结果并重新排队。")
    return plan


def _record(cfg: dict, actions: list, job: dict, result: dict) -> dict:
    key, rid = cfg["project_key"], job["role_id"]
    result.update(action_id=job["id"], at=core.utc_now())
    if result["status"] == "ready":
        result["attempt_id"] = uuid.uuid4().hex
        result["clientRequestId"] = result["attempt_id"]
        result["operation"] = "launch"
        if job["type"] == "recover_role":
            result.update(operation="configure", target_thread_id=job["previous_thread_id"])
    elif result["status"] == "blocked":
        recovery = {"thread_id": job["previous_thread_id"], "generation": job["previous_generation"],
                    "run_id": job.get("run_id", ""), "role_doc": f".ai-team/roles/{rid}.md"}
        checkpoint = core.checkpoints_dir(key) / f"{rid}.json"
        if checkpoint.is_file():
            saved = json.loads(checkpoint.read_text(encoding="utf-8"))
            if saved.get("generation") == recovery["generation"]:
                recovery["checkpoint_at"] = saved.get("saved_at")
        result["recovery"] = recovery
    job["model_plan"] = result
    core.save_pending_actions(key, actions)
    core.append_event(key, kind="model", source="hub", target=rid, summary=result["reason"],
                      meta={"action_id": job["id"], "status": result["status"], "binding": result["binding"]})
    return result


def _snapshot(job: dict, role: dict, rt: dict) -> None:
    job.update(model_chain=model_policy.normalize_chain(role), previous_thread_id=rt.get("thread_id", ""),
               previous_generation=rt.get("generation", 1), previous_status=rt.get("status"))


def _check_open(actions: list, rid: str) -> None:
    if any(a["role_id"] == rid and a["status"] == "pending" and a.get("model_plan") for a in actions):
        raise ValueError("同岗已有未收口的选模动作，请先核查并处理。")


def _current_plan(job: dict, role: dict, rt: dict, key: str) -> dict:
    plan = job["model_plan"]
    if plan["status"] == "ready":
        _validate(job, role, rt, plan["attempt_id"])
        candidate = _select(key, role, plan["index"])
        if candidate["modelSelection"] != plan["modelSelection"]:
            return _stop("已签发的候选无法再次核实，先查原请求结果并刷新目录，禁止重复投递。")
    return plan


def _next_candidate(key: str, role: dict, job: dict, previous: dict,
                    failure: str, confirmed_not_started: bool, retry_after: int | None) -> dict:
    if failure not in model_health.REJECTIONS or confirmed_not_started is not True:
        reason = STOP_REASONS.get(failure, "未确认请求尚未执行")
        return _stop(f"{reason}，已暂停。核对线程、工具副作用与检查点，禁止自动重放。")
    refusal = model_health.record_rejection(key, previous["binding"], failure, retry_after)
    reason = refusal["reason"]
    job.setdefault("model_failures", []).append({
        "attempt_id": previous["attempt_id"], "binding": previous["binding"], "reason": reason,
        "until": refusal["until"],
    })
    result = _select(key, role, previous["index"] + 1)
    result["reason"] = reason + "；" + result["reason"]
    return result


def plan_model(project, role_id: str, *, action_id: str = "", attempt_id: str = "",
               failure: str = "", confirmed_not_started: bool = False, retry_after: int | None = None,
               thread_id: str = "", run_id: str = "", failed_model: dict | None = None) -> dict:
    """Preview without action_id. For a queued job issue one stable T3 request ID per candidate."""
    cfg = core.load_team_config(project)
    key = cfg["project_key"]
    role = role_config(cfg, role_id)
    incident = bool(thread_id or run_id or failed_model)
    if incident and (not thread_id or not run_id or not failed_model or not failure or action_id or attempt_id):
        raise ValueError("在岗故障需要 thread_id、run_id、failed_model 和 failure，不能混用排队动作。")
    if not action_id and not incident:
        if failure or attempt_id:
            raise ValueError("故障回报需要对应的请求标识。")
        return _select(key, role)
    with runtime_lock(key):
        actions = core.load_pending_actions(key)
        rt = core.load_runtime_state(key)["roles"].get(role_id, {})
        if incident:
            binding = model_policy.normalize_chain({"model_binding": failed_model})[0]
            chain = model_policy.normalize_chain(role)
            if (rt.get("thread_id") != thread_id or rt.get("status") != "active"
                    or rt.get("active_model") != binding or binding not in chain):
                raise ValueError("无法将故障对应到现役线程及已确认的模型，请核对运行回执。")
            existing = next((a for a in actions if a.get("run_id") == run_id
                             and a.get("previous_thread_id") == thread_id and a["role_id"] == role_id), None)
            if existing:
                if existing["status"] != "pending":
                    raise ValueError("本次故障已处理，禁止重放。")
                return _current_plan(existing, role, rt, key)
            _check_open(actions, role_id)
            action_id = uuid.uuid4().hex[:10]
            job = {"id": action_id, "type": "recover_role", "role_id": role_id, "run_id": run_id,
                   "failed_model": binding, "note": "核对现役线程故障", "status": "pending",
                   "created_at": core.utc_now(), "payload": {}}
            _snapshot(job, role, rt)
            actions.append(job)
            previous = {"binding": binding, "index": chain.index(binding), "attempt_id": run_id}
        else:
            job = _pending(actions, role_id, action_id)
        if not failure:
            if "model_plan" in job:
                return _current_plan(job, role, rt, key)
            _check_open(actions, role_id)
            if job["type"] == "launch_role" and rt.get("thread_id") and rt.get("status") == "active":
                raise ValueError("岗位已在岗，请使用换班动作。")
            if job["type"] == "handoff_role" and not rt.get("thread_id"):
                raise ValueError("未登记现役线程，请使用上岗动作。")
            result = _select(key, role)
            if result["status"] == "blocked":
                return result
            _snapshot(job, role, rt)
        else:
            if not incident:
                previous = _validate(job, role, rt, attempt_id)
            result = _next_candidate(key, role, job, previous, failure, confirmed_not_started, retry_after)
        _record(cfg, actions, job, result)
        if result["status"] in ("blocked", "exhausted"):
            director = cfg.get("triage", {}).get("fallback_role_id") or "tech-director"
            core.send_inbox_message(project, to_role=director, from_role=role_id, kind="model",
                                    subject=f"{role_id} 模型调度暂停", body=result["reason"], evidence=action_id)
        return result


def check_receipt(cfg: dict, rid: str, rt: dict, action_id: str, attempt_id: str,
                  thread_id: str, active_model: dict | None) -> tuple[list, dict]:
    """Called under the heartbeat lock, before changing the current generation."""
    actions = core.load_pending_actions(cfg["project_key"])
    job = _pending(actions, rid, action_id)
    plan = _validate(job, role_config(cfg, rid), rt, attempt_id)
    same_thread = thread_id == rt.get("thread_id")
    if not thread_id or same_thread != (job["type"] == "recover_role") or active_model != plan["binding"]:
        raise ValueError("线程或实际模型与计划不符，保留原岗并核查。")
    return actions, job


def finish_receipt(cfg: dict, actions: list, job: dict, thread_id: str) -> None:
    job.update(status="done", completed_at=core.utc_now(), thread_id=thread_id)
    plan = job["model_plan"]
    plan.update(status="active", at=job["completed_at"])
    core.save_pending_actions(cfg["project_key"], actions)
    core.append_event(cfg["project_key"], kind="model", source="hub", target=job["role_id"],
                      summary="已收到上岗模型回执", meta={"action_id": job["id"], "binding": plan["binding"]})


def last_event(actions: list, rid: str, thread_id: str) -> dict[str, Any] | None:
    for job in reversed(actions):
        if job["role_id"] != rid or job["status"] == "cancelled":
            continue
        plan = job.get("model_plan")
        if plan and (job["status"] == "pending" or job.get("thread_id") == thread_id):
            return {k: plan[k] for k in ("status", "index", "reason", "at", "binding")}
    return None
