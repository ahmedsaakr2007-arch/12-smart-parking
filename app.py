"""ParkSense - smart parking garage (entry point).

    python app.py           start the app in its own window (no browser tab)
    python app.py --browser open it in the default browser instead
    python app.py --check   build everything and exit (used by the smoke test)
"""

from __future__ import annotations

import os
import sys

from data.database import Database
from data.seed import seed
from logic.hub import ParkSenseHub


def get_hub() -> ParkSenseHub:
    db = Database()
    if not os.path.exists(db.path):        # first run: build and fill the database
        print("Empty database - loading sample data (a few seconds) ...")
        seed(db.path)
    db.connect()
    hub = ParkSenseHub(db)
    return hub


def main() -> int:
    hub = get_hub()
    from ui.api import build_routes
    from ui.server import make_server
    routes = build_routes(hub)
    if "--check" in sys.argv:
        print("App built OK:", len(routes), "actions")
        return 0
    from ui.desktop import run
    return run("ParkSense", lambda port: make_server(routes, "127.0.0.1", port))


if __name__ == "__main__":
    raise SystemExit(main())
