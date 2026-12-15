"""Smoke, sign-in, authorization and hardening tests for the ParkSense web app.

The API part needs only the standard library plus a stand-in for the sign-in service
(tests/support/fake_supabase.py), so no key, network or account is involved. The browser
part skips itself when Playwright is missing:

    pip install playwright
    python tests/test_ui_smoke.py
"""

from __future__ import annotations

import inspect
import json
import os
import re
import socket
import sqlite3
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
from logic.exceptions import IdentityError  # noqa: E402
from logic.hub import ParkSenseHub  # noqa: E402
from ui.api import build_routes  # noqa: E402
from ui.auth import Config, Identity, Sessions  # noqa: E402
from ui.auth import BLOCKED, NO_SESSION, OK, UNBOUND, UNAVAILABLE  # noqa: E402
from ui.server import make_server, resolve_static  # noqa: E402
import ui.server as _server  # noqa: E402

from support.fake_supabase import ANON_KEY, SERVICE_KEY, FakeSupabase  # noqa: E402

try:
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
except ImportError:
    sync_playwright = None  # type: ignore[assignment]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


SUB = "00000000-0000-0000-0000-%012d"


def sub_for(uid: int) -> str:
    """A stable sign-in id per person, so a test can say who it is signed in as."""
    return SUB % uid


def access_token(fake: FakeSupabase, email: str, password: str) -> str:
    """A real access token from the stand-in project, the same call the page makes."""
    body = json.dumps({"email": email, "password": password}).encode("utf-8")
    request = urllib.request.Request(fake.url + "/auth/v1/token?grant_type=password", data=body, method="POST")
    request.add_header("apikey", ANON_KEY)
    request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())["access_token"]


class ServerFixture:
    """A running copy of the app, a stand-in sign-in service, and the helpers the tests use.

    The app is started the way a person starts it, against the stand-in project, and the
    sample garage's own people are linked to sign-in ids: person 9 (Nadia, driver),
    4 (Sara, attendant), 1 (Layla, manager), 50 (a blocked driver) and the rest of the
    drivers the booking test needs. Nothing here reaches a real project.
    """

    proc: subprocess.Popen | None = None
    port = 0
    token = ""                 # the per-run page token the served page carries
    fake: FakeSupabase | None = None
    db_path = ""
    accounts: dict[str, tuple[str, str]] = {}
    tokens: dict[str, str] = {}

    @classmethod
    def setUpClass(cls):
        cls.fake = FakeSupabase()
        cls.db_path = os.path.join(tempfile.mkdtemp(), "t.db")
        people = {"driver": 9, "staff": 4, "manager": 1, "blocked": 50, "unlinked": 9999}
        cls.accounts = {"driver": ("driver9@example.test", "driver-password-1"),
                        "staff": ("staff4@example.test", "staff-password-1"),
                        "manager": ("manager1@example.test", "manager-password-1"),
                        "blocked": ("blocked50@example.test", "blocked-password-1"),
                        "unlinked": ("stranger@example.test", "stranger-password-1")}
        for name, (email, password) in cls.accounts.items():
            cls.fake.add_user(email, password, sub=sub_for(people[name]))
        for uid in range(9, 49):                 # one car-owning driver per bay kind
            cls.accounts["d%d" % uid] = ("driver%d@example.test" % uid, "driver-password-1")
            cls.fake.add_user("driver%d@example.test" % uid, "driver-password-1", sub=sub_for(uid))
        cls.fake.start()

        cls.port = _free_port()
        env = dict(os.environ, PORT=str(cls.port), APP_DB=cls.db_path, NO_BROWSER="1",
                   PS_SUPABASE_URL=cls.fake.url, PS_SUPABASE_ANON_KEY=ANON_KEY)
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

        # link the people the sample garage already has, once the app has seeded it
        con = sqlite3.connect(cls.db_path)
        for uid in list(range(9, 49)) + [50]:
            con.execute("UPDATE users SET auth_uid = ? WHERE id = ?", (sub_for(uid), uid))
        for uid in (4, 1):
            con.execute("UPDATE users SET auth_uid = ? WHERE id = ?", (sub_for(uid), uid))
        con.execute("UPDATE users SET blocked = 1 WHERE id = 50")
        con.commit()
        con.close()

        cls.tokens = {name: cls.login(*creds) for name, creds in cls.accounts.items()}

    @classmethod
    def login(cls, email: str, password: str) -> str:
        assert cls.fake is not None
        return access_token(cls.fake, email, password)

    @classmethod
    def tearDownClass(cls):
        if cls.proc is not None:
            cls.proc.terminate()
        if cls.fake is not None:
            cls.fake.stop()

    def call(self, path: str, body: dict | None = None, as_user: str | None = "driver",
             page_token: str | None = None) -> bytes:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data,
                                         method="POST" if data is not None else "GET")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if path.startswith("/api/"):
            request.add_header("X-PS-Token", self.token if page_token is None else page_token)
        token = self.tokens.get(as_user) if as_user else None
        if token:
            request.add_header("Authorization", "Bearer " + token)
        with urllib.request.urlopen(request, timeout=30) as resp:
            return resp.read()

    def get(self, path: str, as_user: str | None = "driver", page_token: str | None = None) -> bytes:
        return self.call(path, None, as_user, page_token)

    def post(self, path: str, body: dict, as_user: str | None = "driver", page_token: str | None = None) -> bytes:
        return self.call(path, body, as_user, page_token)

    def refused(self, path: str, as_user: str | None = "driver", body: dict | None = None) -> tuple[int, dict]:
        """The status and the JSON body of a refusal, instead of an exception."""
        try:
            self.call(path, body, as_user)
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")
        raise AssertionError("%s was allowed" % path)

    def sign_in(self, page, name: str = "driver") -> None:
        """Sign in through the screen the way a person does, in this browser profile."""
        email, password = self.accounts[name]
        page.goto(f"http://127.0.0.1:{self.port}/")
        page.wait_for_selector(".signin-form input[type=email]", timeout=15000)
        page.fill(".signin-form input[type=email]", email)
        page.fill(".signin-form input[type=password]", password)
        page.click(".signin-go")
        page.wait_for_selector("#content", timeout=20000)
        page.wait_for_timeout(500)


