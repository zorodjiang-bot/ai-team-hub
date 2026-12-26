"""Desktop roster interactions against the shipped static files, with isolated API replies."""
import copy
from urllib.parse import urlsplit

from ai_team_hub import core
from desktop_browser import DesktopBrowserCase, UI


class DesktopRoster(DesktopBrowserCase):
    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1366, "height": 768})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(2500)
        self.errors = []
        self.page.on("pageerror", lambda err: self.errors.append(str(err)))
        self.page.route("**/*", self.serve)
        self.writes = []
        self.jobs = []
        self.roles = []
        for i in range(5):
            role = core.normalize_role({"role_id": f"role-{i}", "display_name": f"成员 {i}",
                                        "category": "lead" if i == 0 else "dev",
                                        "model_binding": {"provider": "alpha", "model": "primary", "effort": "high"},
                                        "model_fallbacks": [{"provider": "beta", "model": "reserve"}]})
            rt = dict(live_title=role["display_name"], status="active", generation=i+1, thread_id=f"thread-{i}", summary="阶段摘要" * 150,
                      item_count=4, run_count=3, compaction_count=int(i == 0), milestone_ready=i == 0,
                      active_model=role["model_binding"])
            role.update(runtime=rt, health=core.compute_health(role, rt))
            self.roles.append(role)
        self.tasks = [dict(id="UP", owner_role="role-1", effective_status="in_progress", title="upstream")]
        self.tasks += [dict(id=f"task-{i}", owner_role=f"role-{i}", effective_status="blocked",
                            title="downstream <b>text</b>", blocked_by=["UP"]) for i in [0, 2, 3]]

    def serve(self, route):
        path = urlsplit(route.request.url).path
        if path in ("/", "/app.js", "/app.css", "/app-icon.png"):
            route.fulfill(path=UI / ({"/": "index.html", "/app-icon.png": "app_icon.png"}.get(path, path[1:])))
        elif path == "/api/hub":
            route.fulfill(json={"projects": [{"project_key": "first", "initialized": True, "name": "Demo"}]})
        elif path == "/api/projects/first":
            route.fulfill(json={"project_key": "first", "roles": self.roles, "config": {"roles": self.roles},
                                "categories": core.ROLE_CATEGORIES, "context_tiers": core.CONTEXT_TIERS,
                                "tasks": self.tasks, "pending_actions": self.jobs, "default_models": core.DEFAULT_MODELS})
        elif path == "/api/projects/first/actions":
            self.writes.append(route.request.post_data_json)
            self.jobs.append(dict(self.writes[-1], status="pending", id="request-1"))
            route.fulfill(json={"ok": True})
        else:
            route.fulfill(status=404)

    def open(self):
        self.page.goto("http://hub.test/")
        self.page.locator("#permanentGrid").get_by_text("成员 0", exact=False).first.wait_for()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_five_in_view_and_keyboard_and_dependencies_select_a_single_detail(self):
        self.open()
        rows = self.page.locator("button[data-role-select]")
        self.assertEqual(rows.count(), 5)
        for width, height in [(1366, 768), (1440, 900), (1920, 1080)]:
            self.page.set_viewport_size(dict(width=width, height=height))
            self.assertTrue(rows.evaluate_all("els => els.every(el => el.getBoundingClientRect().bottom <= innerHeight)"))
        rows.first.click()
        self.page.keyboard.press("ArrowDown")
        self.assertIn("成员 1", self.page.inner_text("#roleInspector"))
        self.page.locator("[data-dependency-role='role-2']").first.click()
        self.assertIn("成员 2", self.page.inner_text("#roleInspector"))
        self.assertIn("downstream <b>text</b>", self.page.inner_text("#roleInspector"))
        self.assertFalse(self.page.locator("#roleInspector b").get_by_text("text").count())
        self.assertEqual(self.writes, [])

    def test_handoff_is_confirmed_once_and_keeps_current_role_until_receipt(self):
        self.open()
        self.page.get_by_role("button", name="申请换班", exact=True).click()
        self.page.keyboard.press("Escape")
        self.assertFalse(self.writes)
        self.page.get_by_role("button", name="申请换班", exact=True).click()
        self.page.get_by_role("button", name="确认提交").click()
        self.page.locator("#roleInspector").get_by_text("等待总监处理", exact=False).first.wait_for()
        self.assertEqual([(a["role_id"], a["type"]) for a in self.writes], [("role-0", "handoff_role")])
        self.assertFalse(self.page.locator('[data-act="handoff"]').count())

    def test_model_view_reports_evidence_and_edits_the_intended_role(self):
        self.roles[2]["runtime"]["executed_model"] = "primary-high"
        self.open()
        self.page.locator('[data-tab="models"]').click()
        matrix = self.page.locator("#panel-models")
        self.assertIn("primary-high", matrix.inner_text())
        self.assertIn("reserve", matrix.inner_text())
        self.assertIn("已核对绑定", matrix.inner_text())
        matrix.locator('[data-act="edit-model"][data-id="role-3"]').click()
        self.assertEqual(self.page.input_value("#fRoleId"), "role-3")
        self.assertEqual(self.writes, [])

    def test_finished_dependencies_and_retired_roles_do_not_mask_active_work(self):
        old = copy.deepcopy(self.roles[-1])
        old.update(role_id="previous", display_name="Previous", tenure="ephemeral")
        old["runtime"]["status"] = "retired"
        self.roles.append(old)
        self.tasks.append(dict(id="done", effective_status="done", owner_role="role-4", title="finished"))
        self.tasks[1]["blocked_by"].append("done")
        self.open()
        self.assertEqual(self.page.locator("button[data-role-select]").count(), 5)
        self.assertIn("等待 UP", self.page.inner_text('[data-role-select="role-0"]'))
        self.assertNotIn("finished", self.page.inner_text("#dependencies"))
        self.page.click('[data-rfilter="all"]')
        self.page.click('[data-role-select="previous"]')
        self.assertFalse(self.page.locator('#roleInspector [data-act="retire"]').count())
