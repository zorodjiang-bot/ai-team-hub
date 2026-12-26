"""Project-local provider evidence. Mutations run under the caller's dispatch lock."""
from __future__ import annotations

import json
import math
import re
import time
from datetime import datetime
from pathlib import Path

from ai_team_hub import core, model_policy

REJECTIONS = {
    "rate_limit": ("请求限流", 60),
    "quota": ("额度耗尽", 900),
    "unavailable": ("服务不可用", 120),
    "model_not_found": ("模型不可用", 300),
}


def _path(key: str) -> Path:
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
        raise ValueError("无效的项目标识")
    return core.runtime_dir(key) / "model_health.json"


def _epoch(now: float | None) -> float:
    if now is None:
        return time.time()
    if type(now) not in (int, float) or not math.isfinite(now) or now < 0:
        raise ValueError("时间必须是非负的 Unix 秒数")
    return now


def _read(key: str, now: float) -> dict:
    path = _path(key)
    if not path.exists():
        return {"rejections": [], "usage": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    data["rejections"] = [row for row in data["rejections"] if row["until"] > now]
    return data


def _identity(binding: dict) -> tuple[str, str]:
    entry = model_policy.normalize_chain({"model_binding": binding})[0]
    return entry["provider"], entry["model"]


def record_rejection(key: str, binding: dict, failure: str, retry_after: int | None = None, *,
                     now: float | None = None) -> dict:
    """Share confirmed refusals by instance, except an unknown model."""
    now = _epoch(now)
    provider, model = _identity(binding)
    if failure not in REJECTIONS:
        raise ValueError("仅明确的模型或渠道拒绝可以进入冷却")
    reason, seconds = REJECTIONS[failure]
    if retry_after is not None:
        if type(retry_after) is not int or retry_after < 1:
            raise ValueError("retry_after 必须是正整数秒")
        seconds = retry_after
    if failure != "model_not_found":
        model = ""
    row = {"provider": provider, "model": model, "until": now + seconds, "reason": reason}
    data = _read(key, now)
    live = {(r["provider"], r["model"]): r for r in data["rejections"]}
    old = live.get((provider, model))
    if old and old["until"] >= row["until"]:
        return old
    live[provider, model] = row
    data["rejections"] = list(live.values())
    core.atomic_write_json(_path(key), data)
    return row


def record_success(key: str, binding: dict, *, now: float | None = None) -> None:
    """A successful request can clear a refusal, but cannot refill quota."""
    provider, model = _identity(binding)
    data = _read(key, _epoch(now))
    remaining = [r for r in data["rejections"] if r["provider"] != provider or r["model"] not in ("", model)]
    if len(remaining) < len(data["rejections"]):
        data["rejections"] = remaining
        core.atomic_write_json(_path(key), data)


def _window(entry: dict) -> dict:
    if not isinstance(entry, dict):
        raise ValueError("用量窗口必须是对象")
    provider = entry.get("provider")
    if not isinstance(provider, str) or not provider.strip() or not provider.strip().isprintable():
        raise ValueError("用量窗口缺少有效的 provider 实例")
    model = entry.get("model", "")
    if model != "" and (not isinstance(model, str) or not model.strip() or not model.strip().isprintable()):
        raise ValueError("用量窗口的 model 必须是有效的模型标识")
    percent = entry.get("remaining_percent")
    if percent is not None and (type(percent) not in (float, int) or not 0 <= percent <= 100):
        raise ValueError("remaining_percent 必须是 0 至 100 的数字或 null")
    reset = entry.get("reset_at")
    if isinstance(reset, str):
        parsed = datetime.fromisoformat(reset[:-1] + "+00:00" if reset.endswith("Z") else reset)
        if parsed.tzinfo is None:
            raise ValueError("reset_at 必须包含时区")
        reset = parsed.timestamp()
    return {"provider": provider.strip(), "model": model.strip(), "remaining_percent": percent,
            "reset_at": _epoch(reset) if reset is not None else None}


def _summarize(data: dict, now: float) -> list[dict]:
    # The tightest live window governs. For equal balances, wait until the
    # last of the equally restrictive windows has reset.
    rows = {}
    for window in data["usage"]:
        provider, model = window["provider"], window.get("model", "")
        row = rows.setdefault((provider, model), {
            "provider": provider, "model": model, "status": "unknown", "reason": "无有效用量窗口",
            "remaining_percent": None, "until": None,
        })
        percent, reset = window["remaining_percent"], window["reset_at"]
        if percent is None or reset is None or reset <= now:
            continue
        if row["remaining_percent"] is not None and (percent, -reset) >= (row["remaining_percent"], -row["until"]):
            continue
        if percent == 0:
            status, reason = "exhausted", "用量窗口额度耗尽"
        elif percent <= 10:
            status, reason = "low", "额度偏低，仍可使用"
        else:
            status, reason = "available", "用量窗口仍有余额"
        row.update(status=status, reason=reason, remaining_percent=percent, until=reset)
    for refusal in data["rejections"]:
        key = (refusal["provider"], refusal["model"])
        usage = rows.get(key, {})
        if usage.get("status") == "exhausted" and usage["until"] >= refusal["until"]:
            continue
        rows[key] = dict(refusal, status="cooldown", remaining_percent=usage.get("remaining_percent"))
    return [rows[key] for key in sorted(rows)]


def sync_usage(key: str, windows: list[dict], *, now: float | None = None) -> list[dict]:
    """Replace the usage snapshot, never the independent request refusals."""
    if not isinstance(windows, list):
        raise ValueError("windows 必须是数组")
    now = _epoch(now)
    data = _read(key, now)
    data["usage"] = [_window(entry) for entry in windows]
    core.atomic_write_json(_path(key), data)
    return _summarize(data, now)


def summary(key: str, *, now: float | None = None) -> list[dict]:
    now = _epoch(now)
    return _summarize(_read(key, now), now)


def unavailable(key: str, models: list[dict], *, now: float | None = None) -> dict[tuple[str, str], str]:
    blocks = {(r["provider"], r["model"]): r["reason"] for r in summary(key, now=now)
              if r["status"] in ("cooldown", "exhausted")}
    result = {}
    for binding in models:
        provider, model = _identity(binding)
        reason = blocks.get((provider, "")) or blocks.get((provider, model))
        if reason:
            result[provider, model] = reason
    return result
