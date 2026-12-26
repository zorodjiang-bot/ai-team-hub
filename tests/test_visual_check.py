"""Regression tests for the optional, offline desktop screenshot gate."""
import io
import tempfile
import unittest
from pathlib import Path

from scripts import desktop_visual as visual

try:
    from PIL import Image
except ImportError:
    Image = None


class DesktopBaselineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_missing_baseline_never_initializes_itself(self):
        with self.assertRaisesRegex(FileNotFoundError, "--update"):
            visual.check(self.root, {"roles.png": b"unexpected"}, update=False)
        self.assertFalse(list(self.root.iterdir()))

    @unittest.skipUnless(Image, "Visual comparison requires Pillow")
    def test_dimension_change_is_reported_without_comparing_unequal_buffers(self):
        def shot(size):
            buf = io.BytesIO()
            Image.new("RGB", size).save(buf, "PNG")
            return {"roles.png": buf.getvalue()}

        visual.check(self.root, shot((24, 16)), update=True)
        issues = visual.check(self.root, shot((24, 17)), update=False)
        self.assertIn("size changed from (24, 16) to (24, 17)", issues[0])
        self.assertFalse(list(self.root.rglob("*.diff.png")))

    @unittest.skipUnless(Image, "Visual comparison requires Pillow")
    def test_one_changed_pixel_fails_and_only_explicit_update_replaces_baseline(self):
        def screenshot(changed=False, compression=6):
            pixels = Image.new("RGB", (24, 16), "white")
            if changed:
                pixels.putpixel((9, 6), (0, 255, 255))
            buf = io.BytesIO()
            pixels.save(buf, "PNG", compress_level=compression)
            return {"roles.png": buf.getvalue()}

        self.assertEqual(visual.check(self.root, screenshot(), update=True), [])
        # Compare rendered pixels, not compressed file contents.
        self.assertEqual(visual.check(self.root, screenshot(compression=0), update=False), [])
        issues = visual.check(self.root, screenshot(changed=True), update=False)
        self.assertEqual(len(issues), 1)
        self.assertIn("1 pixel", issues[0])
        self.assertIn("roles.png", issues[0])
        self.assertEqual(visual.check(self.root, screenshot(), update=False), [])
        self.assertTrue(list(self.root.rglob("roles.diff.png")))
        self.assertEqual(visual.check(self.root, screenshot(changed=True), update=True), [])
        self.assertEqual(visual.check(self.root, screenshot(changed=True), update=False), [])

    def test_fixed_example_uses_real_task_dependencies_without_user_state(self):
        first = visual.sample()
        self.assertEqual(first, visual.sample())
        self.assertEqual(len(first["roles"]), 5)
        blockers = [t["unmet_blockers"][0]["id"] for t in first["tasks"] if t["effective_status"] == "blocked"]
        self.assertEqual(blockers, ["T-001"] * 3)
        self.assertTrue(all(r["model_fallbacks"] for r in first["roles"]))
        self.assertGreater(len(first["inboxes"][0]["body"]), 100)
        self.assertTrue(first["sync_status"]["peers"])
        self.assertTrue(first["worktree_radar"]["is_git"])
        self.assertTrue(first["schedule_radar"]["tasks"])
