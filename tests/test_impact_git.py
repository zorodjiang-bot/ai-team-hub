"""Exercise impact inputs against isolated Git repositories."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_team_hub.impact_git import changed_files


@unittest.skipUnless(shutil.which("git"), "Git is required")
class ImpactGitTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "主仓库 git"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "-q")
        (self.root / ".gitignore").write_text("*.ignore\n", encoding="utf-8")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.root), "-c", "user.name=Test", "-c", "user.email=test@example.org",
             "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
            encoding="utf-8", env=self.env,
        ).strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "snapshot")
        return self.git("rev-parse", "HEAD")

    def test_unborn_head_and_clean_tree(self):
        self.git("add", ".gitignore")
        (self.root / "new").touch()
        (self.root / "tmp.ignore").touch()
        self.assertEqual(changed_files(self.root), {
            "changed_paths": [".gitignore", "new"], "base": None, "head": None,
        })
        with self.assertRaises(ValueError):
            changed_files(self.root, base="HEAD")
        sha = self.commit()
        self.assertEqual(changed_files(self.root), {"changed_paths": [], "base": sha, "head": None})

    def test_worktree_includes_both_rename_paths_and_index_only_changes(self):
        for name in ("旧 文件", "deleted", "modified", "staged"):
            (self.root / name).write_bytes(b"old")
        sha = self.commit()
        self.git("mv", "旧 文件", "new name")
        (self.root / "staged").write_bytes(b"staged content")
        self.git("add", "staged")
        (self.root / "staged").write_bytes(b"old")
        (self.root / "modified").write_bytes(b"new text")
        (self.root / "deleted").unlink()
        (self.root / "dir").mkdir()
        (self.root / "dir" / "新 文件").touch()
        (self.root / "tmp.ignore").touch()
        before = (self.root / ".git" / "index").read_bytes()
        self.assertEqual(changed_files(str(self.root)), {
            "base": sha, "head": None,
            "changed_paths": ["deleted", "dir/新 文件", "modified", "new name", "staged", "旧 文件"],
        })
        self.assertEqual((self.root / ".git" / "index").read_bytes(), before)

    def test_explicit_commits_use_exact_endpoints_without_worktree_changes(self):
        (self.root / "old").write_bytes(b"content")
        first = self.commit()
        self.git("mv", "old", "new")
        last = self.commit()
        (self.root / "new").unlink()
        (self.root / "extra").touch()
        self.assertEqual(changed_files(self.root, base="HEAD~1", head="HEAD"), {
            "base": first, "head": last, "changed_paths": ["new", "old"],
        })
        self.assertEqual(changed_files(self.root, base=first, head=first)["changed_paths"], [])
        self.assertEqual(changed_files(self.root, base=first), {
            "base": first, "head": None, "changed_paths": ["extra", "old"],
        })

    def test_linked_worktree_is_not_redirected_by_git_environment(self):
        sha = self.commit()
        linked = self.root.parent / "linked"
        self.git("worktree", "add", "--detach", "-q", str(linked), sha)
        (self.root / "main-only").touch()
        (linked / "linked-only").touch()
        self.git("-C", str(linked), "add", ".")
        self.git("-C", str(linked), "commit", "-qm", "linked branch")
        linked_sha = self.git("-C", str(linked), "rev-parse", "HEAD")
        main_sha = self.commit()
        (linked / "untracked").touch()
        (linked / ".gitignore").write_bytes(b"changed")
        with patch.dict(os.environ, GIT_DIR=str(self.root / ".git"), GIT_WORK_TREE=str(self.root)):
            self.assertEqual(changed_files(linked), {
                "base": linked_sha, "head": None, "changed_paths": [".gitignore", "untracked"],
            })
            self.assertEqual(changed_files(linked, base=main_sha, head="HEAD"), {
                "base": main_sha, "head": linked_sha, "changed_paths": ["linked-only", "main-only"],
            })

    def test_paths_are_repo_relative_even_when_called_from_a_subdirectory(self):
        sha = self.commit()
        subdir = self.root / "child"
        subdir.mkdir()
        (subdir / "inside").touch()
        (self.root / "outside").touch()
        (self.root / ".gitignore").unlink()
        for base in (None, sha):
            with self.subTest(base=base):
                self.assertEqual(changed_files(subdir, base=base)["changed_paths"],
                                 [".gitignore", "child/inside", "outside"])

    def test_invalid_inputs_never_report_clean(self):
        self.commit()
        for params in ({"head": "HEAD"}, {"base": ""}, {"base": "-h"}, {"base": "--help"},
                       {"base": "not-a-ref"}, {"base": "HEAD", "head": "unknown"},
                       {"base": "HEAD..HEAD"}, {"base": "HEAD\0"}, {"base": 42}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                changed_files(self.root, **params)
        with self.assertRaises(ValueError):
            changed_files(self.root.parent)
        with self.assertRaises(ValueError):
            changed_files("")
        with patch("ai_team_hub.impact_git.subprocess.run", side_effect=FileNotFoundError("git")):
            with self.assertRaisesRegex(ValueError, "[Gg]it"):
                changed_files(self.root)
