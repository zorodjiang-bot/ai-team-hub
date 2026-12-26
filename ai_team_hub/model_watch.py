"""Opt-in, project-scoped T3 health observer. No prompt, thread or quota mutations."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from ai_team_hub import core, model_dispatch, model_health, t3_limits

INTERVAL = 60


def _read(key: str, name: str) -> dict:
    path = core.runtime_dir(key) / name
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def summary(key: str) -> dict:
    data = _read(key, "model_watch.json")
    if not data:
        return {"status": "off", "tracked": 0, "alerts": [], "updated_at": "", "error": ""}
    if data["status"] != "off" and time.time() - data["checked"] > 3 * INTERVAL:
        data.update(status="stale", error="超过三分钟未收到监听回报")
    return {k: data[k] for k in ("status", "tracked", "alerts", "updated_at", "error")}


def _t3(root: Path, *args: str):
    # Only fixed arguments reach the CLI, never a prompt, title or untrusted thread ID.
    command = shutil.which("t3")
    if not command:
        raise FileNotFoundError("t3")
    proc = subprocess.run([str(Path(command).resolve()), *args], cwd=root, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=15, check=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return json.loads(proc.stdout)


def _observe(project, cfg: dict, state: dict, threads: list) -> None:
    key = cfg["project_key"]
    director = cfg.get("triage", {}).get("fallback_role_id") or "tech-director"
    live = core.load_runtime_state(key)["roles"]
    by_thread = {t["threadId"]: t for t in threads}
    seen = state.get("seen", {})
    tracked, alerts = 0, []
    for role in cfg["roles"]:
        rid = role["role_id"]
        rt = live.get(rid, {})
        if role.get("tenure") == "automation" or not role.get("enabled", True) or rt.get("status") != "active":
            continue
        thread = by_thread.get(rt.get("thread_id"))
        if not thread or thread.get("movedTo"):
            alerts.append({"role_id": rid, "reason": "未在此 T3 项目找到登记线程"})
            continue
        tracked += 1
        run = thread.get("latestRunId")
        if (thread.get("status") not in ("failed", "interrupted") or not run or thread.get("waitingForInput")
                or thread.get("pendingBackgroundTasks") or thread.get("blockedOnThreadWait")):
            continue
        reason = "最近一轮失败" if thread["status"] == "failed" else "最近一轮中断"
        alerts.append({"role_id": rid, "reason": reason})
        if seen.get(rid) == [thread["threadId"], run]:
            continue
        core.send_inbox_message(
            project, to_role=director, from_role=rid, kind="model", subject=f"{rid} {reason}",
            body="请核对该轮 T3 记录、工作树和检查点。当前无法证明尚未执行，不自动重放或切换。",
            evidence=run,
        )
        seen[rid] = [thread["threadId"], run]
    state.update(tracked=tracked, alerts=alerts, seen=seen)


def scan(project, *, owner: str = "") -> dict:
    """Read CLI metadata outside the lock, then persist only sanitized observations."""
    root = core.resolve_canonical_root(project)
    cfg = core.load_team_config(root)
    key = cfg["project_key"]
    errors = []
    try:
        rows = _t3(root, "thread", "list", "--json")
        if not isinstance(rows, list) or any(not isinstance(t, dict) or not t.get("threadId") for t in rows):
            raise ValueError("invalid thread list")
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        rows = None
        errors.append(f"T3 线程列表读取失败 ({type(exc).__name__})")
    try:
        limits = _t3(root, "usage", "limits")
        if not isinstance(limits, dict) or not isinstance(limits.get("accounts"), list):
            raise ValueError("invalid usage")
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        limits = None
        errors.append(f"T3 额度读取失败 ({type(exc).__name__})")

    with model_dispatch.runtime_lock(key):
        if owner and _read(key, "watch_control.json").get("owner") != owner:
            return summary(key)
        state = _read(key, "model_watch.json") or {"tracked": 0, "alerts": []}
        if rows is not None:
            _observe(root, cfg, state, rows)
        if limits is not None:
            models = model_dispatch.load_catalog(key)["models"]
            if models:
                windows = t3_limits.usage_windows(limits, models)
                model_health.sync_usage(key, windows)
            else:
                errors.append("未同步可用 T3 模型目录，无法归属额度")
        state.update(status="error" if errors else "ok", error="，".join(errors),
                     checked=time.time(), updated_at=core.utc_now(), owner=owner)
        core.atomic_write_json(core.runtime_dir(key) / "model_watch.json", state)
    return summary(key)


def start(project) -> dict:
    """Use a single local lease per project. No scheduled task or OS login item."""
    root = core.resolve_canonical_root(project)
    key = core.load_team_config(root)["project_key"]
    path = core.runtime_dir(key) / "watch_control.json"
    with model_dispatch.runtime_lock(key):
        previous = _read(key, path.name)
        last = _read(key, "model_watch.json")
        recent = last.get("checked", 0) if last.get("owner") == previous.get("owner") else 0
        if previous.get("owner") and time.time() - max(recent, previous["started"]) < INTERVAL * 3:
            return {"enabled": True, "pid": previous["pid"], "started": False}
        token = uuid.uuid4().hex
        cmd = [sys.executable]
        if not core.is_frozen():
            shim = Path(__file__).resolve().parents[1] / "cli.py"
            cmd.extend(["-B", str(shim)] if shim.is_file() else ["-I", "-m", "ai_team_hub.cli"])
        cmd.extend(["models", "watch", "--project", str(root), "--worker", token])
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True, start_new_session=os.name != "nt",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        core.atomic_write_json(path, {"owner": token, "pid": proc.pid, "started": time.time()})
    return {"enabled": True, "pid": proc.pid, "started": True}


def stop(project) -> dict:
    key = core.load_team_config(project)["project_key"]
    with model_dispatch.runtime_lock(key):
        core.atomic_write_json(core.runtime_dir(key) / "watch_control.json", {"owner": ""})
        state = _read(key, "model_watch.json")
        if state:
            state.update(status="off", error="", updated_at=core.utc_now())
            core.atomic_write_json(core.runtime_dir(key) / "model_watch.json", state)
    return {"enabled": False}


def run(project, owner: str) -> None:
    key = core.load_team_config(project)["project_key"]
    # start() holds the same lock while publishing our lease after Popen.
    with model_dispatch.runtime_lock(key):
        control = _read(key, "watch_control.json")
    while owner and control.get("owner") == owner:
        scan(project, owner=owner)
        for _ in range(INTERVAL // 2):
            time.sleep(2)
            control = _read(key, "watch_control.json")
            if control.get("owner") != owner:
                return


def resume_enabled() -> None:
    """Desktop startup only resumes projects explicitly opted in on this machine."""
    for key, item in core.load_registry().get("projects", {}).items():
        if _read(key, "watch_control.json").get("owner") and Path(item["root"]).is_dir():
            if core.team_config_path(Path(item["root"])).is_file():
                start(item["root"])
