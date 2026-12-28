"""Read-only review of repository paths against ownership and shared contracts."""

from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import PureWindowsPath


def _strings(values: list[str], field: str) -> list[str]:
    if not isinstance(values, list) or any(
        not isinstance(v, str) or not v.strip() or "\0" in v for v in values
    ):
        raise ValueError(f"{field} must be a list of non-empty strings")
    return values


def paths(values: list[str], field: str) -> list[str]:
    result = []
    for raw in _strings(values, field):
        path = raw.replace("\\", "/")
        parts = [s for s in path.split("/") if s not in {"", "."}]
        clean = "/".join(parts)
        if not parts or path.startswith("/") or PureWindowsPath(clean).drive or ".." in parts:
            raise ValueError(f"{field} requires repository-relative paths: {raw!r}")
        result.append(clean + ("/" if path.endswith("/") else ""))
    return list(dict.fromkeys(result))


def role_ids(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v.strip() for v in _strings(values, "impacted_roles")))


def _matches(pattern: str, path: str) -> bool:
    # Match from the repo root. Only ** may span path separators.
    if not any(c in pattern for c in "*?["):
        return path.startswith(pattern) if pattern.endswith("/") else path == pattern
    if pattern.endswith("/"):
        pattern += "**/*"
    parts = path.split("/")
    positions = {0}
    for component in pattern.split("/"):
        if component == "**":
            positions = set(range(min(positions), len(parts) + 1))
        else:
            positions = {i + 1 for i in positions if i < len(parts) and fnmatchcase(parts[i], component)}
        if not positions:
            return False
    return len(parts) in positions


def preview(
    roles: list[dict], contracts: list[dict], changed_paths: list[str], *,
    runtime_roles: dict[str, dict] | None = None, explicit_paths: bool = False,
) -> dict:
    changed = sorted(paths(changed_paths, "changed_paths"))
    known = {role["role_id"] for role in roles}
    runtime_roles = runtime_roles or {}
    inactive = {}
    warnings = []

    def matches(record, field, label):
        patterns = paths(record.get(field, []), field)
        matched = []
        for path in changed:
            if any(_matches(pattern, path) for pattern in patterns):
                matched.append(path)
            elif explicit_paths:
                # Hand-typed names can have typos. Git names are authoritative.
                folded = path.casefold()
                for pattern in patterns:
                    rule = pattern.casefold()
                    if _matches(rule, folded) or (rule.endswith("/") and _matches(rule, folded + "/")):
                        warnings.append(
                            f"{label}: {path!r} did not match {field} rule {pattern!r}; "
                            "check case and trailing slash."
                        )
                        break
        return matched

    ownership = {}
    unowned = set(changed)
    for role in roles:
        rid = role["role_id"]
        if not role.get("enabled", True):
            inactive[rid] = "disabled"
        elif runtime_roles.get(rid, {}).get("status") == "retired":
            inactive[rid] = "retired"
        owned = matches(role, "owned_paths", rid)
        if owned and rid in inactive:
            warnings.append(f"{rid} is {inactive[rid]}; ignored ownership of {len(owned)} matched paths.")
        elif owned:
            ownership[rid] = owned
            unowned.difference_update(owned)

    hits = []
    downstream = set()
    if not contracts:
        warnings.append("No contracts registered. Check downstream dependencies manually.")
    for c in sorted(contracts, key=lambda c: c["id"]):
        cid = c["id"]
        status = c.get("status", "agreed")
        if status == "deprecated":
            continue
        if not c.get("watched_paths"):
            warnings.append(f"{cid}: no watched_paths; check manually.")
            continue
        matched = matches(c, "watched_paths", cid)
        if not matched:
            continue
        if status != "agreed":
            warnings.append(f"{cid}: matched {status} contract; review separately.")
            continue
        targets = role_ids(c.get("impacted_roles", []))
        owner = c["owner_role"]
        if owner not in known:
            warnings.append(f"{cid}: unknown owner_role: {owner}")
        elif owner in inactive:
            warnings.append(f"{cid}: owner_role {owner} is {inactive[owner]}; confirm a replacement.")
        elif owner not in targets:
            # A different file in this diff can make the owner appear in direct_roles.
            missing = sorted(set(matched).difference(ownership.get(owner, ())))
            if missing:
                warnings.append(
                    f"{cid}: {owner} is neither a direct owner nor in impacted_roles for "
                    f"{missing[0]} ({len(missing)} matched paths without this owner)."
                )
        if not targets:
            warnings.append(f"{cid}: no impacted_roles; confirm downstream manually.")
        unknown = sorted(set(targets) - known)
        if unknown:
            warnings.append(f"{cid}: unknown impacted_roles: {', '.join(unknown)}")
        for rid in targets:
            if rid in inactive:
                warnings.append(f"{cid}: impacted role {rid} is {inactive[rid]}; confirm a replacement.")
        downstream.update(targets)
        hits.append({
            "id": cid, "name": c["name"], "version": c.get("version", ""),
            "owner_role": c["owner_role"], "summary": c.get("summary", ""),
            "matched_paths": matched, "impacted_roles": targets,
        })

    reminders = [f"{h['id']} → {', '.join(h['impacted_roles']) or '?'}" for h in hits]
    return {
        "changed_paths": changed,
        "direct_roles": sorted(ownership),
        "ownership": ownership,
        "impacted_roles": sorted(downstream),
        "contracts": hits,
        "unowned_paths": sorted(unowned),
        "warnings": warnings,
        "review": {"contracts": " | ".join(reminders), "runtime": "", "tests": "", "docs": "", "rollback": ""},
    }