class SmokeTest(ServerFixture, unittest.TestCase):
    """The app serves its pages and routes, and the served page carries the run token."""

    def test_index_and_assets(self):
        self.assertIn(b"<div", self.get("/"))
        for asset in ("/theme.css", "/app-core.js", "/app-auth.js", "/app-driver.js", "/app-ops.js",
                      "/app-manage.js", "/app-boot.js", "/kit.js", "/i18n-data.js"):
            self.assertTrue(self.get(asset), asset)

    def test_demo_data_is_seeded_on_first_run(self):
        self.assertGreaterEqual(len(json.loads(self.get("/api/sessions", as_user="staff"))), 250)
        self.assertGreaterEqual(len(json.loads(self.get("/api/chargers", as_user="staff"))), 20)

    def test_api_needs_the_page_token(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get("/api/whoami", page_token="")
        self.assertEqual(caught.exception.code, 403)

    def test_api_routes_answer_json(self):
        routes = [("/api/whoami", "driver"), ("/api/lookups", "driver"), ("/api/levels", "driver"),
                  ("/api/level/map?id=1", "driver"), ("/api/driver/home", "driver"), ("/api/wallet", "driver"),
                  ("/api/vehicles", "driver"), ("/api/reservations", "driver"), ("/api/permits/mine", "driver"),
                  ("/api/my/sessions", "driver"), ("/api/fines/mine", "driver"), ("/api/notifications", "driver"),
                  ("/api/console", "staff"), ("/api/gates", "staff"), ("/api/sessions", "staff"),
                  ("/api/chargers", "staff"), ("/api/violations", "staff"), ("/api/incidents", "staff"),
                  ("/api/waitlist", "staff"), ("/api/validations", "staff"), ("/api/shifts", "staff"),
                  ("/api/rates", "staff"), ("/api/rules", "staff"), ("/api/promos", "staff"),
                  ("/api/permits", "staff"), ("/api/dashboard", "manager"), ("/api/reports", "manager"),
                  ("/api/activity", "manager"), ("/api/people", "manager"), ("/api/search?q=T48", "staff")]
        for route, who in routes:
            self.assertIsNotNone(json.loads(self.get(route, as_user=who)), route)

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
        for uid in range(9, 49):
            for v in json.loads(self.get("/api/vehicles", as_user="d%d" % uid)):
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
                page = ctx.new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                self.sign_in(page, "d%d" % uid)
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
            for who, pages in (("driver", PAGES_D), ("staff", PAGES_O), ("manager", PAGES_M)):
                ctx = browser.new_context()
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                self.sign_in(page, who)
                for name in pages:
                    page.evaluate("h => { location.hash = h }", "#/" + name)
                    page.wait_for_timeout(600)
                    self.assertTrue(page.inner_text("body").strip(), name)
                ctx.close()
            self.assertEqual(errors, [])
            browser.close()


class SignInTest(ServerFixture, unittest.TestCase):
    """What the app does with a session, and what it does without one."""

    def test_nothing_answers_without_a_session(self):
        for path in ("/api/whoami", "/api/lookups", "/api/levels", "/api/driver/home",
                     "/api/wallet", "/api/console", "/api/dashboard", "/api/people"):
            status, body = self.refused(path, as_user=None)
            self.assertEqual(status, 401, path)
            self.assertEqual(body.get("code"), "sign_in_required", path)

    def test_a_made_up_token_is_no_session(self):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/whoami")
        request.add_header("X-PS-Token", self.token)
        request.add_header("Authorization", "Bearer not-a-real-token")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=30)
        self.assertEqual(caught.exception.code, 401)
        self.assertEqual(json.loads(caught.exception.read()).get("code"), "sign_in_required")

    def test_the_person_in_the_url_is_ignored(self):
        me = json.loads(self.get("/api/whoami?u=1&user=1", as_user="driver"))
        self.assertEqual(me["id"], 9, "a driver's request was answered as somebody else")
        self.assertEqual(me["role"], "driver")
        status, body = self.refused("/api/dashboard?u=1", as_user="driver")
        self.assertIn(status, (400, 403), "a driver reached the manager dashboard")
        self.assertIn("managers", body.get("error", ""))

    def test_each_role_gets_its_own_side(self):
        self.assertEqual(json.loads(self.get("/api/whoami", as_user="staff"))["role"], "attendant")
        self.assertEqual(json.loads(self.get("/api/whoami", as_user="manager"))["role"], "manager")
        self.assertIsNotNone(json.loads(self.get("/api/dashboard", as_user="manager")))
        self.assertIn("managers", self.refused("/api/dashboard", as_user="staff")[1].get("error", ""))
        self.assertIn("staff", self.refused("/api/console", as_user="driver")[1].get("error", ""))

    def test_an_identity_with_no_person_in_the_app_is_refused(self):
        status, body = self.refused("/api/whoami", as_user="unlinked")
        self.assertEqual(status, 403)
        self.assertEqual(body.get("code"), "not_set_up")
        self.assertIn("isn't set up in ParkSense", body.get("error", ""))

    def test_a_blocked_person_is_refused(self):
        status, body = self.refused("/api/whoami", as_user="blocked")
        self.assertEqual(status, 403)
        self.assertEqual(body.get("code"), "blocked")

    def test_a_project_that_cannot_answer_is_unavailable_not_a_wrong_password(self):
        self.fake.mode = "error"
        try:
            status, body = self.refused("/api/whoami", as_user="staff")
        finally:
            self.fake.mode = "ok"
        self.assertEqual(status, 503)
        self.assertEqual(body.get("code"), "unavailable")
        self.assertNotIn("match", body.get("error", "").lower())
        self.assertNotIn("password", body.get("error", "").lower())

    def test_signing_out_drops_the_session(self):
        token = self.login("manager1@example.test", "manager-password-1")
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/whoami")
        request.add_header("X-PS-Token", self.token)
        request.add_header("Authorization", "Bearer " + token)
        with urllib.request.urlopen(request, timeout=30) as resp:
            self.assertEqual(json.loads(resp.read())["role"], "manager")
        signout = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/signout", data=b"{}", method="POST")
        signout.add_header("Content-Type", "application/json")
        signout.add_header("X-PS-Token", self.token)
        signout.add_header("Authorization", "Bearer " + token)
        urllib.request.urlopen(signout, timeout=30).read()
        # the same token still validates at the project, so the app is what forgot it
        after = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/whoami")
        after.add_header("X-PS-Token", self.token)
        after.add_header("Authorization", "Bearer " + token)
        with urllib.request.urlopen(after, timeout=30) as resp:
            self.assertEqual(json.loads(resp.read())["role"], "manager")

    @unittest.skipIf(sync_playwright is None, "Playwright is not installed")
    def test_an_expired_access_token_is_renewed_instead_of_signing_the_person_out(self):
        """A session outlives the access token's hour: the page renews it and repeats the call."""
        assert sync_playwright is not None
        with sync_playwright() as pw:
            exe = next((c for c in (os.environ.get("CHROME_PATH"), "/usr/bin/google-chrome") if c and os.path.exists(c)), None)
            try:
                browser = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"])
            except Exception as exc:
                self.skipTest(f"no browser available: {exc}".splitlines()[0])
            ctx = browser.new_context()
            page = ctx.new_page()
            self.sign_in(page, "driver")
            before = page.evaluate("JSON.parse(localStorage.getItem('ps_session')).access")
            # the access token the page holds is no longer one the project knows
            page.evaluate("() => { const s = JSON.parse(localStorage.getItem('ps_session'));"
                          " s.access = 'expired-access-token'; localStorage.setItem('ps_session', JSON.stringify(s)); }")
            page.goto(f"http://127.0.0.1:{self.port}/#/d/wallet")
            page.wait_for_selector("#content", timeout=20000)
            page.wait_for_timeout(800)
            after = page.evaluate("JSON.parse(localStorage.getItem('ps_session')).access")
            self.assertIsNone(page.query_selector(".signin"), "the person was signed out instead of renewed")
            self.assertNotEqual(after, "expired-access-token", "the access token was not renewed")
            self.assertNotEqual(after, before, "the access token did not change")
            ctx.close()
            browser.close()

    def test_the_page_carries_the_project_settings_and_no_privileged_key(self):
        page = urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=30).read().decode("utf-8")
        self.assertIn("window.PS_SUPABASE=", page)
        self.assertIn(ANON_KEY, page, "the page cannot reach the project without its public key")
        self.assertNotIn(SERVICE_KEY, page, "a privileged key reached the page")

    def test_the_old_people_picker_is_gone(self):
        with open(os.path.join(PROJECT, "web", "app-core.js"), encoding="utf-8") as fh:
            core = fh.read()
        for gone in ("ps_u", "ps_mode", "switchUser", "PS.gate"):
            self.assertNotIn(gone, core, "%s is still in the page" % gone)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get("/api/who")
        self.assertEqual(caught.exception.code, 404)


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
        routes = build_routes(ParkSenseHub(db), StubAuth({}))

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

