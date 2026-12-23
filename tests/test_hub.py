#!/usr/bin/env python3
"""Unit and live HTTP API tests for AI Team Hub."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

HUB_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HUB_DIR))


class TestAITeamHub(unittest.TestCase):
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

    def test_init_role_crud_routing_and_health(self) -> None:
        bundle = self.core.init_project_team(self.proj_dir, name="SampleGame", template="indie-game")
        self.assertEqual(bundle["summary"]["permanent_count"], 4)
        self.assertEqual(bundle["summary"]["ephemeral_count"], 0)
        self.assertTrue((self.proj_dir / ".ai-team" / "team.json").is_file())
        # Runtime state must stay outside the project folder
        self.assertFalse((self.proj_dir / ".ai-team" / ".runtime").exists())

        # Add ephemeral role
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

        # Heartbeat + scientific 4-dimension health check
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

        # Compaction hard signal + 200K tier check on a separate Claude-bound role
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
        self.assertTrue(any("自动压缩" in msg for msg in cq["health"]["trigger_reasons"]))
        self.assertTrue(any("实测日志" in msg for msg in cq["health"]["trigger_reasons"]))

        # Committed team.json must not leak machine-specific project_root
        raw_cfg = json.loads((self.proj_dir / ".ai-team" / "team.json").read_text(encoding="utf-8"))
        self.assertNotIn("project_root", raw_cfg)

        # Route checks
        r1 = self.core.route_request(self.proj_dir, "请帮我优化卡牌数值和结算规则")
        self.assertEqual(r1["target_role_id"], "gameplay-lead")

        r_esc = self.core.route_request(self.proj_dir, "别转，我就在这随便聊聊卡牌设计")
        self.assertEqual(r_esc["decision"], "stay_local")

        # Delete ephemeral role
        self.assertTrue(self.core.delete_role(self.proj_dir, "ui-sprint"))
        b3 = self.core.load_project_bundle(self.proj_dir)
        self.assertEqual(b3["summary"]["ephemeral_count"], 0)

    def test_installer_non_destructive(self) -> None:
        import install

        fake_home = self.tmp_root / "colleague_home"
        codex_rules = fake_home / ".codex" / "AGENTS.md"
        codex_rules.parent.mkdir(parents=True)
        codex_rules.write_text("# My Existing Codex Rules\nKeep this untouched.\n", encoding="utf-8")

        claude_dir = fake_home / ".claude"
        claude_dir.mkdir(parents=True)

        code = install.install(home=fake_home, with_rules=True, dry_run=False)
        self.assertEqual(code, 0)
        self.assertTrue((fake_home / ".agents" / "skills" / "team-os" / "SKILL.md").is_file())
        self.assertTrue((fake_home / ".codex" / "skills" / "team-os" / "SKILL.md").is_file())
        self.assertTrue((fake_home / ".claude" / "skills" / "team-os" / "SKILL.md").is_file())
        merged = codex_rules.read_text(encoding="utf-8")
        self.assertIn("Keep this untouched.", merged)
        self.assertIn(install.MARKER_START, merged)
        # Re-running installer must be idempotent
        code2 = install.install(home=fake_home, with_rules=True, dry_run=False)
        self.assertEqual(code2, 0)
        self.assertEqual(codex_rules.read_text(encoding="utf-8").count(install.MARKER_START), 1)

    def test_http_api_roundtrip(self) -> None:
        import server

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.TeamHubHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{port}"
        try:
            # Init project via POST
            req = urllib.request.Request(
                f"{base}/api/projects/init",
                data=json.dumps({"root": str(self.proj_dir), "name": "DemoApp", "template": "fullstack-app"}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 201)
                data = json.loads(resp.read().decode())
            pkey = data["project_key"]

            # Fetch static UI HTML
            with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read().decode()
                self.assertIn("AI Team Hub", html)

            # Create ephemeral role via API and confirm queued launch action
            req2 = urllib.request.Request(
                f"{base}/api/projects/{pkey}/roles",
                data=json.dumps(
                    {
                        "role": {
                            "role_id": "perf-check",
                            "short_tag": "性能",
                            "display_name": "[性能] 接口压测",
                            "tenure": "ephemeral",
                            "category": "qa",
                            "routing_keywords": ["压测"],
                        },
                        "queue_launch": True,
                    }
                ).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req2, timeout=5) as resp:
                self.assertEqual(resp.status, 201)
                created = json.loads(resp.read().decode())
            self.assertEqual(created["queued_action"]["type"], "launch_role")

            # Route simulator endpoint
            with urllib.request.urlopen(f"{base}/api/projects/{pkey}/route?text=%E5%8E%8B%E6%B5%8B", timeout=5) as resp:
                routed = json.loads(resp.read().decode())
            self.assertEqual(routed["target_role_id"], "perf-check")
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
