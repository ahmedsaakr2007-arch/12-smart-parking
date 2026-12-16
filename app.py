"""ParkSense - smart parking garage (entry point).

    python app.py           start the app in its own window (no browser tab)
    python app.py --browser open it in the default browser instead
    python app.py --check   build everything and exit (used by the smoke test)

Sign-in needs a Supabase project. The app reads its URL and public anon key from
PS_SUPABASE_URL and PS_SUPABASE_ANON_KEY, or from a parksense.env file next to the
database. Without them the app still starts and says so on the sign-in screen.
"""

from __future__ import annotations

import os
import sys

from data.database import Database
from data.seed import seed
from logic.hub import ParkSenseHub
from ui.auth import Sessions, load_config


def get_hub() -> tuple[ParkSenseHub, Sessions]:
    db = Database()
    if not os.path.exists(db.path):        # first run: build and fill the database
        print("Empty database - loading sample data (a few seconds) ...")
        seed(db.path)
    db.connect()
    db.ensure_columns()                    # an older database gains the sign-in column
    hub = ParkSenseHub(db)
    return hub, Sessions(db, load_config(db.path))


def main() -> int:
    hub, auth = get_hub()
    from ui.api import build_routes
    from ui.server import make_server
    routes = build_routes(hub, auth)
    if "--check" in sys.argv:
        print("App built OK:", len(routes), "actions")
        return 0
    if auth.config is None:
        print("Sign-in is not configured: set PS_SUPABASE_URL and PS_SUPABASE_ANON_KEY,"
              " or put them in parksense.env next to the database.")
    from ui.desktop import run
    return run("ParkSense", lambda port: make_server(routes, "127.0.0.1", port, page_config=auth.page_config()))


if __name__ == "__main__":
    raise SystemExit(main())
