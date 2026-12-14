"""ParkSenseHub: the one object the UI talks to. Lookups, dashboard, reports and settings live here, the rest in the mixins."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from data.database import Database
from logic import core
from logic.booking import BookingMixin
from logic.parking import ParkingMixin


class ParkSenseHub(BookingMixin, ParkingMixin):
    def __init__(self, db: Database):
        self.db = db

    # ------------------------------------------------------------ who and lookups
    def signed_in_person(self, uid: int) -> dict[str, Any]:
        """The signed-in person as the page needs them: no phone, no flags, no key material."""
        row = self.db.row("SELECT id, name, email, role, title, wallet, tier FROM users WHERE id = ?", [uid])
        self.need(row is not None, "Please sign in.")
        assert row is not None
        return row

    def lookups(self) -> dict[str, Any]:
        return {"levels": self.db.rows("SELECT * FROM levels ORDER BY code"), "rates": self.db.rows("SELECT * FROM rates ORDER BY id"), "gates": self.db.rows("SELECT * FROM gates ORDER BY kind, lane"),
                "settings": {r["key"]: r["value"] for r in self.db.rows("SELECT key, value FROM settings")}, "bay_kinds": core.BAY_KINDS, "kind_colors": core.KIND_COLORS, "bay_colors": core.BAY_COLORS,
                "now": core.stamp(), "multiplier": core.surge_multiplier(self.occupancy_pct(), self.event_factor())}

    def search(self, q: str) -> dict[str, Any]:
        q = q.strip()
        if len(q) < 2:
            return {"sessions": [], "reservations": [], "people": [], "vehicles": []}
        plate = self.norm_plate(q)
        return {"sessions": self.sessions(text=q, limit=6), "reservations": [self.reservation(r["id"]) for r in self.db.rows("SELECT id FROM reservations WHERE code LIKE ? LIMIT 5", [f"%{q.upper()}%"])],
                "people": self.db.rows("SELECT id, name, role, email FROM users WHERE name LIKE ? OR email LIKE ? LIMIT 5", [f"%{q}%", f"%{q}%"]),
                "vehicles": self.db.rows("SELECT v.id, v.plate, v.make, v.model, u.name AS owner FROM vehicles v LEFT JOIN users u ON u.id = v.owner_id WHERE v.plate LIKE ? LIMIT 6", [f"%{plate}%"])}

    # ------------------------------------------------------------ attendant console
    def console(self, uid: int) -> dict[str, Any]:
        sw = self.sweep()
        lv = self.levels_overview()
        day = core.stamp()[:10] + " 00:00"
        return {"levels": lv, "occupancy": self.occupancy_pct(), "multiplier": core.surge_multiplier(self.occupancy_pct(), self.event_factor()), "gates": self.gates(), "events": self.gate_events(12),
                "inside": self.db.value("SELECT COUNT(*) FROM sessions WHERE status IN ('open','paid')", [], 0), "entries": self.db.value("SELECT COUNT(*) FROM sessions WHERE entry_at >= ?", [day], 0),
                "exits": self.db.value("SELECT COUNT(*) FROM sessions WHERE exit_at >= ?", [day], 0), "unpaid": self.db.value("SELECT COUNT(*) FROM sessions WHERE status = 'open'", [], 0),
                "arrivals": [r for r in self.reservations(0, "upcoming") if r["starts"] <= core.stamp(core.now() + timedelta(hours=3))][::-1][:6],
                "incidents": self.db.value("SELECT COUNT(*) FROM incidents WHERE status <> 'resolved'", [], 0), "fines": self.db.value("SELECT COUNT(*) FROM violations WHERE status = 'open'", [], 0),
                "waiting": len(self.waitlist()), "chargers": self.chargers(), "sweep": sw,
                "shift": self.db.row("SELECT * FROM shifts WHERE attendant_id = ? AND closed = 0 ORDER BY starts DESC LIMIT 1", [uid])}

    # ------------------------------------------------------------ shifts
    def shifts(self) -> list[dict[str, Any]]:
        rows = self.db.rows("SELECT s.*, u.name FROM shifts s JOIN users u ON u.id = s.attendant_id ORDER BY s.starts DESC LIMIT 60")
        for r in rows:
            cash = self.db.value("SELECT COALESCE(SUM(amount),0) FROM payments WHERE method = 'cash' AND attendant_id = ? AND at >= ? AND at <= ?", [r["attendant_id"], r["starts"], r["ends"] if r["closed"] else "9999"], 0.0)
            r["cash_taken"] = round(float(cash), 2)
            r["expected"] = round(r["cash_start"] + r["cash_taken"], 2)
            r["variance"] = round(r["cash_end"] - r["expected"], 2) if r["closed"] else 0.0
        return rows

    def start_shift(self, actor: int, post: str, cash: float) -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only staff can start a shift.")
        self.need(not self.db.value("SELECT 1 FROM shifts WHERE attendant_id = ? AND closed = 0", [actor], 0), "You already have an open shift.")
        self.need(float(cash) >= 0, "Cash cannot be negative.")
        sid = self.db.insert("shifts", {"attendant_id": actor, "starts": core.stamp(), "ends": "", "post": post or "Entry", "cash_start": round(float(cash), 2)})
        self.log(actor, "shift.start", post)
        return self.db.row("SELECT * FROM shifts WHERE id = ?", [sid]) or {}

    def close_shift(self, actor: int, shift_id: int, cash_end: float) -> dict[str, Any]:
        s = self.db.row("SELECT * FROM shifts WHERE id = ?", [shift_id])
        self.need(s is not None and s["attendant_id"] == actor, "That is not your shift.")
        assert s is not None
        self.need(s["closed"] == 0, "That shift is already closed.")
        self.need(float(cash_end) >= 0, "Cash cannot be negative.")
        self.db.update("shifts", shift_id, {"ends": core.stamp(), "cash_end": round(float(cash_end), 2), "closed": 1})
        self.log(actor, "shift.close", str(shift_id))
        return next((x for x in self.shifts() if x["id"] == shift_id), {})

    # ------------------------------------------------------------ manager dashboard and reports
    def _days(self, n: int) -> list[str]:
        today = core.now().date()
        return [(today - timedelta(days=n - 1 - i)).isoformat() for i in range(n)]

    def dashboard(self) -> dict[str, Any]:
        self.sweep()
        day = core.stamp()[:10]
        days = self._days(14)
        rev = {r["d"]: r["t"] for r in self.db.rows("SELECT substr(at,1,10) AS d, SUM(amount) AS t FROM payments WHERE kind <> 'topup' AND at >= ? GROUP BY d", [days[0]])}
        ent = {r["d"]: r["n"] for r in self.db.rows("SELECT substr(entry_at,1,10) AS d, COUNT(*) AS n FROM sessions WHERE entry_at >= ? GROUP BY d", [days[0]])}
        hours = [0] * 24
        for s in self.db.rows("SELECT entry_at FROM sessions WHERE entry_at >= ?", [core.stamp(core.now() - timedelta(days=14))]):
            hours[int(s["entry_at"][11:13])] += 1
        today_rev = float(self.db.value("SELECT COALESCE(SUM(amount),0) FROM payments WHERE kind <> 'topup' AND at >= ?", [day + " 00:00"], 0.0))
        closed = self.db.rows("SELECT entry_at, exit_at FROM sessions WHERE status = 'closed' AND exit_at >= ?", [core.stamp(core.now() - timedelta(days=14))])
        avg = sum(core.minutes_between(c["entry_at"], c["exit_at"]) for c in closed) / len(closed) if closed else 0
        res_all = int(self.db.value("SELECT COUNT(*) FROM reservations WHERE status IN ('completed','no_show')", [], 0))
        ns = int(self.db.value("SELECT COUNT(*) FROM reservations WHERE status = 'no_show'", [], 0))
        by_src = self.db.rows("SELECT kind AS name, ROUND(SUM(amount),2) AS n FROM payments WHERE kind <> 'topup' AND at >= ? GROUP BY kind ORDER BY n DESC", [days[0]])
        return {"kpi": {"occupancy": self.occupancy_pct(), "inside": self.db.value("SELECT COUNT(*) FROM sessions WHERE status IN ('open','paid')", [], 0), "revenue_today": round(today_rev, 2), "revenue_14": round(sum(rev.values()), 2),
                        "entries_today": self.db.value("SELECT COUNT(*) FROM sessions WHERE entry_at >= ?", [day + " 00:00"], 0), "avg_stay": core.fmt_duration(avg), "no_show": round(100 * ns / res_all) if res_all else 0,
                        "open_fines": self.db.value("SELECT COUNT(*) FROM violations WHERE status = 'open'", [], 0), "incidents": self.db.value("SELECT COUNT(*) FROM incidents WHERE status <> 'resolved'", [], 0),
                        "permits": self.db.value("SELECT COUNT(*) FROM permits WHERE status = 'active'", [], 0), "ev_kwh": round(float(self.db.value("SELECT COALESCE(SUM(kwh),0) FROM ev_sessions WHERE started >= ?", [day + " 00:00"], 0.0)), 1),
                        "multiplier": core.surge_multiplier(self.occupancy_pct(), self.event_factor())},
                "trend": {"days": days, "revenue": [round(float(rev.get(d, 0)), 2) for d in days], "entries": [ent.get(d, 0) for d in days]}, "hours": hours, "levels": self.levels_overview(), "by_kind": by_src,
                "top": self.db.rows("SELECT u.name, ROUND(SUM(p.amount),2) AS spent, COUNT(*) AS n FROM payments p JOIN users u ON u.id = p.user_id WHERE p.kind <> 'topup' AND p.at >= ? GROUP BY u.id ORDER BY spent DESC LIMIT 6", [days[0]])}

    def reports(self) -> dict[str, Any]:
        since = core.stamp(core.now() - timedelta(days=30))
        buckets = [("< 1 h", 0, 60), ("1 to 3 h", 60, 180), ("3 to 8 h", 180, 480), ("8 to 24 h", 480, 1440), ("> 1 day", 1440, 10 ** 9)]
        durs = [core.minutes_between(r["entry_at"], r["exit_at"]) for r in self.db.rows("SELECT entry_at, exit_at FROM sessions WHERE status = 'closed' AND exit_at >= ?", [since])]
        return {"duration": [{"name": n, "n": len([d for d in durs if lo <= d < hi])} for n, lo, hi in buckets],
                "by_method": self.db.rows("SELECT method AS name, ROUND(SUM(amount),2) AS n FROM payments WHERE kind <> 'topup' AND at >= ? GROUP BY method ORDER BY n DESC", [since]),
                "by_source": self.db.rows("SELECT source AS name, COUNT(*) AS n FROM sessions WHERE entry_at >= ? GROUP BY source ORDER BY n DESC", [since]),
                "violations": self.db.rows("SELECT kind AS name, COUNT(*) AS n FROM violations GROUP BY kind ORDER BY n DESC"),
                "merchants": self.db.rows("SELECT merchant AS name, COUNT(*) AS n FROM validations WHERE used = 1 GROUP BY merchant ORDER BY n DESC LIMIT 8"),
                "levels": self.db.rows("SELECT l.code AS name, COUNT(*) AS n FROM sessions s JOIN bays b ON b.id = s.bay_id JOIN levels l ON l.id = b.level_id WHERE s.entry_at >= ? GROUP BY l.id ORDER BY l.code", [since]),
                "ev": self.db.rows("SELECT substr(started,1,10) AS name, ROUND(SUM(kwh),1) AS n FROM ev_sessions WHERE started >= ? GROUP BY name ORDER BY name", [since]),
                "shifts": self.shifts()[:10], "permits_due": self.db.rows("SELECT p.id, p.ends, v.plate, u.name FROM permits p JOIN vehicles v ON v.id = p.vehicle_id JOIN users u ON u.id = p.owner_id WHERE p.status = 'active' AND p.ends <= ? ORDER BY p.ends", [core.stamp(core.now() + timedelta(days=14))[:10]]),
                "noshows": self.db.rows("SELECT r.code, r.starts, u.name FROM reservations r JOIN users u ON u.id = r.customer_id WHERE r.status = 'no_show' ORDER BY r.starts DESC LIMIT 8")}

    # ------------------------------------------------------------ manager admin
    def people(self, text: str = "") -> list[dict[str, Any]]:
        where, args = "", []
        if text:
            where, args = "WHERE u.name LIKE ? OR u.email LIKE ?", [f"%{text}%", f"%{text}%"]
        return self.db.rows("SELECT u.*, (SELECT COUNT(*) FROM vehicles v WHERE v.owner_id = u.id) AS vehicles, (SELECT COUNT(*) FROM reservations r WHERE r.customer_id = u.id) AS reservations FROM users u " + where + " ORDER BY u.name LIMIT 300", args)

    def set_user_flag(self, actor: int, uid: int, field: str, value: int) -> dict[str, Any]:
        self.need(self.is_manager(actor), "Only a manager can change an account.")
        self.need(field in ("blocked", "disabled_permit"), "Unknown field.")
        self.db.update("users", uid, {field: 1 if value else 0})
        self.log(actor, "user." + field, str(uid), str(value))
        return {"ok": True}

    def link_sign_in(self, actor: int, uid: int, auth_uid: str) -> dict[str, Any]:
        """Point one person's row at the sign-in identity provisioned for them.

        This only writes the link. Creating the identity needs a privileged key, which
        this app does not hold and must never hold: tools/provision_accounts.py does
        that on the owner's machine. An id that already belongs to someone else is
        refused rather than moved, so a mistake cannot quietly take over an account.
        """
        self.need(self.is_manager(actor), "Only a manager can change an account.")
        value = str(auth_uid or "").strip()
        self.need(re.fullmatch(r"[0-9A-Za-z_-]{8,64}", value) is not None, "That is not a sign-in id.")
        self.need(self.db.row("SELECT id FROM users WHERE id = ?", [uid]) is not None, "Person not found.")
        taken = self.db.row("SELECT id FROM users WHERE auth_uid = ? AND id <> ?", [value, uid])
        self.need(taken is None, "That sign-in id is already linked to another person.")
        self.db.update("users", uid, {"auth_uid": value})
        self.log(actor, "user.signin_link", str(uid), "linked")
        return {"ok": True}

    def unlink_sign_in(self, actor: int, uid: int) -> dict[str, Any]:
        """Take the sign-in away from one person, without touching anyone else."""
        self.need(self.is_manager(actor), "Only a manager can change an account.")
        self.db.update("users", uid, {"auth_uid": None})
        self.log(actor, "user.signin_link", str(uid), "unlinked")
        return {"ok": True}

    def save_rates(self, actor: int, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.need(self.is_manager(actor), "Only a manager can change rates.")
        for r in rows:
            self.need(float(r["hourly"]) > 0 and float(r["daily_cap"]) >= float(r["hourly"]) and float(r["night_cap"]) > 0, "Rates must be positive and the daily cap at least one hour.")
            self.db.run("UPDATE rates SET hourly = ?, daily_cap = ?, night_cap = ?, lost_ticket = ? WHERE id = ?", [float(r["hourly"]), float(r["daily_cap"]), float(r["night_cap"]), float(r["lost_ticket"]), int(r["id"])])
        self.log(actor, "rates.save")
        return self.db.rows("SELECT * FROM rates ORDER BY id")

    def rules(self) -> list[dict[str, Any]]:
        return self.db.rows("SELECT * FROM rate_rules ORDER BY kind, starts")

    def save_rule(self, actor: int, data: dict[str, Any]) -> dict[str, Any]:
        self.need(self.is_manager(actor), "Only a manager can change pricing rules.")
        if data.get("id") and "active" in data and len(data) == 2:
            self.db.update("rate_rules", int(data["id"]), {"active": 1 if data["active"] else 0})
            return {"ok": True}
        name, mult = str(data.get("name", "")).strip(), float(data.get("multiplier") or 1)
        self.need(len(name) >= 3, "Give the rule a name.")
        self.need(1.0 <= mult <= 3.0, "The multiplier is 1.0 to 3.0.")
        self.need(core.parse(str(data.get("starts", ""))) is not None and core.parse(str(data.get("ends", ""))) is not None and str(data["ends"]) > str(data["starts"]), "Use start and end like 2026-12-05 18:00, the end after the start.")
        rid = self.db.insert("rate_rules", {"name": name, "kind": "event", "threshold": 0, "multiplier": mult, "starts": data["starts"], "ends": data["ends"]})
        self.log(actor, "rule.new", name)
        return self.db.row("SELECT * FROM rate_rules WHERE id = ?", [rid]) or {}

    def promos(self) -> list[dict[str, Any]]:
        return self.db.rows("SELECT * FROM promo_codes ORDER BY active DESC, expires DESC")

    def save_promo(self, actor: int, data: dict[str, Any]) -> dict[str, Any]:
        self.need(self.is_manager(actor), "Only a manager can change promo codes.")
        if data.get("id"):
            self.db.update("promo_codes", int(data["id"]), {"active": 1 if data.get("active") else 0})
            return {"ok": True}
        code = str(data.get("code", "")).strip().upper()
        self.need(len(code) >= 4, "A code has at least 4 characters.")
        self.need(not self.db.value("SELECT 1 FROM promo_codes WHERE code = ?", [code], 0), "That code exists.")
        pct = int(data.get("percent") or 0)
        self.need(5 <= pct <= 50, "A promo is 5 to 50 percent.", "P14")
        self.need(core.parse(str(data.get("expires", "")) + " 00:00") is not None, "Use an expiry like 2026-12-31.")
        pid = self.db.insert("promo_codes", {"code": code, "percent": pct, "expires": data["expires"], "max_uses": int(data.get("max_uses") or 100), "note": str(data.get("note", ""))})
        self.log(actor, "promo.new", code)
        return self.db.row("SELECT * FROM promo_codes WHERE id = ?", [pid]) or {}

    def validations(self) -> list[dict[str, Any]]:
        return self.db.rows("SELECT * FROM validations ORDER BY used, expires DESC LIMIT 100")

    def save_settings(self, actor: int, values: dict[str, Any]) -> dict[str, Any]:
        self.need(self.is_manager(actor), "Only a manager can change settings.")
        for k in ("garage_name", "permit_price", "currency"):
            if k in values:
                v = str(values[k]).strip()
                if k == "permit_price":
                    self.need(v.replace(".", "", 1).isdigit() and 20 <= float(v) <= 1000, "A monthly permit costs 20 to 1000 dollars.")
                self.db.run("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", [k, v])
        self.log(actor, "settings.save")
        return self.lookups()["settings"]

    def activity(self) -> list[dict[str, Any]]:
        return self.db.rows("SELECT a.*, u.name AS actor FROM activity_log a LEFT JOIN users u ON u.id = a.actor_id ORDER BY a.id DESC LIMIT 200")
