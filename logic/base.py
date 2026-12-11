"""Shared helpers for the ParkSense logic mixins."""

from __future__ import annotations

import re
from typing import Any

from data.database import Database
from logic import core, policy
from logic.exceptions import ValidationError


class BaseMixin:
    db: Database

    def need(self, ok: bool, message: str, rule: str | None = None) -> None:
        if not ok:
            raise ValidationError(message, rule)

    def log(self, actor: int | None, action: str, subject: str = "", detail: str = "") -> None:
        self.db.insert("activity_log", {"at": core.stamp(), "actor_id": actor, "action": action, "subject": subject, "detail": detail})

    def notify(self, user_id: int, title: str, body: str = "", link: str = "") -> None:
        self.db.insert("notifications", {"user_id": user_id, "title": title, "body": body, "link": link, "created": core.stamp(), "read": 0})

    def setting(self, key: str, default: str = "") -> str:
        return str(self.db.value("SELECT value FROM settings WHERE key = ?", [key], default))

    def user(self, uid: int) -> dict[str, Any]:
        row = self.db.row("SELECT * FROM users WHERE id = ?", [uid])
        self.need(row is not None, "Person not found.")
        assert row is not None
        return row

    def role_of(self, uid: int) -> str:
        """The stored role name for a person, or "" when there is no such person."""
        return str(self.db.value("SELECT role FROM users WHERE id = ?", [uid], "") or "")

    def is_staff(self, uid: int) -> bool:
        return policy.at_least(self.role_of(uid), policy.STAFF)

    def is_manager(self, uid: int) -> bool:
        return policy.at_least(self.role_of(uid), policy.MANAGER)

    @staticmethod
    def norm_plate(text: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", str(text).upper())

    def rate_for(self, vehicle: dict[str, Any]) -> dict[str, Any]:
        key = "ev" if vehicle.get("ev") else str(vehicle.get("kind", "car"))
        row = self.db.row("SELECT * FROM rates WHERE vehicle_kind = ?", [key]) or self.db.row("SELECT * FROM rates WHERE vehicle_kind = 'car'")
        assert row is not None
        return row

    def vehicle(self, vid: int) -> dict[str, Any]:
        row = self.db.row("SELECT * FROM vehicles WHERE id = ?", [vid])
        self.need(row is not None, "Vehicle not found.")
        assert row is not None
        return row

    # ------------------------------------------------------------ occupancy
    def reserved_bay_ids(self, at: str | None = None) -> set[int]:
        """Bays held by a booked reservation whose hold window covers the moment (P6)."""
        t = at or core.stamp()
        rows = self.db.rows("SELECT bay_id, starts, ends FROM reservations WHERE status = 'booked' AND ends > ?", [t])
        out = set()
        for r in rows:
            lo, hi = core.hold_window(r["starts"])
            if lo <= t <= r["ends"] and t <= max(hi, r["ends"]):
                out.add(r["bay_id"])
        return out

    def occupancy_pct(self) -> float:
        total = int(self.db.value("SELECT COUNT(*) FROM bays b JOIN levels l ON l.id = b.level_id WHERE b.state <> 'out_of_service' AND l.open = 1", [], 0))
        used = int(self.db.value("SELECT COUNT(*) FROM bays WHERE state = 'occupied'", [], 0))
        return round(100.0 * used / total, 1) if total else 0.0

    def event_factor(self, at: str | None = None) -> float:
        t = at or core.stamp()
        rows = self.db.rows("SELECT multiplier FROM rate_rules WHERE active = 1 AND kind IN ('event','holiday') AND starts <= ? AND ends >= ?", [t, t])
        f = 1.0
        for r in rows:
            f = max(f, float(r["multiplier"]))
        return f
