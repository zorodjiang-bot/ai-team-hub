#!/usr/bin/env python3
"""Multi-developer, multi-machine team synchronization & shared interface contracts.

Two zero-dependency sync transports that NEVER pollute `main` branch or dirty working trees:
1. Git Orphan Ref (`refs/ai-team/sync`): pure Git plumbing (`hash-object`, `mktree`, `commit-tree`, `update-ref`).
2. LAN Peer HTTP Relay (`POST /api/projects/<key>/sync/exchange`): 1-click bidirectional CRDT-lite merge over office LAN.
"""

from __future__ import annotations

import copy
import getpass
import hashlib
import json
import os
import socket
import subprocess
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from ai_team_hub import core
from ai_team_hub import tasks as task_engine

DEFAULT_SYNC_REF = "refs/ai-team/sync"
VALID_CONTRACT_STATUSES = ("draft", "agreed", "deprecated")


def _contracts_path(project_key: str) -> Path:
    return core.runtime_dir(project_key) / "contracts.json"


def _peers_path(project_key: str) -> Path:
    return core.runtime_dir(project_key) / "peers.json"


def local_peer_id(project_root: str | Path | None = None) -> str:
    author = task_engine.current_author(project_root)
    host = socket.gethostname()
    if "@" in author:
        return author
    return f"{author}@{host}"


# ---------------------------------------------------------------------------
# Shared Interface Contracts (cross-role & cross-developer API/data agreements)
# ---------------------------------------------------------------------------

def load_contracts(project_key: str) -> list[dict[str, Any]]:
    p = _contracts_path(project_key)
    if not p.is_file():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    return list(data.get("contracts", []))


def save_contracts(project_key: str, contracts: list[dict[str, Any]]) -> None:
    core.atomic_write_json(
        _contracts_path(project_key),
        {"version": 1, "project_key": project_key, "contracts": contracts, "updated_at": core.utc_now()},
    )


def upsert_contract(
    project_root: str | Path,
    *,
    name: str,
    owner_role: str,
    version: str = "v1",
    summary: str = "",
    schema_or_path: str = "",
    consumers: list[str] | str | None = None,
    status: str = "agreed",
    contract_id: str = "",
) -> dict[str, Any]:
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Contract name is required.")
    clean_owner = str(owner_role or "").strip()
    if not clean_owner:
        raise ValueError("owner_role is required.")
    st_val = str(status or "agreed").strip().lower()
    if st_val not in VALID_CONTRACT_STATUSES:
        st_val = "agreed"
    if isinstance(consumers, str):
        cons_list = [x.strip() for x in consumers.replace("，", ",").split(",") if x.strip()]
    elif isinstance(consumers, list):
        cons_list = [str(x).strip() for x in consumers if str(x).strip()]
    else:
        cons_list = []

    canonical = core.resolve_canonical_root(project_root)
    cfg = core.load_team_config(canonical)
    pkey = cfg["project_key"]
    contracts = load_contracts(pkey)

    existing_idx = None
    cid = str(contract_id or "").strip()
    if cid:
        existing_idx = next((i for i, c in enumerate(contracts) if c["id"].lower() == cid.lower()), None)
    if existing_idx is None:
        existing_idx = next((i for i, c in enumerate(contracts) if c["name"].lower() == clean_name.lower()), None)

    now = core.utc_now()
    if existing_idx is not None:
        cur = copy.deepcopy(contracts[existing_idx])
        cur.update(
            {
                "name": clean_name,
                "owner_role": clean_owner,
                "version": str(version or cur.get("version", "v1")).strip(),
                "summary": str(summary or cur.get("summary", "")).strip(),
                "schema_or_path": str(schema_or_path or cur.get("schema_or_path", "")).strip(),
                "consumers": cons_list or cur.get("consumers", []),
                "status": st_val,
                "author": task_engine.current_author(canonical),
                "rev": int(cur.get("rev", 1)) + 1,
                "updated_at": now,
            }
        )
        contracts[existing_idx] = cur
        saved = cur
    else:
        cid = f"C-{hashlib.sha1(f'{clean_name}|{uuid.uuid4().hex}'.encode()).hexdigest()[:4]}"
        saved = {
            "id": cid,
            "name": clean_name,
            "owner_role": clean_owner,
            "version": str(version or "v1").strip(),
            "summary": str(summary or "").strip(),
            "schema_or_path": str(schema_or_path or "").strip(),
            "consumers": cons_list,
            "status": st_val,
            "author": task_engine.current_author(canonical),
            "rev": 1,
            "created_at": now,
            "updated_at": now,
        }
        contracts.append(saved)

    save_contracts(pkey, contracts)
    core.append_event(
        pkey,
        kind="contract",
        source=clean_owner,
        target=",".join(saved["consumers"]) or "team",
        summary=f"接口契约 {saved['id']}（{saved['name']} {saved['version']} · {saved['status']}）已更新",
    )
    return saved


