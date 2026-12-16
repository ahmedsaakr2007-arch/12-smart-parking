"""Prove, before a client demo, that the demo accounts really sign in.

    python tools/check_signin.py --roster demo-accounts.json

It answers one question: can two provisioned and linked accounts, with two different
roles, sign in from a clean session and land in the app as themselves? Not "do the rows
exist". Each check below has to pass, and the run fails if any of them does not:

1. the password is accepted by the project, and the project returns a session;
2. that session's identity is linked to the person the roster names, with the role the
   roster intends (so a driver cannot come back as a manager);
3. the app itself accepts the session: its own API answers ``/api/whoami`` with that
   person, which is the same path every page uses;
4. in a browser, from a fresh profile with nothing stored, the sign-in screen accepts
   the email and password and the app opens on that role's home;
5. a wrong password is refused, so a green run means something.

Passwords are read from the environment variables the roster names, are never printed,
and no token is printed either. The check writes nothing to the database and creates
nothing on the project.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import DEFAULT_DB, Database                  # noqa: E402
from logic.hub import ParkSenseHub                              # noqa: E402
from ui.api import build_routes                                 # noqa: E402
from ui.auth import Sessions, load_config                       # noqa: E402
from ui.server import make_server                               # noqa: E402

PASS, FAIL = "PASS", "FAIL"
SERVER_TOKEN = "check-signin"
results: list[tuple[str, str, str]] = []


def record(ok: bool, what: str, detail: str = "") -> bool:
    results.append((PASS if ok else FAIL, what, detail))
    print("  %s  %s%s" % (PASS if ok else FAIL, what, ("  (" + detail + ")") if detail else ""))
    return ok


def grant(url: str, anon: str, email: str, password: str) -> dict | None:
    """The same call the sign-in screen makes."""
    body = json.dumps({"email": email, "password": password}).encode("utf-8")
    request = urllib.request.Request(url.rstrip("/") + "/auth/v1/token?grant_type=password", data=body, method="POST")
    request.add_header("apikey", anon)
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError:
        return None
    except (urllib.error.URLError, OSError, ValueError):
        return None


def whoami_via_app(port: int, token: str) -> dict | None:
    request = urllib.request.Request("http://127.0.0.1:%d/api/whoami" % port, method="GET")
    request.add_header("Authorization", "Bearer " + token)
    request.add_header("X-PS-Token", SERVER_TOKEN)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode("utf-8", "replace") or "{}")
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
        return None


# The two widths the app is actually used at. The phone one is not optional: the header
# shows initials instead of the name there, so a check that looks for the name in the page
# body passes on a desktop and fails on a correct app at 390 px.
WIDTHS = ((390, 844, "phone"), (1280, 900, "desktop"))


def account_control(page):
    """The account button for this role, brought on screen: an operator's is behind the menu."""
    def find():
        return page.query_selector(".dhead .whoami") or page.query_selector(".osb .whoami")

    el = find()
    if el is not None:
        box = el.bounding_box()
        width = (page.viewport_size or {}).get("width") or 0
        if box and width and (box["x"] < 0 or box["x"] + box["width"] > width + 1):
            menu = page.query_selector(".obar .icon-btn")
            if menu:
                menu.click()
                page.wait_for_timeout(300)
                el = find()
    return el


def account_target(page) -> dict:
    """The account button and the initials inside it, measured where a thumb has to hit it.

    At phone width this control is the only way out of the app, so its size and the
    visibility of the avatar are part of the design, not decoration: the check above
    proves who is signed in by opening the dialog, and this one proves the thing that
    opens it can still be reached.
    """
    el = account_control(page)
    if el is None:
        return {}
    box = el.bounding_box() or {}
    av = el.query_selector(".avatar")
    abox = (av.bounding_box() or {}) if av else {}
    width = (page.viewport_size or {}).get("width") or 0
    inside = bool(box and abox) and (abox["x"] >= box["x"] - 1
                                     and abox["x"] + abox["width"] <= box["x"] + box["width"] + 1
                                     and abox["y"] >= box["y"] - 1
                                     and abox["y"] + abox["height"] <= box["y"] + box["height"] + 1)
    return {"button": box, "avatar": abox, "initials": (av.inner_text().strip() if av else ""),
            "avatar_inside": inside,
            "on_screen": bool(box) and box["x"] >= 0 and box["x"] + box["width"] <= width + 1}


