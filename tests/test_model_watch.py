"""Exercise the read-only T3 observer with local runtime storage."""
import json
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from ai_team_hub import core, model_dispatch


class WatchTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        self.project = root / "repo"
        self.project.mkdir()
        paths = patch.multiple(core, HUB_DATA_ROOT=root / "home", HUB_REGISTRY_PATH=root / "home" / "hub.json",
                               RUNTIME_ROOT=root / "home" / "runtime")
        paths.start()
        self.addCleanup(paths.stop)
        cfg = core.init_project_team(self.project, custom_roles=[
            {"role_id": "dev"}, {"role_id": "bot", "tenure": "automation"},
            {"role_id": "gone"}, {"role_id": "tech-director"}])
        self.key = cfg["project_key"]
        for rid in ("dev", "bot", "gone"):
            core.update_heartbeat(self.project, role_id=rid, thread_id="t-" + rid,
                                  status="retired" if rid == "gone" else "active")
        self.rows = [{"threadId": "t-" + rid, "status": "failed", "latestRunId": "run-" + rid,
                      "title": "private thread contents", "model": "test", "providerInstanceId": "codex"}
                     for rid in ("dev", "bot", "gone", "other")]
        model_dispatch.sync_models(self.key, [{"providerInstanceId": "codex", "driverKind": "codex",
                                               "models": [{"id": "test"}]}])
        self.usage = {"accounts": [{"driver": "codex", "email": "hidden@example.com", "limits": {
            "checkedAt": core.utc_now(),
            "windows": [{"id": "primary", "usedPercent": 100,
                         "resetsAt": datetime.fromtimestamp(time.time() + 3600, timezone.utc).isoformat()}]}}]}
        from ai_team_hub import model_watch
        self.watch = model_watch

    def scan(self):
        with patch.object(self.watch, "_t3", side_effect=[self.rows, self.usage]) as reader:
            result = self.watch.scan(self.project)
            self.assertEqual([c.args[1:] for c in reader.call_args_list],
                             [("thread", "list", "--json"), ("usage", "limits")])
            return result

    def test_only_new_failures_of_registered_active_roles_emit_one_message_no_model_switch(self):
        state = core.state_path(self.key).read_bytes()
        first = self.scan()
        self.assertEqual(first["tracked"], 1)
        self.assertEqual([a["role_id"] for a in first["alerts"]], ["dev"])
        self.scan()
        self.assertEqual(len(core.load_inbox(self.key, "tech-director")), 1)
        self.rows[0].update(latestRunId="run-2", status="cancelled")
        self.assertEqual(self.scan()["alerts"], [])
        self.rows[0].update(latestRunId="run-3", status="failed")
        self.scan()
        self.assertEqual(len(core.load_inbox(self.key, "tech-director")), 2)
        self.assertEqual(core.state_path(self.key).read_bytes(), state)
        self.assertFalse(core.load_pending_actions(self.key))
        runtime = " ".join(p.read_text(encoding="utf-8") for p in core.runtime_dir(self.key).rglob("*.json"))
        self.assertNotIn("hidden@example.com", runtime)
        self.assertNotIn("private thread contents", runtime)
        view = core.load_project_bundle(self.project)
        self.assertEqual(view["model_watch"]["status"], "ok")
        self.assertEqual(view["model_health"][0]["status"], "exhausted")

    def test_failure_does_not_erase_quota_or_expose_command_output(self):
        self.scan()
        with patch.object(self.watch, "_t3", side_effect=OSError("sensitive error")):
            status = self.watch.scan(self.project)
        self.assertEqual(status["status"], "error")
        self.assertNotIn("sensitive", json.dumps(status))
        self.assertEqual(len(status["alerts"]), 1)
        self.assertEqual(core.load_project_bundle(self.project)["model_health"][0]["status"], "exhausted")
        with patch("time.time", return_value=time.time()+500):
            self.assertEqual(self.watch.summary(self.key)["status"], "stale")

    def test_watcher_skips_busy_and_ambiguous_results(self):
        for kwargs in ({"waitingForInput": True}, {"pendingBackgroundTasks": ["task"]},
                       {"movedTo": "unrelated"}, {"latestRunId": None}, {"status": "running"}):
            defaults = {"threadId": "t-dev", "status": "failed", "latestRunId": "unsafe"}
            self.rows[0] = {**defaults, **kwargs}
            self.scan()
        self.assertEqual(core.load_inbox(self.key, "tech-director"), [])
        self.assertFalse(core.load_pending_actions(self.key))

    def test_stop_does_not_touch_another_process_and_disabled_projects_stay_off(self):
        self.assertEqual(self.watch.summary(self.key)["status"], "off")
        with patch("subprocess.Popen") as spawn:
            self.watch.resume_enabled()
            self.assertFalse(spawn.called)
            self.watch.stop(self.project)
            self.assertEqual(self.watch.summary(self.key)["status"], "off")