def delete_contract(project_root: str | Path, contract_id: str) -> bool:
    cfg = core.load_team_config(project_root)
    pkey = cfg["project_key"]
    contracts = load_contracts(pkey)
    before = len(contracts)
    contracts = [c for c in contracts if c["id"].lower() != contract_id.strip().lower()]
    if len(contracts) == before:
        return False
    save_contracts(pkey, contracts)
    return True


# ---------------------------------------------------------------------------
# Peer presence & deterministic LWW-CRDT Sync Bundle Merge
# ---------------------------------------------------------------------------

def load_peers(project_key: str) -> dict[str, dict[str, Any]]:
    p = _peers_path(project_key)
    if not p.is_file():
        return {}
    return json.loads(p.read_text(encoding="utf-8")).get("peers", {})


def save_peers(project_key: str, peers: dict[str, dict[str, Any]]) -> None:
    core.atomic_write_json(
        _peers_path(project_key),
        {"version": 1, "project_key": project_key, "peers": peers, "updated_at": core.utc_now()},
    )


def build_local_sync_bundle(project_root: str | Path) -> dict[str, Any]:
    """Build a portable, path-free sync payload containing DAG tasks, contracts, and peer presence."""
    canonical = core.resolve_canonical_root(project_root)
    cfg = core.load_team_config(canonical)
    pkey = cfg["project_key"]
    st = core.load_runtime_state(pkey)
    t_store = task_engine.load_tasks_store(pkey)
    contracts = load_contracts(pkey)
    peers = load_peers(pkey)

    pid = local_peer_id(canonical)
    active_roles = []
    for r in cfg.get("roles", []):
        rt = st.get("roles", {}).get(r["role_id"], {})
        if rt.get("status") == "active":
            active_roles.append(
                {
                    "role_id": r["role_id"],
                    "display_name": r["display_name"],
                    "generation": rt.get("generation", 1),
                    "branch": rt.get("branch", r.get("branch_hint", "")),
                    "summary": rt.get("summary", ""),
                }
            )
    peers[pid] = {
        "peer_id": pid,
        "author": task_engine.current_author(canonical),
        "updated_at": core.utc_now(),
        "active_roles": active_roles,
    }
    save_peers(pkey, peers)

    return {
        "schema": "ai-team-hub.sync.v1",
        "project_key": pkey,
        "project_name": cfg.get("project_name", canonical.name),
        "exported_at": core.utc_now(),
        "sender_peer": pid,
        "tasks": t_store.get("tasks", []),
        "contracts": contracts,
        "peers": peers,
    }


def _lww_newer(incoming: dict[str, Any], local: dict[str, Any]) -> bool:
    inc_key = (int(incoming.get("rev", 1) or 1), str(incoming.get("updated_at", "")))
    loc_key = (int(local.get("rev", 1) or 1), str(local.get("updated_at", "")))
    return inc_key > loc_key