class StubAuth:
    """Stands in for the session resolver: a token names a person, or it does not."""

    def __init__(self, people: dict[str, int], status: str = OK):
        self.people = people
        self.status = status
        self.forgotten: list[str] = []

    def identity(self, token: str) -> Identity:
        if self.status != OK:
            return Identity(self.status, None)
        uid = self.people.get(token or "")
        return Identity(OK, {"id": uid}) if uid else Identity(NO_SESSION, None)

    def forget(self, token: str) -> None:
        self.forgotten.append(token)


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
        self.auth = StubAuth({"driver": 9, "staff": 4, "manager": 1})
        self.routes = build_routes(self.hub, self.auth)

    def test_a_driver_is_refused_and_the_handler_never_runs(self):
        for path in ("/api/console", "/api/dashboard"):     # staff-only, then manager-only
            self.hub.reached.clear()
            with self.assertRaises(Refused, msg=path):
                self.routes[path]({"_auth": "driver"}, {})
            self.assertEqual(self.hub.reached, [], "%s ran its handler for a driver" % path)

    def test_the_same_wiring_still_lets_the_right_role_through(self):
        # a gate that refused everyone would pass the test above and be useless
        self.hub.reached.clear()
        self.routes["/api/console"]({"_auth": "staff"}, {})
        self.assertEqual(self.hub.reached, ["console"])
        self.hub.reached.clear()
        self.routes["/api/dashboard"]({"_auth": "manager"}, {})
        self.assertEqual(self.hub.reached, ["dashboard"])

    def test_no_session_is_refused_before_the_role_rule(self):
        for path in ("/api/console", "/api/dashboard", "/api/whoami"):
            self.hub.reached.clear()
            with self.assertRaises(IdentityError, msg=path) as caught:
                self.routes[path]({"_auth": ""}, {})
            self.assertEqual(caught.exception.status, "no_session", path)
            self.assertEqual(self.hub.reached, [], "%s ran its handler without a session" % path)


