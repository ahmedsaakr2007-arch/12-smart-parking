"""Data tier: the SQLite connection and small query helpers used by the logic tier."""

from __future__ import annotations

import os
import sqlite3
import sys
from typing import Any, Iterable

if getattr(sys, "frozen", False):
    # Packaged exe (PyInstaller): read bundled files from its temp folder,
    # keep the database next to the exe so it survives restarts.
    _RESOURCE_DIR = getattr(sys, "_MEIPASS")
    _RUN_DIR = os.path.dirname(sys.executable)
else:
    _RESOURCE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _RUN_DIR = _RESOURCE_DIR

BASE_DIR = _RESOURCE_DIR
SCHEMA_PATH = os.path.join(_RESOURCE_DIR, "data", "schema.sql")
DEFAULT_DB = os.environ.get("APP_DB") or os.path.join(_RUN_DIR, "parksense.db")


class Database:
    def __init__(self, path: str | None = None):
        self.path = path or DEFAULT_DB
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            try:                                   # the database holds plates, names and payments
                os.chmod(self.path, 0o600)         # keep it readable only by the person running the app
            except OSError:                        # Windows uses folder permissions instead
                pass
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def init_schema(self) -> None:
        with open(SCHEMA_PATH, encoding="utf-8") as fh:
            self.connect().executescript(fh.read())
        self.connect().commit()

    reset = init_schema

    def ensure_columns(self) -> None:
        """Bring a database that already exists up to the schema this build expects.

        schema.sql drops and recreates, which is right for the sample data but would
        throw away a database that is already there. A missing column is added instead,
        and a second run finds nothing to do.
        """
        columns = {row["name"] for row in self.rows("PRAGMA table_info(users)")}
        if columns and "auth_uid" not in columns:
            self.run("ALTER TABLE users ADD COLUMN auth_uid TEXT")
            self.run("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_auth_uid ON users(auth_uid)")

    # ------------------------------------------------------------ helpers
    def rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.connect().execute(sql, tuple(args)).fetchall()]

    def row(self, sql: str, args: Iterable[Any] = ()) -> dict[str, Any] | None:
        r = self.connect().execute(sql, tuple(args)).fetchone()
        return dict(r) if r is not None else None

    def value(self, sql: str, args: Iterable[Any] = (), default: Any = 0) -> Any:
        r = self.connect().execute(sql, tuple(args)).fetchone()
        return default if r is None or r[0] is None else r[0]

    def run(self, sql: str, args: Iterable[Any] = ()) -> int:
        cur = self.connect().execute(sql, tuple(args))
        self.connect().commit()
        return int(cur.lastrowid or 0)

    def insert(self, table: str, values: dict[str, Any]) -> int:
        cols = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        return self.run(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(values.values()))

    def update(self, table: str, row_id: Any, values: dict[str, Any], key: str = "id") -> None:
        if not values:
            return
        sets = ", ".join(f"{c} = ?" for c in values)
        self.run(f"UPDATE {table} SET {sets} WHERE {key} = ?", [*values.values(), row_id])