def merge_sync_bundle(project_root: str | Path, remote_bundle: dict[str, Any]) -> dict[str, Any]:
    """Deterministically CRDT-merge remote tasks, contracts, and peer presence into local state."""
    if not isinstance(remote_bundle, dict) or remote_bundle.get("schema") != "ai-team-hub.sync.v1":
        raise ValueError("Invalid sync bundle schema; expected 'ai-team-hub.sync.v1'.")

    canonical = core.resolve_canonical_root(project_root)
    cfg = core.load_team_config(canonical)
    pkey = cfg["project_key"]

    # 1. Merge tasks (LWW by rev + updated_at, with cycle-safe blocked_by check)
    store = task_engine.load_tasks_store(pkey)
    before_views, _ = task_engine.enrich_tasks(store.get("tasks", []))
    before_eff = {t["id"]: t["effective_status"] for t in before_views}
    by_id = {t["id"]: copy.deepcopy(t) for t in store.get("tasks", [])}

    tasks_added = tasks_updated = 0
    for rt in remote_bundle.get("tasks", []):
        tid = str(rt.get("id", "")).strip()
        if not tid:
            continue
        if tid not in by_id:
            cand = copy.deepcopy(rt)
            deps = [d for d in cand.get("blocked_by", []) if d != tid]
            if task_engine.has_cycle(by_id, tid, deps):
                cand["blocked_by"] = []
            by_id[tid] = cand
            tasks_added += 1
        elif _lww_newer(rt, by_id[tid]):
            cand = copy.deepcopy(rt)
            deps = [d for d in cand.get("blocked_by", []) if d != tid]
            if task_engine.has_cycle(by_id, tid, deps):
                cand["blocked_by"] = by_id[tid].get("blocked_by", [])
            by_id[tid] = cand
            tasks_updated += 1

    store["tasks"] = list(by_id.values())
    task_engine.save_tasks_store(pkey, store)

    # Detect any local tasks newly unlocked by remote completions!
    after_views, _ = task_engine.enrich_tasks(store["tasks"])
    newly_unblocked = []
    for t in after_views:
        if before_eff.get(t["id"]) == "blocked" and t["effective_status"] == "ready":
            newly_unblocked.append(t)
            core.send_inbox_message(
                canonical,
                to_role=t["owner_role"],
                from_role=remote_bundle.get("sender_peer", "team-sync"),
                kind="task_unblocked",
                subject=f"远端同步解锁任务：{t['id']} {t['title']}",
                body=f"同步自 {remote_bundle.get('sender_peer', '队友')} 后，前置依赖已全部完成，{t['id']} 现已就绪。",
            )

    # 2. Merge contracts (LWW by rev + updated_at)
    c_by_id = {c["id"]: copy.deepcopy(c) for c in load_contracts(pkey)}
    contracts_merged = 0
    for rc in remote_bundle.get("contracts", []):
        cid = str(rc.get("id", "")).strip()
        if not cid:
            continue
        if cid not in c_by_id or _lww_newer(rc, c_by_id[cid]):
            c_by_id[cid] = copy.deepcopy(rc)
            contracts_merged += 1
    save_contracts(pkey, list(c_by_id.values()))

    # 3. Merge peer presence
    peers = load_peers(pkey)
    for pid, pinfo in (remote_bundle.get("peers") or {}).items():
        if pid not in peers or str(pinfo.get("updated_at", "")) >= str(peers[pid].get("updated_at", "")):
            peers[pid] = copy.deepcopy(pinfo)
    save_peers(pkey, peers)

    sender = remote_bundle.get("sender_peer", "peer")
    if tasks_added or tasks_updated or contracts_merged:
        core.append_event(
            pkey,
            kind="sync",
            source=sender,
            target="team",
            summary=f"多人协同合并：新增任务 {tasks_added}、更新 {tasks_updated}、契约 {contracts_merged}、解锁 {len(newly_unblocked)}",
        )
    return {
        "ok": True,
        "sender_peer": sender,
        "tasks_added": tasks_added,
        "tasks_updated": tasks_updated,
        "contracts_merged": contracts_merged,
        "newly_unblocked": [t["id"] for t in newly_unblocked],
        "peer_count": len(peers),
    }


# ---------------------------------------------------------------------------
# Transport A: Pure Git Orphan Ref Sync (`refs/ai-team/sync`, ZERO main pollution)
# ---------------------------------------------------------------------------

def _git_plumbing(canonical: Path, args: list[str], *, stdin_text: str | None = None, timeout: float = 10.0) -> tuple[int, str, str]:
    env = dict(os.environ)
    # Ensure commit-tree works even on machines without global git identity
    env.setdefault("GIT_AUTHOR_NAME", getpass.getuser())
    env.setdefault("GIT_AUTHOR_EMAIL", f"{getpass.getuser()}@ai-team-hub.local")
    env.setdefault("GIT_COMMITTER_NAME", env["GIT_AUTHOR_NAME"])
    env.setdefault("GIT_COMMITTER_EMAIL", env["GIT_AUTHOR_EMAIL"])
    # Use raw UTF-8 bytes so Windows never translates LF -> CRLF into git mktree / hash-object
    stdin_bytes = stdin_text.encode("utf-8") if stdin_text is not None else None
    cp = subprocess.run(
        ["git", "-C", str(canonical), *args],
        input=stdin_bytes,
        capture_output=True,
        timeout=timeout,
        env=env,
    )
    return (
        cp.returncode,
        cp.stdout.decode("utf-8", errors="replace"),
        cp.stderr.decode("utf-8", errors="replace"),
    )


