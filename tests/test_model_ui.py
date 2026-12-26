"""Browser checks for the role editor. Optional: Playwright and Chromium or Chrome."""

import shutil
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from ai_team_hub import core

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


UI = Path(__file__).resolve().parents[1] / "ai_team_hub" / "ui"
SMALL = {"provider": "account-1", "model": "small", "effort": "medium"}
LARGE = {"provider": "account-2", "model": "large", "effort": "default"}
CUSTOM = {"provider": "remote", "model": "org/custom-v2", "effort": "extended"}


@unittest.skipUnless(sync_playwright, "Optional browser checks require Playwright")
class ModelEditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        paths = [pw.chromium.executable_path, shutil.which("google-chrome"), shutil.which("chromium"),
                 "C:/Program Files/Google/Chrome/Application/chrome.exe"]
        binary = next((path for path in paths if path and Path(path).is_file()), None)
        if not binary:
            raise unittest.SkipTest("Browser checks require Chromium or Chrome")
        cls.browser = pw.chromium.launch(executable_path=binary)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(2500)
        self.role = core.normalize_role({"role_id": "dev", "model_binding": SMALL})
        self.project_role = self.role.copy()
        self.status = {}
        self.role["runtime"] = {"live_title": "Dev", "run_count": 0, "item_count": 0}
        self.role["health"] = core.compute_health(self.role, {})
        self.catalog = [
            {**SMALL, "efforts": ["medium", "high"], "context_tier": "standard_200k"},
            {**LARGE, "efforts": [], "context_tier": "large_1m"},
            {**LARGE, "model": "extra", "efforts": ["low"], "context_tier": "large_1m"},
        ]
        self.page.route("**/*", self.serve)
        self.rows = self.page.locator("#modelChain li")

    def serve(self, route):
        path = urlsplit(route.request.url).path
        if path in ("/", "/app.css", "/app.js"):
            route.fulfill(path=UI / (path[1:] or "index.html"))
        elif path == "/api/hub":
            route.fulfill(json={"projects": [{"initialized": True, "project_key": "test"}]})
        elif path == "/api/projects/test":
            route.fulfill(json={
                "config": {"roles": [self.project_role]}, "project_root": "/projects/dev",
                "roles": [self.role], "categories": core.ROLE_CATEGORIES, **self.status,
                "context_tiers": core.CONTEXT_TIERS, "default_models": core.DEFAULT_MODELS,
                "model_catalog": {"models": self.catalog, "updated_at": "2020-06-01T00:00:00Z" if self.catalog else "",
                                  "partial": ["account-2"] if self.catalog else []},
            })
        elif path.startswith("/api/projects/test/roles"):
            route.fulfill(json={"ok": True})
        else:
            route.fulfill(status=404)

    def open_editor(self, new=False):
        self.page.goto("http://hub.test/")
        self.page.locator('[data-act="edit"]').wait_for()
        self.page.locator("#btnAddPermanent" if new else '[data-act="edit"]').click()

    def save(self):
        with self.page.expect_request(lambda req: req.method in ("POST", "PUT")) as pending:
            self.page.locator('#roleForm [type="submit"]').click()
        return pending.value.post_data_json

    def test_new_role_orders_candidates_and_sends_only_selected_fields(self):
        self.open_editor(new=True)
        self.assertFalse(self.page.is_visible("#localModels"))
        self.page.fill("#fRoleId", "designer")
        self.assertEqual(self.rows.count(), 1)
        self.rows.first.get_by_label("推理强度").select_option("high")
        self.page.click("#addFallback")
        self.page.click("#addFallback")
        self.rows.last.get_by_role("button", name="上移").click()
        self.rows.last.get_by_role("button", name="移除").click()
        payload = self.save()
        self.assertNotIn("model_scope", payload)
        role = payload["role"]
        self.assertEqual(role["model_binding"], {**SMALL, "effort": "high"})
        self.assertEqual(role["model_fallbacks"], [{**LARGE, "model": "extra"}])

    def test_drag_to_primary_updates_only_default_thresholds(self):
        self.role["model_fallbacks"] = [LARGE, CUSTOM]
        self.role["handoff_budget"]["warn_items"] = 900
        self.role["handoff_budget"]["max_transcript_kb"] = 2072
        self.role.update(enabled=False, persona_prompt="Keep this role-specific guidance.")
        self.open_editor()
        self.assertEqual(self.rows.count(), 3)
        self.rows.nth(1).locator("[draggable=true]").drag_to(self.rows.first)
        self.assertEqual(self.page.input_value("#fWarnItems"), "900")
        self.assertEqual(self.page.input_value("#fMaxItems"), "2400")
        self.assertEqual(self.page.input_value("#fWarnRuns"), "35")
        role = self.save()["role"]
        self.assertEqual(role["model_binding"], LARGE)
        self.assertEqual(role["model_fallbacks"], [SMALL, CUSTOM])
        self.assertEqual(role["handoff_budget"]["max_transcript_kb"], 2072)
        self.assertNotEqual(role["handoff_budget"].get("warn_transcript_kb"), 400)
        self.assertFalse(role["enabled"])
        self.assertEqual(role["persona_prompt"], "Keep this role-specific guidance.")

    def test_duplicate_is_blocked_even_if_effort_differs(self):
        self.open_editor()
        self.page.click("#addFallback")
        self.rows.last.get_by_label("实例").select_option("account-1")
        self.rows.last.get_by_label("推理强度").select_option("default")
        self.page.locator('#roleForm [type="submit"]').click()
        self.assertTrue(self.page.is_visible("#roleModal"))
        self.assertIn("重复", self.page.inner_text("#modelError"))
        self.rows.last.get_by_label("实例").select_option("account-2")
        self.rows.last.get_by_label("模型", exact=True).select_option("extra")
        self.assertEqual(self.save()["role"]["model_fallbacks"], [{**LARGE, "model": "extra"}])

    def test_offline_custom_role_mobile_preserves_config_and_escapes_runtime(self):
        self.catalog = []
        self.role["model_binding"] = CUSTOM
        self.role.pop("model_fallbacks", None)
        self.role["runtime"].update(active_model=LARGE, model_event={
            "status": "blocked", "index": 1, "reason": "<b>quota</b>", "at": "2026-06-01T00:00:00Z",
        })
        self.page.set_viewport_size({"width": 360, "height": 780})
        self.open_editor()
        card = self.page.inner_text("#permanentGrid")
        self.assertIn("org/custom-v2", card)
        self.assertIn("account-2", card)
        self.assertIn("已核对绑定", card)
        self.assertNotIn("实际执行", card)
        self.assertIn("<b>quota</b>", card)
        self.assertIn("未同步", self.page.inner_text("#modelCatalogInfo"))
        self.assertTrue(self.page.locator("#roleModal .modal").evaluate("el => el.scrollWidth <= el.clientWidth"))
        self.assertEqual(self.save()["role"]["model_binding"], CUSTOM)

    def test_automation_edit_does_not_enqueue_launch(self):
        self.role.update(tenure="automation", handoff_mode="never", auto_triage_target=False)
        self.open_editor()
        self.assertFalse(self.page.is_visible('[data-act="launch"]'))
        self.assertNotIn("queue_launch", payload := self.save())
        self.assertEqual(payload["role"]["tenure"], "automation")

    def test_manual_entry_is_not_reported_as_confirmed_or_running(self):
        self.role["runtime"]["model_event"] = {"status": "ready", "binding": LARGE, "index": 1}
        self.open_editor()
        self.assertIn("尚无运行回报", self.page.inner_text("#permanentGrid"))
        self.assertIn("account-2", self.page.inner_text("#permanentGrid"))
        info = self.page.inner_text("#modelCatalogInfo")
        self.assertIn("过期", info)
        self.assertIn("不完整", info)
        self.rows.first.get_by_role("button", name="手填").click()
        self.rows.first.get_by_label("实例").fill(" remote ")
        self.rows.first.get_by_label("模型", exact=True).fill("org/custom-v2")
        self.rows.first.get_by_label("推理强度").fill("extended")
        self.assertIn("未验证", self.rows.first.inner_text())
        self.assertEqual(self.save()["role"]["model_binding"], CUSTOM)

    def test_actual_execution_takes_precedence_over_plan(self):
        self.role["runtime"].update(active_model=SMALL, executed_model="small-medium")
        self.open_editor()
        self.assertIn("small-medium", self.page.inner_text("#permanentGrid"))
        self.assertIn("实际执行", self.page.inner_text("#permanentGrid"))

    def test_local_model_change_preserves_project_thresholds_and_other_edits(self):
        self.open_editor()
        self.page.check("#localModels")
        self.rows.first.get_by_label("实例").select_option("account-2")
        self.page.fill("#fMission", "Shared change")
        self.assertEqual(self.page.input_value("#fMaxItems"), "1400")
        payload = self.save()
        self.assertEqual(payload["model_scope"], "local")
        self.assertEqual(payload["role"]["model_binding"], LARGE)
        self.assertEqual(payload["role"]["mission"], "Shared change")
        self.assertEqual(payload["role"]["handoff_budget"]["max_items"], 1400)

    def test_unchecking_existing_local_override_warns_and_writes_chain_to_project(self):
        self.role.update(model_scope="local", model_binding=LARGE, model_fallbacks=[SMALL])
        self.open_editor()
        self.assertIn("本机覆盖", self.page.inner_text("#permanentGrid"))
        self.assertTrue(self.page.is_checked("#localModels"))
        self.page.uncheck("#localModels")
        self.assertIn("移除本机覆盖", self.page.inner_text("#scopeHint"))
        self.assertEqual(self.page.input_value("#fMaxItems"), "2400")
        payload = self.save()
        self.assertEqual(payload["model_scope"], "project")
        self.assertEqual(payload["role"]["model_binding"], LARGE)
        self.assertEqual(payload["role"]["model_fallbacks"], [SMALL])

    def test_health_distinguishes_unknown_from_zero_and_shows_escaped_watch_alerts(self):
        self.status.update(
            model_health=[
                {"provider": "desk", "model": "", "remaining_percent": 0, "status": "exhausted", "until": 1900000000},
                {"provider": "remote", "model": "model-x", "remaining_percent": None, "status": "unknown"},
                {"provider": "desk", "model": "other", "remaining_percent": 9.5, "status": "low"},
                {"provider": "desk", "model": "tiny", "remaining_percent": 0.002, "status": "low"},
                {"provider": "desk", "model": "long", "remaining_percent": 67.92846322, "status": "available"},
                {"provider": "slow", "model": "", "status": "cooldown", "reason": "请求限流", "until": 1900000001},
            ],
            model_watch={"updated_at": "2026-06-01T00:00:00Z", "status": "error", "tracked": 2,
                         "alerts": [{"role_id": "dev", "reason": "<i>alarm</i>"}], "error": "probe failed"},
        )
        self.page.set_viewport_size({"width": 360, "height": 780})
        self.open_editor()
        panel = self.page.locator("#modelHealth")
        self.assertTrue(panel.is_visible())
        text = panel.inner_text()
        for value in ("剩余 0%", "剩余 9.5%", "model-x", "用量未知", "请求限流", "冷却", "<i>alarm</i>", "probe failed"):
            self.assertIn(value, text)
        self.assertEqual(text.count("剩余 0%"), 1)
        self.assertIn("剩余 <0.01%", text)
        self.assertIn("剩余 67.93%", text)
        self.assertTrue(panel.evaluate("el => el.scrollWidth <= el.clientWidth"))

    def test_catalog_only_command_does_not_enqueue_or_execute_a_handoff(self):
        self.page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
            value: { writeText: async (text) => { window.lastCopy = text; } }
        })""")
        self.open_editor()
        self.page.locator("#copyModelCatalog").click()
        cmd = self.page.evaluate("window.lastCopy")
        self.assertIn("/projects/dev", cmd)
        self.assertIn("sync_models", cmd)
        self.assertIn("ai-team-hub mcp", cmd)
        self.assertIn("tools/list", cmd)
        self.assertNotIn("model_plan", cmd)
        self.assertTrue(self.page.is_visible("#roleModal"))
        self.page.locator('[data-close="roleModal"]').first.click()
        self.page.click("#btnCopySyncCmd")
        dispatch = self.page.evaluate("window.lastCopy")
        self.assertIn("model_plan", dispatch)
        self.assertIn("clientRequestId", dispatch)
        self.assertIn("model_failure", dispatch)
        self.assertIn("ai-team-hub mcp", dispatch)
        self.assertIn("tools/call", dispatch)
