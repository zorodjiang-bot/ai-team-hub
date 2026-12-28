"""Contract impact must report downstream obligations even on an upstream-only diff."""

import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ai_team_hub import cli, core, impact, mcp_server, team_sync


class ContractImpactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name) / "home"
        self.root = Path(tmp.name) / "project"
        self.root.mkdir()
        paths = patch.multiple(core, HUB_DATA_ROOT=home, HUB_REGISTRY_PATH=home / "hub.json",
                               RUNTIME_ROOT=home / "runtime")
        paths.start()
        self.addCleanup(paths.stop)
        self.key = core.init_project_team(self.root, template="quant-research")["project_key"]

    def save(self, name="report", **fields):
        return team_sync.upsert_contract(self.root, name=name, owner_role="data-lead", **fields)

    def preview(self, *paths):
        return team_sync.contract_impact(self.root, changed_paths=list(paths))

    def test_retired_owner_no_longer_masks_gaps_and_can_return(self):
        self.save(watched_paths=["data/"], impacted_roles=["qa-verifier"])
        rt = core.load_runtime_state(self.key)
        rt["roles"]["data-lead"] = {"status": "retired"}
        core.save_runtime_state(self.key, rt)
        r = self.preview("data/source.py")
        self.assertEqual(r["direct_roles"], [])
        self.assertEqual(r["ownership"], {})
        self.assertEqual(r["unowned_paths"], ["data/source.py"])
        self.assertEqual(r["impacted_roles"], ["qa-verifier"])
        self.assertIn("retired", str(r["warnings"]))
        self.assertIn("data-lead", str(r["warnings"]))
        self.assertEqual(self.preview("tests/source.py")["warnings"], [])
        rt["roles"]["data-lead"]["status"] = "active"
        core.save_runtime_state(self.key, rt)
        self.assertEqual(self.preview("data/source.py")["direct_roles"], ["data-lead"])

    def test_disabled_role_does_not_mask_shared_or_vacant_ownership(self):
        roles = [
            {"role_id": "old", "enabled": False, "owned_paths": ["src/", "legacy/"]},
            {"role_id": "current", "auto_triage_target": False, "owned_paths": ["src/"]},
        ]
        r = impact.preview(roles, [], ["src/main", "legacy/main"])
        self.assertEqual(r["direct_roles"], ["current"])
        self.assertEqual(r["unowned_paths"], ["legacy/main"])
        self.assertTrue(any("old" in w and "disabled" in w for w in r["warnings"]))

    def test_inactive_contract_roles_are_flagged_even_without_matching_ownership(self):
        c = self.save(watched_paths=["api/"], impacted_roles=["qa-verifier"])
        rt = core.load_runtime_state(self.key)
        rt["roles"].update({"data-lead": {"status": "retired"}, "qa-verifier": {"status": "retired"}})
        core.save_runtime_state(self.key, rt)
        r = self.preview("api/input")
        self.assertEqual(r["contracts"][0]["impacted_roles"], ["qa-verifier"])
        for role in ("data-lead", "qa-verifier"):
            self.assertTrue(any(c["id"] in w and role in w and "retired" in w for w in r["warnings"]))

    def test_owner_gap_is_checked_per_contract_and_path_not_for_the_whole_diff(self):
        c = self.save(watched_paths=["api/", "data/"], impacted_roles=["qa-verifier"])
        other = self.save("other", watched_paths=["api/"], impacted_roles=["data-lead"])
        r = self.preview("api/schema", "data/source")
        self.assertEqual(r["direct_roles"], ["data-lead"])
        self.assertTrue(any(c["id"] in w and "data-lead" in w and "api/schema" in w for w in r["warnings"]))
        self.assertNotIn(other["id"], str(r["warnings"]))
        self.assertNotIn("data/source", str(r["warnings"]))
        self.assertEqual(self.preview("data/source")["warnings"], [])

    def test_upstream_only_diff_still_requires_downstream_review(self):
        c = self.save(watched_paths=[r".\data\**\*.json", "data/**/*.json", "config/"],
                      impacted_roles=["qa-verifier", "strategy-lead", "qa-verifier"])
        self.assertEqual(c["watched_paths"], ["data/**/*.json", "config/"])
        before = {p: p.read_bytes() for p in core.runtime_dir(self.key).rglob("*") if p.is_file()}
        r = self.preview("data/a.json", r"data\中 文\b.json", "data/a.json", "data/raw.csv",
                         "config/params.toml", "database/a.json")
        self.assertEqual(r["direct_roles"], ["data-lead"])
        self.assertEqual(r["impacted_roles"], ["qa-verifier", "strategy-lead"])
        self.assertEqual(r["unowned_paths"], ["config/params.toml", "database/a.json"])
        self.assertEqual(r["contracts"][0]["matched_paths"],
                         ["config/params.toml", "data/a.json", "data/中 文/b.json"])
        self.assertEqual(set(r["review"]), {"contracts", "runtime", "tests", "docs", "rollback"})
        self.assertIn(c["id"], r["review"]["contracts"])
        self.assertIn("strategy-lead", r["review"]["contracts"])
        self.assertFalse(r["review"]["tests"])
        self.assertEqual(before, {p: p.read_bytes() for p in core.runtime_dir(self.key).rglob("*") if p.is_file()})

    def test_globs_are_rooted_and_single_star_never_crosses_components(self):
        self.save(watched_paths=["data/*.py", "tests/case?.txt", "config/a.yml"],
                  impacted_roles=["strategy-lead"])
        r = self.preview("data/a/b.py", "tests/case01.txt", "other/config/a.yml", "config/a.ymlx")
        self.assertEqual(r["contracts"], [])
        self.assertEqual(r["direct_roles"], ["data-lead", "qa-verifier"])
        hits = self.preview("data/b.py", "tests/case1.txt", "config/a.yml")["contracts"]
        self.assertEqual(len(hits[0]["matched_paths"]), 3)

    def test_explicit_wrong_case_suggests_rule_without_conflating_distinct_files(self):
        c = self.save(watched_paths=["data/**/Report.py"], impacted_roles=["qa-verifier"])
        r = self.preview(r"Data\day\report.py")
        self.assertEqual(r["contracts"], [])
        self.assertEqual(r["direct_roles"], [])
        self.assertTrue(any("data-lead" in w and "data/" in w for w in r["warnings"]))
        self.assertTrue(any(c["id"] in w and "data/**/Report.py" in w for w in r["warnings"]))
        self.assertEqual(self.preview("data/day/Report.py")["warnings"], [])
        self.assertEqual(self.preview("data/day/other.py")["warnings"], [])

    def test_explicit_directory_missing_slash_gets_hint_not_an_implicit_match(self):
        c = self.save(watched_paths=["data/vendor/"], impacted_roles=["qa-verifier"])
        r = self.preview("data/vendor")
        self.assertEqual(r["contracts"], [])
        self.assertTrue(any(c["id"] in w and "data/vendor/" in w for w in r["warnings"]))
        self.assertEqual(self.preview("data/vendor/")["impacted_roles"], ["qa-verifier"])
        self.assertEqual(self.preview("data/vendor2")["warnings"], [])

    def test_git_paths_do_not_get_manual_typo_hints(self):
        self.save(watched_paths=["data/vendor/", "data/File.py"], impacted_roles=["qa-verifier"])
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, capture_output=True)
        (self.root / "data").mkdir()
        (self.root / "data" / "vendor").touch()
        (self.root / "data" / "file.py").touch()
        r = team_sync.contract_impact(self.root)
        self.assertEqual(r["warnings"], [])
        self.assertEqual(r["contracts"], [])
        self.assertIn("data/vendor", r["changed_paths"])

    def test_shared_file_combines_all_owners_and_contracts_without_self_exclusion(self):
        roles = [{"role_id": "alpha", "owned_paths": ["src/*.py"]},
                 {"role_id": "beta", "owned_paths": ["src/"]}]
        contracts = [dict(id=rid, name=rid, owner_role="former", watched_paths=["src/"],
                          impacted_roles=[rid]) for rid in ("beta", "alpha")]
        report = impact.preview(roles, contracts, ["src", "src/mod.py", "Src/mod.py"])
        self.assertEqual(report["direct_roles"], ["alpha", "beta"])
        self.assertEqual(report["impacted_roles"], ["alpha", "beta"])
        self.assertEqual([h["id"] for h in report["contracts"]], ["alpha", "beta"])
        self.assertEqual(report["unowned_paths"], ["Src/mod.py", "src"])
        self.assertIn("former", str(report["warnings"]))

    def test_review_keys_and_tool_schema_stay_in_sync(self):
        schema = next(t["inputSchema"] for t in mcp_server.TOOLS if t["name"] == "team_sync")
        self.assertIn("impact", schema["properties"]["action"]["enum"])
        self.assertTrue({"watched_paths", "impacted_roles", "changed_paths", "base", "head"}
                        <= schema["properties"].keys())
        skill = core.resource_path("skills", "ship-clean", "SKILL.md").read_text(encoding="utf-8")
        for key in self.preview()["review"]:
            self.assertIn(f"| {key} |", skill)

    def test_old_writers_keep_fields_new_writers_can_clear_and_peers_preserve(self):
        self.save(watched_paths=["data/"], impacted_roles=["strategy-lead"])
        updated = self.save(summary="new summary")
        self.assertEqual(updated["watched_paths"], ["data/"])
        bundle = team_sync.build_local_sync_bundle(self.root)
        team_sync.save_contracts(self.key, [])
        team_sync.merge_sync_bundle(self.root, bundle)
        self.assertEqual(self.preview("data/x")["impacted_roles"], ["strategy-lead"])
        cleared = self.save(impacted_roles=[])
        self.assertEqual(cleared["impacted_roles"], [])
        self.assertTrue(self.preview("data/x")["warnings"])
        self.assertEqual(self.save(watched_paths=[])["watched_paths"], [])

    def test_legacy_drift_and_lifecycle_never_produce_silent_clearance(self):
        legacy = self.save("old", consumers="free text")
        draft = self.save("next", watched_paths=["data/"], status="draft", impacted_roles=["qa-verifier"])
        self.save("retired", status="deprecated", watched_paths=["data/"], impacted_roles=["data-lead"])
        records = team_sync.load_contracts(self.key)
        records.append(dict(legacy, id="drift", watched_paths=["data/"], impacted_roles=["former-role"]))
        team_sync.save_contracts(self.key, records)
        r = self.preview("data/x")
        warnings = str(r["warnings"])
        self.assertIn(legacy["id"], warnings)
        self.assertIn(draft["id"], warnings)
        self.assertIn("former-role", warnings)
        self.assertEqual([c["id"] for c in r["contracts"]], ["drift"])
        self.assertEqual(r["impacted_roles"], ["former-role"])

    def test_reject_invalid_configuration_before_write(self):
        for value in ("../a", "D:\\user", "/root", "a/../b", "", "  ", 42):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.save(watched_paths=[value])
        for fields in ({"watched_paths": "data/"}, {"impacted_roles": "qa-verifier"},
                       {"impacted_roles": ["missing"]}):
            with self.assertRaises(ValueError):
                self.save(**fields)
        self.assertEqual(team_sync.load_contracts(self.key), [])
        with self.assertRaises(ValueError):
            team_sync.contract_impact(self.root, changed_paths=[], base="HEAD")
        with self.assertRaises(ValueError):
            self.preview("..\\a")
        self.assertEqual(self.preview()["changed_paths"], [])

    def test_cli_mcp_roundtrip(self):
        def command(*args):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(["contract", *args, "--project", str(self.root)]), 0)
            return json.loads(out.getvalue())

        def mcp(action, **kwargs):
            return mcp_server.dispatch_tool("team_sync", dict(project=str(self.root), action=action, **kwargs))

        command("set", "--owner", "data-lead", "--name", "api", "--watch", "data/",
                "--watch", "scripts/", "--impact-role", "strategy-lead")
        self.assertEqual(mcp("impact", changed_paths=["scripts/x"])["impacted_roles"], ["strategy-lead"])
        mcp("upsert_contract", name="api", role_id="data-lead",
            watched_paths=["tests/"], impacted_roles=["data-lead"])
        r = command("impact", "--path", "tests/y", "--path", "scripts/x")
        self.assertEqual(r, mcp("impact", changed_paths=["scripts/x", "tests/y"]))
        self.assertEqual(r["impacted_roles"], ["data-lead"])
        self.assertEqual(r["contracts"][0]["matched_paths"], ["tests/y"])
        command("set", "--owner", "data-lead", "--name", "api", "--clear-watches", "--clear-impact-roles")
        cleared = mcp("list_contracts")["contracts"][0]
        self.assertEqual((cleared["watched_paths"], cleared["impacted_roles"]), ([], []))

    def test_redirected_cli_json_round_trips_paths_on_legacy_windows_code_pages(self):
        # Frozen Windows executables can use the ANSI code page for pipes.
        data = self.preview("data/原始 文件.py", "tests/新样例.txt")
        pipe = io.BytesIO()
        with io.TextIOWrapper(pipe, encoding="cp936") as stream, contextlib.redirect_stdout(stream):
            cli._print_json(data)
            stream.flush()
            self.assertEqual(json.loads(pipe.getvalue().decode("utf-8")), data)

    def test_linked_worktree_uses_shared_contracts_but_its_own_changes(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)
        git("init", "-q")
        git("add", ".ai-team")
        git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "init")
        other = self.root.parent / "linked"
        git("worktree", "add", "--detach", str(other), "HEAD")
        self.save(watched_paths=["data/"], impacted_roles=["strategy-lead"])
        (other / "data").mkdir()
        (other / "data" / "x").touch()
        self.assertEqual(team_sync.contract_impact(self.root)["changed_paths"], [])
        self.assertEqual(team_sync.contract_impact(other)["impacted_roles"], ["strategy-lead"])
