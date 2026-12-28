"""Isolated installation of the bundled review skills."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ai_team_hub import install


class ReviewInstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        self.bundle = Path(tmp.name) / "package" / "skills"
        for name in ("team-os", "ship-clean", "text-debt"):
            (self.bundle / name).mkdir(parents=True)
            (self.bundle / name / "SKILL.md").write_bytes(f"# {name}\n".encode())
        (self.bundle.parent / "global-constitution.md").write_bytes(b"optional template")
        bundled = patch.object(install, "BUNDLED_SKILL", self.bundle / "team-os")
        bundled.start()
        self.addCleanup(bundled.stop)
        for folder in (".codex", ".claude", ".config/opencode", ".gemini",
                       ".t3/userdata/providers/antigravity/instance/config"):
            (self.home / folder).mkdir(parents=True)
        _, targets = install.discover_agent_targets(self.home)
        self.roots = [root for _, root in targets]

    def run_install(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = install.main(["--home", str(self.home), *args])
        self.assertEqual(code, expected, err.getvalue())
        return out.getvalue(), err.getvalue()

    def test_all_installs_three_skills_and_preserves_rule_ownership(self):
        codex = self.home / ".codex/AGENTS.md"
        owned = f"{install.CONSTITUTION_MARKER}\nMy Team OS rules\n".encode()
        codex.write_bytes(owned)
        self.run_install("--all")
        for root in self.roots:
            for name in ("team-os", "ship-clean", "text-debt"):
                self.assertEqual((root / name / "SKILL.md").read_bytes(),
                                 (self.bundle / name / "SKILL.md").read_bytes())
        self.assertEqual(codex.read_bytes(), owned)
        claude = (self.home / ".claude/CLAUDE.md").read_text(encoding="utf-8")
        self.assertEqual(claude.count(install.MARKER_START), 1)
        self.assertNotIn("optional template", claude)
        self.assertNotIn(install.CONSTITUTION_MARKER, claude)
        self.assertFalse(list(self.home.rglob("global-constitution.md")))

    def test_repeat_keeps_identical_review_files_but_updates_team_os(self):
        self.run_install("--no-rules")
        canonical = self.home / ".agents/skills"
        review = canonical / "ship-clean/SKILL.md"
        os.utime(review, (1000000000, 1000000000))
        before = review.stat().st_mtime_ns
        extra = review.with_name("notes.md")
        extra.write_bytes(b"mine")
        (canonical / "team-os/SKILL.md").write_bytes(b"old")
        _, err = self.run_install("--no-rules")
        self.assertEqual(err, "")
        self.assertEqual(review.stat().st_mtime_ns, before)
        self.assertEqual(extra.read_bytes(), b"mine")
        self.assertEqual((canonical / "team-os/SKILL.md").read_bytes(), b"# team-os\n")
        self.assertFalse((self.home / ".codex/AGENTS.md").exists())

    def test_conflicting_client_skips_only_that_skill_on_every_target(self):
        personal = self.roots[-1] / "ship-clean/SKILL.md"
        personal.parent.mkdir(parents=True)
        personal.write_bytes(b"personal")
        for args in (("--dry-run",), ()):
            _, err = self.run_install(*args)
            self.assertIn(str(personal.parent), err)
            self.assertIn("all targets", err)
            self.assertEqual(personal.read_bytes(), b"personal")
            for root in self.roots[:-1]:
                self.assertFalse((root / "ship-clean").exists())
        for root in self.roots:
            self.assertTrue((root / "text-debt/SKILL.md").is_file())
            self.assertTrue((root / "team-os/SKILL.md").is_file())

    def test_existing_incomplete_skill_directory_is_not_claimed(self):
        existing = self.home / ".agents/skills/text-debt"
        existing.mkdir(parents=True)
        (existing / "private.txt").write_bytes(b"local")
        _, err = self.run_install()
        self.assertIn(str(existing), err)
        self.assertEqual((existing / "private.txt").read_bytes(), b"local")
        for root in self.roots:
            self.assertFalse((root / "text-debt/SKILL.md").exists())

    def test_dry_run_reports_all_skills_without_writes(self):
        before = set(self.home.rglob("*"))
        out, _ = self.run_install("--dry-run", "--all")
        self.assertEqual(set(self.home.rglob("*")), before)
        for root in self.roots:
            for name in ("team-os", "ship-clean", "text-debt"):
                self.assertIn(str(root / name), out)

    def test_incomplete_bundle_fails_before_writes(self):
        (self.bundle / "text-debt/SKILL.md").unlink()
        before = set(self.home.rglob("*"))
        _, err = self.run_install(expected=1)
        self.assertIn("text-debt", err)
        self.assertEqual(set(self.home.rglob("*")), before)
