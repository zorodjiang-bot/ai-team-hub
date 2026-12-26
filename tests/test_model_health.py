"""Shared provider health with isolated, temporary per-project runtimes."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_team_hub import core
from ai_team_hub import model_health as health


PRIMARY = {"provider": "account-1", "model": "one", "effort": "high"}
SIBLING = {"provider": "account-1", "model": "two"}
OTHER = {"provider": "account-2", "model": "one"}
MODELS = [PRIMARY, SIBLING, OTHER]


class TestModelHealth(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        location = patch.object(core, "RUNTIME_ROOT", self.root)
        location.start()
        self.addCleanup(location.stop)

    def test_no_health_evidence_has_no_side_effects(self):
        self.assertEqual(health.summary("p", now=20), [])
        self.assertEqual(health.unavailable("p", MODELS, now=20), {})
        self.assertFalse(list(self.root.iterdir()))

    def test_instance_failures_block_siblings_only_in_same_project(self):
        for code, seconds in (("quota", 900), ("rate_limit", 60), ("unavailable", 120)):
            with self.subTest(code=code):
                row = health.record_rejection(code, PRIMARY, code, now=100)
                self.assertEqual(row["until"], 100 + seconds)
                self.assertEqual(row["model"], "")
                self.assertEqual(set(health.unavailable(code, MODELS, now=101)),
                                 {("account-1", "one"), ("account-1", "two")})
                self.assertEqual(health.unavailable("another-project", MODELS, now=101), {})
                self.assertEqual(health.unavailable(code, MODELS, now=100 + seconds), {})

    def test_retry_after_and_missing_model_scope(self):
        health.record_rejection("p", PRIMARY, "model_not_found", retry_after=25, now=100)
        self.assertEqual(set(health.unavailable("p", MODELS, now=124)), {("account-1", "one")})
        row, = health.summary("p", now=124)
        self.assertEqual((row["provider"], row["model"], row["until"]), ("account-1", "one", 125))
        self.assertEqual(row["status"], "cooldown")
        self.assertIsNone(row["remaining_percent"])
        self.assertEqual(health.unavailable("p", MODELS, now=125), {})

    def test_shorter_second_rejection_does_not_mask_outstanding_limit(self):
        health.record_rejection("p", PRIMARY, "quota", retry_after=500, now=10)
        health.record_rejection("p", SIBLING, "rate_limit", retry_after=5, now=12)
        row, = health.summary("p", now=40)
        self.assertEqual(row["until"], 510)
        self.assertIn("额度", row["reason"])

    def test_success_in_other_model_clears_shared_but_not_individual_failures(self):
        health.record_rejection("p", PRIMARY, "model_not_found", now=10)
        health.record_rejection("p", SIBLING, "unavailable", now=10)
        health.record_rejection("p", OTHER, "rate_limit", now=10)
        health.record_success("p", SIBLING, now=11)
        self.assertEqual(set(health.unavailable("p", MODELS, now=12)), {("account-1", "one"), ("account-2", "one")})
        health.record_success("p", PRIMARY, now=13)
        self.assertEqual(set(health.unavailable("p", MODELS, now=14)), {("account-2", "one")})

    def test_bad_failure_or_retry_does_not_poison_health(self):
        for failure, retry in (("timeout", 60), ("cancelled", None), ("task_failed", None),
                               ("quota", 0), ("quota", True), ("quota", -2), ("quota", "5")):
            with self.subTest(failure=failure, retry=retry), self.assertRaises(ValueError):
                health.record_rejection("p", PRIMARY, failure, retry, now=0)
        with self.assertRaises(ValueError):
            health.record_rejection("../other", PRIMARY, "quota", now=5)
        self.assertFalse(list(self.root.iterdir()))

    def test_usage_blocks_only_explicit_zero_until_window_resets(self):
        windows = [
            {"provider": "account-1", "remaining_percent": 0, "reset_at": "1970-01-01T00:03:00Z"},
            {"provider": "account-1", "remaining_percent": 8.25, "reset_at": 400},
            {"provider": "account-2", "remaining_percent": 0.01, "reset_at": 500},
        ]
        rows = health.sync_usage("p", windows, now=100)
        self.assertEqual([(r["provider"], r["status"], r["remaining_percent"], r["until"]) for r in rows],
                         [("account-1", "exhausted", 0, 180), ("account-2", "low", 0.01, 500)])
        self.assertEqual(set(health.unavailable("p", MODELS, now=179)), {("account-1", "one"), ("account-1", "two")})
        self.assertEqual(health.unavailable("another", MODELS, now=110), {})
        self.assertEqual(health.unavailable("p", MODELS, now=180), {})
        self.assertEqual(health.summary("p", now=180)[0]["remaining_percent"], 8.25)
        self.assertEqual(health.summary("p", now=400)[0]["status"], "unknown")
        self.assertIsNone(health.summary("p", now=400)[0]["remaining_percent"])

    def test_success_never_erases_active_zero_quota_evidence(self):
        health.record_rejection("p", PRIMARY, "rate_limit", retry_after=500, now=1)
        health.sync_usage("p", [
            {"provider": "account-1", "remaining_percent": 0, "reset_at": 200},
            {"provider": "account-1", "remaining_percent": 0, "reset_at": 160},
        ], now=2)
        health.record_success("p", SIBLING, now=3)
        row, = health.summary("p", now=4)
        self.assertEqual((row["status"], row["until"], row["remaining_percent"]), ("exhausted", 200, 0))
        self.assertEqual(len(health.unavailable("p", MODELS, now=199)), 2)
        self.assertEqual(health.unavailable("p", MODELS, now=200), {})

    def test_sync_preserves_unexpired_refusal_and_does_not_store_extra_fields(self):
        health.record_rejection("p", PRIMARY, "unavailable", retry_after=15, now=1)
        row, = health.sync_usage("p", [
            {"provider": "account-1", "remaining_percent": 60, "reset_at": 500, "token": "secret"},
        ], now=2)
        self.assertEqual((row["status"], row["until"], row["remaining_percent"]), ("cooldown", 16, 60))
        self.assertEqual(len(health.unavailable("p", MODELS, now=3)), 2)
        self.assertEqual(health.summary("p", now=16)[0]["status"], "available")
        self.assertNotIn("secret", (self.root / "p" / "model_health.json").read_text(encoding="utf-8"))

    def test_incomplete_or_expired_evidence_stays_unknown(self):
        for window in ({}, {"remaining_percent": 0}, {"reset_at": 30},
                       {"remaining_percent": None, "reset_at": 30}, {"remaining_percent": 0, "reset_at": 4}):
            with self.subTest(window=window):
                row, = health.sync_usage("p", [dict(window, provider="account-1")], now=5)
                self.assertEqual(row["status"], "unknown")
                self.assertIsNone(row["remaining_percent"])
                self.assertIsNone(row["until"])
                self.assertEqual(health.unavailable("p", MODELS, now=6), {})

    def test_shared_and_model_specific_windows_are_isolated_and_both_apply(self):
        rows = health.sync_usage("p", [
            {"provider": "account-1", "model": "one", "remaining_percent": 0, "reset_at": 50},
            {"provider": "account-1", "model": "two", "remaining_percent": 90, "reset_at": 100},
            {"provider": "account-1", "remaining_percent": 0, "reset_at": 25},
        ], now=5)
        self.assertEqual([(r["model"], r["remaining_percent"]) for r in rows], [("", 0), ("one", 0), ("two", 90)])
        self.assertEqual(len(health.unavailable("p", MODELS, now=24)), 2)
        self.assertEqual(set(health.unavailable("p", MODELS, now=25)), {("account-1", "one")})
        health.record_success("p", PRIMARY, now=30)
        self.assertEqual(set(health.unavailable("p", MODELS, now=49)), {("account-1", "one")})
        self.assertEqual(health.unavailable("p", MODELS, now=50), {})

    def test_invalid_model_scope_cannot_silently_block_a_whole_provider(self):
        for model in (False, 0, [], " ", "x\ny"):
            with self.subTest(model=model), self.assertRaises(ValueError):
                health.sync_usage("p", [
                    {"provider": "account-1", "model": model, "remaining_percent": 0, "reset_at": 100},
                ], now=1)

    def test_malformed_usage_is_rejected_before_replacing_evidence(self):
        good = {"provider": "account-1", "remaining_percent": 0, "reset_at": 100}
        health.sync_usage("p", [good], now=1)
        for bad in [None, {}, [False], [{}], [dict(good, provider=" ")],
                    *[[dict(good, remaining_percent=v)] for v in (True, -0.1, 101, "50", float("nan"))],
                    *[[dict(good, reset_at=v)] for v in (False, float("inf"), -3, "invalid", "2030-01-01T00:00:00")]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                health.sync_usage("p", bad, now=2)
        self.assertEqual(len(health.unavailable("p", MODELS, now=3)), 2)
