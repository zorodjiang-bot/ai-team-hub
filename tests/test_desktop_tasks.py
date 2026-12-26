"""Desktop task, contract and collaboration flows on a disconnected browser fixture."""

from urllib.parse import urlsplit

from ai_team_hub import core
from desktop_browser import DesktopBrowserCase, UI


class DesktopTasks(DesktopBrowserCase):
    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1366, "height": 768})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(2400)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.writes = []
        self.roles = []
        for rid, name in (("dev", "接口开发"), ("qa", "测试与验收")):
            role = core.normalize_role({"role_id": rid, "display_name": name})
            role["health"] = core.compute_health(role, {})
            role["runtime"] = {"live_title": name, "status": "active", "run_count": 0, "item_count": 0}
            self.roles.append(role)
        self.tasks = [
            {"id": "T-A", "owner_role": "dev", "priority": "P0", "title": "更换计费接口",
             "description": "旧版并行", "effective_status": "in_progress", "blocks": ["T-B"]},
            {"id": "T-B", "owner_role": "qa", "priority": "P1", "title": "压测 <i>新接口</i>",
             "effective_status": "blocked", "blocked_by": ["T-A"],
             "unmet_blockers": [{"id": "T-A", "owner_role": "dev"}]},
            {"id": "T-C", "owner_role": "qa", "priority": "P2", "title": "回放脚本",
             "effective_status": "done", "evidence": "a123 / 复现记录"},
            {"id": "T-D", "owner_role": "qa", "priority": "P2", "title": "旧工单",
             "effective_status": "cancelled"},
        ]
        self.profile = {"peer_slug": "my-team", "owner_name": "本人", "director_role_id": "qa"}
        self.page.route("**/*", self.serve)

    def tearDown(self):
        self.assertFalse(self.errors)

    def serve(self, route):
        path = urlsplit(route.request.url).path
        if route.request.method != "GET":
            self.writes.append((path, route.request.post_data_json))
            route.fulfill(json={"ok": True})
        elif path == "/app-icon.png":
            route.fulfill(path=UI / "app_icon.png")
        elif path in ("/", "/app.css", "/app.js", "/manifest.webmanifest"):
            route.fulfill(path=UI / (path[1:] or "index.html"))
        elif path == "/api/hub":
            route.fulfill(json={"projects": [{"initialized": True, "project_key": "test", "name": "Sample"},
                                                 {"initialized": True, "project_key": "other", "name": "Other"}]})
        elif path == "/api/projects/test/sync/digest":
            route.fulfill(json={"ok": True, "fetch": {"fetched_remote": False, "fetch_note": "private diagnostic"},
                                "peers": [{"owner_name": "同事甲", "peer_slug": "ally", "since": "first-check",
                                           "blocked_tasks": [{"id": "T-R", "title": "<i>补充说明</i>"}]}]})
        elif path in ("/api/projects/test", "/api/projects/other"):
            route.fulfill(json={
                "project_key": path.split("/")[-1], "project_name": "Sample", "project_root": "/projects/test",
                "config": {"roles": self.roles}, "roles": self.roles, "categories": core.ROLE_CATEGORIES,
                "context_tiers": core.CONTEXT_TIERS, "default_models": core.DEFAULT_MODELS,
                "tasks": self.tasks, "contracts": [
                    {"id": "C-A", "name": "报表格式", "owner_role": "dev", "consumers": ["qa"], "version": "v2",
                     "status": "agreed", "summary": "金额保留两位小数", "schema_or_path": "billing.json"}],
                "peer_profile": self.profile,
                "sync_status": {"local_ref": "refs/ai-team/peers/my-team",
                                "peers": [{"peer_slug": "ally", "owner_name": "同事甲"}],
                                "file_collisions": [{"owner_name": "同事甲", "files": ["a.py"]}]},
                "sync_tickets": [
                    {"id": "Q-A", "status": "open", "subject": "确认格式", "from_peer": "ally",
                     "to_peer": "my-team", "round_count": 1, "max_rounds": 2,
                     "messages": [{"body": "精确到分吗？", "author_name": "同事甲", "evidence": "<i>x</i>"},
                                  {"body": "请确认"}]},
                    {"id": "Q-B", "status": "escalated_to_humans", "subject": "需确认的分歧", "messages": []}],
            })
        else:
            route.fulfill(status=404)

    def test_inspect_upstream_and_submit_only_that_tasks_evidence(self):
        p = self.page
        p.goto("http://hub.test/?tab=tasks")
        p.locator('[data-tstatus="blocked"]').click()
        p.select_option("#taskRoleFilter", "qa")
        p.locator('#dagBoard button[data-topen="T-B"]').first.press("Enter")
        self.assertIn("<i>新接口</i>", p.inner_text("#taskDetailTitle"))
        self.assertFalse(p.locator("#dagBoard i").count())
        p.locator('#taskDetailBody button[data-topen="T-A"]').click()
        self.assertIn("更换计费接口", p.inner_text("#taskDetailTitle"))
        self.assertTrue(p.is_visible('#taskDetailBody button[data-topen="T-B"]'))
        p.click('#taskDetailFooter [data-tact="complete"]')
        p.fill("#tcEvidence", "提交 a1b2")
        with p.expect_request("**/tasks/T-A/transition"):
            p.click('#taskCompleteForm [type="submit"]')
        self.assertEqual(self.writes, [("/api/projects/test/tasks/T-A/transition",
                                       {"action": "complete", "evidence": "提交 a1b2"})])

    def test_filtered_board_and_search_surface_closed_tasks_and_contract_details(self):
        p = self.page
        p.goto("http://hub.test/?tab=tasks&task_view=board")
        p.locator('[data-tstatus="all"]').wait_for()
        self.assertIn("旧工单", p.inner_text("#dagBoard"))
        p.fill("#taskSearchInput", "复现记录")
        p.click('[data-tstatus="done"]')
        self.assertTrue(p.is_visible('#dagBoard button[data-topen="T-C"]'))
        self.assertGreater(p.locator('#dagBoard button[data-topen="T-C"]').bounding_box()["width"],
                           p.locator("#dagBoard").bounding_box()["width"] / 2)
        p.click('[data-tview="list"]')
        self.assertIn("回放脚本", p.inner_text("#dagBoard"))
        p.click("#contractsList summary")
        self.assertIn("billing.json", p.inner_text("#contractsList"))
        self.assertIn("测试与验收", p.inner_text("#contractsList"))
        self.assertTrue(p.is_visible('#contractsList [data-cdel="C-A"]'))
        self.assertFalse(self.writes)

    def test_settings_out_of_the_way_and_ticket_history_is_plain_text(self):
        p = self.page
        p.goto("http://hub.test/?tab=sync")
        p.locator("#peersList [data-pask]").wait_for()
        self.assertFalse(p.is_visible("#profOwnerName"))
        p.click("#panel-sync details:has(#profOwnerName) summary")
        self.assertEqual(p.input_value("#profDirectorRole"), "qa")
        self.assertIn("a.py", p.inner_text("#collisionBanner"))
        p.click("#peersList [data-pask]")
        self.assertEqual(p.input_value("#paToPeer"), "ally")
        p.keyboard.press("Escape")
        p.locator("#peerTicketsList summary").first.click()
        self.assertIn("精确到分吗？", p.inner_text("#peerTicketsList"))
        self.assertIn("<i>x</i>", p.inner_text("#peerTicketsList"))
        self.assertEqual(p.locator("#peerTicketsList i").count(), 0)
        self.assertFalse(p.locator('[data-qreply="Q-B"]').count())
        p.click('[data-qreply="Q-A"]')
        self.assertTrue(p.is_visible("#ticketReplyModal"))
        self.assertFalse(self.writes)

    def test_late_digest_cannot_overwrite_another_project(self):
        p = self.page
        pending = []
        p.route("**/sync/digest?*", pending.append)
        p.goto("http://hub.test/?tab=sync")
        with p.expect_request("**/sync/digest?*"):
            p.click("#btnCheckDigest")
        p.select_option("#projectSelect", "other")
        p.wait_for_function("document.querySelector('#digestDiffBox').dataset.project === 'other'")
        with p.expect_request_finished(lambda request: "/sync/digest?" in request.url):
            pending[0].fulfill(json={"ok": True, "peers": []})
        p.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        self.assertFalse(p.is_visible("#digestDiffBox"))

    def test_cached_digest_shows_missing_remote_and_blocked_work_without_raw_git_diagnostics(self):
        p = self.page
        p.goto("http://hub.test/?tab=sync")
        p.click('#peersList [data-pdiff="ally"]')
        p.locator("#digestDiffBox").wait_for()
        diff = p.inner_text("#digestDiffBox")
        self.assertIn("本机快照", diff)
        self.assertIn("T-R <i>补充说明</i>", diff)
        self.assertFalse(p.locator("#digestDiffBox i").count())
        self.assertNotIn("private diagnostic", diff)
        self.assertFalse(self.writes)