# --------------------------------------------------------------------------- policy coverage

# Routes with no role rule: every signed-in person may call them, and they act on the
# signed-in person themselves. They are not open to a caller with no session, which is
# checked separately (SignInTest.test_nothing_answers_without_a_session).
UNGUARDED = frozenset({
    "/api/whoami", "/api/signout",
    "/api/bays/available", "/api/charge/start", "/api/charge/stop", "/api/driver/home",
    "/api/fine/pay", "/api/fines/mine", "/api/level/map", "/api/levels", "/api/lookups",
    "/api/my/sessions", "/api/notifications", "/api/notifications/read", "/api/permit/buy",
    "/api/permits/mine", "/api/promo/check", "/api/reservation", "/api/reservation/cancel",
    "/api/reservations", "/api/reserve", "/api/reserve/price", "/api/session", "/api/session/pay",
    "/api/vehicle/add", "/api/vehicle/remove", "/api/vehicles", "/api/waitlist/join",
    "/api/wallet", "/api/wallet/topup",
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
        self.routes = build_routes(self.hub, StubAuth({"manager": 1}))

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
                self.routes[path]({"_auth": "manager"}, {})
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


# --------------------------------------------------------------------------- the resolver

class SessionCacheTest(unittest.TestCase):
    """The resolver keeps a validated token for a few minutes, and re-checks the person.

    No HTTP server here: the resolver is the unit under test, with a clock the test moves.
    """

    def setUp(self):
        self.fake = FakeSupabase()
        self.sub = self.fake.add_user("cached@example.test", "password-1", sub=sub_for(77))
        self.fake.start()
        self.db = Database(os.path.join(tempfile.mkdtemp(), "cache.db"))
        self.db.init_schema()
        self.uid = self.db.insert("users", {"name": "Cached Person", "email": "cached@example.test", "role": "driver"})
        self.db.update("users", self.uid, {"auth_uid": self.sub})
        self.now = [1000.0]
        self.sessions = Sessions(self.db, Config(self.fake.url, ANON_KEY), clock=lambda: self.now[0])
        self.token = access_token(self.fake, "cached@example.test", "password-1")

    def tearDown(self):
        self.fake.stop()

    def who(self) -> int:
        return self.fake.calls.count("GET /auth/v1/user")

    def test_a_token_is_validated_once_then_remembered(self):
        first = self.sessions.identity(self.token)
        self.assertEqual(first.status, OK)
        self.assertEqual(first.user["id"], self.uid)
        for _ in range(5):
            self.assertEqual(self.sessions.identity(self.token).status, OK)
        self.assertEqual(self.who(), 1, "the project was asked once per request instead of once per session")

    def test_the_cache_expires_and_the_token_is_checked_again(self):
        self.sessions.identity(self.token)
        self.now[0] += Sessions.ttl_seconds + 1
        self.assertEqual(self.sessions.identity(self.token).status, OK)
        self.assertEqual(self.who(), 2)

    def test_blocking_the_person_takes_effect_within_the_cache(self):
        self.assertEqual(self.sessions.identity(self.token).status, OK)
        self.db.update("users", self.uid, {"blocked": 1})
        self.assertEqual(self.sessions.identity(self.token).status, BLOCKED)

    def test_forgetting_a_token_asks_the_project_again(self):
        self.sessions.identity(self.token)
        self.sessions.forget(self.token)
        self.assertEqual(self.sessions.identity(self.token).status, OK)
        self.assertEqual(self.who(), 2)

    def test_an_identity_with_no_person_is_unbound(self):
        self.fake.add_user("stranger@example.test", "password-2", sub=sub_for(78))
        stranger = access_token(self.fake, "stranger@example.test", "password-2")
        self.assertEqual(self.sessions.identity(stranger).status, UNBOUND)

    def test_a_project_that_cannot_be_reached_is_unavailable(self):
        dead = Sessions(self.db, Config("http://127.0.0.1:1", ANON_KEY), timeout=2)
        self.assertEqual(dead.identity("any-token").status, UNAVAILABLE)

    def test_a_project_that_answers_500_is_unavailable(self):
        self.fake.mode = "error"
        try:
            self.assertEqual(self.sessions.identity("any-token").status, UNAVAILABLE)
        finally:
            self.fake.mode = "ok"

    def test_no_token_is_no_session(self):
        self.assertEqual(self.sessions.identity("").status, NO_SESSION)
        self.assertEqual(self.sessions.identity(None).status, NO_SESSION)


# --------------------------------------------------------------------------- provisioning

class ProvisionTest(unittest.TestCase):
    """The provisioning script, run the way the owner runs it: twice, and against a
    project that does not match the database. It has to reconcile, and it has to stop
    instead of guessing.
    """

    def setUp(self):
        self.fake = FakeSupabase()
        self.fake.start()
        self.dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.dir, "p.db")
        db = Database(self.db_path)
        db.init_schema()
        db.insert("users", {"id": 1, "name": "Layla Haddad", "email": "layla@parksense.test", "role": "manager"})
        db.insert("users", {"id": 3, "name": "Omar Fahmy", "email": "omar@parksense.test", "role": "attendant"})
        db.insert("users", {"id": 9, "name": "Nadia Ismail", "email": "nadia.ismail@mail.test", "role": "driver"})
        db.close()
        self.roster = os.path.join(self.dir, "roster.json")
        self.write_roster([
            {"email": "nadia@example.test", "user_id": 9, "role": "driver", "password_env": "PS_PW_DRIVER"},
            {"email": "omar@example.test", "user_id": 3, "role": "attendant", "password_env": "PS_PW_STAFF"},
        ])

    def tearDown(self):
        self.fake.stop()

    def write_roster(self, entries: list[dict]) -> None:
        with open(self.roster, "w", encoding="utf-8") as fh:
            json.dump(entries, fh)

    def env(self, **extra) -> dict:
        base = dict(os.environ, PS_SUPABASE_URL=self.fake.url, PS_SUPABASE_ANON_KEY=ANON_KEY,
                    PS_SUPABASE_SERVICE_ROLE_KEY=SERVICE_KEY,
                    PS_PW_DRIVER="driver-password-1", PS_PW_STAFF="staff-password-1")
        base.update(extra)
        return base

    def run_script(self, *args: str, env: dict | None = None):
        return subprocess.run([sys.executable, os.path.join(PROJECT, "tools", "provision_accounts.py"),
                               "--roster", self.roster, "--db", self.db_path, *args],
                              cwd=PROJECT, env=env or self.env(), capture_output=True, text=True)

    def links(self) -> dict[int, str]:
        db = Database(self.db_path)
        db.connect()
        rows = {r["id"]: r["auth_uid"] for r in db.rows("SELECT id, auth_uid FROM users")}
        db.close()
        return rows

    def test_a_dry_run_writes_nothing(self):
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("dry run", done.stdout)
        self.assertEqual(self.fake.users, {}, "a dry run created an account")
        self.assertEqual(self.links(), {1: None, 3: None, 9: None})

    def test_it_creates_two_accounts_and_links_them(self):
        done = self.run_script("--apply")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(len(self.fake.users), 2)
        links = self.links()
        self.assertIn(links[9], self.fake.users)
        self.assertIn(links[3], self.fake.users)
        self.assertEqual(self.fake.users[links[9]]["email"], "nadia@example.test")
        self.assertEqual(self.fake.users[links[3]]["email"], "omar@example.test")

    def test_running_it_again_creates_nothing_new(self):
        self.assertEqual(self.run_script("--apply").returncode, 0)
        first = self.links()
        done = self.run_script("--apply")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(len(self.fake.users), 2, "the second run created another account")
        self.assertEqual(self.links(), first, "the second run moved a link")
        self.assertEqual(done.stdout.count("update"), 2, done.stdout)

    def test_a_link_that_points_somewhere_else_stops_the_run(self):
        other = self.fake.add_user("someone-else@example.test", "driver-password-1")
        self.assertEqual(self.run_script("--apply").returncode, 0)
        db = Database(self.db_path)
        db.connect()
        db.update("users", 9, {"auth_uid": other})       # the row now points at another account
        db.close()
        done = self.run_script("--apply")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("Stopped", done.stdout)
        self.assertIn(other, done.stdout, "the run did not name the link it found")
        self.assertIn("Nothing was written", done.stdout)

    def test_two_accounts_for_one_address_stop_the_run(self):
        self.fake.add_user("nadia@example.test", "driver-password-1")
        self.fake.add_user("nadia@example.test", "driver-password-1")
        done = self.run_script("--apply")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("two sign-in accounts", done.stdout)
        self.assertEqual(self.links(), {1: None, 3: None, 9: None})

    def test_a_role_that_does_not_match_stops_the_run(self):
        self.write_roster([{"email": "omar@example.test", "user_id": 3, "role": "manager", "password_env": "PS_PW_STAFF"}])
        done = self.run_script("--apply")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("is attendant in the database", done.stdout)
        self.assertEqual(self.fake.users, {})

    def test_without_the_privileged_key_it_stops(self):
        env = self.env()
        env.pop("PS_SUPABASE_SERVICE_ROLE_KEY")
        done = self.run_script("--apply", env=env)
        self.assertEqual(done.returncode, 2)
        self.assertIn("PS_SUPABASE_SERVICE_ROLE_KEY", done.stdout)
        self.assertIn("environment only", done.stdout)
        self.assertEqual(self.fake.users, {})

    def test_without_a_password_in_the_environment_it_stops(self):
        env = self.env()
        env.pop("PS_PW_DRIVER")
        done = self.run_script("--apply", env=env)
        self.assertEqual(done.returncode, 1)
        self.assertIn("PS_PW_DRIVER", done.stdout)

    def test_no_key_and_no_password_is_ever_printed(self):
        done = self.run_script("--apply")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        output = done.stdout + done.stderr
        for secret in (SERVICE_KEY, ANON_KEY, "driver-password-1", "staff-password-1"):
            self.assertNotIn(secret, output, "the run printed a secret")


# --------------------------------------------------------------------------- before a demo

class CheckSigninTest(unittest.TestCase):
    """The pre-demo check has to be able to fail, or a green run means nothing."""

    def setUp(self):
        self.fake = FakeSupabase()
        self.driver_sub = self.fake.add_user("nadia@example.test", "driver-password-1", sub=sub_for(9))
        self.staff_sub = self.fake.add_user("omar@example.test", "staff-password-1", sub=sub_for(3))
        self.fake.start()
        self.dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.dir, "c.db")
        db = Database(self.db_path)
        db.init_schema()
        db.insert("users", {"id": 3, "name": "Omar Fahmy", "email": "omar@parksense.test", "role": "attendant"})
        db.insert("users", {"id": 9, "name": "Nadia Ismail", "email": "nadia.ismail@mail.test", "role": "driver"})
        db.update("users", 9, {"auth_uid": self.driver_sub})
        db.update("users", 3, {"auth_uid": self.staff_sub})
        db.close()
        self.roster = os.path.join(self.dir, "roster.json")
        with open(self.roster, "w", encoding="utf-8") as fh:
            json.dump([{"email": "nadia@example.test", "user_id": 9, "role": "driver", "password_env": "PS_PW_DRIVER"},
                       {"email": "omar@example.test", "user_id": 3, "role": "attendant", "password_env": "PS_PW_STAFF"}], fh)

    def tearDown(self):
        self.fake.stop()

    def run_check(self, *args: str):
        env = dict(os.environ, PS_SUPABASE_URL=self.fake.url, PS_SUPABASE_ANON_KEY=ANON_KEY,
                   PS_PW_DRIVER="driver-password-1", PS_PW_STAFF="staff-password-1")
        return subprocess.run([sys.executable, os.path.join(PROJECT, "tools", "check_signin.py"),
                               "--roster", self.roster, "--db", self.db_path, *args],
                              cwd=PROJECT, env=env, capture_output=True, text=True)

    def test_two_accounts_that_sign_in_pass(self):
        done = self.run_check("--no-browser")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("Ready to demo", done.stdout)
        self.assertIn("a wrong password is refused", done.stdout)

    def test_an_account_that_cannot_sign_in_fails_the_check(self):
        self.fake.users[self.staff_sub]["password"] = "changed-in-the-dashboard"
        done = self.run_check("--no-browser")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("Do not demo", done.stdout)

    def test_an_unlinked_account_fails_the_check(self):
        db = Database(self.db_path)
        db.connect()
        db.update("users", 3, {"auth_uid": None})
        db.close()
        done = self.run_check("--no-browser")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("linked to nobody", done.stdout)

    def test_one_account_is_not_enough(self):
        with open(self.roster, "w", encoding="utf-8") as fh:
            json.dump([{"email": "nadia@example.test", "user_id": 9, "role": "driver", "password_env": "PS_PW_DRIVER"}], fh)
        done = self.run_check("--no-browser")
        self.assertEqual(done.returncode, 2)
        self.assertIn("at least two accounts", done.stdout)


