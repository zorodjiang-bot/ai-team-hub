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
