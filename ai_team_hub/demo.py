#!/usr/bin/env python3
"""One-command interactive Demo Sandbox generator for AI Team Hub evaluators & colleagues."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from ai_team_hub import core
from ai_team_hub import tasks as task_engine
from ai_team_hub import team_sync


def create_demo_sandbox(target_dir: str | Path | None = None) -> dict[str, Any]:
    """Create a realistic isolated demo Git repo + 2 worktrees + DAG tasks + contracts + inbox."""
    base = Path(target_dir).expanduser().resolve() if target_dir else (core.HUB_DATA_ROOT / "demo-sandbox")
    repo = base / "acme-saas-demo"
    wt_feat = base / "acme-saas-demo-wt-api"
    repo.mkdir(parents=True, exist_ok=True)

    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Demo Bot",
        "GIT_AUTHOR_EMAIL": "demo@ai-team-hub.local",
        "GIT_COMMITTER_NAME": "Demo Bot",
        "GIT_COMMITTER_EMAIL": "demo@ai-team-hub.local",
    }

    def _git(cwd: Path, *cmd: str) -> None:
        subprocess.run(["git", "-C", str(cwd), *cmd], check=True, capture_output=True, env=git_env)

    if not (repo / ".git").exists():
        _git(repo, "init", "-b", "main")
        (repo / "README.md").write_text("# ACME SaaS Demo (AI Team Hub Sandbox)\n", encoding="utf-8")
        _git(repo, "add", "README.md")
        _git(repo, "commit", "-m", "chore: initial demo repository")

    bundle = core.init_project_team(repo, name="ACME SaaS (Demo)", template="fullstack-app", overwrite=False)
    if (repo / ".ai-team").is_dir():
        st = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True)
        if st.stdout.strip():
            _git(repo, "add", ".ai-team")
            _git(repo, "commit", "-m", "chore(team): onboard demo Team OS roster")

    if not wt_feat.exists():
        _git(repo, "worktree", "add", "-b", "feat/billing-v2", str(wt_feat))
        (wt_feat / "billing_api.py").write_text("# Demo billing endpoint v2\n", encoding="utf-8")
        _git(wt_feat, "add", "billing_api.py")
        _git(wt_feat, "commit", "-m", "feat(billing): scaffold v2 checkout endpoint")
        (wt_feat / "draft_notes.tmp").write_text("uncommitted work in progress\n", encoding="utf-8")

    # Seed realistic 4-dim context telemetry across roles
    core.update_heartbeat(
        repo,
        role_id="tech-director",
        generation=1,
        item_count=120,
        run_count=6,
        status="active",
        branch="main",
        worktree=str(repo),
        summary="统筹 Billing v2 跨端接口契约与发版排期",
    )
    core.update_heartbeat(
        repo,
        role_id="backend-dev",
        generation=2,
        item_count=1780,
        run_count=28,
        compaction_count=1,
        transcript_kb=860,
        status="active",
        branch="feat/billing-v2",
        worktree=str(wt_feat),
        summary="正在实现幂等扣款接口；已触发 1 次压缩，本步收尾建议换班 G3",
    )
    core.update_heartbeat(
        repo,
        role_id="frontend-dev",
        generation=1,
        item_count=420,
        run_count=11,
        status="active",
        branch="main",
        summary="等待后端 Billing v2 契约落地后联调收银台 UI",
    )
    core.update_heartbeat(
        repo,
        role_id="qa-verifier",
        generation=1,
        item_count=260,
        run_count=8,
        status="active",
        branch="main",
        summary="已准备好幂等重试与边界异常自动化回归套件",
    )

    # Seed DAG tasks if empty
    if not task_engine.list_tasks(repo)["tasks"]:
        t1 = task_engine.create_task(
            repo,
            title="完成 Billing v2 幂等扣款 API 与单测",
            owner_role="backend-dev",
            priority="P0",
            description="支持 Idempotency-Key 防重复扣款，并输出 OpenAPI schema",
            created_by="tech-director",
        )
        task_engine.transition_task(repo, t1["id"], action="claim", actor="backend-dev")
        t2 = task_engine.create_task(
            repo,
            title="前端收银台接入 Billing v2 支付态流转",
            owner_role="frontend-dev",
            priority="P0",
            blocked_by=[t1["id"]],
            description="上游 API 完工后自动解锁；覆盖移动端弱网重试提示",
            created_by="tech-director",
        )
        task_engine.create_task(
            repo,
            title="端到端双端并发压测与合入验收",
            owner_role="qa-verifier",
            priority="P1",
            blocked_by=[t2["id"]],
            description="复现断网重放场景，全绿后出具验收回执",
            created_by="tech-director",
        )

    # Seed shared interface contract & git orphan ref snapshot
    if not team_sync.load_contracts(bundle["project_key"]):
        team_sync.upsert_contract(
            repo,
            name="Billing Checkout API",
            owner_role="backend-dev",
            version="v2.0",
            status="agreed",
            summary="POST /api/v2/checkout 必带 Idempotency-Key 头，返回 {order_id, status, retryable}",
            schema_or_path="docs/contracts/billing-v2.yaml",
            consumers=["frontend-dev", "qa-verifier"],
        )

    team_sync.git_sync_snapshot(repo)
    return core.load_project_bundle(repo)
