"""Exercise model policies through the same public entry points as a director."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from ai_team_hub import core, mcp_server

MAIN = {"provider": "codex", "model": "astra", "effort": "high"}
OTHER = {"provider": "other", "model": "small", "effort": "medium"}
CATALOG = [
    {"providerInstanceId": "codex", "driverKind": "codex", "models": [
        {"id": "astra", "options": [{"id": "reasoningEffort", "values": ["high"]}]}]},
    {"providerInstanceId": "other", "driverKind": "opencode", "models": [
        {"id": "small", "options": [{"id": "variant", "values": ["medium"]}]}]},
]


class TestModelDispatch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name) / "hub"
        self.project = home.parent / "sample"
        self.project.mkdir()
        roots = patch.multiple(core, HUB_DATA_ROOT=home, HUB_REGISTRY_PATH=home / "hub.json",
                               RUNTIME_ROOT=home / "runtime")
        roots.start()
        self.addCleanup(roots.stop)
        self.role = {"role_id": "dev", "model_binding": MAIN, "model_fallbacks": [OTHER],
                     "handoff_budget": {"warn_runs": 16}}
        bundle = core.init_project_team(self.project, custom_roles=[self.role, {"role_id": "lead"}])
        self.key = bundle["project_key"]

    def call(self, action, **args):
        return mcp_server.dispatch_tool("team_handoff", {
            "project": str(self.project), "role_id": "dev", "action": action, **args})

    def read(self):
        return core.load_project_bundle(self.project)["roles"][0]

    def queue(self, typ="launch_role"):
        return self.call("queue_action", action_type=typ)["action"]

    def begin(self, typ="launch_role"):
        self.call("sync_models", providers=CATALOG)
        return self.call("model_plan", action_id=self.queue(typ)["id"])

    def report_failure(self, plan, code="rate_limit", **kwargs):
        return self.call("model_failure", action_id=plan["action_id"], attempt_id=plan["attempt_id"],
                         failure=code, **kwargs)

    def confirm(self, plan, **kwargs):
        args = dict(project=str(self.project), role_id="dev", thread_id="t-new",
                    action_id=plan["action_id"], attempt_id=plan["attempt_id"],
                    active_model=plan["binding"], archive_previous=True)
        return mcp_server.dispatch_tool("team_heartbeat", {**args, **kwargs})

    def test_legacy_and_template_entries_round_trip_without_losing_fallbacks(self):
        exported = core.export_team_template(self.project)
        self.assertEqual(exported["roles"][0].get("model_fallbacks"), [OTHER])
        exported["roles"][1].pop("model_fallbacks", None)
        core.import_team_template(self.project, exported, mode="replace")
        self.assertEqual(self.read()["model_fallbacks"], [OTHER])
        self.assertEqual(core.load_team_config(self.project)["roles"][1]["model_fallbacks"], [])
        with self.assertRaises(ValueError):
            core.upsert_role(self.project, {**self.role, "model_fallbacks": [MAIN]})
        self.assertEqual(self.read()["model_fallbacks"], [OTHER])

    def test_plan_uses_latest_policy_not_enqueue_snapshot_and_no_catalog_is_not_success(self):
        job = self.queue()
        self.assertEqual(job["payload"].get("model_fallbacks"), [OTHER])
        self.assertEqual(self.call("model_plan")["status"], "blocked")
        self.call("sync_models", providers=CATALOG)
        core.upsert_role(self.project, {**self.role, "model_binding": OTHER, "model_fallbacks": [MAIN]})
        plan = self.call("model_plan", action_id=job["id"])
        self.assertEqual(plan["modelSelection"], {"instanceId": "other", "model": "small",
                                                  "options": {"variant": "medium"}})
        self.assertEqual(plan["attempt_id"], self.call("model_plan", action_id=job["id"])["attempt_id"])
        self.assertIsNone(self.read()["runtime"]["active_model"])
        self.assertEqual(self.read()["runtime"]["model_event"]["status"], "ready")
        self.assertFalse((self.project / ".ai-team" / "model_catalog.json").exists())

    def test_executed_receipt_only_after_verified_thread_and_no_stale_retry(self):
        core.update_heartbeat(self.project, role_id="dev", thread_id="t-old", generation=2, item_count=1450)
        first = self.begin("handoff_role")
        self.assertEqual(first["modelSelection"]["options"], {"reasoningEffort": "high"})
        second = self.report_failure(first, confirmed_not_started=True)
        self.assertEqual(second["index"], 1)
        self.assertNotEqual(first["attempt_id"], second["attempt_id"])
        self.assertEqual(self.read()["runtime"]["thread_id"], "t-old")
        with self.assertRaises(ValueError):
            self.confirm(first)
        with self.assertRaises(ValueError):
            self.confirm(second, active_model=MAIN)
        self.assertEqual(self.read()["runtime"]["thread_id"], "t-old")
        self.confirm(second, generation=3, executed_model="small-medium")
        role = self.read()
        self.assertEqual(role["runtime"]["active_model"], OTHER)
        self.assertEqual(role["runtime"]["executed_model"], "small-medium")
        self.assertEqual(role["runtime"]["model_event"]["status"], "active")
        self.assertEqual(role["runtime"]["archived_threads"][-1]["thread_id"], "t-old")
        self.assertEqual(role["health"]["resolved_tier"], "standard_200k")
        self.assertEqual(role["health"]["effective_budget"]["warn_items"], 800)
        self.assertEqual(role["health"]["effective_budget"]["warn_runs"], 16)
        self.assertEqual(role["runtime"]["item_count"], 0)
        self.assertEqual(core.load_pending_actions(self.key)[0]["status"], "done")
        with self.assertRaises(ValueError):
            self.report_failure(second, confirmed_not_started=True)
        core.update_heartbeat(self.project, role_id="dev", thread_id="t-next")
        self.assertIsNone(self.read()["runtime"]["active_model"])
        self.assertFalse(self.read()["runtime"]["executed_model"])

    def test_exhaustion_notifies_director_and_cooldown_expires(self):
        with patch("time.time", return_value=2000000000):
            first = self.begin()
            second = self.report_failure(first, confirmed_not_started=True, retry_after=120)
            self.assertEqual(self.call("model_plan")["binding"], OTHER)
            none = self.report_failure(second, code="quota", confirmed_not_started=True, retry_after=300)
            self.assertEqual(none["status"], "exhausted")
            self.assertIsNone(none["modelSelection"])
            self.assertEqual(len(core.load_inbox(self.key, "tech-director")), 1)
            self.assertIsNone(self.call("model_plan")["binding"])
        with patch("time.time", return_value=2000000121):
            self.assertEqual(self.call("model_plan")["binding"], MAIN)
            self.assertEqual(self.call("model_plan", action_id=first["action_id"])["status"], "exhausted")

    def test_uncertain_delivery_and_non_model_failures_never_replay(self):
        for code, extra in [("rate_limit", {}), ("rate_limit", {"confirmed_not_started": "false"}),
                            ("timeout", {"confirmed_not_started": True}),
                            ("cancelled", {"confirmed_not_started": True}),
                            ("task_failed", {"confirmed_not_started": True})]:
            with self.subTest(code=code, extra=extra):
                first = self.begin()
                stop = self.report_failure(first, code, **extra)
                self.assertEqual(stop["status"], "blocked")
                self.assertIsNone(stop["modelSelection"])
                self.assertEqual(self.call("model_plan", action_id=first["action_id"])["status"], "blocked")
                core.complete_action(self.key, first["action_id"], status="cancelled")
        self.assertIsNone(self.read()["runtime"]["active_model"])

    def test_older_attempt_cannot_advance_after_config_or_thread_change(self):
        plan = self.begin()
        core.upsert_role(self.project, {**self.role, "model_fallbacks": []})
        with self.assertRaises(ValueError):
            self.report_failure(plan, confirmed_not_started=True)
        with self.assertRaises(ValueError):
            self.confirm(plan)
        core.upsert_role(self.project, self.role)
        core.update_heartbeat(self.project, role_id="dev", thread_id="external")
        with self.assertRaises(ValueError):
            self.confirm(plan)
        self.assertEqual(self.read()["runtime"]["thread_id"], "external")

    def test_concurrent_directors_share_one_attempt_id_and_cancel_blocks_confirm(self):
        self.call("sync_models", providers=CATALOG)
        action_id = self.queue()["id"]
        with ThreadPoolExecutor(max_workers=3) as pool:
            plans = list(pool.map(lambda _: self.call("model_plan", action_id=action_id), range(3)))
        self.assertEqual(len({p["attempt_id"] for p in plans}), 1)
        core.complete_action(self.key, action_id, status="cancelled")
        with self.assertRaises(ValueError):
            self.confirm(plans[0])

    def test_cli_ingests_catalog_and_previews_without_runtime_writes(self):
        cmd = [sys.executable, "-m", "ai_team_hub.cli", "models"]
        opts = {"env": {**os.environ, "AI_TEAM_HUB_HOME": str(core.HUB_DATA_ROOT),
                        "PYTHONIOENCODING": "utf-8"}, "encoding": "utf-8", "capture_output": True}
        sync = subprocess.run(cmd + ["sync", "--project", str(self.project), "--file", "-"],
                              input=json.dumps({"providers": CATALOG}), **opts)
        self.assertEqual(sync.returncode, 0, sync.stderr)
        preview = subprocess.run(cmd + ["plan", "--project", str(self.project), "--role", "dev"], **opts)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(json.loads(preview.stdout)["binding"], MAIN)
        self.assertFalse(core.load_pending_actions(self.key))

    def test_existing_thread_failover_is_idempotent_preserves_generation_and_keeps_activity(self):
        self.call("sync_models", providers=CATALOG)
        self.confirm_existing()
        incident = dict(thread_id="existing", run_id="failed-1", failed_model=MAIN,
                        failure="rate_limit", confirmed_not_started=True)
        plan = self.call("model_failure", **incident)
        self.assertEqual(plan["operation"], "configure")
        self.assertEqual(plan["target_thread_id"], "existing")
        self.assertEqual(plan["binding"], OTHER)
        self.assertEqual(self.call("model_failure", **incident)["attempt_id"], plan["attempt_id"])
        self.assertEqual(len(core.load_pending_actions(self.key)), 1)
        self.assertEqual(self.read()["runtime"]["active_model"], MAIN)
        with self.assertRaises(ValueError):
            self.confirm(plan, thread_id="wrong")
        self.confirm(plan, thread_id="existing")
        rt = self.read()["runtime"]
        self.assertEqual(rt["active_model"], OTHER)
        self.assertEqual(rt["generation"], 5)
        self.assertEqual(rt["item_count"], 400)
        self.assertFalse(rt["archived_threads"])
        with self.assertRaises(ValueError):
            self.call("model_failure", **incident)

    def confirm_existing(self):
        core.update_heartbeat(self.project, role_id="dev", thread_id="existing",
                              active_model=MAIN, generation=5, item_count=400)

    def test_mismatched_incident_stops_and_interruption_leaves_recovery_evidence(self):
        self.call("sync_models", providers=CATALOG)
        self.confirm_existing()
        for thread, model in [("wrong", MAIN), ("existing", OTHER)]:
            with self.assertRaises(ValueError):
                self.call("model_failure", thread_id=thread, run_id="r", failed_model=model,
                          failure="unavailable", confirmed_not_started=True)
        self.assertEqual(core.load_pending_actions(self.key), [])
        with self.assertRaises(ValueError):
            core.update_heartbeat(self.project, role_id="dev", thread_id="old", active_model=MAIN)
        cp = core.checkpoints_dir(self.key) / "dev.json"
        core.atomic_write_json(cp, {"saved_at": "2026-01-01T12:30:02Z", "generation": 5})
        plan = self.call("model_failure", thread_id="existing", run_id="run-crash", failed_model=MAIN,
                         failure="interrupted", confirmed_not_started=False)
        self.assertEqual(plan["status"], "blocked")
        self.assertIsNone(plan["modelSelection"])
        self.assertEqual(plan["recovery"]["run_id"], "run-crash")
        self.assertEqual(plan["recovery"]["checkpoint_at"], "2026-01-01T12:30:02Z")
        self.assertEqual(self.read()["runtime"]["generation"], 5)

    def test_no_silent_routing_past_partial_catalog_and_obsolete_offers(self):
        providers = [{**CATALOG[0], "models": [], "omittedModels": 5}, CATALOG[1]]
        self.call("sync_models", providers=providers)
        job = self.queue()
        self.assertEqual(self.call("model_plan", action_id=job["id"])["status"], "blocked")
        with patch("time.time", return_value=2000000000):
            self.call("sync_models", providers=CATALOG)
            plan = self.call("model_plan", action_id=job["id"])
        self.assertEqual(plan["status"], "ready")
        with patch("time.time", return_value=2000000901):
            self.assertEqual(self.call("model_plan", action_id=job["id"])["status"], "blocked")
            self.call("sync_models", providers=[CATALOG[1]])
            self.assertEqual(self.call("model_plan", action_id=job["id"])["status"], "blocked")
        # A delayed real receipt is authoritative even if the new catalog no longer lists it.
        self.confirm(plan)

    def test_automation_does_not_launch_or_receive_incident_retries(self):
        core.upsert_role(self.project, {**self.role, "tenure": "automation"})
        with self.assertRaises(ValueError):
            self.queue()
        with self.assertRaises(ValueError):
            self.call("model_failure", thread_id="scheduler", run_id="run", failed_model=MAIN,
                      failure="quota", confirmed_not_started=True)
        self.assertFalse(core.load_pending_actions(self.key))

    def test_local_chain_does_not_leak_to_team_or_template_and_applies_at_launch(self):
        from ai_team_hub import model_dispatch
        new = {"model_binding": OTHER, "model_fallbacks": [MAIN]}
        old = core.team_config_path(self.project).read_bytes()
        model_dispatch.set_local_models(self.project, {"dev": new})
        self.assertEqual(self.read()["model_scope"], "local")
        self.assertEqual(self.read()["model_binding"], OTHER)
        self.assertEqual(self.read()["health"]["resolved_tier"], "standard_200k")
        self.assertEqual(self.read()["health"]["effective_budget"]["warn_runs"], 16)
        self.assertEqual(self.read()["health"]["effective_budget"]["warn_items"], 800)
        self.assertEqual(core.export_team_template(self.project)["roles"][0]["model_binding"], MAIN)
        self.assertEqual(core.team_config_path(self.project).read_bytes(), old)
        plan = self.begin()
        self.assertEqual(plan["binding"], OTHER)
        self.assertEqual(core.load_pending_actions(self.key)[0]["payload"]["model_fallbacks"], [MAIN])
        model_dispatch.set_local_models(self.project, {"dev": None})
        self.assertEqual(self.read()["model_scope"], "project")
        with self.assertRaises(ValueError):
            self.confirm(plan)

    def test_cockpit_local_save_does_not_rewrite_legacy_configuration(self):
        from ai_team_hub import model_dispatch
        cfg = core.load_team_config(self.project)
        original = cfg["roles"][0]
        original.pop("model_fallbacks")
        original["custom_extension"] = "kept"
        core.save_team_config(self.project, cfg)
        before = core.team_config_path(self.project).read_bytes()
        changes = {**original, "model_binding": OTHER, "model_fallbacks": [MAIN]}
        model_dispatch.save_role(self.project, changes, scope="local")
        self.assertEqual(self.read()["model_binding"], OTHER)
        self.assertEqual(core.team_config_path(self.project).read_bytes(), before)
        model_dispatch.save_role(self.project, changes, scope="project")
        self.assertEqual(self.read()["model_scope"], "project")
        self.assertEqual(core.load_team_config(self.project)["roles"][0]["model_binding"], OTHER)

    def test_new_role_uses_shared_cooldown_and_known_quota_without_inventing_capacity(self):
        from ai_team_hub import model_dispatch, model_health
        core.upsert_role(self.project, {**self.role, "role_id": "peer"}, is_new=True)
        first = self.begin()
        self.report_failure(first, confirmed_not_started=True)
        self.assertEqual(model_dispatch.plan_model(self.project, "peer")["binding"], OTHER)
        model_health.sync_usage(self.key, [{"provider": "other", "remaining_percent": 0, "reset_at": 4102444800}])
        self.assertEqual(model_dispatch.plan_model(self.project, "peer")["status"], "exhausted")
        self.assertEqual(len(core.load_project_bundle(self.project)["model_health"]), 2)
        model_health.record_success(self.key, MAIN)
        self.assertEqual(self.call("model_plan")["binding"], MAIN)