class CheckSigninWidthTest(unittest.TestCase):
    """The browser step has to pass at phone width on the garage the app actually ships.

    On the sample data the driver's name is not in the page body at 390 px: the header
    shows initials there. A check that looked for the name in the body therefore failed on
    a correct app at phone width and passed at 1280. This fixture uses the sample garage on
    purpose, because with a bare database the same broken check passes and proves nothing.
    """

    def setUp(self):
        self.fake = FakeSupabase()
        self.driver_sub = self.fake.add_user("nadia@example.test", "driver-password-1", sub=sub_for(9))
        self.staff_sub = self.fake.add_user("omar@example.test", "staff-password-1", sub=sub_for(4))
        self.fake.start()
        self.dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.dir, "c.db")
        seed(self.db_path)                              # the sample garage the app ships with
        db = Database(self.db_path)
        db.connect()
        db.ensure_columns()
        db.update("users", 9, {"auth_uid": self.driver_sub})
        db.update("users", 4, {"auth_uid": self.staff_sub})
        db.close()
        self.roster = os.path.join(self.dir, "roster.json")
        with open(self.roster, "w", encoding="utf-8") as fh:
            json.dump([{"email": "nadia@example.test", "user_id": 9, "role": "driver", "password_env": "PS_PW_DRIVER"},
                       {"email": "omar@example.test", "user_id": 4, "role": "attendant", "password_env": "PS_PW_STAFF"}], fh)

    def tearDown(self):
        self.fake.stop()

    def run_check(self, *args: str):
        env = dict(os.environ, PS_SUPABASE_URL=self.fake.url, PS_SUPABASE_ANON_KEY=ANON_KEY,
                   PS_PW_DRIVER="driver-password-1", PS_PW_STAFF="staff-password-1")
        return subprocess.run([sys.executable, os.path.join(PROJECT, "tools", "check_signin.py"),
                               "--roster", self.roster, "--db", self.db_path, *args],
                              cwd=PROJECT, env=env, capture_output=True, text=True)

    @unittest.skipIf(sync_playwright is None, "Playwright is not installed")
    def test_the_browser_step_passes_at_both_widths(self):
        done = self.run_check()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("at 390px", done.stdout)
        self.assertIn("at 1280px", done.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