def describe_box(box: dict) -> str:
    return "%dx%d" % (round(box.get("width") or 0), round(box.get("height") or 0)) if box else "missing"


def account_dialog(page) -> str:
    """Open the account button and return the text of the dialog it shows.

    This is where the design puts the signed-in person's name, role and email at phone
    width, so it is what a phone check can rely on. An operator's account button lives in
    the sidebar, which is behind the menu button on a narrow screen.
    """
    el = account_control(page)
    if el is None:
        raise AssertionError("no account button on the page")
    el.click()
    page.wait_for_selector(".modal", timeout=8000)
    page.wait_for_timeout(200)
    return page.inner_text(".modal")


def browser_checks(page_url: str, accounts: list[dict]) -> None:
    """Two fresh browser profiles, one sign-in each, through the real screen, at both widths."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        record(False, "browser sign-in", "Playwright is not installed: pip install playwright")
        return
    exe = next((c for c in (os.environ.get("CHROME_PATH"), "/usr/bin/google-chrome") if c and os.path.exists(c)), None)
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"])
        except Exception as exc:                                  # no browser on this machine
            record(False, "browser sign-in", str(exc).splitlines()[0])
            return
        home_of = {"driver": "d/home", "attendant": "o/console", "manager": "o/dashboard"}
        for account in accounts:
            for width, height, shape in WIDTHS:
                ctx = browser.new_context(viewport={"width": width, "height": height})   # a clean profile
                page = ctx.new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                label = "%s (%s) at %dpx" % (account["email"], account["role"], width)
                try:
                    page.goto(page_url)
                    page.wait_for_selector(".signin-form input[type=email]", timeout=15000)
                    page.fill(".signin-form input[type=email]", account["email"])
                    page.fill(".signin-form input[type=password]", account["password"])
                    page.click(".signin-go")
                    page.wait_for_selector("#content", timeout=20000)
                    page.wait_for_timeout(600)
                    landed = page.url.endswith("#/" + home_of[account["role"]])
                    if shape == "desktop":
                        # the name really is in the page at this width
                        shown = account["name"].split(" ")[0] in page.inner_text("body")
                    else:
                        # at phone width the header shows initials, so the person is proven
                        # by the account dialog, which carries name, role and email
                        target = account_target(page)
                        button, avatar = target.get("button") or {}, target.get("avatar") or {}
                        usable = (bool(button) and button.get("width", 0) >= 40
                                  and button.get("height", 0) >= 32 and target.get("on_screen"))
                        record(usable, "the account button is big enough to hit at %dpx" % width,
                               "" if usable else "it is %s, on screen: %s" % (describe_box(button), target.get("on_screen")))
                        initials = (bool(avatar) and avatar.get("width", 0) >= 24
                                    and avatar.get("height", 0) >= 24 and bool(target.get("initials"))
                                    and bool(target.get("avatar_inside")))
                        record(initials, "the account button shows its initials at %dpx" % width,
                               "" if initials else "avatar %s inside the button: %s, text %r"
                               % (describe_box(avatar), target.get("avatar_inside"), target.get("initials")))
                        dialog = account_dialog(page)
                        shown = bool(account["name"]) and account["name"] in dialog
                    ok = landed and shown
                    detail = ""
                    if not landed:
                        detail = "landed on %s" % page.url.split("#")[-1]
                    elif not shown:
                        detail = "the signed-in person was not shown at %dpx" % width
                    record(ok, "browser sign-in as " + label, detail)
                    record(not errors, "no page errors during the sign-in as " + label, "; ".join(errors[:2]))
                except Exception as exc:
                    record(False, "browser sign-in as " + label, str(exc).splitlines()[0])
                finally:
                    ctx.close()
        browser.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="Check that the demo accounts really sign in.")
    ap.add_argument("--roster", required=True, help="the same JSON roster used for provisioning")
    ap.add_argument("--db", default=DEFAULT_DB, help="path to the app's database (default: %(default)s)")
    ap.add_argument("--no-browser", action="store_true", help="skip the browser step")
    args = ap.parse_args()

    config = load_config(args.db)
    if config is None:
        print("Stopped: no project URL or public anon key. Set PS_SUPABASE_URL and PS_SUPABASE_ANON_KEY,")
        print("or put them in parksense.env next to the database.")
        return 2
    if not os.path.exists(args.db):
        print("Stopped: %s does not exist. Start the app once first." % args.db)
        return 2

    with open(args.roster, encoding="utf-8") as fh:
        entries = json.load(fh)
    accounts = []
    for entry in entries:
        password = os.environ.get(str(entry.get("password_env", "")), "")
        if not password:
            print("Stopped: %s is not set, so %s cannot be checked." % (entry.get("password_env"), entry.get("email")))
            return 2
        accounts.append({"email": entry["email"], "password": password, "role": entry["role"],
                         "user_id": int(entry["user_id"]), "name": ""})
    roles = {a["role"] for a in accounts}
    if len(accounts) < 2 or len(roles) < 2:
        print("Stopped: a demo needs at least two accounts with two different roles; the roster has %d account(s) "
              "and %d role(s)." % (len(accounts), len(roles)))
        return 2

    db = Database(args.db)
    db.connect()
    db.ensure_columns()
    hub = ParkSenseHub(db)
    auth = Sessions(db, config)
    server = make_server(build_routes(hub, auth), "127.0.0.1", 0, token=SERVER_TOKEN, page_config=auth.page_config())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = int(server.server_address[1])
    page_url = "http://127.0.0.1:%d/" % port

    print("Sign-in check for %d accounts on %s" % (len(accounts), config.url))
    try:
        for account in accounts:
            print("%s (%s)" % (account["email"], account["role"]))
            session = grant(config.url, config.anon_key, account["email"], account["password"])
            if not record(bool(session and session.get("access_token")), "the project accepted the password"):
                continue
            token = str(session["access_token"])
            sub = str((session.get("user") or {}).get("id") or "")
            row = db.row("SELECT id, name, email, role FROM users WHERE auth_uid = ?", [sub])
            account["name"] = (row or {}).get("name", "")
            record(row is not None, "the identity is linked to a person in the app",
                   "" if row else "auth id %s is linked to nobody" % (sub or "?"))
            record(bool(row) and row["id"] == account["user_id"],
                   "the link points at the person the roster names (id %d)" % account["user_id"],
                   "" if row and row["id"] == account["user_id"] else "linked to %s" % (row and row["id"]))
            record(bool(row) and row["role"] == account["role"],
                   "the role is the one intended (%s)" % account["role"],
                   "" if row and row["role"] == account["role"] else "row role is %s" % (row and row["role"]))
            me = whoami_via_app(port, token)
            record(bool(me) and me.get("id") == account["user_id"] and me.get("role") == account["role"],
                   "the app's own API answers with this person")
        wrong = grant(config.url, config.anon_key, accounts[0]["email"], accounts[0]["password"] + "-not-the-password")
        record(wrong is None, "a wrong password is refused")
        if not args.no_browser:
            browser_checks(page_url, accounts)
    finally:
        server.shutdown()
        server.server_close()

    failed = [r for r in results if r[0] == FAIL]
    print()
    print("%d checks, %d failed" % (len(results), len(failed)))
    if failed:
        print("Do not demo until these pass: " + ", ".join(r[1] for r in failed))
        return 1
    print("Both accounts sign in, as two different roles. Ready to demo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
