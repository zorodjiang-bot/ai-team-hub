"""T3 limits parsing from synthetic snapshots, without accounts or a server."""
import unittest

from ai_team_hub import model_policy


MODELS = model_policy.normalize_catalog([
    {"driverKind": "codex", "providerInstanceId": "codex", "models": [{"id": "one"}, {"id": "two"}]},
    {"driverKind": "antigravity", "providerInstanceId": "antigravity", "models": [
        {"id": "gemini-a"}, {"id": "gemini-b"}, {"id": "claude-c"},
    ]},
    {"driverKind": "opencode", "providerInstanceId": "team", "models": [
        {"id": "x/one"}, {"id": "x/two"}, {"id": "y/one"},
    ]},
])
CHECKED = "1970-01-01T00:20:00Z"
WINDOW = {"id": "primary", "usedPercent": 100, "remainingPercent": 0, "resetsAt": "1970-01-01T02:00:00Z"}


def account(driver, *windows, checked=CHECKED):
    return {"driver": driver, "id": "private", "limits": {"checkedAt": checked, "windows": list(windows)}}


class TestT3Limits(unittest.TestCase):
    def parse(self, *accounts, sources=None, models=MODELS):
        from ai_team_hub.t3_limits import usage_windows

        return usage_windows({"accounts": list(accounts), "quotaSources": sources or []}, models, now=1800)

    def test_instance_windows_do_not_leak_metadata_or_treat_rounded_zero_as_exhaustion(self):
        windows = self.parse(account("codex", dict(WINDOW, usedPercent=99.75, label="private"),
                                     dict(WINDOW, id="secondary", usedPercent=100.1)))
        self.assertEqual(windows, [
            {"provider": "codex", "model": "", "remaining_percent": 0.25, "reset_at": 7200},
            {"provider": "codex", "model": "", "remaining_percent": 0, "reset_at": 7200},
        ])

    def test_unknown_ambiguous_and_nonstandard_instances_are_not_attributed_by_driver(self):
        row = account("codex", WINDOW)
        other = {"provider": "codex-test", "driverKind": "codex", "model": "one"}
        self.assertEqual(self.parse(row, row), [])
        self.assertEqual(self.parse(row, models=[*MODELS, other]), [])
        self.assertEqual(self.parse(row, models=[other]), [])
        self.assertEqual(self.parse(account("opencode", WINDOW), account("unknown", WINDOW)), [])

    def test_only_live_confirmed_limits_survive(self):
        for checked in (None, "bad", "1970-01-01T00:14:59Z", "1970-01-01T00:31:00Z", "1970-01-01T00:20:00"):
            with self.subTest(checked=checked):
                self.assertEqual(self.parse(account("codex", WINDOW, checked=checked)), [])
        for overrides in ({"resetsAt": "1970-01-01T00:30:00Z"}, {"resetsAt": None},
                          {"overageAllowed": True}, {"id": "misc"}, {"usedPercent": None},
                          {"usedPercent": -1}, {"usedPercent": "100"}, {"usedPercent": True},
                          {"usedPercent": float("nan")}, {"usedPercent": float("inf")}):
            with self.subTest(overrides=overrides):
                self.assertEqual(self.parse(account("codex", dict(WINDOW, **overrides))), [])
        self.assertEqual(len(self.parse(account("codex", WINDOW, checked="1970-01-01T08:15:00+08:00"))), 1)

    def test_gemini_quota_never_blocks_other_families_or_overrides_a_model_scope(self):
        rows = self.parse(account("antigravity",
                                  dict(WINDOW, id="gemini-5h"),
                                  dict(WINDOW, id="gemini-weekly", modelIds=["gemini-b", "claude-c"]),
                                  dict(WINDOW, id="3p-weekly"),
                                  dict(WINDOW, id="gemini-unknown")))
        self.assertEqual([r["model"] for r in rows], ["gemini-a", "gemini-b", "gemini-b"])

    def test_quota_sources_require_unambiguous_instance_and_intersect_both_scope_filters(self):
        scoped = dict(WINDOW, modelIds=["x/two", "y/one"], providerIds=["x"])
        source = {"checkedAt": CHECKED, "accounts": [{"windows": [scoped]}]}
        self.assertEqual(self.parse(sources=[source]), [])
        self.assertEqual(self.parse(sources=[dict(source, providerInstanceId="missing")]), [])
        expected = [{"provider": "team", "model": "x/two", "remaining_percent": 0, "reset_at": 7200}]
        self.assertEqual(self.parse(sources=[dict(source, providerInstanceId="team")]), expected)
        entry = {"providerInstanceId": "team", "windows": [scoped]}
        self.assertEqual(self.parse(sources=[dict(source, accounts=[entry])]), expected)
        self.assertEqual(self.parse(sources=[dict(source, accounts=[entry, entry])]), [])
        self.assertEqual(self.parse(sources=[dict(source, providerInstanceId="codex", accounts=[entry])]), [])

    def test_unknown_restrictions_never_turn_into_instance_wide_exhaustion(self):
        for scope in ({"modelIds": []}, {"providerIds": None}, {"modelIds": "one"}, {"modelIds": ["missing"]}):
            with self.subTest(scope=scope):
                self.assertEqual(self.parse(account("codex", dict(WINDOW, **scope))), [])
