"""Desktop upgrades tested against isolated ports and a temporary shortcut folder."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from ai_team_hub import __version__, core, desktop_app


class DesktopUpgradeTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        home = patch.object(core, "HUB_DATA_ROOT", self.root / "hub")
        home.start()
        self.addCleanup(home.stop)

    def health_server(self, doc, redirect=None):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != "/api/health":
                    self.send_error(404)
                    return
                self.send_response(302 if redirect else 200)
                if redirect:
                    self.send_header("Location", f"http://127.0.0.1:{redirect}/api/health")
                self.end_headers()
                self.wfile.write(json.dumps(doc).encode())

            def log_message(self, *args):
                return

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(httpd.shutdown)
        return httpd.server_port

    def test_reuse_requires_matching_app_and_version_on_that_port(self):
        good = {"ok": True, "app": "ai-team-hub", "version": __version__}
        current = self.health_server(good)
        self.assertTrue(desktop_app.is_hub_server_alive(current))
        for doc in [dict(good, version="0.0.0"), dict(good, app="other"), dict(good, ok=False),
                    {"ok": True, "version": __version__}]:
            with self.subTest(response=doc):
                self.assertFalse(desktop_app.is_hub_server_alive(self.health_server(doc)))
        self.assertFalse(desktop_app.is_hub_server_alive(self.health_server({}, redirect=current)))

    def test_upgrade_opens_another_port_without_stopping_old_service(self):
        old = self.health_server({"ok": True, "app": "ai-team-hub", "version": "0.0.0"})
        core.atomic_write_json(desktop_app._state_file(), {"port": old, "pid": 1})
        opened = []
        with patch.object(desktop_app, "_spawn_app_window", side_effect=lambda url, *_a, **_kw: opened.append(url)), \
                patch.object(desktop_app, "_show_error_dialog", side_effect=AssertionError):
            code = desktop_app.launch_desktop_app(port=old, idle_seconds=0)
        self.assertEqual(code, 0)
        self.assertEqual(len(opened), 1)
        self.assertNotEqual(urlsplit(opened[0]).port, old)
        self.assertTrue(desktop_app._port_in_use("127.0.0.1", old))

    def test_stale_or_invalid_saved_state_cannot_mask_compatible_preferred_port(self):
        current = self.health_server({"ok": True, "app": "ai-team-hub", "version": __version__})
        other = self.health_server({"ok": True, "app": "other", "version": __version__})
        for state in [{"port": other}, {"port": 99999}, []]:
            with self.subTest(state=state):
                desktop_app._state_file().write_text(json.dumps(state), encoding="utf-8")
                self.assertEqual(desktop_app._detect_running_port(current), current)

    @unittest.skipUnless(os.name == "nt", "Windows shortcut")
    def test_shortcut_upgrade_keeps_name_icon_and_pythonw_and_marks_version(self):
        desktop = self.root / "desktop"
        with patch.object(desktop_app, "__version__", "0.0.0", create=True):
            desktop_app.install_windows_desktop_shortcut(desktop_dir=desktop)
        result = desktop_app.install_windows_desktop_shortcut(desktop_dir=desktop, port=9321)
        self.assertEqual(list(desktop.iterdir()), [desktop / "AI Team Hub.lnk"])
        link = self.read_link(result["shortcut_path"])
        self.assertIn(__version__, link["Description"])
        self.assertIn("serve --app --port 9321", link["Arguments"])
        self.assertEqual(Path(link["IconLocation"].split(",")[0]), desktop_app.icon_ico_path())
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        self.assertEqual(Path(link["TargetPath"]), pythonw if pythonw.exists() else Path(sys.executable))

    @unittest.skipUnless(os.name == "nt", "Windows shortcut")
    def test_bundled_shortcut_uses_executable_and_persistent_icon(self):
        binary = self.root / "ai-team-hub.exe"
        binary.touch()
        unpacked = self.root / "unpacked"
        icon = unpacked / "ai_team_hub" / "ui" / "app_icon.ico"
        icon.parent.mkdir(parents=True)
        shutil.copyfile(desktop_app.icon_ico_path(), icon)
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "_MEIPASS", str(unpacked), create=True), \
                patch.object(sys, "executable", str(binary)):
            result = desktop_app.install_windows_desktop_shortcut(desktop_dir=self.root / "desktop", port=9321)
        link = self.read_link(result["shortcut_path"])
        self.assertEqual(Path(link["TargetPath"]), binary)
        self.assertEqual(link["Arguments"], "serve --app --port 9321")
        installed_icon = Path(link["IconLocation"].split(",")[0])
        self.assertFalse(installed_icon.is_relative_to(unpacked))
        self.assertEqual(installed_icon.read_bytes(), icon.read_bytes())

    def read_link(self, path):
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
             "$path = [Console]::In.ReadToEnd() | ConvertFrom-Json; "
             "(New-Object -ComObject WScript.Shell).CreateShortcut($path) | "
             "Select-Object TargetPath,Arguments,IconLocation,Description | ConvertTo-Json"],
            input=json.dumps(path), capture_output=True, text=True, encoding="utf-8", check=True, timeout=15,
        )
        return json.loads(result.stdout)
