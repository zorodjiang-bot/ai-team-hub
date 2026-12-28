"""Read local Git paths for the contract impact report."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any


def _git(root: Path, *args: str, missing_ok: bool = False) -> str:
    # A hook may carry the calling repository's index and worktree into this process.
    env = os.environ.copy()
    for name in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(name, None)
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "-c", "core.fsmonitor=false", *args],
            stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"Git {args[0]} failed: {exc}") from exc
    if proc.returncode == 1 and missing_ok:
        return ""
    if proc.returncode:
        error = proc.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(f"Git {args[0]} failed ({proc.returncode}): {error}")
    return proc.stdout.decode("utf-8", errors="surrogateescape")


def _resolve(root: Path, rev: str) -> str:
    return _git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", rev, missing_ok=True).strip()


def _commit(root: Path, ref: str) -> str:
    if (not isinstance(ref, str) or not ref or ref.startswith("-") or ".." in ref
            or ":" in ref or not ref.isprintable() or ref.strip() != ref):
        raise ValueError(f"Invalid Git revision: {ref!r}")
    sha = _resolve(root, f"{ref}^{{commit}}")
    if not sha:
        raise ValueError(f"Unknown Git commit: {ref!r}")
    return sha


def changed_files(
    project_root: str | Path, *, base: str | None = None, head: str | None = None,
) -> dict[str, Any]:
    """Return sorted repository-relative paths from the supplied local worktree.

    With no endpoints, include staged and unstaged changes even if they cancel
    out. An unborn HEAD has base=None. An explicit base compares the final
    worktree to that commit, unless head selects a second commit instead.
    """
    if not project_root:
        raise ValueError("project_root is required")
    root = Path(project_root)
    if base is None:
        if head is not None:
            raise ValueError("head requires base")
        start = _resolve(root, "HEAD^{commit}") or None
        # An unborn HEAD must be symbolic and point to a branch that does not exist yet.
        if start is None and _resolve(root, _git(root, "symbolic-ref", "HEAD").strip()):
            raise ValueError("Git HEAD does not point to a valid commit")
        end = None
        status = _git(root, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all")
        paths = {entry[3:] for entry in status.split("\0") if entry}
    else:
        start = _commit(root, base)
        end = _commit(root, head) if head is not None else None
        endpoints = [start, end] if end else [start]
        diff = _git(root, "diff", "--name-only", "-z", "--no-relative", "--no-renames",
                    "--no-ext-diff", "--no-textconv", *endpoints, "--")
        paths = set(diff.split("\0"))
        if end is None:
            extras = _git(root, "ls-files", "-z", "--others", "--exclude-standard", "--full-name", "--", ":/")
            paths.update(extras.split("\0"))
        paths.discard("")
    return {"changed_paths": sorted(paths), "base": start, "head": end}