def _render_sync_summary_md(bundle: dict[str, Any]) -> str:
    lines = [
        f"# Team OS Shared Sync Snapshot · {bundle.get('project_name')}",
        "",
        f"- Exported At: `{bundle.get('exported_at')}`",
        f"- Sender: `{bundle.get('sender_peer')}`",
        f"- Tasks: `{len(bundle.get('tasks', []))}` | Contracts: `{len(bundle.get('contracts', []))}` | Peers: `{len(bundle.get('peers', {}))}`",
        "",
        "## Tasks",
    ]
    for t in bundle.get("tasks", []):
        lines.append(f"- `{t['id']}` [{t.get('status')}] ({t.get('owner_role')}) {t.get('title')}")
    lines.append("\n## Interface Contracts")
    for c in bundle.get("contracts", []):
        lines.append(f"- `{c['id']}` **{c.get('name')}** `{c.get('version')}` ({c.get('status')}) — {c.get('owner_role')}: {c.get('summary')}")
    return "\n".join(lines) + "\n"


def git_sync_read_ref(project_root: str | Path, *, ref: str = DEFAULT_SYNC_REF) -> dict[str, Any] | None:
    canonical = core.resolve_canonical_root(project_root)
    rc, out, _ = _git_plumbing(canonical, ["show", f"{ref}:bundle.json"])
    if rc != 0 or not out.strip():
        return None
    return json.loads(out)


def git_sync_status(project_root: str | Path, *, ref: str = DEFAULT_SYNC_REF) -> dict[str, Any]:
    canonical = core.resolve_canonical_root(project_root)
    rc, sha, _ = _git_plumbing(canonical, ["rev-parse", "--verify", "--quiet", ref])
    cfg = core.load_team_config(canonical)
    pkey = cfg["project_key"]
    return {
        "ref": ref,
        "has_local_ref": rc == 0,
        "ref_commit": sha.strip()[:10] if rc == 0 else "",
        "local_peer": local_peer_id(canonical),
        "peers": list(load_peers(pkey).values()),
        "contract_count": len(load_contracts(pkey)),
    }


def git_sync_snapshot(
    project_root: str | Path,
    *,
    ref: str = DEFAULT_SYNC_REF,
    extra_parents: list[str] | None = None,
) -> dict[str, Any]:
    """Commit merged sync bundle into an orphan Git ref (`refs/ai-team/sync`) without touching working tree or main."""
    canonical = core.resolve_canonical_root(project_root)
    # First merge any existing local ref state so we never lose unmerged updates
    existing_bundle = git_sync_read_ref(canonical, ref=ref)
    if existing_bundle:
        merge_sync_bundle(canonical, existing_bundle)

    bundle = build_local_sync_bundle(canonical)
    bundle_json = json.dumps(bundle, ensure_ascii=False, indent=2) + "\n"
    summary_md = _render_sync_summary_md(bundle)

    rc1, blob_json, err1 = _git_plumbing(canonical, ["hash-object", "-w", "--stdin"], stdin_text=bundle_json)
    if rc1 != 0:
        raise RuntimeError(f"git hash-object bundle.json failed: {err1}")
    rc2, blob_md, err2 = _git_plumbing(canonical, ["hash-object", "-w", "--stdin"], stdin_text=summary_md)
    if rc2 != 0:
        raise RuntimeError(f"git hash-object SUMMARY.md failed: {err2}")

    tree_spec = (
        f"100644 blob {blob_md.strip()}\tSUMMARY.md\n"
        f"100644 blob {blob_json.strip()}\tbundle.json\n"
    )
    rc3, tree_sha, err3 = _git_plumbing(canonical, ["mktree"], stdin_text=tree_spec)
    if rc3 != 0:
        raise RuntimeError(f"git mktree failed: {err3}")

    parents: list[str] = []
    rc_parent, parent_sha, _ = _git_plumbing(canonical, ["rev-parse", "--verify", "--quiet", ref])
    if rc_parent == 0 and parent_sha.strip():
        parents.append(parent_sha.strip())
    for ep in extra_parents or []:
        clean_ep = ep.strip()
        if clean_ep and clean_ep not in parents:
            parents.append(clean_ep)

    commit_args = ["commit-tree", tree_sha.strip(), "-m", f"team-sync: {bundle['sender_peer']} ({len(bundle['tasks'])} tasks, {len(bundle['contracts'])} contracts)"]
    for psha in parents:
        commit_args.extend(["-p", psha])
    rc4, commit_sha, err4 = _git_plumbing(canonical, commit_args)
    if rc4 != 0:
        raise RuntimeError(f"git commit-tree failed: {err4}")

    rc5, _, err5 = _git_plumbing(canonical, ["update-ref", ref, commit_sha.strip()])
    if rc5 != 0:
        raise RuntimeError(f"git update-ref failed: {err5}")

    return {
        "ok": True,
        "ref": ref,
        "commit": commit_sha.strip(),
        "tasks": len(bundle["tasks"]),
        "contracts": len(bundle["contracts"]),
        "peers": len(bundle["peers"]),
    }


