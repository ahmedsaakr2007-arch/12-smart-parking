"""Smoke, authorization and hardening tests for the ParkSense web app.

The API part needs only the standard library. The browser part skips itself when Playwright is missing:

    pip install playwright && playwright install chromium
    python tests/test_ui_smoke.py
"""

from __future__ import annotations

import inspect
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
PAGES_D = ["d/home", "d/find", "d/book", "d/trips", "d/parked", "d/wallet", "d/cars", "d/permits", "d/fines", "d/alerts"]
PAGES_O = ["o/console", "o/gates", "o/sessions", "o/chargers", "o/fines", "o/incidents", "o/waitlist", "o/shifts", "o/validations"]
PAGES_M = ["o/dashboard", "o/reports", "o/rates", "o/rules", "o/promos", "o/permits", "o/people", "o/activity", "o/settings"]

sys.path.insert(0, PROJECT)

from data.database import Database  # noqa: E402
from data.seed import seed  # noqa: E402
from logic import policy  # noqa: E402
from logic.hub import ParkSenseHub  # noqa: E402
from ui.api import build_routes  # noqa: E402
from ui.server import make_server, resolve_static  # noqa: E402
import ui.server as _server  # noqa: E402

try:
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
except ImportError:
    sync_playwright = None  # type: ignore[assignment]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class ServerFixture:
    """A running copy of the app plus the helpers the tests use. Not a TestCase on its own."""

    proc: subprocess.Popen | None = None
    port = 0
    token = ""

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        env = dict(os.environ, PORT=str(cls.port), APP_DB=os.path.join(tempfile.mkdtemp(), "t.db"), NO_BROWSER="1")
        cls.proc = subprocess.Popen([sys.executable, "app.py"], cwd=PROJECT, env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(120):
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", cls.port)) == 0:
                    break
            time.sleep(0.5)
        else:
            raise RuntimeError("server did not start")
        page = urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/", timeout=30).read().decode("utf-8")
        found = re.search(r'window\.PS_TOKEN="([^"]+)"', page)
        cls.token = found.group(1) if found else ""
        if not cls.token:
            raise RuntimeError("the served page carried no API token")

    @classmethod
    def tearDownClass(cls):
        if cls.proc is not None:
            cls.proc.terminate()

    def get(self, path: str, token: str | None = None) -> bytes:
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}")
        if path.startswith("/api/"):
            request.add_header("X-PS-Token", self.token if token is None else token)
        with urllib.request.urlopen(request, timeout=30) as resp:
            return resp.read()

    def post(self, path: str, body: dict, token: str | None = None) -> bytes:
        data = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method="POST")
        request.add_header("Content-Type", "application/json")
        request.add_header("X-PS-Token", self.token if token is None else token)
        with urllib.request.urlopen(request, timeout=30) as resp:
            return resp.read()


