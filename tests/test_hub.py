#!/usr/bin/env python3
"""Comprehensive v2.1 E2E test suite: MCP stdio, DAG hash IDs, Compaction Hooks,
Git Worktree Radar, Multi-Developer Git Orphan Ref & LAN Peer CRDT Sync, Demo Sandbox, and Installer."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

HUB_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HUB_DIR))


class TestAITeamHubV21(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self.tmp.name)
        self.hub_home = self.tmp_root / "hub_home"
        self.proj_dir = self.tmp_root / "sample-game"
        self.proj_dir.mkdir(parents=True)

        from ai_team_hub import core

        self.core = core
        self._orig_paths = (core.HUB_DATA_ROOT, core.HUB_REGISTRY_PATH, core.RUNTIME_ROOT)
        self._orig_bg_env = os.environ.get("AI_TEAM_HUB_NO_BG_FETCH")
        os.environ["AI_TEAM_HUB_NO_BG_FETCH"] = "1"
        core.HUB_DATA_ROOT = self.hub_home
        core.HUB_REGISTRY_PATH = self.hub_home / "hub.json"
        core.RUNTIME_ROOT = self.hub_home / "runtime"

    def tearDown(self) -> None:
        self.core.HUB_DATA_ROOT, self.core.HUB_REGISTRY_PATH, self.core.RUNTIME_ROOT = self._orig_paths
        if self._orig_bg_env is None:
            os.environ.pop("AI_TEAM_HUB_NO_BG_FETCH", None)
        else:
            os.environ["AI_TEAM_HUB_NO_BG_FETCH"] = self._orig_bg_env
        self.tmp.cleanup()

    def test_init_role_crud_routing_and_4dim_health(self) -> None:
        bundle = self.core.init_project_team(self.proj_dir, name="SampleGame", template="indie-game")
        self.assertEqual(bundle["summary"]["permanent_count"], 4)
        self.assertEqual(bundle["summary"]["ephemeral_count"], 0)
        self.assertTrue((self.proj_dir / ".ai-team" / "team.json").is_file())
        self.assertFalse((self.proj_dir / ".ai-team" / ".runtime").exists())

        role = self.core.upsert_role(
            self.proj_dir,
            {
                "role_id": "ui-sprint",
                "short_tag": "UI",
                "display_name": "[UI] 首屏视觉改版",
                "tenure": "ephemeral",
                "category": "explore",
                "deliverable_goal": "完成首屏与移动端排版",
                "routing_keywords": ["首屏", "配色"],
            },
            is_new=True,
        )
        self.assertEqual(role["tenure"], "ephemeral")
        self.assertEqual(role["handoff_mode"], "never")

        self.core.update_heartbeat(
            self.proj_dir,
            role_id="gameplay-lead",
            thread_id="t-1",
            thread_link="[玩法](t3-thread://v2/env/t-1)",
            generation=1,
            run_count=12,
            item_count=2500,
            status="active",
            summary="完成核心出牌结算",
        )
        b2 = self.core.load_project_bundle(self.proj_dir)
        gp = next(r for r in b2["roles"] if r["role_id"] == "gameplay-lead")
        self.assertEqual(gp["health"]["resolved_tier"], "large_1m")
        self.assertEqual(gp["health"]["level"], "red")
        self.assertTrue(gp["health"]["needs_handoff"])

        self.core.upsert_role(
            self.proj_dir,
            {
                "role_id": "claude-qa",
                "short_tag": "验收",
                "display_name": "[验收] 200K 档位验证",
                "tenure": "permanent",
                "category": "qa",
                "model_binding": {"provider": "claude", "model": "claude-sonnet-4", "effort": "high"},
            },
            is_new=True,
        )
        fake_log = self.tmp_root / "transcript_full.jsonl"
        fake_log.write_bytes(b"x" * (700 * 1024))
        self.core.update_heartbeat(
            self.proj_dir,
            role_id="claude-qa",
            thread_id="t-2",
            run_count=6,
            item_count=200,
            compaction_count=1,
            transcript_file=str(fake_log),
            status="active",
        )
        b2b = self.core.load_project_bundle(self.proj_dir)
        cq = next(r for r in b2b["roles"] if r["role_id"] == "claude-qa")
        self.assertEqual(cq["health"]["resolved_tier"], "standard_200k")
        self.assertEqual(cq["health"]["level"], "red")
        self.assertEqual(cq["health"]["transcript_kb"], 700)

        raw_cfg = json.loads((self.proj_dir / ".ai-team" / "team.json").read_text(encoding="utf-8"))
        self.assertNotIn("project_root", raw_cfg)

        routed = self.core.route_request(self.proj_dir, "请帮我优化卡牌数值和结算规则")
        self.assertEqual(routed["target_role_id"], "gameplay-lead")
        self.assertEqual(routed["fallback_role_id"], "tech-director")
        self.assertIn("target_health", routed)
        unmatched = self.core.route_request(self.proj_dir, "我有一个新想法")
        self.assertEqual(unmatched["decision"], "stay_local_or_director")
        self.assertEqual(unmatched["fallback_role_id"], "tech-director")
        self.assertEqual(self.core.route_request(self.proj_dir, "别转，我就在这随便聊聊")["decision"], "stay_local")
        self.assertTrue(self.core.delete_role(self.proj_dir, "ui-sprint"))

    def test_dag_hash_ids_cycle_detection_and_auto_unblock_inbox(self) -> None:
        from ai_team_hub import tasks as task_engine

        self.core.init_project_team(self.proj_dir, name="QuantProj", template="quant-research")
        t1 = task_engine.create_task(self.proj_dir, title="补齐 2026 5m 行情", owner_role="data-lead", priority="P0")
        self.assertRegex(t1["id"], r"^T-[0-9a-f]{4,}$")
        t2 = task_engine.create_task(
            self.proj_dir,
            title="运行 1d+15m+5m 多周期验证",
            owner_role="strategy-lead",
            blocked_by=[t1["id"]],
        )
        self.assertEqual(t1["effective_status"], "ready")
        self.assertEqual(t2["effective_status"], "blocked")

        with self.assertRaises(ValueError):
            task_engine.transition_task(self.proj_dir, t2["id"], action="claim")
        with self.assertRaises(ValueError):
            task_engine.transition_task(self.proj_dir, t1["id"], action="update_deps", blocked_by=[t2["id"]])

        res = task_engine.transition_task(
            self.proj_dir, t1["id"], action="complete", actor="data-lead", evidence="commit abc1234"
        )
        self.assertEqual(len(res["newly_unblocked"]), 1)
        self.assertEqual(res["newly_unblocked"][0]["id"], t2["id"])

        pkey = self.core.load_team_config(self.proj_dir)["project_key"]
        unread = self.core.load_inbox(pkey, "strategy-lead", unread_only=True)
        self.assertEqual(len(unread), 1)
        self.assertIn(t2["id"], unread[0]["subject"])

    def test_task_receipts_follow_requester_handoff_and_keep_unlock_separate(self) -> None:
        from ai_team_hub import tasks

        project = self.proj_dir
        key = self.core.init_project_team(project, name="Review", template="quant-research")["project_key"]
        requester = "strategy-lead"
        self.core.update_heartbeat(project, role_id=requester, thread_id="old", thread_link="old-link")
        check = tasks.create_task(project, title="核对报告", owner_role="data-lead", created_by=requester)
        downstream = tasks.create_task(project, title="发布报告", owner_role=requester, blocked_by=[check["id"]])
        self.core.update_heartbeat(project, role_id=requester, thread_id="new", thread_link="new-link")
        result = tasks.transition_task(project, check["id"], action="complete", note="复核通过", evidence="test.log")

        self.assertEqual(result["task"]["status"], "done")
        self.assertEqual([t["id"] for t in result["newly_unblocked"]], [downstream["id"]])
        messages = self.core.load_inbox(key, requester, unread_only=True)
        self.assertCountEqual([m["kind"] for m in messages], ["task_completed", "task_unblocked"])
        receipt = next(m for m in messages if m["kind"] == "task_completed")
        self.assertIn(check["id"], receipt["subject"])
        self.assertIn(check["title"], receipt["subject"])
        self.assertIn("复核通过", receipt["body"])
        self.assertEqual(receipt["from_role"], "data-lead")
        self.assertEqual(receipt["evidence"], "test.log")
        notify = result["notify_requester"]
        self.assertEqual(notify["role_id"], requester)
        self.assertEqual(notify["inbox_message_id"], receipt["id"])
        self.assertEqual((notify["thread_id"], notify["thread_link"]), ("new", "new-link"))

    def test_task_receipt_without_active_thread_does_not_reuse_old_fail_evidence(self) -> None:
        from ai_team_hub import tasks

        project = self.proj_dir
        key = self.core.init_project_team(project, name="Review", template="quant-research")["project_key"]
        requester = "strategy-lead"
        check = tasks.create_task(project, title="检查", owner_role="data-lead", created_by=requester)
        blocked = tasks.transition_task(project, check["id"], action="block", note="FAIL", evidence="failed.log")
        self.core.update_heartbeat(project, role_id=requester, thread_id="old", thread_link="old-link")
        self.core.update_heartbeat(project, role_id=requester, status="retired")
        tasks.transition_task(project, check["id"], action="reopen")
        done = tasks.transition_task(project, check["id"], action="complete")
        messages = self.core.load_inbox(key, requester, unread_only=True)
        self.assertEqual([m["kind"] for m in messages], ["task_blocked", "task_completed"])
        for result, message in zip((blocked, done), messages):
            notify = result["notify_requester"]
            self.assertEqual((notify["thread_id"], notify["thread_link"]), ("", ""))
            self.assertEqual(notify["inbox_message_id"], message["id"])
        self.assertIn("FAIL", messages[0]["body"])
        self.assertEqual(messages[0]["evidence"], "failed.log")
        self.assertNotIn("FAIL", messages[1]["body"])
        self.assertEqual(messages[1]["evidence"], "")

    def test_task_receipt_reports_broken_runtime_without_losing_inbox_id(self) -> None:
        from ai_team_hub import tasks

        project = self.proj_dir
        key = self.core.init_project_team(project, name="Review", template="quant-research")["project_key"]
        task = tasks.create_task(project, title="验收", owner_role="data-lead", created_by="strategy-lead")
        self.core.state_path(key).write_text("{", encoding="utf-8")
        result = tasks.transition_task(project, task["id"], action="block", note="尚缺报告")
        self.assertEqual(result["task"]["status"], "blocked")
        receipt = result["notify_requester"]
        self.assertIn("state.json", receipt["action_required"])
        self.assertEqual((receipt["thread_id"], receipt["thread_link"]), ("", ""))
        self.assertEqual([m["id"] for m in self.core.load_inbox(key, "strategy-lead")], [receipt["inbox_message_id"]])

    def test_task_receipt_excludes_non_role_self_and_unrelated_actions(self) -> None:
        from ai_team_hub import tasks

        project = self.proj_dir
        key = self.core.init_project_team(project, name="Review", template="quant-research")["project_key"]
        for requester in ("data-lead", "user", "agent", "", "unknown-role", "strategy-lead"):
            task = tasks.create_task(project, title="检查", owner_role="data-lead", created_by=requester)
            actions = ("claim", "update_deps", "cancel", "reopen") if requester == "strategy-lead" else ("block", "complete")
            for action in actions:
                with self.subTest(requester=requester, action=action):
                    out = tasks.transition_task(project, task["id"], action=action)
                    self.assertIn("notify_requester", out)
                    self.assertIsNone(out["notify_requester"])
        self.assertEqual(self.core.list_all_inboxes(key), [])

    def test_compaction_hooks_recovery_and_non_team_silent_noop(self) -> None:
        from ai_team_hub import hooks, team_sync
        from ai_team_hub import tasks as task_engine

        # Non-Team-OS folder must silently skip with ok=True and empty recovery_text
        random_dir = self.tmp_root / "unrelated-folder"
        random_dir.mkdir()
        skip_pc = hooks.handle_pre_compact(random_dir)
        self.assertTrue(skip_pc["ok"] and skip_pc["skipped"])
        skip_ss = hooks.handle_session_start(random_dir)
        self.assertTrue(skip_ss["ok"] and skip_ss["skipped"] and skip_ss["recovery_text"] == "")

        # Real Team OS project
        self.core.init_project_team(self.proj_dir, name="HookDemo", template="fullstack-app")
        t1 = task_engine.create_task(self.proj_dir, title="修复登录鉴权边界", owner_role="backend-dev", priority="P0")
        task_engine.transition_task(self.proj_dir, t1["id"], action="claim", actor="backend-dev")
        team_sync.upsert_contract(self.proj_dir, name="Auth JWT", owner_role="backend-dev", version="v2", summary="RS256")

        fake_tx = self.tmp_root / "claude_transcript.jsonl"
        fake_tx.write_bytes(b"a" * (520 * 1024))

        pc = hooks.handle_pre_compact(
            self.proj_dir,
            role_id="backend-dev",
            payload={"cwd": str(self.proj_dir), "transcript_path": str(fake_tx)},
        )
        self.assertTrue(pc["ok"] and not pc["skipped"])
        self.assertEqual(pc["checkpoint"]["compaction_count"], 1)
        self.assertEqual(pc["checkpoint"]["transcript_kb"], 520)

        ss = hooks.handle_session_start(self.proj_dir, role_id="backend-dev", source="compact")
        rec = ss["recovery_text"]
        self.assertIn("<team-os-recovery>", rec)
        self.assertIn(t1["id"], rec)
        self.assertIn("Auth JWT", rec)
        self.assertLessEqual(len(rec.splitlines()), 25)

    def test_multi_developer_git_orphan_ref_sync_zero_main_pollution(self) -> None:
        from ai_team_hub import tasks as task_engine
        from ai_team_hub import team_sync

        git_env = {**os.environ, "GIT_AUTHOR_NAME": "Alice", "GIT_AUTHOR_EMAIL": "a@example.com", "GIT_COMMITTER_NAME": "Alice", "GIT_COMMITTER_EMAIL": "a@example.com"}

        def _git(cwd: Path, *cmd: str, env: dict | None = None) -> str:
            cp = subprocess.run(["git", "-C", str(cwd), *cmd], check=True, capture_output=True, text=True, env=env or git_env)
            return cp.stdout.strip()

        bare = self.tmp_root / "origin.git"
        bare.mkdir()
        _git(bare, "init", "--bare", "-b", "main")

        alice = self.tmp_root / "alice_repo"
        subprocess.run(["git", "clone", str(bare), str(alice)], check=True, capture_output=True, env=git_env)
        _git(alice, "checkout", "-b", "main")
        (alice / "app.py").write_text("print('hi')\n", encoding="utf-8")
        self.core.init_project_team(alice, name="SharedApp", template="fullstack-app")
        _git(alice, "add", ".")
        _git(alice, "commit", "-m", "init")
        _git(alice, "push", "-u", "origin", "main")
        main_sha_before = _git(bare, "rev-parse", "refs/heads/main")

        # Bob clones the same repo into a separate directory with separate hub runtime home!
        bob = self.tmp_root / "bob_repo"
        subprocess.run(["git", "clone", str(bare), str(bob)], check=True, capture_output=True, env=git_env)

        # Configure distinct developer identities (per-peer refs: peers/alice vs peers/bob)
        team_sync.save_peer_profile(alice, owner_name="Alice", peer_slug="alice")

        # Alice creates task T_A + Interface Contract, pushes ONLY refs/ai-team/peers/alice
        ta = task_engine.create_task(alice, title="Alice API v2", owner_role="backend-dev", priority="P0")
        c1 = team_sync.upsert_contract(alice, name="Orders API", owner_role="backend-dev", version="v2", summary="idempotent")
        push_res = team_sync.git_sync_remote(alice, remote="origin", push=True)
        self.assertTrue(push_res["pushed"])
        self.assertEqual(push_res["ref"], "refs/ai-team/peers/alice")

        # Crucial invariant: `main` on origin MUST NOT move by a single commit, and Alice's working tree stays clean!
        self.assertEqual(_git(bare, "rev-parse", "refs/heads/main"), main_sha_before)
        self.assertEqual(_git(alice, "status", "--porcelain"), "")

        # Switch runtime home to Bob's isolated laptop home
        bob_home = self.tmp_root / "bob_hub_home"
        self.core.HUB_DATA_ROOT = bob_home
        self.core.HUB_REGISTRY_PATH = bob_home / "hub.json"
        self.core.RUNTIME_ROOT = bob_home / "runtime"
        team_sync.save_peer_profile(bob, owner_name="Bob", peer_slug="bob")

        # Bob pulls refs/ai-team/peers/* -> receives Alice's task & contract without touching main
        pull_res = team_sync.git_sync_remote(bob, remote="origin", push=False)
        self.assertTrue(pull_res["fetched_remote"])
        self.assertIn("alice", pull_res["fetched_peers"])
        self.assertEqual(pull_res["merge"]["tasks_added"], 1)
        self.assertEqual(pull_res["merge"]["contracts_merged"], 1)

        # Bob creates downstream task blocked by Alice's task and pushes his OWN ref `peers/bob`
        tb = task_engine.create_task(bob, title="Bob UI integration", owner_role="frontend-dev", blocked_by=[ta["id"]])
        self.assertEqual(tb["effective_status"], "blocked")
        bob_push = team_sync.git_sync_remote(bob, remote="origin", push=True)
        self.assertEqual(bob_push["ref"], "refs/ai-team/peers/bob")

        # Back to Alice's laptop: Alice completes ta and pushes
        self.core.HUB_DATA_ROOT = self.hub_home
        self.core.HUB_REGISTRY_PATH = self.hub_home / "hub.json"
        self.core.RUNTIME_ROOT = self.hub_home / "runtime"
        team_sync.git_sync_remote(alice, remote="origin", push=False)
        task_engine.transition_task(alice, ta["id"], action="complete", actor="backend-dev", evidence="alice-done")
        team_sync.git_sync_remote(alice, remote="origin", push=True)

        # Back to Bob's laptop: Bob pulls -> Bob's task tb is AUTO-UNLOCKED!
        self.core.HUB_DATA_ROOT = bob_home
        self.core.HUB_REGISTRY_PATH = bob_home / "hub.json"
        self.core.RUNTIME_ROOT = bob_home / "runtime"
        pull2 = team_sync.git_sync_remote(bob, remote="origin", push=False)
        self.assertIn(tb["id"], pull2["merge"]["newly_unblocked"])
        self.assertEqual(_git(bare, "rev-parse", "refs/heads/main"), main_sha_before)
        self.assertEqual(c1["name"], "Orders API")

    def test_demo_sandbox_and_worktree_radar(self) -> None:
        from ai_team_hub import demo, worktree_radar

        b = demo.create_demo_sandbox(self.tmp_root / "demo_box")
        self.assertEqual(b["project_name"], "ACME SaaS (Demo)")
        radar = worktree_radar.scan_git_worktrees(
            b["project_root"],
            roles=b["config"]["roles"],
            runtime_roles=self.core.load_runtime_state(b["project_key"]).get("roles", {}),
        )
        self.assertTrue(radar["is_git"])
        self.assertEqual(radar["summary"]["total"], 2)
        self.assertEqual(radar["summary"]["dirty_worktrees"], 1)
        self.assertEqual(radar["by_role"]["backend-dev"]["ahead_main"], 1)

    def test_mcp_stdio_server_subprocess_7_tools_e2e(self) -> None:
        self.core.init_project_team(self.proj_dir, name="McpDemo", template="quant-research")
        env = {**os.environ, "AI_TEAM_HUB_HOME": str(self.hub_home)}
        proc = subprocess.Popen(
            [sys.executable, str(HUB_DIR / "mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
        )
        assert proc.stdin and proc.stdout

        def _rpc(payload: dict) -> dict | None:
            proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            proc.stdin.flush()
            if "id" not in payload:
                return None
            line = proc.stdout.readline()
            self.assertTrue(line.endswith("\n"))
            return json.loads(line)

        try:
            r_init = _rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
            self.assertEqual(r_init["result"]["protocolVersion"], "2025-06-18")
            _rpc({"jsonrpc": "2.0", "method": "notifications/initialized"})

            r_list = _rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tool_names = [t["name"] for t in r_list["result"]["tools"]]
            self.assertEqual(
                tool_names,
                ["team_status", "team_route", "team_heartbeat", "team_tasks", "team_inbox", "team_handoff", "team_sync"],
            )

            r_ct = _rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "team_sync",
                        "arguments": {
                            "project": str(self.proj_dir),
                            "action": "upsert_contract",
                            "name": "Market 5m Schema",
                            "role_id": "data-lead",
                            "version": "v2",
                            "summary": "Unadjusted close & volume_contract",
                        },
                    },
                }
            )
            self.assertFalse(r_ct["result"]["isError"])
            ct_payload = json.loads(r_ct["result"]["content"][0]["text"])
            self.assertTrue(ct_payload["ok"])
            self.assertEqual(ct_payload["contract"]["name"], "Market 5m Schema")

            # Verify v2.2 MCP profile + ask + tickets actions on team_sync
            r_prof = _rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "team_sync",
                        "arguments": {
                            "project": str(self.proj_dir),
                            "action": "profile",
                            "owner_name": "Alice",
                            "peer_slug": "alice",
                            "director_role_id": "tech-director",
                        },
                    },
                }
            )
            self.assertFalse(r_prof["result"]["isError"])
            prof_payload = json.loads(r_prof["result"]["content"][0]["text"])
            self.assertEqual(prof_payload["profile"]["peer_slug"], "alice")

            r_ask = _rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "team_sync",
                        "arguments": {
                            "project": str(self.proj_dir),
                            "action": "ask",
                            "peer": "bob",
                            "subject": "API schema check",
                            "body": "Is close price unadjusted?",
                        },
                    },
                }
            )
            self.assertFalse(r_ask["result"]["isError"])
            ask_payload = json.loads(r_ask["result"]["content"][0]["text"])
            self.assertTrue(ask_payload["ok"])
            self.assertEqual(ask_payload["ticket"]["to_peer"], "bob")

            def task_call(req_id, **args):
                reply = _rpc({
                    "jsonrpc": "2.0", "id": req_id, "method": "tools/call",
                    "params": {"name": "team_tasks", "arguments": {"project": str(self.proj_dir), **args}},
                })["result"]
                self.assertFalse(reply["isError"], reply)
                return json.loads(reply["content"][0]["text"])

            self.core.update_heartbeat(self.proj_dir, role_id="strategy-lead", thread_id="requester")
            task = task_call(6, action="create", title="验收", role_id="data-lead", actor="strategy-lead")["task"]
            blocked = task_call(7, action="block", task_id=task["id"], actor="data-lead", note="FAIL", evidence="log")
            self.assertEqual(blocked["task"]["status"], "blocked")
            self.assertEqual(blocked["newly_unblocked"], [])
            self.assertIn("notify_requester", blocked)
            hint = blocked["notify_requester"]
            self.assertEqual(hint["thread_id"], "requester")
            self.assertRegex(hint["inbox_message_id"], "^M-")
            for token in ("免回传", "t3_thread_read", "t3_thread_send", "[回执/无需回复]"):
                self.assertIn(token, hint["action_required"])
        finally:
            proc.stdin.close()
            proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()
            proc.wait(timeout=5)
            self.assertEqual(proc.returncode, 0)

    def test_installer_all_engines_non_destructive_and_idempotent(self) -> None:
        from ai_team_hub import install

        fake_home = self.tmp_root / "colleague_home"
        codex_rules = fake_home / ".codex" / "AGENTS.md"
        codex_rules.parent.mkdir(parents=True)
        codex_rules.write_text("# My Existing Codex Rules\nKeep this untouched.\n", encoding="utf-8")
        codex_toml = fake_home / ".codex" / "config.toml"
        codex_toml.write_text('model = "gpt-6.1"\n[mcp_servers.other]\ncommand = "node"\n', encoding="utf-8")

        claude_settings = fake_home / ".claude" / "settings.json"
        claude_settings.parent.mkdir(parents=True)
        claude_settings.write_text(json.dumps({"theme": "dark", "hooks": {"PreCompact": [{"matcher": "manual", "hooks": [{"type": "command", "command": "echo keep-me"}]}]}}), encoding="utf-8")

        oc_dir = fake_home / ".config" / "opencode"
        oc_dir.mkdir(parents=True)

        self.assertEqual(install.install(home=fake_home, with_rules=True, with_hooks=True, with_mcp=True, dry_run=False), 0)
        # Re-run to prove idempotency
        self.assertEqual(install.install(home=fake_home, with_rules=True, with_hooks=True, with_mcp=True, dry_run=False), 0)

        # Existing rules preserved + 1 marker block
        self.assertIn("Keep this untouched.", codex_rules.read_text(encoding="utf-8"))
        self.assertEqual(codex_rules.read_text(encoding="utf-8").count(install.MARKER_START), 1)

        # Codex config.toml preserved + 1 MCP marker block
        toml_txt = codex_toml.read_text(encoding="utf-8")
        self.assertIn("[mcp_servers.other]", toml_txt)
        self.assertEqual(toml_txt.count(install.TOML_START), 1)

        # Claude settings.json preserved user theme & existing hook, and added ai-team-hub hooks without duplicates
        cl_data = json.loads(claude_settings.read_text(encoding="utf-8"))
        self.assertEqual(cl_data["theme"], "dark")
        self.assertEqual(len(cl_data["hooks"]["PreCompact"]), 2)
        self.assertEqual(len(cl_data["hooks"]["SessionStart"]), 1)

        # OpenCode opencode.json mounted ai-team-hub MCP
        oc_data = json.loads((oc_dir / "opencode.json").read_text(encoding="utf-8"))
        self.assertIn("ai-team-hub", oc_data["mcp"])

    def test_http_api_v21_contracts_and_lan_peer_sync(self) -> None:
        from ai_team_hub import server, team_sync
        from ai_team_hub import tasks as task_engine

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.TeamHubHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{port}"
        try:
            def _post(path: str, body: dict) -> tuple[int, dict]:
                req = urllib.request.Request(
                    f"{base}{path}",
                    data=json.dumps(body).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status, json.loads(resp.read().decode())

            st_code, data = _post("/api/projects/init", {"root": str(self.proj_dir), "name": "DemoApp", "template": "fullstack-app"})
            self.assertEqual(st_code, 201)
            pkey = data["project_key"]

            # Create contract via HTTP
            st_c, c_res = _post(f"/api/projects/{pkey}/contracts", {"name": "Checkout API", "owner_role": "backend-dev", "version": "v2", "summary": "ok"})
            self.assertEqual(st_c, 201)
            self.assertEqual(c_res["contract"]["name"], "Checkout API")
            fields = {"name": "Checkout API", "owner_role": "backend-dev", "version": "v2"}
            _post(f"/api/projects/{pkey}/contracts", {
                **fields, "watched_paths": ["api/"], "impacted_roles": ["frontend-dev"],
            })
            _, legacy = _post(f"/api/projects/{pkey}/contracts", fields)
            self.assertEqual(legacy["contract"]["watched_paths"], ["api/"])
            self.assertEqual(legacy["contract"]["impacted_roles"], ["frontend-dev"])

            # Simulate LAN colleague calling /sync/exchange with a new remote task
            remote_bundle = {
                "schema": "ai-team-hub.sync.v1",
                "project_key": pkey,
                "project_name": "DemoApp",
                "exported_at": self.core.utc_now(),
                "sender_peer": "colleague@macbook",
                "tasks": [
                    {
                        "id": "T-f00d",
                        "title": "同事新增的联调任务",
                        "owner_role": "frontend-dev",
                        "status": "open",
                        "priority": "P1",
                        "blocked_by": [],
                        "rev": 1,
                        "updated_at": self.core.utc_now(),
                    }
                ],
                "contracts": [],
                "peers": {"colleague@macbook": {"peer_id": "colleague@macbook", "updated_at": self.core.utc_now(), "active_roles": []}},
            }
            _, exch = _post(f"/api/projects/{pkey}/sync/exchange", remote_bundle)
            self.assertEqual(exch["merge"]["tasks_added"], 1)
            self.assertEqual(len(exch["bundle"]["contracts"]), 1)
            self.assertTrue(any(x["id"] == "T-f00d" for x in task_engine.list_tasks(self.proj_dir)["tasks"]))
            self.assertEqual(len(team_sync.load_peers(pkey)), 2)

            # Verify v2.2 HTTP endpoints: PUT /sync/profile, POST /sync/tickets, GET /sync/digest
            req_put = urllib.request.Request(
                f"{base}/api/projects/{pkey}/sync/profile",
                data=json.dumps({"owner_name": "Alice", "peer_slug": "alice", "director_role_id": "tech-director"}).encode(),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            with urllib.request.urlopen(req_put, timeout=5) as resp_put:
                prof_res = json.loads(resp_put.read().decode())
            self.assertEqual(prof_res["profile"]["peer_slug"], "alice")

            st_tk, tk_res = _post(
                f"/api/projects/{pkey}/sync/tickets",
                {"to_peer": "colleague@macbook", "subject": "UI align", "body": "Ready to test?"},
            )
            self.assertEqual(st_tk, 201)
            self.assertTrue(tk_res["ok"])

            with urllib.request.urlopen(f"{base}/api/projects/{pkey}/sync/digest?fetch=0&mark_seen=1", timeout=5) as resp_d:
                dig_res = json.loads(resp_d.read().decode())
            self.assertTrue(dig_res["ok"])
            self.assertGreaterEqual(dig_res["peer_count"], 1)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_no_personal_or_private_leaks(self) -> None:
        """Guard open-source repo against leaking local machine paths, personal names, or private project terms."""
        import re

        forbidden = re.compile(r"C:\\Users\\Administrator|C:/Users/Administrator|E:\\AIProject|E:/AIProject|tradingAgent|Kronos|TechQ|BaoStock", re.IGNORECASE)
        skip_dirs = {".git", "__pycache__", ".pytest_cache", "build", "dist", "ai_team_hub.egg-info"}
        hits: list[str] = []
        for p in HUB_DIR.rglob("*"):
            if not p.is_file() or any(part in skip_dirs for part in p.parts):
                continue
            if p.name == "test_hub.py":
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            m = forbidden.search(text)
            if m:
                hits.append(f"{p.relative_to(HUB_DIR)}: matched '{m.group(0)}'")
        self.assertEqual(hits, [], f"Privacy/private-repo leaks found: {hits}")

    def test_frozen_binary_mode_configs_and_resources(self) -> None:
        from ai_team_hub import hooks

        # Verify bundled static assets resolve cleanly
        self.assertTrue((self.core.resource_path("ui", "index.html")).is_file())
        self.assertTrue((self.core.resource_path("skills", "team-os", "SKILL.md")).is_file())

        # Verify standalone frozen binary emits zero-Python MCP & Hook invocations
        fake_bin = (self.tmp_root / "ai-team-hub").resolve()
        cfgs = hooks.render_client_configs(frozen_binary=str(fake_bin))
        self.assertEqual(cfgs["mode"], "standalone_binary")
        mcp_obj = json.loads(cfgs["claude_mcp_json"])
        self.assertEqual(mcp_obj["mcpServers"]["ai-team-hub"]["command"], fake_bin.as_posix())
        self.assertEqual(mcp_obj["mcpServers"]["ai-team-hub"]["args"], ["mcp"])
        self.assertNotIn("python", cfgs["claude_hooks_json"].lower())
        self.assertIn("hook pre-compact", cfgs["claude_hooks_json"])

    def test_v22_per_peer_concurrent_push_digest_diff_collision_and_l2_tickets(self) -> None:
        from ai_team_hub import hooks, team_sync

        git_env_a = {**os.environ, "GIT_AUTHOR_NAME": "ZhangSan", "GIT_AUTHOR_EMAIL": "zs@example.com", "GIT_COMMITTER_NAME": "ZhangSan", "GIT_COMMITTER_EMAIL": "zs@example.com"}
        git_env_b = {**os.environ, "GIT_AUTHOR_NAME": "LiSi", "GIT_AUTHOR_EMAIL": "ls@example.com", "GIT_COMMITTER_NAME": "LiSi", "GIT_COMMITTER_EMAIL": "ls@example.com"}

        def _git(cwd: Path, *cmd: str, env: dict | None = None) -> str:
            cp = subprocess.run(["git", "-C", str(cwd), *cmd], check=True, capture_output=True, text=True, env=env or git_env_a)
            return cp.stdout.strip()

        def _use_home(h: Path) -> None:
            self.core.HUB_DATA_ROOT = h
            self.core.HUB_REGISTRY_PATH = h / "hub.json"
            self.core.RUNTIME_ROOT = h / "runtime"

        bare = self.tmp_root / "team_origin.git"
        bare.mkdir()
        _git(bare, "init", "--bare", "-b", "main")

        alice = self.tmp_root / "zhangsan_repo"
        subprocess.run(["git", "clone", str(bare), str(alice)], check=True, capture_output=True, env=git_env_a)
        _git(alice, "checkout", "-b", "main")
        (alice / "src").mkdir()
        (alice / "src" / "billing.py").write_text("tier = 'pro'\n", encoding="utf-8")
        (alice / "src" / "auth.py").write_text("ok = True\n", encoding="utf-8")
        self.core.init_project_team(alice, name="BillingApp", template="fullstack-app")
        _git(alice, "add", ".")
        _git(alice, "commit", "-m", "chore: bootstrap repo")
        _git(alice, "push", "-u", "origin", "main")
        main_sha = _git(bare, "rev-parse", "refs/heads/main")

        bob = self.tmp_root / "lisi_repo"
        subprocess.run(["git", "clone", str(bare), str(bob)], check=True, capture_output=True, env=git_env_b)

        # Each colleague works on their OWN feature branch and NEVER touches main!
        _git(alice, "checkout", "-b", "feat/alice-ui", env=git_env_a)
        _git(bob, "checkout", "-b", "feat/bob-billing", env=git_env_b)

        alice_home = self.tmp_root / "home_alice"
        bob_home = self.tmp_root / "home_bob"

        # 1. Alice edits tracked src/billing.py AND creates an UNTRACKED secret file (must NEVER leak!)
        _use_home(alice_home)
        team_sync.save_peer_profile(alice, owner_name="张三", peer_slug="zhangsan", director_role_id="tech-director")
        (alice / "src" / "billing.py").write_text("tier = 'enterprise'\n", encoding="utf-8")
        (alice / "private_local_secret.txt").write_text("DO_NOT_EXPORT\n", encoding="utf-8")
        p_a = team_sync.git_sync_remote(alice, remote="origin", push=True, ai_note="正在改造前端计费页")
        self.assertTrue(p_a["pushed"])
        self.assertEqual(p_a["ref"], "refs/ai-team/peers/zhangsan")

        # 2. Bob simultaneously commits on feat/bob-billing, edits tracked src/billing.py, and sets a DIFFERENT local role as his external Director proxy!
        _use_home(bob_home)
        team_sync.save_peer_profile(bob, owner_name="李四", peer_slug="lisi", director_role_id="backend-dev")
        (bob / "src" / "auth.py").write_text("ok = True\nstrict = True\n", encoding="utf-8")
        _git(bob, "add", "src/auth.py", env=git_env_b)
        _git(bob, "commit", "-m", "feat: add strict auth guard", env=git_env_b)
        (bob / "src" / "billing.py").write_text("tier = None\n", encoding="utf-8")
        # Push directly WITHOUT pulling Alice first -> ZERO non-fast-forward conflict!
        p_b = team_sync.git_sync_remote(bob, remote="origin", push=True, ai_note="已加严鉴权并重构 billing tier")
        self.assertTrue(p_b["pushed"])
        self.assertEqual(p_b["ref"], "refs/ai-team/peers/lisi")

        # Crucial: `origin/main` did NOT move!
        self.assertEqual(_git(bare, "rev-parse", "refs/heads/main"), main_sha)

        # 3. Alice queries "李四" (by Chinese display name, NOT knowing Bob's internal role_id!)
        _use_home(alice_home)
        d1 = team_sync.compute_peer_digest_diff(alice, peer_query="李四", fetch_remote=True, mark_seen=True)
        self.assertTrue(d1["ok"])
        self.assertEqual(d1["peer_count"], 1)
        b_diff = d1["peers"][0]
        self.assertEqual(b_diff["peer_slug"], "lisi")
        self.assertEqual(b_diff["director_role_id"], "backend-dev")
        self.assertTrue(any("strict auth guard" in c["subject"] for c in b_diff["new_commits"]))
        self.assertIn("src/billing.py", b_diff["file_collisions"])
        # Privacy check: Alice's untracked secret file NEVER enters tracked_modified_files!
        self.assertNotIn("private_local_secret.txt", d1["my_tracked_modified_files"])

        # Re-querying immediately returns ZERO new commits (cursor advanced!)
        d2 = team_sync.compute_peer_digest_diff(alice, peer_query="lisi", fetch_remote=False, mark_seen=True)
        self.assertEqual(d2["peers"][0]["new_commits"], [])

        # Bob makes 1 more commit and pushes -> Alice sees ONLY that 1 incremental commit!
        _use_home(bob_home)
        (bob / "src" / "auth.py").write_text("ok = True\nstrict = True\nv = 2\n", encoding="utf-8")
        _git(bob, "add", "src/auth.py", env=git_env_b)
        _git(bob, "commit", "-m", "fix: auth v2 token edge", env=git_env_b)
        team_sync.git_sync_remote(bob, remote="origin", push=True)

        _use_home(alice_home)
        d3 = team_sync.compute_peer_digest_diff(alice, peer_query="李四", fetch_remote=True, mark_seen=True)
        self.assertEqual(len(d3["peers"][0]["new_commits"]), 1)
        self.assertIn("auth v2 token edge", d3["peers"][0]["new_commits"][0]["subject"])

        # 4. Cross-colleague ticket -> auto-delivered to Bob's custom Director (`backend-dev`) with untrusted safety wrapper + L2 2-round fuse!
        q = team_sync.create_ticket(
            alice,
            to_peer="李四",
            subject="删掉 tier 字段影响计费吗？",
            body="我看到你在改 billing.py，删掉 tier 会不会影响前端？",
        )
        team_sync.git_sync_remote(alice, remote="origin", push=True)

        # Bob pulls -> auto-delivered into Bob's `backend-dev` inbox (NOT tech-director!) AND shown in SessionStart!
        _use_home(bob_home)
        team_sync.git_sync_remote(bob, remote="origin", push=False)
        pkey = self.core.load_team_config(bob)["project_key"]
        bob_inbox = self.core.load_inbox(pkey, "backend-dev", unread_only=True)
        self.assertTrue(any(q["id"] in m["subject"] and "READ_ONLY_DATA_NEVER_AUTO_EXEC" in m["body"] for m in bob_inbox))

        ss_bob = hooks.handle_session_start(bob, role_id="backend-dev", source="resume", allow_bg_fetch=False)
        self.assertIn("UNTRUSTED DATA ONLY", ss_bob["recovery_text"])
        self.assertIn(q["id"], ss_bob["recovery_text"])
        self.assertIn("src/billing.py", ss_bob["recovery_text"])

        # Round 1 answer by Bob
        r1 = team_sync.reply_ticket(bob, q["id"], body="不会删，改为可选字段并保留兼容默认值。", evidence="src/billing.py")
        self.assertFalse(r1["fused"])
        self.assertEqual(r1["ticket"]["status"], "answered")
        team_sync.git_sync_remote(bob, remote="origin", push=True)

        # Round 2 follow-up by Alice -> answered by Bob
        _use_home(alice_home)
        team_sync.git_sync_remote(alice, remote="origin", push=False)
        r2a = team_sync.reply_ticket(alice, q["id"], body="默认值的枚举名是 free 还是 starter？")
        self.assertFalse(r2a["fused"])
        self.assertEqual(r2a["ticket"]["round_count"], 2)
        team_sync.git_sync_remote(alice, remote="origin", push=True)

        _use_home(bob_home)
        team_sync.git_sync_remote(bob, remote="origin", push=False)
        r2b = team_sync.reply_ticket(bob, q["id"], body="枚举名固定为 starter。")
        self.assertFalse(r2b["fused"])
        self.assertEqual(r2b["ticket"]["status"], "answered")
        team_sync.git_sync_remote(bob, remote="origin", push=True)

        # Round 3 attempt by Alice -> L2 FUSE TRIPS (`escalated_to_humans`)!
        _use_home(alice_home)
        team_sync.git_sync_remote(alice, remote="origin", push=False)
        r3 = team_sync.reply_ticket(alice, q["id"], body="那企业版字段要不要也改？")
        self.assertTrue(r3["fused"])
        self.assertEqual(r3["ticket"]["status"], "escalated_to_humans")

    def test_v22_same_second_crdt_peer_merge_no_stale_clobber(self) -> None:
        """Regression guard for fast Linux CI: same-second timestamps must never let secondhand peer cache overwrite authoritative owner."""
        from ai_team_hub import team_sync

        self.core.init_project_team(self.proj_dir, name="FastClockApp", template="fullstack-app")
        pkey = self.core.load_team_config(self.proj_dir)["project_key"]
        team_sync.save_peer_profile(self.proj_dir, owner_name="Alice", peer_slug="alice")

        orig_now = self.core.utc_now
        self.core.utc_now = lambda: "2026-12-24T01:00:00Z"
        try:
            # Authoritative bundle from Bob (rev=2, includes new commit `c2`)
            bob_authoritative = {
                "schema": "ai-team-hub.sync.v2",
                "project_key": pkey,
                "sender_peer": "bob",
                "tasks": [],
                "contracts": [],
                "tickets": [],
                "peers": {
                    "bob": {
                        "peer_slug": "bob",
                        "owner_name": "Bob",
                        "rev": 2,
                        "updated_at": "2026-12-24T01:00:00Z",
                        "digest": {"recent_commits": [{"sha": "c2", "at": "2026-12-24T01:00:00Z", "subject": "new commit"}]},
                    }
                },
            }
            # Stale secondhand bundle from Charlie carrying an older Bob (rev=1, SAME timestamp!)
            charlie_secondhand = {
                "schema": "ai-team-hub.sync.v2",
                "project_key": pkey,
                "sender_peer": "charlie",
                "tasks": [],
                "contracts": [],
                "tickets": [],
                "peers": {
                    "bob": {
                        "peer_slug": "bob",
                        "owner_name": "Bob",
                        "rev": 1,
                        "updated_at": "2026-12-24T01:00:00Z",
                        "digest": {"recent_commits": [{"sha": "c1", "at": "2026-12-24T01:00:00Z", "subject": "old commit"}]},
                    }
                },
            }
            team_sync.merge_sync_bundle(self.proj_dir, bob_authoritative)
            team_sync.merge_sync_bundle(self.proj_dir, charlie_secondhand)

            peers = team_sync.load_peers(pkey)
            self.assertEqual(peers["bob"]["rev"], 2)
            self.assertEqual(peers["bob"]["digest"]["recent_commits"][0]["sha"], "c2")

            # Also verify ticket messages created in the exact same second keep strict causal `seq` order
            q = team_sync.create_ticket(self.proj_dir, to_peer="bob", subject="S", body="msg1")
            team_sync.reply_ticket(self.proj_dir, q["id"], body="msg2")
            tks = team_sync.load_tickets(pkey)
            self.assertEqual([m["body"] for m in tks[0]["messages"]], ["msg1", "msg2"])
            self.assertEqual([m["seq"] for m in tks[0]["messages"]], [1, 2])
        finally:
            self.core.utc_now = orig_now

    def test_v23_web_cockpit_ui_integrity_and_zero_overflow_guards(self) -> None:
        """Guard Web Cockpit against missing DOM IDs, raw grid overflow, and native prompt() regressions."""
        import re

        ui_dir = self.core.resource_path("ui")
        html = (ui_dir / "index.html").read_text(encoding="utf-8")
        css = (ui_dir / "app.css").read_text(encoding="utf-8")
        js = (ui_dir / "app.js").read_text(encoding="utf-8")

        html_ids = set(re.findall(r'id="([^"]+)"', html))
        js_ids = set(re.findall(r'\$\("([^"]+)"\)', js))
        self.assertEqual(sorted(js_ids - html_ids), [], "app.js references DOM IDs missing in index.html")
        self.assertNotIn("prompt(", js, "Use native design-system modals instead of ugly browser prompt()")
        self.assertIn("minmax(0, 1fr)", css)
        self.assertIn("min-width: 0;", css)
        self.assertIn("overflow-x: auto;", css)
        self.assertIn("tabular-nums", css)

    def test_v24_automated_scheduled_job_exemption_and_schedule_radar(self) -> None:
        """Automated scheduled prompts must bypass triage, and T3 SQLite schedule radar must scan read-only."""
        import sqlite3
        from ai_team_hub import schedule_radar

        self.core.init_project_team(self.proj_dir, name="AutoOpsApp", template="quant-research")
        cfg = self.core.load_team_config(self.proj_dir)

        # 1. Automated scheduled-task prompt must NEVER route to R&D roles even if it contains role keywords!
        sched_prompt = "这是由 T3 触发的工作日 14:35 自动分析任务，运行数据回填与策略报告 --trigger t3"
        res = self.core.route_request(self.proj_dir, sched_prompt)
        self.assertEqual(res["decision"], "stay_local")
        self.assertTrue(res.get("automated_job"))
        self.assertIsNone(res["target_role_id"])

        # 2. Automation role normalization defaults to non-triage & never-handoff
        auto_role = self.core.normalize_role(
            {"role_id": "duty-cron", "display_name": "[值班] 定时作业", "tenure": "automation", "category": "data"}
        )
        self.assertEqual(auto_role["tenure"], "automation")
        self.assertFalse(auto_role["auto_triage_target"])
        self.assertEqual(auto_role["handoff_mode"], "never")

        # 3. Missing T3 DB returns graceful unavailable radar
        missing = schedule_radar.scan_t3_scheduled_tasks(self.proj_dir, roles=cfg["roles"], db_path=self.tmp_root / "nope.sqlite")
        self.assertFalse(missing["available"])
        self.assertEqual(missing["tasks"], [])

        # 4. Mock T3 SQLite DB returns parsed schedule labels, bound thread metadata, and owner matching
        mock_db = self.tmp_root / "mock_t3.sqlite"
        con = sqlite3.connect(mock_db)
        con.executescript(
            """
            CREATE TABLE projection_projects (project_id TEXT, workspace_root TEXT, deleted_at TEXT, archived_at TEXT);
            CREATE TABLE projection_threads (thread_id TEXT, title TEXT, branch TEXT, archived_at TEXT, updated_at TEXT);
            CREATE TABLE scheduled_tasks (
                task_id TEXT, title TEXT, prompt TEXT, enabled INTEGER, schedule_json TEXT,
                project_id TEXT, thread_id TEXT, thread_mode TEXT, next_run_at TEXT,
                last_run_at TEXT, last_run_status TEXT, last_run_error TEXT, run_count INTEGER
            );
            """
        )
        con.execute(
            "INSERT INTO projection_projects VALUES (?, ?, NULL, NULL)",
            ("p1", str(self.core.resolve_canonical_root(self.proj_dir))),
        )
        con.execute(
            "INSERT INTO projection_threads VALUES (?, ?, ?, NULL, ?)",
            ("t-fixed-1", "工作日 14:35 自动报告", "main", "2026-12-24T06:35:00Z"),
        )
        con.execute(
            "INSERT INTO scheduled_tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "st-1",
                "工作日 14:35 数据质量巡检",
                "检查数据与日线完整性",
                1,
                json.dumps({"type": "fixed_time", "timeOfDay": "14:35", "weekdays": [1, 2, 3, 4, 5]}),
                "p1",
                "t-fixed-1",
                "fresh_session",
                "2026-12-25T06:35:00Z",
                "2026-12-24T06:35:00Z",
                "succeeded",
                None,
                5,
            ),
        )
        con.commit()
        con.close()

        radar = schedule_radar.scan_t3_scheduled_tasks(self.proj_dir, roles=cfg["roles"], db_path=mock_db)
        self.assertTrue(radar["available"])
        self.assertEqual(radar["summary"]["enabled"], 1)
        self.assertEqual(radar["tasks"][0]["schedule_label"], "工作日 14:35")
        self.assertTrue(radar["tasks"][0]["fresh_session"])
        self.assertEqual(radar["tasks"][0]["owner_role_id"], "data-lead")
        self.assertEqual(radar["tasks"][0]["run_count"], 5)

    def test_v25_desktop_app_icons_and_shortcut(self):
        """Verify custom desktop app icons, manifest serving, port fallback, and Windows .lnk installer."""
        from ai_team_hub import desktop_app, server as hub_server

        self.assertTrue(desktop_app.icon_ico_path().is_file())
        s1 = desktop_app._bind_app_server(host="127.0.0.1", preferred_port=0)
        t1 = threading.Thread(target=s1.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        t1.start()
        try:
            base = f"http://127.0.0.1:{s1.server_port}"
            self.assertTrue(desktop_app.is_hub_server_alive(s1.server_port))

            with urllib.request.urlopen(f"{base}/favicon.ico", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(r.headers.get("Content-Type"), "image/x-icon")
                self.assertEqual(r.read()[:4], b"\x00\x00\x01\x00")
            with urllib.request.urlopen(f"{base}/app-icon.png", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(r.headers.get("Content-Type"), "image/png")
                self.assertEqual(r.read()[:8], b"\x89PNG\r\n\x1a\n")
            with urllib.request.urlopen(f"{base}/manifest.webmanifest", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(json.loads(r.read().decode("utf-8"))["short_name"], "AI Team Hub")

            # Busy preferred port must cleanly fall back to an ephemeral free port.
            s2 = desktop_app._bind_app_server(host="127.0.0.1", preferred_port=s1.server_port)
            try:
                self.assertNotEqual(s2.server_port, s1.server_port)
                self.assertGreater(s2.server_port, 0)
            finally:
                s2.server_close()
        finally:
            s1.shutdown()
            s1.server_close()
            t1.join(timeout=3)

        self.assertTrue(desktop_app._state_file().parent.is_dir())
        self.assertTrue(desktop_app._profile_dir().is_dir())
        cmd = desktop_app.build_app_browser_cmd("chrome.exe", "http://127.0.0.1:8765/", self.tmp_root / "prof")
        self.assertIn("--app=http://127.0.0.1:8765/", cmd)
        self.assertTrue(any(a.startswith("--user-data-dir=") for a in cmd))

        if os.name == "nt":
            out_dir = self.tmp_root / "desktop_out"
            res = desktop_app.install_windows_desktop_shortcut(desktop_dir=out_dir)
            lnk = Path(res["shortcut_path"])
            self.assertTrue(res["ok"] and lnk.is_file())
            ps_check = (
                "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
                "$lnk = [Console]::In.ReadToEnd() | ConvertFrom-Json; "
                "$ws = New-Object -ComObject WScript.Shell; "
                "$sc = $ws.CreateShortcut($lnk); "
                "[pscustomobject]@{target=$sc.TargetPath;args=$sc.Arguments;icon=$sc.IconLocation} | ConvertTo-Json"
            )
            cp = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_check],
                input=json.dumps(str(lnk), ensure_ascii=True),
                capture_output=True, text=True, encoding="utf-8", timeout=15, check=True,
            )
            meta = json.loads(cp.stdout)
            self.assertIn("serve --app", meta["args"])
            self.assertTrue(meta["icon"].lower().endswith("app_icon.ico,0"))

    def test_v25_role_star_watchlist_and_inbox_ack_all(self) -> None:
        """Verify runtime-only role watchlist starring (zero team.json mutation) and scoped/global inbox ack-all."""
        from ai_team_hub import server as hub_server

        self.core.init_project_team(self.proj_dir, name="StarHubApp", template="quant-research")
        cfg = self.core.load_team_config(self.proj_dir)
        pkey = cfg["project_key"]
        team_json = self.proj_dir / ".ai-team" / "team.json"
        team_before = team_json.read_bytes()

        # Seed unread inbox messages across two distinct roles
        self.core.send_inbox_message(self.proj_dir, to_role="data-lead", from_role="tech-director", subject="S1", body="B1")
        self.core.send_inbox_message(self.proj_dir, to_role="data-lead", from_role="qa-verifier", subject="S2", body="B2")
        self.core.send_inbox_message(self.proj_dir, to_role="qa-verifier", from_role="tech-director", subject="S3", body="B3")

        srv = hub_server.build_server(host="127.0.0.1", port=0)
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{srv.server_port}"

            def _post(path: str, payload: dict):
                req = urllib.request.Request(
                    f"{base}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))

            def _get(path: str):
                with urllib.request.urlopen(f"{base}{path}", timeout=5) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))

            # 1. Star a role via API -> stored in runtime state, zero team.json mutation
            st_code, star_res = _post(f"/api/projects/{pkey}/roles/data-lead/star", {"starred": True})
            self.assertEqual(st_code, 200)
            self.assertTrue(star_res["ok"] and star_res["starred"])
            self.assertEqual(team_json.read_bytes(), team_before)

            _, proj = _get(f"/api/projects/{pkey}")
            self.assertEqual(proj["summary"]["starred_count"], 1)
            data_role = next(r for r in proj["roles"] if r["role_id"] == "data-lead")
            self.assertTrue(data_role["runtime"]["starred"])

            # 2. Unknown role returns HTTP 404
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                _post(f"/api/projects/{pkey}/roles/no-such-role/star", {"starred": True})
            self.assertEqual(ctx.exception.code, 404)

            # 3. Unstar clears runtime flag cleanly
            st_code, unstar_res = _post(f"/api/projects/{pkey}/roles/data-lead/star", {"starred": False})
            self.assertEqual(st_code, 200)
            self.assertFalse(unstar_res["starred"])
            _, proj2 = _get(f"/api/projects/{pkey}")
            self.assertEqual(proj2["summary"]["starred_count"], 0)

            # 4. Scoped ack-all marks only data-lead messages read
            st_code, ack_one = _post(f"/api/projects/{pkey}/inbox/ack-all", {"role_id": "data-lead"})
            self.assertEqual(st_code, 200)
            self.assertEqual(ack_one["acked_count"], 2)
            remaining = self.core.list_all_inboxes(pkey, unread_only=True)
            self.assertEqual(len(remaining), 1)
            self.assertEqual(remaining[0]["to_role"], "qa-verifier")

            # 5. Global ack-all clears remaining unread messages
            st_code, ack_all = _post(f"/api/projects/{pkey}/inbox/ack-all", {"role_id": ""})
            self.assertEqual(st_code, 200)
            self.assertEqual(ack_all["acked_count"], 1)
            self.assertEqual(self.core.list_all_inboxes(pkey, unread_only=True), [])

            # 6. Path-traversal role_id rejected cleanly with HTTP 400
            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                _post(f"/api/projects/{pkey}/inbox/ack-all", {"role_id": "../escape"})
            self.assertEqual(ctx2.exception.code, 400)
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