def git_sync_remote(
    project_root: str | Path,
    *,
    remote: str = "origin",
    ref: str = DEFAULT_SYNC_REF,
    push: bool = False,
) -> dict[str, Any]:
    """Fetch remote `refs/ai-team/sync`, CRDT-merge into local runtime, update local ref as a proper fast-forward merge commit, and optionally push ONLY that ref."""
    canonical = core.resolve_canonical_root(project_root)
    temp_ref = "refs/ai-team/remote-fetch"
    rc_f, _, err_f = _git_plumbing(canonical, ["fetch", remote, f"{ref}:{temp_ref}"], timeout=20.0)
    fetched = rc_f == 0
    merge_res = None
    remote_sha = ""
    if fetched:
        rc_rs, out_rs, _ = _git_plumbing(canonical, ["rev-parse", "--verify", "--quiet", temp_ref])
        if rc_rs == 0:
            remote_sha = out_rs.strip()
        remote_bundle = git_sync_read_ref(canonical, ref=temp_ref)
        if remote_bundle:
            merge_res = merge_sync_bundle(canonical, remote_bundle)
        _git_plumbing(canonical, ["update-ref", "-d", temp_ref])

    snap = git_sync_snapshot(canonical, ref=ref, extra_parents=[remote_sha] if remote_sha else None)
    pushed = False
    push_err = ""
    if push:
        rc_p, _, err_p = _git_plumbing(canonical, ["push", remote, f"{ref}:{ref}"], timeout=20.0)
        pushed = rc_p == 0
        if not pushed:
            push_err = err_p.strip()
            raise RuntimeError(f"git push {remote} {ref} failed: {push_err}")

    return {
        "ok": True,
        "remote": remote,
        "ref": ref,
        "fetched_remote": fetched,
        "fetch_note": "" if fetched else (err_f.strip() or "Remote sync ref not created yet"),
        "merge": merge_res,
        "snapshot": snap,
        "pushed": pushed,
    }


# ---------------------------------------------------------------------------
# Transport B: LAN Peer HTTP Bidirectional Sync (zero Git remote required)
# ---------------------------------------------------------------------------

def sync_with_peer_url(project_root: str | Path, peer_base_url: str) -> dict[str, Any]:
    """Perform a single-roundtrip bidirectional CRDT merge with a colleague's running AI Team Hub Web Cockpit."""
    canonical = core.resolve_canonical_root(project_root)
    local_bundle = build_local_sync_bundle(canonical)
    pkey = local_bundle["project_key"]
    base = peer_base_url.rstrip("/")
    endpoint = f"{base}/api/projects/{pkey}/sync/exchange"
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(local_bundle, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    remote_bundle = data.get("bundle")
    local_merge = merge_sync_bundle(canonical, remote_bundle) if remote_bundle else None
    return {
        "ok": True,
        "peer_url": base,
        "peer_merge": data.get("merge"),
        "local_merge": local_merge,
    }
