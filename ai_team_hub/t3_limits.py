"""Extract attributable quota windows without retaining T3 account details."""
from __future__ import annotations

import math
import time
from collections import Counter, defaultdict
from datetime import datetime


def _timestamp(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        return stamp.timestamp() if stamp.tzinfo is not None else None
    except (ValueError, OverflowError, OSError):
        return None


def _objects(rows):
    if isinstance(rows, list):
        yield from (row for row in rows if isinstance(row, dict))


def _limits(report, instances):
    """Only two native drivers have known account and window semantics."""
    accounts = list(_objects(report.get("accounts")))
    counts = Counter(a["driver"] for a in accounts if isinstance(a.get("driver"), str))
    for account in accounts:
        driver = account.get("driver")
        if driver in ("codex", "antigravity") and counts[driver] == 1 and instances[driver] == {driver}:
            limits = account.get("limits")
            if isinstance(limits, dict):
                yield driver, limits.get("checkedAt"), limits.get("windows")
    # Quota source IDs / account keys are not provider instance IDs. Never
    # infer a mapping from names, email, or a shared driver such as OpenCode.
    mapped = defaultdict(list)
    for source in _objects(report.get("quotaSources")):
        instance = source.get("providerInstanceId")
        for account in _objects(source.get("accounts")):
            provider = account.get("providerInstanceId", instance)
            if not isinstance(provider, str) or (instance is not None and instance != provider):
                continue
            checked = account.get("checkedAt", source.get("checkedAt"))
            mapped[provider].append((checked, account.get("windows")))
    for provider, reports in mapped.items():
        if len(reports) == 1:
            yield provider, *reports[0]


def _scope(provider: str, window: dict, models: list[str]) -> list[str]:
    """Narrow by the exact model slug and T3's subprovider prefix."""
    scoped = False
    for field in ("modelIds", "providerIds"):
        if field not in window:
            continue
        scoped = True
        ids = window[field]
        if not isinstance(ids, list) or not ids or not all(isinstance(v, str) and v for v in ids):
            return []
        models = [m for m in models if (m if field == "modelIds" else m.partition("/")[0]) in ids]
    name = window.get("id")
    if provider == "antigravity":
        if name in ("gemini-5h", "gemini-weekly"):
            return [m for m in models if m.startswith("gemini-")]
        # No unambiguous third-party family mapping without explicit IDs.
        if name in ("3p-5h", "3p-weekly") and scoped:
            return [m for m in models if not m.startswith("gemini-")]
        return []
    if provider == "codex" and name not in ("primary", "secondary", "weekly"):
        return []
    return models if scoped else [""]


def usage_windows(report: dict, models: list[dict], *, now: float | None = None) -> list[dict]:
    """Convert a cached T3 limits report to unmerged model_health windows."""
    if not isinstance(report, dict):
        raise ValueError("T3 用量报告必须是对象")
    now = time.time() if now is None else now
    instances = defaultdict(set)
    catalog = defaultdict(list)
    for model in models:
        instances[model.get("driverKind")].add(model["provider"])
        catalog[model["provider"]].append(model["model"])
    result = []
    for provider, checked_at, windows in _limits(report, instances):
        checked = _timestamp(checked_at)
        if provider not in catalog or checked is None or not 0 <= now - checked <= 900:
            continue
        for window in _objects(windows):
            reset = _timestamp(window.get("resetsAt"))
            if reset is None or reset <= now or window.get("overageAllowed", False) is not False:
                continue
            # T3 rounds remainingPercent. Zero there can still mean 0.25% remains.
            used = window.get("usedPercent")
            if type(used) not in (int, float) or used < 0 or not math.isfinite(used):
                continue
            for model in _scope(provider, window, catalog[provider]):
                result.append({"provider": provider, "model": model, "remaining_percent": max(0, 100 - used),
                               "reset_at": reset})
    return result