class SmokeTest(ServerFixture, unittest.TestCase):
    """The app serves its pages and routes, and the served page carries the run token."""

    def test_index_and_assets(self):
        self.assertIn(b"<div", self.get("/"))
        for asset in ("/theme.css", "/app-core.js", "/app-driver.js", "/app-ops.js", "/app-manage.js", "/app-boot.js", "/kit.js", "/i18n-data.js"):
            self.assertTrue(self.get(asset))

    def test_demo_data_is_seeded_on_first_run(self):
        self.assertGreaterEqual(len(json.loads(self.get("/api/sessions?u=4"))), 250)
        self.assertGreaterEqual(len(json.loads(self.get("/api/chargers?u=4"))), 20)

    def test_api_needs_the_page_token(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get("/api/who", token="")
        self.assertEqual(caught.exception.code, 403)

    def test_api_routes_answer_json(self):
        for route in ("/api/who", "/api/lookups", "/api/levels", "/api/level/map?id=1", "/api/driver/home?u=9", "/api/wallet?u=9", "/api/vehicles?u=9", "/api/reservations?u=9",
                      "/api/permits/mine?u=9", "/api/my/sessions?u=9", "/api/fines/mine?u=9", "/api/notifications?u=9",
                      "/api/console?u=4", "/api/gates?u=4", "/api/sessions?u=4", "/api/chargers?u=4", "/api/violations?u=4", "/api/incidents?u=4", "/api/waitlist?u=4",
                      "/api/validations?u=4", "/api/shifts?u=4", "/api/rates?u=4", "/api/rules?u=4", "/api/promos?u=4", "/api/permits?u=4",
                      "/api/dashboard?u=1", "/api/reports?u=1", "/api/activity?u=1", "/api/people?u=1", "/api/search?u=4&q=T48"):
            self.assertIsNotNone(json.loads(self.get(route)), route)

    def test_unknown_api_route_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get("/api/nope")
        self.assertEqual(ctx.exception.code, 404)

    def test_the_page_policy_names_a_nonce_and_no_inline_script(self):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/")
        with urllib.request.urlopen(request, timeout=30) as resp:
            policy = resp.headers.get("Content-Security-Policy") or ""
            page = resp.read().decode("utf-8")
        found = re.search(r"script-src 'self' 'nonce-([^']+)'", policy)
        self.assertIsNotNone(found, policy)
        script_src = re.search(r"script-src([^;]*)", policy)
        self.assertIsNotNone(script_src, policy)
        self.assertNotIn("unsafe-inline", script_src.group(1), "inline script is still allowed")
        self.assertIn('nonce="%s"' % found.group(1), page)

    def cars_by_bay_kind(self) -> dict[str, tuple[int, int, str]]:
        """One driver car per bay kind the booking page has to offer: EV, motorcycle, van."""
        wanted = ("ev", "motorcycle", "van")
        found: dict[str, tuple[int, int, str]] = {}
        for uid in range(9, 45):
            for v in json.loads(self.get("/api/vehicles?u=%d" % uid)):
                for kind in wanted:
                    if kind not in found and kind in (v.get("kinds") or []):
                        found[kind] = (uid, v["id"], v["plate"])
            if len(found) == len(wanted):
                break
        self.assertEqual(sorted(found), sorted(wanted), "the sample garage has no car of every kind")
        return found

    @unittest.skipIf(sync_playwright is None, "Playwright is not installed")
    def test_a_driver_books_a_bay_of_the_kind_their_car_needs_from_the_page(self):
        """A car that needs an EV, motorcycle or van bay can pick one on the page and book it.

        The booking page does the whole job: the bay type comes from the page, the list it
        asks for is what the car may take, and the reservation goes through without a
        hand-built request.
        """
        assert sync_playwright is not None
        cases = self.cars_by_bay_kind()
        day = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        with sync_playwright() as pw:
            exe = next((c for c in (os.environ.get("CHROME_PATH"), "/usr/bin/google-chrome") if c and os.path.exists(c)), None)
            try:
                browser = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"])
            except Exception as exc:                       # no browser installed: skip, do not fail
                self.skipTest(f"no browser available: {exc}".splitlines()[0])
            for kind, label in (("ev", "EV charging"), ("motorcycle", "Motorcycle"), ("van", "Van")):
                uid, vid, plate = cases[kind]
                ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
                ctx.add_init_script(f"localStorage.setItem('ps_u','{uid}');localStorage.setItem('ps_mode','d')")
                page = ctx.new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{self.port}/#/d/book")
                page.wait_for_selector("#content .form-grid select", timeout=15000)
                page.wait_for_timeout(400)
                page.select_option("#content .form-grid select", value=str(vid))
                page.eval_on_selector("#content input[type=date]", "(el, v) => { el.value = v; el.dispatchEvent(new Event('change', {bubbles: true})); }", day)
                page.eval_on_selector("#content input[type=time]", "(el, v) => { el.value = v; el.dispatchEvent(new Event('change', {bubbles: true})); }", "09:00")
                page.wait_for_selector("#content .chips button", timeout=15000)
                page.wait_for_timeout(900)
                chips = page.eval_on_selector_all("#content .chips button", "els => els.map(e => e.textContent.trim())")
                self.assertIn(label, chips, f"{plate}: the page offered the bay types {chips}")
                page.click(f"#content .chips button:has-text('{label}')")
                page.wait_for_timeout(1200)
                titles = page.eval_on_selector_all(".bays .bay", "els => els.map(e => e.getAttribute('title'))")
                self.assertTrue(titles, f"{plate}: the page offered no {label} bay")
                self.assertTrue(all(f" - {label} - " in t for t in titles), f"{plate}: offered a bay of another kind: {titles[:5]}")
                page.click(".bays .bay")
                page.wait_for_selector("button:has-text('Pay and reserve')", timeout=15000)
                page.click("button:has-text('Pay and reserve')")
                page.wait_for_selector(".toast", timeout=15000)
                message = page.inner_text(".toast")
                self.assertTrue(message.startswith("Reserved"), f"{plate}: {message}")
                self.assertEqual(errors, [], f"{plate}: the page raised {errors}")
                ctx.close()
            browser.close()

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


class RoleRuleTest(unittest.TestCase):
    """The role policy on its own: synthetic roles and synthetic actions, no HTTP call,
    no database and no real route.

    It covers role rules only and says nothing about identity. The app takes the
    signed-in person from the request itself, so a green run here means the rules are
    stated correctly; it does not mean anyone was authenticated.
    """

    def test_a_manager_action_is_permitted_for_a_manager(self):
        self.assertTrue(policy.permits("manager", "/api/rates/save"))

    def test_the_same_action_is_refused_for_a_driver(self):
        self.assertFalse(policy.permits("driver", "/api/rates/save"))

    def test_a_staff_action_separates_an_attendant_from_a_driver(self):
        self.assertTrue(policy.permits("attendant", "/api/console"))
        self.assertFalse(policy.permits("driver", "/api/console"))

    def test_a_missing_or_unknown_role_is_refused_a_guarded_action(self):
        for role in (None, "", "manager ", "MANAGER", "admin", "root"):
            self.assertFalse(policy.permits(role, "/api/dashboard"), role)

    def test_an_action_no_rule_names_needs_no_role(self):
        self.assertEqual(policy.level_for("/api/wallet"), policy.DRIVER)
        self.assertTrue(policy.permits("driver", "/api/wallet"))

    def test_a_refusal_names_the_role_it_asks_for(self):
        self.assertIn("managers", policy.refusal("/api/rates/save"))
        self.assertIn("staff", policy.refusal("/api/console"))


class GuardTest(unittest.TestCase):
    """Hardening: every refusal must happen before any route runs, so these use an inert handler."""

    server = None
    port = 0
    token = "guard-test-token"
    calls: list = []

    @classmethod
    def setUpClass(cls):
        workdir = tempfile.mkdtemp()
        db = Database(os.path.join(workdir, "guard.db"))
        seed(db.path)
        db.connect()
        routes = build_routes(ParkSenseHub(db))

        def probe(query, body):
            cls.calls.append({"query": query, "body": body})
            return {"reached": True}

        routes["/api/_probe"] = probe
        cls.server = make_server(routes, "127.0.0.1", 0, token=cls.token)
        cls.port = int(cls.server.server_address[1])
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        if cls.server is not None:
            cls.server.shutdown()
            cls.server.server_close()

    def setUp(self):
        self.calls.clear()

    def raw(self, path: str, headers: list, body: bytes = b"") -> int:
        """Send over a plain socket, so a header value can be any bytes at all."""
        lines = ["POST %s HTTP/1.1" % path, "Host: 127.0.0.1:%d" % self.port]
        lines += ["%s: %s" % (name, value) for name, value in headers]
        request = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + body
        with socket.create_connection(("127.0.0.1", self.port), timeout=30) as sock:
            sock.sendall(request)
            reply = sock.recv(300)
        return int(reply.split(b" ")[1])

    def test_bad_content_length_is_refused_before_the_route(self):
        base = [("X-PS-Token", self.token), ("Content-Type", "application/json")]
        for value in ("abc", "-5", "", "99999999999999999999", "1200000", "\u0665", "\u00b2", "+5", "5x", "5 "):
            status = self.raw("/api/_probe", base + [("Content-Length", value)])
            self.assertEqual(status, 413, "Content-Length %r" % value)
        status = self.raw("/api/_probe", base)
        self.assertEqual(status, 413, "missing Content-Length")
        self.assertEqual(self.calls, [], "the route ran for a refused body")

    def test_a_malformed_token_is_refused_with_an_answer(self):
        base = [("Content-Type", "application/json"), ("Content-Length", "2")]
        status = self.raw("/api/_probe", base, b"{}")                                  # no token at all
        self.assertEqual(status, 403)
        status = self.raw("/api/_probe", base + [("X-PS-Token", "\u00e9")], b"{}")     # not ASCII
        self.assertEqual(status, 403)
        status = self.raw("/api/_probe", base + [("X-PS-Token", self.token + "x")], b"{}")
        self.assertEqual(status, 403)
        self.assertEqual(self.calls, [], "the route ran for a refused token")

    def test_foreign_origin_is_refused_before_the_route(self):
        base = [("X-PS-Token", self.token), ("Content-Type", "application/json"), ("Content-Length", "2")]
        status = self.raw("/api/_probe", base + [("Origin", "http://evil.example:%d" % self.port)], b"{}")
        self.assertEqual(status, 403)
        status = self.raw("/api/_probe", base + [("Origin", "http://127.0.0.1:%d" % self.port)], b"{}")
        self.assertEqual(status, 200)
        self.assertEqual(len(self.calls), 1, "only the allowed request should reach the route")

    def test_symlink_cannot_escape_the_web_root(self):
        root = tempfile.mkdtemp()
        outside = tempfile.mkdtemp()
        with open(os.path.join(root, "ok.txt"), "w", encoding="utf-8") as fh:
            fh.write("inside")
        with open(os.path.join(outside, "secret.txt"), "w", encoding="utf-8") as fh:
            fh.write("outside")
        try:
            os.symlink(os.path.join(outside, "secret.txt"), os.path.join(root, "escape.txt"))
        except (OSError, NotImplementedError, AttributeError):
            self.skipTest("this host cannot create a symlink")
        self.assertIsNone(resolve_static(root, "/escape.txt"), "a symlink out of the root was allowed")
        self.assertIsNone(resolve_static(root, "/../secret.txt"), "a path walking out was allowed")
        allowed = resolve_static(root, "/ok.txt")
        self.assertIsNotNone(allowed, "a file inside the root was refused")
        self.assertEqual(os.path.realpath(allowed), os.path.realpath(os.path.join(root, "ok.txt")))


# --------------------------------------------------------------------------- role wiring

class Refused(Exception):
    """What the inert hub raises where the app raises a permission refusal."""


class RecordingHub:
    """An inert hub: every handler records that it was reached and returns a marker.

    No database, no route body, no state change. ``role_of``/``need`` are the same
    contract the real guard calls, so the routes built here carry the app's own
    guard wiring around handlers that can only report being entered.
    """

    def __init__(self, roles: dict[int, str]):
        self.roles = roles
        self.reached: list[str] = []

    def role_of(self, uid: int) -> str:
        return self.roles.get(uid, "")

    def is_staff(self, uid: int) -> bool:
        return self.roles.get(uid) in ("attendant", "manager")

    def is_manager(self, uid: int) -> bool:
        return self.roles.get(uid) == "manager"

    def need(self, ok: bool, message: str, rule: str | None = None) -> None:
        if not ok:
            raise Refused(message)

    def __getattr__(self, name: str):
        def handler(*args, **kwargs):
            self.reached.append(name)
            return {"reached": name}
        return handler


class AuthorizationWiringTest(unittest.TestCase):
    """The guard assembly itself: a driver is refused on a staff-only and on a
    manager-only route, and the handler behind the guard is never entered.

    Inert handlers only. This says nothing about identity, which is still the
    caller's claim; it proves the role gate is wired and runs first.
    """

    def setUp(self):
        self.hub = RecordingHub({1: "manager", 4: "attendant", 9: "driver"})
        self.routes = build_routes(self.hub)

    def test_a_driver_is_refused_and_the_handler_never_runs(self):
        for path in ("/api/console", "/api/dashboard"):     # staff-only, then manager-only
            self.hub.reached.clear()
            with self.assertRaises(Refused, msg=path):
                self.routes[path]({"u": "9"}, {})
            self.assertEqual(self.hub.reached, [], "%s ran its handler for a driver" % path)

    def test_the_same_wiring_still_lets_the_right_role_through(self):
        # a gate that refused everyone would pass the test above and be useless
        self.hub.reached.clear()
        self.routes["/api/console"]({"u": "4"}, {})
        self.assertEqual(self.hub.reached, ["console"])
        self.hub.reached.clear()
        self.routes["/api/dashboard"]({"u": "1"}, {})
        self.assertEqual(self.hub.reached, ["dashboard"])


# --------------------------------------------------------------------------- policy coverage

# Every route the base commit at e539b04 also left unguarded, derived from its own
# route table and checked against it: the base refuses 37 and leaves these 29 open.
# They are per-user or money routes keyed by the caller-supplied id, not role routes.
# A route may not appear here unless it was already unguarded in the base.
UNGUARDED = frozenset({
    "/api/bays/available", "/api/charge/start", "/api/charge/stop", "/api/driver/home",
    "/api/fine/pay", "/api/fines/mine", "/api/level/map", "/api/levels", "/api/lookups",
    "/api/my/sessions", "/api/notifications", "/api/notifications/read", "/api/permit/buy",
    "/api/permits/mine", "/api/promo/check", "/api/reservation", "/api/reservation/cancel",
    "/api/reservations", "/api/reserve", "/api/reserve/price", "/api/session", "/api/session/pay",
    "/api/vehicle/add", "/api/vehicle/remove", "/api/vehicles", "/api/waitlist/join",
    "/api/wallet", "/api/wallet/topup", "/api/who",
})

# A hub method counts as writing if its own source contains one of these.
WRITES = ("db.insert", "db.update", "db.run(", "db.execute(", "self.log(", "self.notify(")


def _writes(method: str) -> bool:
    fn = getattr(ParkSenseHub, method, None)
    if fn is None:
        return False
    try:
        return any(w in inspect.getsource(fn) for w in WRITES)
    except (OSError, TypeError):
        return False


class PolicyCoverageTest(unittest.TestCase):
    """The policy table must name every state-changing route, and the unguarded list
    must match the routes that are deliberately unguarded. A route added later with
    no entry fails here instead of quietly shipping open.
    """

    def setUp(self):
        self.hub = RecordingHub({1: "manager"})
        self.routes = build_routes(self.hub)

    def test_every_route_is_either_guarded_or_listed_unguarded(self):
        unclassified = sorted(set(self.routes) - set(policy.ACTIONS) - UNGUARDED)
        self.assertEqual(unclassified, [], "route(s) with no policy entry: %s" % unclassified)

    def test_the_unguarded_list_names_only_real_routes(self):
        self.assertEqual(sorted(UNGUARDED - set(self.routes)), [], "listed unguarded route no longer exists")
        self.assertEqual(sorted(UNGUARDED & set(policy.ACTIONS)), [], "route is both guarded and listed unguarded")

    def test_every_state_changing_route_is_classified(self):
        changing = []
        for path in sorted(self.routes):
            self.hub.reached.clear()
            try:
                self.routes[path]({"u": "1"}, {})
            except Exception:
                pass
            if any(_writes(name) for name in set(self.hub.reached)):
                changing.append(path)
        self.assertGreater(len(changing), 20, "the write detector found almost nothing: %d" % len(changing))
        unclassified = [p for p in changing if p not in policy.ACTIONS and p not in UNGUARDED]
        self.assertEqual(unclassified, [], "state-changing route(s) with no entry: %s" % unclassified)


# --------------------------------------------------------------------------- nonce coverage

class NonceCoverageTest(unittest.TestCase):
    """Every inline script in the served page carries the response nonce, and the page
    response carries no blanket inline allowance. Fails if an attributed inline script
    is added that the literal tag replacement misses.
    """

    def _serve(self, page: bytes) -> tuple[str, str]:
        root = tempfile.mkdtemp()
        with open(os.path.join(root, "index.html"), "wb") as fh:
            fh.write(page)
        saved = _server.WEB_DIR
        _server.WEB_DIR = root
        server = None
        try:
            server = make_server({}, "127.0.0.1", 0, token="nonce-test-token")
            threading.Thread(target=server.serve_forever, daemon=True).start()
            port = server.server_address[1]
            with urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=15) as resp:
                return resp.read().decode("utf-8"), resp.headers.get("Content-Security-Policy") or ""
        finally:
            if server is not None:
                server.shutdown()
                server.server_close()
            _server.WEB_DIR = saved

    def check(self, page: bytes) -> None:
        html, csp = self._serve(page)
        nonce = re.search(r"'nonce-([^']+)'", csp)
        self.assertIsNotNone(nonce, "the page response carried no nonce: %s" % csp)
        script_src = re.search(r"script-src([^;]*)", csp)
        self.assertIsNotNone(script_src, csp)
        self.assertNotIn("unsafe-inline", script_src.group(1), "the page still allows inline script")
        tags = re.findall(r"<script[^>]*>", html)
        inline = [t for t in tags if "src=" not in t]
        self.assertGreaterEqual(len(inline), 2, "expected the theme script and the token script")
        missing = [t for t in inline if 'nonce="%s"' % nonce.group(1) not in t]
        self.assertEqual(missing, [], "inline script(s) served without the nonce: %s" % missing)

    def test_every_inline_script_carries_the_nonce(self):
        with open(os.path.join(PROJECT, "web", "index.html"), "rb") as fh:
            self.check(fh.read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
