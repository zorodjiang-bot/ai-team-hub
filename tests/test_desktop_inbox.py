"""Browser tests for the inbox and routing views. All requests stay in the fixture."""
from urllib.parse import urlsplit

from ai_team_hub import core
from desktop_browser import DesktopBrowserCase, UI


class DesktopInboxTest(DesktopBrowserCase):
    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1366, "height": 768})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(2400)
        self.page.route("**/*", self.serve)
        self.writes = []
        self.messages = [
            {"id": f"M-{i}", "from_role": "qa", "to_role": "dev" if i % 2 else "qa",
             "subject": f"回执 {i}", "body": f"第 {i} 轮 <b>确认</b>", "evidence": "<script>1</script>",
             "acked": i > 1, "at": "2026-05-21T12:00:00Z"} for i in range(3)
        ]
        self.settings = {"triage": {"mode": "auto_forward", "fallback_role_id": "dev"}}
        self.roles = []
        for rid, name in (("dev", "研发"), ("qa", "验收")):
            r = core.normalize_role({"role_id": rid, "display_name": name})
            r.update(runtime={"live_title": name, "status": "active", "generation": 1},
                     health=core.compute_health(r, {}))
            self.roles.append(r)

    def serve(self, route):
        path = urlsplit(route.request.url).path
        if route.request.method != "GET":
            self.writes.append((path, route.request.post_data_json))
            if path.endswith("/settings"):
                self.settings.update(route.request.post_data_json)
            route.fulfill(json={"ok": True})
        elif path == "/" or (UI / path[1:]).is_file():
            route.fulfill(path=UI / (path[1:] or "index.html"))
        elif path == "/api/hub":
            route.fulfill(json={"projects": [{"initialized": True, "project_key": "demo", "name": "Demo"}]})
        elif path == "/api/projects/demo":
            route.fulfill(json={
                "project_key": "demo", "project_name": "Demo", "project_root": "/projects/demo",
                "roles": self.roles, "config": {"roles": self.roles, **self.settings},
                "categories": core.ROLE_CATEGORIES, "default_models": core.DEFAULT_MODELS,
                "context_tiers": core.CONTEXT_TIERS, "inboxes": self.messages[:40],
                "summary": {"unread_inbox_count": sum(not m["acked"] for m in self.messages)},
                "pending_actions": [{"status": "pending", "type": "launch_role", "role_id": "qa", "id": "a1",
                                     "note": "等验收后再启动", "model_plan": {"reason": "模型目录已过期"}}],
                "events": [{"kind": "model", "summary": "换班已排队"}, {"kind": "task", "summary": "已完成"}],
                "client_configs": {"claude_cli_cmd": "x" * 2048, "codex_toml": "example\nline2"},
            })
        elif path.endswith("/inbox"):
            route.fulfill(json={"messages": self.messages})
        elif path.endswith("/route"):
            route.fulfill(json={"decision": "stay_local_or_director", "fallback_display_name": "研发",
                                "reason": "没有命中专业岗位"})
        else:
            route.fulfill(status=404)

    def open_page(self, tab="ops"):
        self.page.goto("http://hub.test/?tab=" + tab)
        self.page.locator("#fallbackRoleSelect option").first.wait_for(state="attached")

    def test_reading_by_keyboard_does_not_ack_other_roles(self):
        self.open_page()
        p = self.page
        rows = p.locator("[data-inselect]")
        self.assertEqual(rows.count(), 2)
        self.assertTrue(rows.first.evaluate("el => el.tabIndex === 0"))
        self.assertEqual(p.locator("#inboxRoleFilter option[value=dev]").text_content(), "研发")
        rows.first.focus()
        p.keyboard.press("ArrowDown")
        self.assertIn("第 1 轮 <b>确认</b>", p.inner_text("#inboxDetailPane"))
        self.assertEqual(p.locator("#inboxDetailPane script, #inboxDetailPane b").count(), 0)
        self.assertEqual(self.writes, [])
        p.select_option("#inboxRoleFilter", "dev")
        self.assertEqual(rows.count(), 1)
        self.assertIn("1", p.inner_text("#btnAckAllInbox"))
        with p.expect_request("**/ack-all") as sent:
            p.click("#btnAckAllInbox")
        self.assertEqual(sent.value.post_data_json, {"role_id": "dev"})

    def test_older_unread_remains_accessible_outside_the_summary_page(self):
        self.messages = [dict(self.messages[2], id=f"M-{i}") for i in range(40)] + [
            dict(self.messages[0], id="old-unread", subject="旧未读")]
        self.open_page()
        self.page.locator('[data-inselect="old-unread"]').wait_for()
        self.assertIn("旧未读", self.page.inner_text("#inboxDetailPane"))
        self.assertFalse(self.writes)

    def test_partial_history_keeps_unread_total_and_blocks_bulk_ack_until_retry(self):
        self.messages = [dict(self.messages[0], id=f"M-{i}") for i in range(41)]
        p = self.page
        p.route("**/demo/inbox", lambda route: route.fulfill(status=503, json={"error": "busy"}), times=1)
        self.open_page("triage")
        self.assertEqual(p.locator("#opsInboxBadge").text_content(), "41")
        p.click('[data-tab="ops"]')
        p.locator("#inboxStatus button").wait_for()
        self.assertTrue(p.is_disabled("#btnAckAllInbox"))
        self.assertIn("busy", p.inner_text("#inboxStatus"))
        p.click("#inboxStatus button")
        p.locator('[data-inselect="M-40"]').wait_for()
        self.assertTrue(p.is_enabled("#btnAckAllInbox"))
        self.assertFalse(self.writes)

    def test_selecting_a_message_and_acknowledging_it_are_distinct_actions(self):
        self.open_page()
        p = self.page
        p.click('[data-inselect="M-1"]')
        self.assertFalse(self.writes)
        with p.expect_request("**/inbox/dev/M-1/ack") as sent:
            p.click("#inboxDetailPane [data-ack-id]")
        self.assertEqual(sent.value.method, "POST")

    def test_queue_events_and_long_setup_command_are_separate_from_reader(self):
        self.open_page()
        p = self.page
        self.assertFalse(p.is_visible("#pendingList"))
        p.click('[data-opstab="queue"]')
        self.assertTrue(p.is_visible('[data-pa="done"][data-aid="a1"]'))
        self.assertIn("等验收后再启动", p.inner_text("#pendingList"))
        self.assertIn("模型目录已过期", p.inner_text("#pendingList"))
        p.click('[data-opstab="events"]')
        p.click('[data-evkind="model"]')
        self.assertIn("换班已排队", p.inner_text("#eventsList"))
        self.assertNotIn("已完成", p.inner_text("#eventsList"))
        p.click('[data-opstab="setup"]')
        self.assertTrue(p.locator("#cfgCodeBox").evaluate("el => el.scrollWidth > el.clientWidth"))
        self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        p.click('[data-cfg="codex_toml"]')
        self.assertEqual(p.inner_text("#cfgCodeBox"), "example\nline2")

    def test_preview_explains_saved_rules_and_invalid_rounds_cannot_be_saved(self):
        self.open_page("triage")
        p = self.page
        p.fill("#simInput", "说个需求")
        p.click("#btnSimulate")
        p.locator("#simResult").get_by_text("研发", exact=False).wait_for()
        p.check('[value="confirm_before_forward"]')
        self.assertTrue(p.is_disabled("#archiveTriageThread"))
        self.assertTrue(p.is_visible("#triageDirty"))
        p.fill("#l2MaxRounds", "6")
        p.click("#btnSaveRules")
        self.assertFalse(self.writes)
        p.fill("#l2MaxRounds", "4")
        with p.expect_request("**/settings") as saved:
            p.click("#btnSaveRules")
        data = saved.value.post_data_json
        self.assertEqual(data["communication"]["l2_max_ping_pong_rounds"], 4)
        self.assertEqual(data["triage"]["mode"], "confirm_before_forward")
        self.assertTrue(data["triage"]["archive_triage_thread"])
