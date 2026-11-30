"""Smoke test of the ParkSense web app: the server starts, every API route answers and every page opens.

The API part needs only the standard library. The browser part skips itself when Playwright is missing:

    pip install playwright && playwright install chromium
    python tests/test_ui_smoke.py
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
PAGES_D = ["d/home", "d/find", "d/book", "d/trips", "d/parked", "d/wallet", "d/cars", "d/permits", "d/fines", "d/alerts"]
PAGES_O = ["o/console", "o/gates", "o/sessions", "o/chargers", "o/fines", "o/incidents", "o/waitlist", "o/shifts", "o/validations"]
PAGES_M = ["o/dashboard", "o/reports", "o/rates", "o/rules", "o/promos", "o/permits", "o/people", "o/activity", "o/settings"]

try:
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
except ImportError:
    sync_playwright = None  # type: ignore[assignment]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class SmokeTest(unittest.TestCase):
    proc: subprocess.Popen
    port: int

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        env = dict(os.environ, PORT=str(cls.port), APP_DB=os.path.join(tempfile.mkdtemp(), "t.db"), NO_BROWSER="1")
        cls.proc = subprocess.Popen([sys.executable, "app.py"], cwd=PROJECT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(120):
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", cls.port)) == 0:
                    return
            time.sleep(0.5)
        raise RuntimeError("server did not start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()

    def get(self, path: str) -> bytes:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=30) as resp:
            return resp.read()

    def test_index_and_assets(self):
        self.assertIn(b"<div", self.get("/"))
        for asset in ("/theme.css", "/app-core.js", "/app-driver.js", "/app-ops.js", "/app-manage.js", "/app-boot.js", "/kit.js", "/i18n-data.js"):
            self.assertTrue(self.get(asset))

    def test_demo_data_is_seeded_on_first_run(self):
        self.assertGreaterEqual(len(json.loads(self.get("/api/sessions?u=4"))), 250)
        self.assertGreaterEqual(len(json.loads(self.get("/api/chargers?u=4"))), 20)

    def test_api_routes_answer_json(self):
        for route in ("/api/who", "/api/lookups", "/api/levels", "/api/level/map?id=1", "/api/driver/home?u=9", "/api/wallet?u=9", "/api/vehicles?u=9", "/api/reservations?u=9",
                      "/api/permits/mine?u=9", "/api/my/sessions?u=9", "/api/fines/mine?u=9", "/api/notifications?u=9",
                      "/api/console?u=4", "/api/gates?u=4", "/api/sessions?u=4", "/api/chargers?u=4", "/api/violations?u=4", "/api/incidents?u=4", "/api/waitlist?u=4",
                      "/api/validations?u=4", "/api/shifts?u=4", "/api/rates?u=4", "/api/rules?u=4", "/api/promos?u=4", "/api/permits?u=4",
                      "/api/dashboard?u=1", "/api/reports?u=1", "/api/activity?u=1", "/api/people?u=1", "/api/search?u=4&q=T48"):
            self.assertIsNotNone(json.loads(self.get(route)), route)

    def test_driver_cannot_open_staff_or_manager_routes(self):
        for route in ("/api/console?u=9", "/api/dashboard?u=4", "/api/dashboard?u=9"):
            with self.assertRaises(urllib.error.HTTPError, msg=route) as ctx:
                self.get(route)
            self.assertIn(ctx.exception.code, (400, 403))

    def test_unknown_api_route_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get("/api/nope")
        self.assertEqual(ctx.exception.code, 404)

    @unittest.skipIf(sync_playwright is None, "Playwright is not installed")
    def test_every_page_opens_without_errors(self):
        assert sync_playwright is not None
        with sync_playwright() as pw:
            exe = next((c for c in (os.environ.get("CHROME_PATH"), "/usr/bin/google-chrome") if c and os.path.exists(c)), None)
            try:
                browser = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"])
            except Exception as exc:                       # no browser installed: skip, do not fail
                self.skipTest(f"no browser available: {exc}".splitlines()[0])
            errors: list[str] = []
            for uid, mode, pages in (("9", "d", PAGES_D), ("4", "o", PAGES_O), ("1", "o", PAGES_M)):
                ctx = browser.new_context()
                ctx.add_init_script(f"localStorage.setItem('ps_u','{uid}');localStorage.setItem('ps_mode','{mode}')")
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{self.port}/#/{pages[0]}")
                for name in pages:
                    page.evaluate("h => { location.hash = h }", "#/" + name)
                    page.wait_for_timeout(600)
                    self.assertTrue(page.inner_text("body").strip(), name)
                ctx.close()
            self.assertEqual(errors, [])
            browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
