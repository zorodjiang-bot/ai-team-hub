#!/usr/bin/env python3
"""Comprehensive unit, MCP stdio E2E, DAG, Hooks, Worktree Radar, and HTTP API tests for AI Team Hub v2."""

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


class TestAITeamHubV2(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self.tmp.name)
        self.hub_home = self.tmp_root / "hub_home"
        self.proj_dir = self.tmp_root / "sample-game"
        self.proj_dir.mkdir(parents=True)

        import core

        self.core = core
        self._orig_paths = (core.HUB_DATA_ROOT, core.HUB_REGISTRY_PATH, core.RUNTIME_ROOT)
        core.HUB_DATA_ROOT = self.hub_home
        core.HUB_REGISTRY_PATH = self.hub_home / "hub.json"
        core.RUNTIME_ROOT = self.hub_home / "runtime"

    def tearDown(self) -> None:
        self.core.HUB_DATA_ROOT, self.core.HUB_REGISTRY_PATH, self.core.RUNTIME_ROOT = self._orig_paths
        self.tmp.cleanup()

    def test_init_role_crud_routing_and_4dim_health(self) -> None:
        bundle = self.core.init_project_team(self.proj_dir, name="SampleGame", template="indie-game")
        self.assertEqual(bundle["summary"]["permanent_count"], 4)
        self.assertEqual(bundle["summary"]["ephemeral_count"], 0)
        self.assertTrue((self.proj_dir / ".ai-team" / "team.json").is_file())
        self.assertFalse((self.proj_dir / ".ai-team" / ".runtime").exists())

        # Ephemeral role CRUD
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

        # 1M tier primary itemCount check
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
        self.assertTrue(any("交互密度" in msg for msg in gp["health"]["trigger_reasons"]))

        # 200K tier + compaction hard signal + measured transcript KB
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

        # Static team.json must not leak machine-specific project_root
        raw_cfg = json.loads((self.proj_dir / ".ai-team" / "team.json").read_text(encoding="utf-8"))
        self.assertNotIn("project_root", raw_cfg)

        # Route & escape phrase checks
        r1 = self.core.route_request(self.proj_dir, "请帮我优化卡牌数值和结算规则")
        self.assertEqual(r1["target_role_id"], "gameplay-lead")
        r_esc = self.core.route_request(self.proj_dir, "别转，我就在这随便聊聊卡牌设计")
        self.assertEqual(r_esc["decision"], "stay_local")

        self.assertTrue(self.core.delete_role(self.proj_dir, "ui-sprint"))
        self.assertEqual(self.core.load_project_bundle(self.proj_dir)["summary"]["ephemeral_count"], 0)

    def test_dag_tasks_cycle_detection_and_auto_unblock_inbox(self) -> None:
        import tasks as task_engine

        self.core.init_project_team(self.proj_dir, name="QuantProj", template="quant-research")
        t1 = task_engine.create_task(self.proj_dir, title="补齐 2026 5m 行情", owner_role="data-lead", priority="P0")
        t2 = task_engine.create_task(
            self.proj_dir,
            title="运行 1d+15m+5m 多周期验证",
            owner_role="strategy-lead",
            blocked_by=[t1["id"]],
        )
        self.assertEqual(t1["effective_status"], "ready")
        self.assertEqual(t2["effective_status"], "blocked")

        # Claiming blocked task must fail explicitly
        with self.assertRaises(ValueError):
            task_engine.transition_task(self.proj_dir, t2["id"], action="claim")

        # Indirect cycle T-001 -> T-002 -> T-001 must fail explicitly
        with self.assertRaises(ValueError):
            task_engine.transition_task(self.proj_dir, t1["id"], action="update_deps", blocked_by=[t2["id"]])

        # Completing T-001 must auto-unblock T-002 and notify strategy-lead inbox
        res = task_engine.transition_task(
            self.proj_dir, t1["id"], action="complete", actor="data-lead", evidence="commit abc1234"
        )
        self.assertEqual(len(res["newly_unblocked"]), 1)
        self.assertEqual(res["newly_unblocked"][0]["id"], t2["id"])
        self.assertEqual(res["newly_unblocked"][0]["effective_status"], "ready")

        pkey = self.core.load_team_config(self.proj_dir)["project_key"]
        unread = self.core.load_inbox(pkey, "strategy-lead", unread_only=True)
        self.assertEqual(len(unread), 1)
        self.assertIn(t2["id"], unread[0]["subject"])
        self.assertTrue((self.core.inbox_dir(pkey) / "strategy-lead.md").is_file())

    def test_compaction_hooks_and_session_recovery(self) -> None:
        import hooks
        import tasks as task_engine

        self.core.init_project_team(self.proj_dir, name="HookDemo", template="fullstack-app")
        t1 = task_engine.create_task(self.proj_dir, title="修复登录鉴权边界", owner_role="backend-dev", priority="P0")
        task_engine.transition_task(self.proj_dir, t1["id"], action="claim", actor="backend-dev")

        fake_tx = self.tmp_root / "claude_transcript.jsonl"
        fake_tx.write_bytes(b"a" * (520 * 1024))

        pc = hooks.handle_pre_compact(
            self.proj_dir,
            role_id="backend-dev",
            payload={"cwd": str(self.proj_dir), "transcript_path": str(fake_tx)},
        )
        self.assertTrue(pc["ok"])
        self.assertEqual(pc["checkpoint"]["compaction_count"], 1)
        self.assertEqual(pc["checkpoint"]["transcript_kb"], 520)
        self.assertTrue(Path(pc["checkpoint_path"]).is_file())

        ss = hooks.handle_session_start(self.proj_dir, role_id="backend-dev", source="compact")
        self.assertTrue(ss["ok"])
        rec = ss["recovery_text"]
        self.assertIn("<team-os-recovery>", rec)
        self.assertIn("T-001", rec)
        self.assertIn(".ai-team/roles/backend-dev.md", rec)
        self.assertLessEqual(len(rec.splitlines()), 25)

    def test_git_worktree_radar_real_repo(self) -> None:
        import worktree_radar

        repo = self.tmp_root / "real-git-repo"
        wt2 = self.tmp_root / "real-git-wt-feat"
        repo.mkdir()
        git_env = {**os.environ, "GIT_AUTHOR_NAME": "Tester", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "Tester", "GIT_COMMITTER_EMAIL": "t@example.com"}

        def _run(cwd: Path, *cmd: str) -> None:
            subprocess.run(["git", "-C", str(cwd), *cmd], check=True, capture_output=True, env=git_env)

        _run(repo, "init", "-b", "main")
        (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
        _run(repo, "add", "README.md")
        _run(repo, "commit", "-m", "init")
        _run(repo, "worktree", "add", "-b", "exp/feature-x", str(wt2))
        (wt2 / "feat.txt").write_text("hello\n", encoding="utf-8")
        _run(wt2, "add", "feat.txt")
        _run(wt2, "commit", "-m", "feat commit")
        (wt2 / "dirty.tmp").write_text("untracked\n", encoding="utf-8")

        self.core.init_project_team(repo, name="GitRadarDemo", template="fullstack-app")
        _run(repo, "add", ".ai-team")
        _run(repo, "commit", "-m", "chore: add team roster")
        self.core.update_heartbeat(repo, role_id="backend-dev", branch="exp/feature-x", worktree=str(wt2), status="active")

        cfg = self.core.load_team_config(repo)
        st = self.core.load_runtime_state(cfg["project_key"])
        radar = worktree_radar.scan_git_worktrees(repo, roles=cfg["roles"], runtime_roles=st["roles"])
        self.assertTrue(radar["is_git"])
        self.assertEqual(radar["summary"]["total"], 2)
        self.assertEqual(radar["summary"]["dirty_worktrees"], 1)
        self.assertIn("backend-dev", radar["by_role"])
        b_wt = radar["by_role"]["backend-dev"]
        self.assertEqual(b_wt["branch"], "exp/feature-x")
        self.assertEqual(b_wt["ahead_main"], 1)
        self.assertEqual(b_wt["behind_main"], 1)
        self.assertEqual(b_wt["dirty_count"], 1)

    def test_mcp_stdio_server_subprocess_e2e(self) -> None:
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
            self.assertTrue(line.endswith("\n"), f"Expected newline-delimited JSON, got: {line!r}")
            return json.loads(line)

        try:
            r_init = _rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
            self.assertEqual(r_init["result"]["protocolVersion"], "2025-06-18")
            _rpc({"jsonrpc": "2.0", "method": "notifications/initialized"})

            r_list = _rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tool_names = [t["name"] for t in r_list["result"]["tools"]]
            self.assertEqual(tool_names, ["team_status", "team_route", "team_heartbeat", "team_tasks", "team_inbox", "team_handoff"])

            r_create = _rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "team_tasks",
                        "arguments": {"project": str(self.proj_dir), "action": "create", "role_id": "data-lead", "title": "MCP 创建任务"},
                    },
                }
            )
            self.assertFalse(r_create["result"]["isError"])
            created_payload = json.loads(r_create["result"]["content"][0]["text"])
            self.assertEqual(created_payload["task"]["id"], "T-001")

            r_res = _rpc({"jsonrpc": "2.0", "id": 4, "method": "resources/list"})
            uris = [r["uri"] for r in r_res["result"]["resources"]]
            self.assertIn("team://projects", uris)
        finally:
            proc.stdin.close()
            proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()
            proc.wait(timeout=5)
            self.assertEqual(proc.returncode, 0)

    def test_installer_non_destructive_and_template_exchange(self) -> None:
        import install

        fake_home = self.tmp_root / "colleague_home"
        codex_rules = fake_home / ".codex" / "AGENTS.md"
        codex_rules.parent.mkdir(parents=True)
        codex_rules.write_text("# My Existing Codex Rules\nKeep this untouched.\n", encoding="utf-8")
        (fake_home / ".claude").mkdir(parents=True)

        self.assertEqual(install.install(home=fake_home, with_rules=True, dry_run=False), 0)
        self.assertTrue((fake_home / ".codex" / "skills" / "team-os" / "SKILL.md").is_file())
        merged = codex_rules.read_text(encoding="utf-8")
        self.assertIn("Keep this untouched.", merged)
        self.assertIn(install.MARKER_START, merged)
        # Idempotent re-run
        self.assertEqual(install.install(home=fake_home, with_rules=True, dry_run=False), 0)
        self.assertEqual(codex_rules.read_text(encoding="utf-8").count(install.MARKER_START), 1)

        # Template export -> import into second project
        self.core.init_project_team(self.proj_dir, name="SrcProj", template="quant-research")
        tpl = self.core.export_team_template(self.proj_dir)
        self.assertNotIn("project_root", json.dumps(tpl))

        dst_dir = self.tmp_root / "dst-proj"
        dst_dir.mkdir()
        self.core.init_project_team(dst_dir, name="DstProj", template="blank")
        imported = self.core.import_team_template(dst_dir, tpl, mode="merge")
        self.assertGreaterEqual(len(imported["roles"]), 4)

    def test_http_api_v2_roundtrip(self) -> None:
        import server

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

            # Create upstream + downstream DAG tasks via HTTP
            _, r1 = _post(f"/api/projects/{pkey}/tasks", {"title": "接口开发", "owner_role": "backend-dev", "priority": "P0"})
            _, r2 = _post(f"/api/projects/{pkey}/tasks", {"title": "前端联调", "owner_role": "frontend-dev", "blocked_by": [r1["task"]["id"]]})
            self.assertEqual(r2["task"]["effective_status"], "blocked")

            # Complete upstream -> verify downstream unlocked
            _, comp = _post(f"/api/projects/{pkey}/tasks/{r1['task']['id']}/transition", {"action": "complete", "evidence": "e2e-ok"})
            self.assertEqual(len(comp["newly_unblocked"]), 1)

            # Verify full project view includes tasks, inboxes, client_configs
            with urllib.request.urlopen(f"{base}/api/projects/{pkey}", timeout=5) as resp:
                full = json.loads(resp.read().decode())
            self.assertEqual(full["task_summary"]["done"], 1)
            self.assertEqual(full["task_summary"]["ready"], 1)
            self.assertGreaterEqual(len(full["inboxes"]), 1)
            self.assertIn("claude_cli_cmd", full["client_configs"])

            # Verify configs endpoint & template export endpoint
            with urllib.request.urlopen(f"{base}/api/projects/{pkey}/template/export", timeout=5) as resp:
                tpl = json.loads(resp.read().decode())
            self.assertEqual(tpl["schema"], "ai-team-hub.template.v1")
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
