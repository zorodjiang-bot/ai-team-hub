"""Optional browser fixture for the static cockpit tests."""
import shutil
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


UI = Path(__file__).resolve().parents[1] / "ai_team_hub" / "ui"


@unittest.skipUnless(sync_playwright, "Optional browser checks require Playwright")
class DesktopBrowserCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        paths = [pw.chromium.executable_path, shutil.which("google-chrome"), shutil.which("chromium"),
                 "C:/Program Files/Google/Chrome/Application/chrome.exe"]
        binary = next((path for path in paths if path and Path(path).is_file()), None)
        if not binary:
            raise unittest.SkipTest("Browser checks require Chromium or Chrome")
        cls.browser = pw.chromium.launch(executable_path=binary)
        cls.addClassCleanup(cls.browser.close)
