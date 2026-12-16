"""Create the sign-in accounts for ParkSense and link them to people in the local database.

Run by the owner, on his own machine, by hand. Never by the app, and never from a page.

    PS_SUPABASE_SERVICE_ROLE_KEY=... python tools/provision_accounts.py --roster demo-accounts.json
    PS_SUPABASE_SERVICE_ROLE_KEY=... python tools/provision_accounts.py --roster demo-accounts.json --apply

The roster is a JSON list, one entry per person who should be able to sign in:

    [
      {"email": "nadia@example.com", "user_id": 9, "role": "driver",  "password_env": "PS_DEMO_PASSWORD_DRIVER"},
      {"email": "omar@example.com",  "user_id": 3, "role": "attendant", "password_env": "PS_DEMO_PASSWORD_STAFF"}
    ]

``user_id`` is the row in this app's own ``users`` table, named explicitly. The script
never chooses that row by matching an email address, because an address that looks
familiar is not evidence that it is the same person. ``role`` is what the owner intends
that person to be, and the script refuses to link an identity to a row whose role is
something else.

Rules the script keeps, because it will be run again:

* It is a dry run unless ``--apply`` is passed. The dry run prints exactly what it would
  do and writes nothing.
* It reconciles instead of creating: an account that already exists for the address is
  updated (password, confirmed) rather than created a second time, and a link that is
  already right is left alone.
* It stops instead of guessing. Two auth accounts for one address, a link that already
  points at a different identity, a roster that names one row twice, a row that is not
  there: each of those stops the run and names the two things it could not choose
  between. Nothing is written after a stop.
* The privileged key comes from ``PS_SUPABASE_SERVICE_ROLE_KEY`` in the environment and
  from nowhere else. There is no file fallback and no default, because a file can be
  committed by accident. The key is never printed, logged or written anywhere.
* Passwords come from the environment variables the roster names, are never printed, and
  are never written into the repository.

The project URL is not a secret: it is read from ``PS_SUPABASE_URL`` or from
``parksense.env`` next to the database, the same file the app reads.

Admin endpoints used (Supabase Auth / GoTrue, the same calls the JS admin SDK makes):
    GET  /auth/v1/admin/users?page=N&per_page=200
    POST /auth/v1/admin/users            {"email", "password", "email_confirm": true}
    PUT  /auth/v1/admin/users/{id}       {"password", "email_confirm": true}
Creating with ``email_confirm: true`` marks the address confirmed at creation, so no
email is sent and the free plan's 2-emails-per-hour limit is never touched.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import DEFAULT_DB, Database          # noqa: E402
from ui.auth import ENV_URL, load_config                # noqa: E402

SERVICE_KEY_ENV = "PS_SUPABASE_SERVICE_ROLE_KEY"
PER_PAGE = 200
MAX_PAGES = 20


class Stop(Exception):
    """Something the script will not guess about. Carries the reason shown to the owner."""


# ------------------------------------------------------------------ the project
def call(url: str, key: str, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url.rstrip("/") + path, data=data, method=method)
    request.add_header("apikey", key)
    request.add_header("Authorization", "Bearer " + key)
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            text = response.read().decode("utf-8", "replace")
            return json.loads(text or "{}")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            payload = json.loads(exc.read().decode("utf-8", "replace") or "{}")
            detail = str(payload.get("msg") or payload.get("error_description") or payload.get("error") or "")
        except (ValueError, OSError):
            detail = ""
        raise Stop("the project answered %d for %s %s%s" % (exc.code, method, path, (": " + detail) if detail else "")) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise Stop("could not reach the project for %s %s (%s)" % (method, path, exc)) from exc


def auth_users(url: str, key: str) -> list[dict]:
    """Every auth user on the project, paged. Free projects are small; the cap is a guard."""
    out: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        payload = call(url, key, "GET", "/auth/v1/admin/users?page=%d&per_page=%d" % (page, PER_PAGE))
        batch = payload.get("users") if isinstance(payload, dict) else payload
        if not isinstance(batch, list) or not batch:
            break
        out.extend(batch)
        if len(batch) < PER_PAGE:
            break
    return out


def find_one(users: list[dict], email: str) -> dict | None:
    """The one auth user with this address, or a stop when there is more than one."""
    wanted = email.strip().lower()
    hits = [u for u in users if str(u.get("email") or "").strip().lower() == wanted]
    if len(hits) > 1:
        ids = ", ".join(str(u.get("id")) for u in hits)
        raise Stop("two sign-in accounts already use %s (%s). Delete one of them before running this again." % (email, ids))
    return hits[0] if hits else None


# ------------------------------------------------------------------ the local rows
def local_row(db: Database, user_id: int) -> dict:
    row = db.row("SELECT id, name, email, role, auth_uid FROM users WHERE id = ?", [user_id])
    if row is None:
        raise Stop("there is no person with id %d in %s" % (user_id, db.path))
    return row


def check_roster(entries: list[dict]) -> None:
    if not entries:
        raise Stop("the roster is empty")
    seen_rows: dict[int, str] = {}
    seen_mail: dict[str, str] = {}
    for entry in entries:
        for field in ("email", "user_id", "role", "password_env"):
            if not entry.get(field):
                raise Stop("a roster entry is missing %s: %r" % (field, entry))
        if entry["role"] not in ("driver", "attendant", "manager"):
            raise Stop("%s has role %r, which is not driver, attendant or manager" % (entry["email"], entry["role"]))
        row = int(entry["user_id"])
        if row in seen_rows:
            raise Stop("the roster names person %d twice (%s and %s). One person, one account." % (row, seen_rows[row], entry["email"]))
        seen_rows[row] = entry["email"]
        mail = str(entry["email"]).strip().lower()
        if mail in seen_mail:
            raise Stop("the roster names %s twice" % mail)
        seen_mail[mail] = mail


def password_for(entry: dict) -> str:
    name = str(entry["password_env"])
    value = os.environ.get(name, "")
    if not value:
        raise Stop("%s is not set in the environment, so there is no password for %s. "
                   "Export it for this run; it is never read from a file." % (name, entry["email"]))
    if len(value) < 8:
        raise Stop("the password in %s is shorter than 8 characters" % name)
    return value


# ------------------------------------------------------------------ the run
def main() -> int:
    ap = argparse.ArgumentParser(description="Create and link the ParkSense sign-in accounts.")
    ap.add_argument("--roster", required=True, help="JSON list of {email, user_id, role, password_env}")
    ap.add_argument("--apply", action="store_true", help="write the changes (default: show them and stop)")
    ap.add_argument("--db", default=DEFAULT_DB, help="path to the app's database (default: %(default)s)")
    args = ap.parse_args()

    key = os.environ.get(SERVICE_KEY_ENV, "").strip()
    if not key:
        print("Stopped: %s is not set. The privileged key is read from the environment only, "
              "never from a file, so that it cannot be committed by accident." % SERVICE_KEY_ENV)
        return 2
    config = load_config(args.db)
    url = (os.environ.get(ENV_URL) or (config.url if config else "")).strip()
    if not url:
        print("Stopped: no project URL. Set %s or put it in parksense.env next to the database." % ENV_URL)
        return 2
    if not os.path.exists(args.db):
        print("Stopped: %s does not exist. Start the app once so it creates and fills the database." % args.db)
        return 2

    try:
        with open(args.roster, encoding="utf-8") as fh:
            entries = json.load(fh)
        if not isinstance(entries, list):
            raise Stop("the roster must be a JSON list")
        check_roster(entries)

        db = Database(args.db)
        db.connect()
        db.ensure_columns()
        existing = auth_users(url, key)

        plan = []
        for entry in entries:
            row = local_row(db, int(entry["user_id"]))
            if row["role"] != entry["role"]:
                raise Stop("the roster says %s should be %s, but person %d (%s) is %s in the database. "
                           "Fix the roster or the person; the script will not change a role."
                           % (entry["email"], entry["role"], row["id"], row["name"], row["role"]))
            password = password_for(entry)
            account = find_one(existing, str(entry["email"]))
            if account is None:
                action = "create"
                auth_id = ""
            else:
                # the password cannot be read back from the project, so an existing
                # account is always set to the password this run was given
                action = "update"
                auth_id = str(account.get("id") or "")
                if row["auth_uid"] and str(row["auth_uid"]) != auth_id:
                    raise Stop("person %d (%s) is already linked to sign-in id %s, but %s belongs to sign-in id %s. "
                               "The script will not move a link between accounts."
                               % (row["id"], row["name"], row["auth_uid"], entry["email"], auth_id))
                other = db.row("SELECT id, name FROM users WHERE auth_uid = ? AND id <> ?", [auth_id, row["id"]])
                if other is not None:
                    raise Stop("sign-in id %s is already linked to person %d (%s) and cannot also be linked to %d (%s)."
                               % (auth_id, other["id"], other["name"], row["id"], row["name"]))
            plan.append({"entry": entry, "row": row, "action": action, "auth_id": auth_id, "password": password})
    except Stop as exc:
        print("Stopped: %s" % exc)
        print("Nothing was written.")
        return 1

    print("%s (%s)" % (url, "apply" if args.apply else "dry run, nothing is written"))
    for item in plan:
        row, entry = item["row"], item["entry"]
        print("  %-28s %-6s person %-3d %-22s %s" % (entry["email"], item["action"], row["id"], row["name"], entry["role"]))

    if not args.apply:
        print("Re-run with --apply to write this.")
        return 0

    for item in plan:
        entry, row = item["entry"], item["row"]
        try:
            if item["action"] == "create":
                created = call(url, key, "POST", "/auth/v1/admin/users",
                               {"email": entry["email"], "password": item["password"], "email_confirm": True,
                                "user_metadata": {"name": row["name"]}})
                auth_id = str((created.get("user") or created).get("id") or "")
                if not auth_id:
                    raise Stop("the project created %s but returned no id" % entry["email"])
            else:
                auth_id = item["auth_id"]
                call(url, key, "PUT", "/auth/v1/admin/users/" + auth_id,
                     {"password": item["password"], "email_confirm": True})
            if row["auth_uid"] != auth_id:
                db.update("users", row["id"], {"auth_uid": auth_id})
            print("  linked %s to person %d (%s)" % (entry["email"], row["id"], row["name"]))
        except Stop as exc:
            print("Stopped: %s" % exc)
            print("Accounts handled before this point stay as they are; run the same command again to reconcile.")
            return 1
    print("Done. Run tools/check_signin.py with the same roster before a demo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
