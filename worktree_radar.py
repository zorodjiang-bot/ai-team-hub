#!/usr/bin/env python3
"""Read-only Git Worktree Radar for AI Team Hub.

Concurrently inspects all git worktrees belonging to a repository:
- current branch, HEAD short SHA, last commit subject & timestamp
- dirty file counts (staged / unstaged / untracked)
- ahead / behind commits relative to the default branch (main/master)
- automatic role binding based on runtime worktree path or branch hint
"""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import core


def _git(cwd: Path, args: list[str], timeout: float = 3.0) -> tuple[int, str, str]:
    try:
        cp = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return cp.returncode, cp.stdout, cp.stderr
    except Exception as exc:
        return -1, "", str(exc)


def detect_default_branch(canonical_root: Path) -> str:
    for cand in ("main", "master"):
        rc, _, _ = _git(canonical_root, ["show-ref", "--verify", "--quiet", f"refs/heads/{cand}"])
        if rc == 0:
            return cand
    rc, out, _ = _git(canonical_root, ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"])
    if rc == 0 and out.strip():
        return out.strip()
    rc, out, _ = _git(canonical_root, ["branch", "--show-current"])
    return out.strip() if rc == 0 else ""


def _parse_worktree_porcelain(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            if cur:
                entries.append(cur)
                cur = None
            continue
        if line.startswith("worktree "):
            if cur:
                entries.append(cur)
            cur = {
                "path": Path(line[len("worktree ") :].strip()).resolve().as_posix(),
                "head": "",
                "branch": "",
                "detached": False,
                "locked": False,
                "prunable": False,
            }
        elif cur is not None:
            if line.startswith("HEAD "):
                cur["head"] = line[5:].strip()
            elif line.startswith("branch "):
                ref = line[7:].strip()
                cur["branch"] = ref.removeprefix("refs/heads/")
            elif line == "detached":
                cur["detached"] = True
            elif line.startswith("locked"):
                cur["locked"] = True
            elif line.startswith("prunable"):
                cur["prunable"] = True
    if cur:
        entries.append(cur)
    return entries


def _inspect_single_worktree(entry: dict[str, Any], default_branch: str, canonical_posix: str) -> dict[str, Any]:
    wt_path = Path(entry["path"])
    info = dict(entry)
    info["is_main"] = entry["path"].lower() == canonical_posix.lower()
    info["exists"] = wt_path.is_dir()
    info["head_short"] = (entry.get("head") or "")[:7]
    info["last_commit_subject"] = ""
    info["last_commit_at"] = ""
    info["dirty_count"] = 0
    info["staged_count"] = 0
    info["unstaged_count"] = 0
    info["untracked_count"] = 0
    info["ahead_main"] = 0
    info["behind_main"] = 0
    info["error"] = ""

    if not wt_path.is_dir():
        info["error"] = "Worktree directory missing on disk"
        return info

    rc_st, out_st, err_st = _git(wt_path, ["status", "--porcelain=v1"])
    if rc_st != 0:
        info["error"] = (err_st or "git status failed").strip()
    else:
        staged = unstaged = untracked = 0
        for ln in out_st.splitlines():
            if len(ln) < 2:
                continue
            x, y = ln[0], ln[1]
            if x == "?" and y == "?":
                untracked += 1
            else:
                if x not in (" ", "?"):
                    staged += 1
                if y not in (" ", "?"):
                    unstaged += 1
        info["staged_count"] = staged
        info["unstaged_count"] = unstaged
        info["untracked_count"] = untracked
        info["dirty_count"] = staged + unstaged + untracked

    rc_log, out_log, _ = _git(wt_path, ["log", "-1", "--format=%h%x1f%s%x1f%cI"])
    if rc_log == 0 and out_log.strip():
        parts = out_log.strip().split("\x1f")
        if len(parts) >= 3:
            info["head_short"] = parts[0]
            info["last_commit_subject"] = parts[1]
            info["last_commit_at"] = parts[2]

    if default_branch and info["branch"] != default_branch:
        rc_div, out_div, _ = _git(wt_path, ["rev-list", "--left-right", "--count", f"{default_branch}...HEAD"])
        if rc_div == 0 and out_div.strip():
            parts = out_div.strip().split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                info["behind_main"] = int(parts[0])
                info["ahead_main"] = int(parts[1])

    return info


def scan_git_worktrees(
    project_root: str | Path,
    *,
    roles: list[dict[str, Any]] | None = None,
    runtime_roles: dict[str, Any] | None = None,
) -> dict[str, Any]:
    canonical = core.resolve_canonical_root(project_root)
    canonical_posix = canonical.as_posix()
    rc, out, err = _git(canonical, ["worktree", "list", "--porcelain"])
    if rc != 0:
        return {
            "is_git": False,
            "default_branch": "",
            "worktrees": [],
            "by_role": {},
            "summary": {"total": 0, "dirty_worktrees": 0, "behind_main_worktrees": 0},
            "error": (err or "Not a git repository").strip(),
        }

    default_branch = detect_default_branch(canonical)
    raw_entries = _parse_worktree_porcelain(out)
    if not raw_entries:
        return {
            "is_git": True,
            "default_branch": default_branch,
            "worktrees": [],
            "by_role": {},
            "summary": {"total": 0, "dirty_worktrees": 0, "behind_main_worktrees": 0},
            "error": "",
        }

    with ThreadPoolExecutor(max_workers=min(6, len(raw_entries))) as pool:
        inspected = list(pool.map(lambda e: _inspect_single_worktree(e, default_branch, canonical_posix), raw_entries))

    roles = roles or []
    runtime_roles = runtime_roles or {}
    by_role: dict[str, dict[str, Any]] = {}

    def _norm_path(p: str) -> str:
        if not p:
            return ""
        try:
            return Path(p).expanduser().resolve().as_posix().lower()
        except Exception:
            return p.replace("\\", "/").lower().rstrip("/")

    wt_by_path = {_norm_path(w["path"]): w for w in inspected}
    wt_by_branch = {w["branch"]: w for w in inspected if w.get("branch")}
    main_wt = next((w for w in inspected if w["is_main"]), inspected[0] if inspected else None)

    for w in inspected:
        w["matched_roles"] = []

    for r in roles:
        rid = r["role_id"]
        rt = runtime_roles.get(rid, {})
        matched = None
        rt_wt = _norm_path(rt.get("worktree", ""))
        if rt_wt and rt_wt in wt_by_path:
            matched = wt_by_path[rt_wt]
        if matched is None and rt.get("branch") and rt["branch"] in wt_by_branch:
            matched = wt_by_branch[rt["branch"]]
        if matched is None and r.get("branch_hint"):
            hint = r["branch_hint"]
            if hint in wt_by_branch:
                matched = wt_by_branch[hint]
            elif hint.endswith(("/", "-")):
                matched = next((w for w in inspected if w.get("branch", "").startswith(hint)), None)
        if matched is None and r.get("workspace_mode") in ("main_readonly", "main_shared"):
            matched = main_wt
        if matched is not None:
            matched["matched_roles"].append({"role_id": rid, "display_name": r.get("display_name", rid)})
            by_role[rid] = {
                "path": matched["path"],
                "branch": matched["branch"] or "(detached)",
                "head_short": matched["head_short"],
                "dirty_count": matched["dirty_count"],
                "ahead_main": matched["ahead_main"],
                "behind_main": matched["behind_main"],
                "is_main": matched["is_main"],
                "last_commit_subject": matched["last_commit_subject"],
                "error": matched["error"],
            }

    return {
        "is_git": True,
        "default_branch": default_branch,
        "worktrees": inspected,
        "by_role": by_role,
        "summary": {
            "total": len(inspected),
            "dirty_worktrees": sum(1 for w in inspected if w["dirty_count"] > 0),
            "behind_main_worktrees": sum(1 for w in inspected if w["behind_main"] > 0),
        },
        "error": "",
    }
