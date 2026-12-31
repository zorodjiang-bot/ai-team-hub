"""UI-DFS Stage 3 security & token invariants for ai-team-hub server and UI."""
from __future__ import annotations

import re
import threading
import unittest
import urllib.request
from pathlib import Path

from ai_team_hub.server import MAIN_CSP, build_server


class TestUiCspAndTokens(unittest.TestCase):
    def test_server_backlog_strict_csp_tokens_and_favicon(self) -> None:
        httpd = build_server(host="127.0.0.1", port=0)
        self.assertGreaterEqual(httpd.request_queue_size, 128)
        self.assertTrue(httpd.daemon_threads)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{httpd.server_port}"
            for path in ("/", "/tokens.css", "/app.css", "/favicon.ico", "/api/health"):
                with urllib.request.urlopen(f"{base}{path}", timeout=5) as resp:
                    self.assertIn(resp.status, (200, 204))
                    csp = resp.headers.get("Content-Security-Policy", "")
                    self.assertEqual(csp, MAIN_CSP)
                    self.assertIn("style-src 'self'", csp)
                    self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                    if path == "/tokens.css":
                        txt = resp.read().decode("utf-8")
                        self.assertIn('[data-theme="dark"]', txt)
                        self.assertIn('[data-theme="light"]', txt)
                        self.assertIn("prefers-reduced-motion", txt)
                        self.assertNotIn("http://", txt)
                        self.assertNotIn("https://", txt)
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=3)

    def test_ui_assets_zero_inline_styles_and_truncation_disclosure(self) -> None:
        ui_dir = Path(__file__).resolve().parents[1] / "ai_team_hub" / "ui"
        for name in ("index.html", "app.js"):
            src = (ui_dir / name).read_text(encoding="utf-8")
            self.assertIsNone(
                re.search(r'(?:style="|\.style\.|setAttribute\(["\']style)', src),
                f"{name} contains inline style",
            )
        app_js = (ui_dir / "app.js").read_text(encoding="utf-8")
        self.assertIn('class="inbox-subject" title="', app_js)
        self.assertIn('class="inbox-snippet" title="', app_js)
        self.assertIn('<span title="${escapeHtml(preview)}">', app_js)


if __name__ == "__main__":
    unittest.main()
