"""Role model configuration and T3 selection without starting any threads."""

import unittest

from ai_team_hub import model_policy as policy


class TestModelPolicy(unittest.TestCase):
    def test_legacy_default_only_applies_to_missing_primary(self):
        self.assertEqual(policy.normalize_chain({}), [
            {"provider": "antigravity", "model": "gemini-4-neon", "effort": "xhigh"}
        ])
        role = {
            "model_binding": {"provider": " first ", "model": " m ", "effort": " high "},
            "model_fallbacks": [{"provider": "other", "model": "m"}, {"provider": "first", "model": "n"}],
        }
        self.assertEqual(policy.normalize_chain(role), [
            {"provider": "first", "model": "m", "effort": "high"},
            {"provider": "other", "model": "m", "effort": "default"},
            {"provider": "first", "model": "n", "effort": "default"},
        ])

    def test_invalid_bindings_are_never_silently_replaced(self):
        entry = {"provider": "first", "model": "m"}
        for value in (None, 0, "", {}, [], {"provider": "p"}, {"model": "m"},
                      dict(entry, provider=" "), dict(entry, model=False), dict(entry, effort=None),
                      dict(entry, effort=""), dict(entry, model="a\nb")):
            for role in ({"model_binding": value}, {"model_fallbacks": [value]}):
                with self.subTest(role=role), self.assertRaises(ValueError):
                    policy.normalize_chain(role)
        for value in ("", {}, None, False, [dict(entry, effort="high")], [dict(entry, provider="first ")]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                policy.normalize_chain({"model_binding": entry, "model_fallbacks": value})


class TestModelCatalog(unittest.TestCase):
    def test_preserves_exact_instance_and_supported_options_only(self):
        provider = {
            "providerInstanceId": "codex-two", "driverKind": "codex", "displayName": "Work",
            "constraints": [], "canRunChildTask": False, "token": "private",
            "models": [{
                "id": "gpt-6.3-astra", "label": "Astra", "private": "secret",
                "options": [
                    {"id": "fastMode", "values": [True, False]},
                    {"id": "reasoningEffort", "values": ["low", "high", "high"], "default": "high"},
                ],
            }],
        }
        rows = policy.normalize_catalog([provider, dict(provider, providerInstanceId="codex-one")])
        self.assertEqual([m["provider"] for m in rows], ["codex-two", "codex-one"])
        self.assertEqual(rows[0]["driverKind"], "codex")
        self.assertEqual(rows[0]["model"], "gpt-6.3-astra")
        self.assertIn("Astra", rows[0]["label"])
        self.assertEqual(rows[0]["context_tier"], "large_1m")
        self.assertEqual(rows[0]["option_id"], "reasoningEffort")
        self.assertEqual(rows[0]["efforts"], ["low", "high"])
        self.assertEqual(rows[0]["effort"], "high")
        self.assertNotIn("private", str(rows))
        self.assertNotIn("secret", str(rows))

    def test_omitted_defaults_and_empty_options_do_not_invent_strength(self):
        rows = policy.normalize_catalog([{
            "providerInstanceId": "p", "models": [
                {"id": "m", "options": None}, {"id": "n", "options": []},
                {"id": "o", "options": [{"id": "variant", "values": ["t3:default", "minimal"], "default": "t3:default"}]},
                {"id": "q", "options": [{"id": "thought_level", "values": ["deep"]}]},
            ],
        }])
        self.assertEqual([(m["option_id"], m["efforts"], m["effort"]) for m in rows], [
            ("", [], "default"), ("", [], "default"),
            ("variant", ["minimal"], "default"), ("thought_level", ["deep"], "default"),
        ])

    def test_constraints_and_disabled_flags_exclude_providers_or_models(self):
        provider = {"providerInstanceId": "p", "models": [{"id": "m"}]}
        for fields in ({"disabled": True}, {"enabled": False}, {"available": False},
                       {"constraints": ["Provider instance is disabled."]},
                       {"constraints": ["Provider is not authenticated."]}):
            with self.subTest(fields=fields):
                self.assertEqual(policy.normalize_catalog([dict(provider, **fields)]), [])
                self.assertEqual(policy.normalize_catalog([dict(provider, models=[dict(id="m", **fields)])]), [])

    def test_partial_catalog_only_lists_enabled_instances_with_omissions(self):
        providers = [
            {"providerInstanceId": "claudeAgent", "omittedModels": 9, "constraints": ["Provider instance is disabled."]},
            {"providerInstanceId": "inactive", "omittedModels": 8, "enabled": False},
            {"providerInstanceId": "disabled", "omittedModels": 7, "disabled": True},
            {"providerInstanceId": "offline", "omittedModels": 6, "available": False},
            {"providerInstanceId": "z", "omittedModels": 2, "canRunChildTask": False},
            {"providerInstanceId": "complete", "omittedModels": 0},
            {"providerInstanceId": "unspecified", "omittedModels": None},
            {"providerInstanceId": "a", "omittedModels": 1, "constraints": []},
            {"providerInstanceId": " z ", "omittedModels": 4},
            {"provider": "compact", "model": "m"},
        ]
        self.assertEqual(policy.partial_providers(providers), ["a", "z"])
        self.assertEqual(policy.partial_providers([]), [])

    def test_invalid_omission_counts_do_not_silently_mark_a_catalog_complete(self):
        for bad in (None, {}, [None], [{}], [{"providerInstanceId": " ", "omittedModels": 1}],
                    [{"omittedModels": 1}], [{"provider": "p", "omittedModels": 1}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                policy.partial_providers(bad)
        for count in (-1, 1.2, "0", True, False, []):
            with self.subTest(count=count), self.assertRaises(ValueError):
                policy.partial_providers([{"providerInstanceId": "p", "omittedModels": count}])

    def test_compact_catalog_round_trip_and_duplicate_protection(self):
        row = {"provider": "p", "model": "m", "option_id": "effort", "efforts": ["max"], "effort": "max"}
        models = policy.normalize_catalog([row, row])
        self.assertEqual(len(models), 1)
        self.assertEqual(models[0]["efforts"], ["max"])
        self.assertEqual(models[0]["effort"], "max")
        self.assertEqual(models[0]["option_id"], "effort")
        self.assertEqual(policy.normalize_catalog(models), models)
        with self.assertRaises(ValueError):
            policy.normalize_catalog([row, dict(row, efforts=["low"])])

    def test_malformed_catalog_does_not_become_a_generic_instance(self):
        for bad in (None, {}, [None], [{"driverKind": "codex", "models": [{"id": "m"}]}],
                    [{"providerInstanceId": "p", "models": [{}]}], [{"provider": "p", "model": " "}],
                    [{"providerInstanceId": "p", "models": [{"id": "m", "options": "bad"}]}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                policy.normalize_catalog(bad)


class TestModelSelection(unittest.TestCase):
    def setUp(self):
        self.role = {
            "model_binding": {"provider": "p", "model": "m", "effort": "high"},
            "model_fallbacks": [
                {"provider": "other", "model": "m", "effort": "low"},
                {"provider": "p", "model": "n"},
            ],
        }
        self.models = [
            {"provider": "p", "model": "n"},
            {"provider": "other", "model": "m", "option_id": "effort", "efforts": ["low"]},
            {"provider": "p", "model": "m", "option_id": "reasoningEffort", "efforts": ["high"]},
        ]

    def test_role_order_beats_catalog_order_and_uses_provider_specific_options(self):
        for option in ("variant", "thought_level", "reasoningEffort", "effort"):
            with self.subTest(option=option):
                self.models[-1]["option_id"] = option
                result = policy.select_model(self.role, self.models)
                self.assertEqual(result["status"], "ready")
                self.assertEqual(result["index"], 0)
                self.assertEqual(result["binding"], self.role["model_binding"])
                self.assertEqual(result["modelSelection"], {"instanceId": "p", "model": "m", "options": {option: "high"}})
                self.assertEqual(result["skipped"], [])

    def test_unavailable_is_scoped_to_a_single_instance_and_model(self):
        result = policy.select_model(self.role, self.models, unavailable={("p", "m"): "限流"})
        self.assertEqual(result["index"], 1)
        self.assertEqual(result["skipped"], [{"index": 0, "reason": "限流"}])
        self.assertEqual(result["modelSelection"], {"instanceId": "other", "model": "m", "options": {"effort": "low"}})

    def test_wrong_effort_or_disabled_model_is_skipped_without_downgrading(self):
        self.models[2]["efforts"] = ["low"]
        self.models[1]["enabled"] = False
        result = policy.select_model(self.role, self.models)
        self.assertEqual(result["index"], 2)
        self.assertEqual([row["index"] for row in result["skipped"]], [0, 1])
        self.assertIn("high", result["skipped"][0]["reason"])
        self.assertEqual(result["modelSelection"], {"instanceId": "p", "model": "n", "options": {}})

    def test_no_assumptions_about_unsynced_or_partial_catalog(self):
        for catalog in ([], None, [{"provider": "unlisted", "model": "m", "driverKind": "p"}]):
            with self.subTest(catalog=catalog):
                result = policy.select_model(self.role, catalog)
                self.assertEqual(result["status"], "exhausted")
                self.assertIsNone(result["index"])
                self.assertIsNone(result["binding"])
                self.assertIsNone(result["modelSelection"])
                self.assertEqual(len(result["skipped"]), 3)
                self.assertIn("核对", result["reason"])
                self.assertIn("目录未列出", result["skipped"][0]["reason"])
                self.assertNotIn("不可用", result["skipped"][0]["reason"])

    def test_resume_never_loops_back_to_a_previous_model(self):
        self.models[0].update(option_id="variant", efforts=["high"], effort="high")
        result = policy.select_model(self.role, self.models, start_index=2)
        self.assertEqual(result["index"], 2)
        self.assertEqual(result["modelSelection"]["options"], {})
        self.assertEqual(result["binding"]["effort"], "default")
        self.assertEqual(result["skipped"], [])
        self.assertEqual(policy.select_model(self.role, self.models, start_index=3)["status"], "exhausted")
        for bad in (-1, 0.5, False):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                policy.select_model(self.role, self.models, start_index=bad)
