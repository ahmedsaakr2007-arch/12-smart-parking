"""Garage operations: bays, entry and exit, fees and payments, EV charging, violations, incidents (P1-P5, P9-P13, P16-P20)."""

from __future__ import annotations

import random
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from logic import core
from logic.base import BaseMixin


class ParkingMixin(BaseMixin):
    if TYPE_CHECKING:
        def _charge(self, uid: int, amount: float, method: str, kind: str = "parking", **links: Any) -> int: ...
        def _refund(self, uid: int, amount: float, note: str) -> None: ...

    # ------------------------------------------------------------ bays and levels
    def levels_overview(self) -> list[dict[str, Any]]:
        held = self.reserved_bay_ids()
        out = []
        for lv in self.db.rows("SELECT * FROM levels ORDER BY code"):
            bays = self.db.rows("SELECT id, kind, state FROM bays WHERE level_id = ?", [lv["id"]])
            usable = [b for b in bays if b["state"] != "out_of_service"]
            occ = len([b for b in bays if b["state"] == "occupied"])
            res = len([b for b in bays if b["state"] == "free" and b["id"] in held])
            free = len(usable) - occ - res
            kinds = {k: len([b for b in bays if b["kind"] == k and b["state"] == "free" and b["id"] not in held]) for k in core.BAY_KINDS}
            lv.update({"total": len(bays), "usable": len(usable), "occupied": occ, "reserved": res, "free": free, "oos": len(bays) - len(usable), "free_by_kind": kinds, "pct": round(100.0 * (occ + res) / len(usable)) if usable else 0})
            out.append(lv)
        return out

    def level_map(self, level_id: int) -> dict[str, Any]:
        lv = self.db.row("SELECT * FROM levels WHERE id = ?", [level_id])
        self.need(lv is not None, "Level not found.")
        assert lv is not None
        held = self.reserved_bay_ids()
        sess = {s["bay_id"]: s for s in self.db.rows("SELECT id, bay_id, plate, entry_at, ticket, source FROM sessions WHERE status IN ('open','paid') AND bay_id IS NOT NULL")}
        res = {r["bay_id"]: r for r in self.db.rows("SELECT r.bay_id, r.starts, r.ends, v.plate FROM reservations r JOIN vehicles v ON v.id = r.vehicle_id WHERE r.status = 'booked' AND r.ends > ? ORDER BY r.starts", [core.stamp()])}
        bays = self.db.rows("SELECT b.*, c.status AS charger, c.id AS charger_id FROM bays b LEFT JOIN ev_chargers c ON c.bay_id = b.id WHERE b.level_id = ? ORDER BY b.row_no, b.col_no", [level_id])
        for b in bays:
            b["view"] = "reserved" if b["state"] == "free" and b["id"] in held else b["state"]
            s = sess.get(b["id"])
            b["plate"] = s["plate"] if s else ""
            b["session_id"] = s["id"] if s else None
            b["since"] = s["entry_at"] if s else ""
            nxt = res.get(b["id"])
            b["next_res"] = nxt["starts"] if nxt else ""
        return {"level": lv, "bays": bays}

    def set_bay_state(self, actor: int, bay_id: int, state: str) -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only staff can change a bay.")
        bay = self.db.row("SELECT * FROM bays WHERE id = ?", [bay_id])
        self.need(bay is not None, "Bay not found.")
        assert bay is not None
        self.need(state in ("free", "out_of_service"), "A bay is set to free or out of service.")
        self.need(bay["state"] != "occupied", "A vehicle is parked there. Check it out first.", "P19")
        if state == "out_of_service":
            self.need(not self.db.value("SELECT 1 FROM reservations WHERE bay_id = ? AND status = 'booked' AND ends > ?", [bay_id, core.stamp()], 0), "That bay has a booked reservation. Move or cancel it first.", "P19")
        self.db.update("bays", bay_id, {"state": state})
        self.log(actor, "bay." + state, bay["label"])
        return self.db.row("SELECT * FROM bays WHERE id = ?", [bay_id]) or {}

    def set_level_open(self, actor: int, level_id: int, open_: bool) -> dict[str, Any]:
        self.need(self.is_manager(actor), "Only a manager can open or close a level.")
        if not open_:
            inside = self.db.value("SELECT COUNT(*) FROM sessions s JOIN bays b ON b.id = s.bay_id WHERE b.level_id = ? AND s.status IN ('open','paid')", [level_id], 0)
            self.need(inside == 0, f"{inside} vehicles are still inside that level.", "P19")
        self.db.update("levels", level_id, {"open": 1 if open_ else 0})
        self.log(actor, "level." + ("open" if open_ else "close"), str(level_id))
        return {"ok": True}

    # ------------------------------------------------------------ sessions
    def _ticket(self) -> str:
        while True:
            t = "T" + "".join(random.choice("0123456789") for _ in range(6))
            if not self.db.value("SELECT 1 FROM sessions WHERE ticket = ?", [t], 0):
                return t

    def find_bay(self, level_id: int, vehicle: dict[str, Any], owner: dict[str, Any] | None, charge: bool, accessible: bool) -> dict[str, Any] | None:
        held = self.reserved_bay_ids()
        soon = {r["bay_id"] for r in self.db.rows("SELECT bay_id FROM reservations WHERE status = 'booked' AND starts <= ? AND ends > ?", [core.stamp(core.now() + timedelta(minutes=60)), core.stamp()])}
        want = ["standard", "compact"]
        if vehicle["kind"] == "motorcycle":
            want = ["motorcycle"]
        elif vehicle["kind"] == "van":
            want = ["van"]
        elif charge and vehicle["ev"]:
            want = ["ev"]
        elif accessible and owner and owner["disabled_permit"]:
            want = ["disabled"]
        marks = ",".join("?" for _ in want)
        where = f"b.state = 'free' AND l.open = 1 AND b.kind IN ({marks})"
        args: list[Any] = list(want)
        if level_id:
            where += " AND b.level_id = ?"
            args.append(level_id)
        rows = self.db.rows(f"SELECT b.* FROM bays b JOIN levels l ON l.id = b.level_id WHERE {where} AND l.height_m >= ? ORDER BY l.code, b.row_no, b.col_no", [*args, vehicle["height_m"]])
        for b in rows:
            if b["id"] not in held and b["id"] not in soon:
                return b
        return None

    def _gate_event(self, gate_id: int, plate: str, result: str, reason: str = "", session_id: int | None = None) -> None:
        self.db.insert("gate_events", {"gate_id": gate_id or 1, "at": core.stamp(), "plate": plate, "result": result, "reason": reason, "session_id": session_id})

    def entry(self, actor: int, data: dict[str, Any]) -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only the gate attendant can let a vehicle in.")
        plate = self.norm_plate(data.get("plate", ""))
        gate_id = int(data.get("gate_id") or self.db.value("SELECT id FROM gates WHERE kind = 'entry' AND status <> 'offline' ORDER BY lane LIMIT 1", [], 0))
        self.need(len(plate) >= 3, "Type the plate number.")
        gate = self.db.row("SELECT * FROM gates WHERE id = ?", [gate_id])
        self.need(gate is not None and gate["kind"] == "entry", "Pick an entry gate.")
        assert gate is not None
        if gate["status"] == "offline":
            self._gate_event(gate_id, plate, "denied", "Gate offline")
            self.need(False, "That gate is offline.")
        if self.db.value("SELECT 1 FROM sessions WHERE plate = ? AND status IN ('open','paid')", [plate], 0):
            self._gate_event(gate_id, plate, "denied", "Already inside")
            self.need(False, "That plate is already inside (anti-passback).", "P10")
        veh = self.db.row("SELECT * FROM vehicles WHERE plate = ?", [plate])
        if veh is None:
            kind = str(data.get("kind") or "car")
            self.need(kind in core.KINDS, "Unknown vehicle kind.")
            vid = self.db.insert("vehicles", {"owner_id": None, "plate": plate, "kind": "car" if kind == "ev" else kind, "ev": 1 if kind == "ev" else 0, "height_m": 1.6 if kind != "van" else 2.0})
            veh = self.vehicle(vid)
        owner = self.db.row("SELECT * FROM users WHERE id = ?", [veh["owner_id"]]) if veh["owner_id"] else None
        now = core.stamp()
        res = self.db.row("SELECT * FROM reservations WHERE vehicle_id = ? AND status = 'booked' ORDER BY starts LIMIT 1", [veh["id"]])
        permit = self.db.row("SELECT * FROM permits WHERE vehicle_id = ? AND status = 'active' AND starts <= ? AND ends >= ?", [veh["id"], now[:10], now[:10]])
        bay, source, mult, res_id, permit_id = None, "walkup", 1.0, None, None
        level_id = int(data.get("level_id") or 0)
        if res is not None:
            lo, hi = core.hold_window(res["starts"])
            if now < lo:
                res = None
            elif now > max(hi, res["ends"]):
                res = None
        if res is not None:
            bay = self.db.row("SELECT * FROM bays WHERE id = ?", [res["bay_id"]])
            assert bay is not None
            self.need(bay["state"] == "free", "The reserved bay is still taken. Call a manager.")
            source, res_id = "reservation", res["id"]
        else:
            if permit is not None and permit["level_id"]:
                level_id = level_id or permit["level_id"]
            bay = self.find_bay(level_id, veh, owner, bool(data.get("charge")), bool(data.get("accessible")))
            if bay is None and level_id:
                bay = self.find_bay(0, veh, owner, bool(data.get("charge")), bool(data.get("accessible")))
            if bay is None:
                self._gate_event(gate_id, plate, "denied", "Garage full")
                self.need(False, "No suitable bay is free. Offer the waiting list.", "P9")
            assert bay is not None
            lv = self.db.row("SELECT * FROM levels WHERE id = ?", [bay["level_id"]]) or {}
            if permit is not None and (not permit["level_id"] or permit["level_id"] == bay["level_id"]):
                source, permit_id = "permit", permit["id"]
            mult = core.surge_multiplier(self.occupancy_pct(), self.event_factor())
            reason = core.bay_accepts(bay["kind"], veh["kind"], bool(veh["ev"]), bool(owner and owner["disabled_permit"]))
            self.need(reason is None, reason or "", "P9")
            self.need(lv.get("height_m", 9) >= veh["height_m"], "The vehicle is too tall for that level.", "P10")
        sid = self.db.insert("sessions", {"ticket": self._ticket(), "vehicle_id": veh["id"], "plate": plate, "bay_id": bay["id"], "source": source, "reservation_id": res_id, "permit_id": permit_id,
                                         "entry_at": now, "multiplier": mult, "attendant_id": actor})
        self.db.update("bays", bay["id"], {"state": "occupied"})
        if res_id:
            self.db.update("reservations", res_id, {"status": "arrived"})
        self._gate_event(gate_id, plate, "ok", source, sid)
        self.log(actor, "entry", plate, f"{source} {bay['label']}")
        if owner:
            self.notify(owner["id"], "Welcome to ParkSense", f"You are in bay {bay['label']}. Ticket {self.db.value('SELECT ticket FROM sessions WHERE id = ?', [sid], '')}.", "d/home")
        return self.session(sid)

    def session_row(self, sid: int) -> dict[str, Any]:
        row = self.db.row("SELECT s.*, b.label AS bay, b.kind AS bay_kind, l.code AS level, l.name AS level_name, l.color AS level_color, v.kind AS vkind, v.ev AS vev, v.make, v.model, v.color AS vcolor, v.owner_id, u.name AS owner "
                          "FROM sessions s LEFT JOIN bays b ON b.id = s.bay_id LEFT JOIN levels l ON l.id = b.level_id LEFT JOIN vehicles v ON v.id = s.vehicle_id LEFT JOIN users u ON u.id = v.owner_id WHERE s.id = ?", [sid])
        self.need(row is not None, "Session not found.")
        assert row is not None
        return row

    def quote(self, s: dict[str, Any], at: str | None = None) -> dict[str, Any]:
        """The full bill of a session at a moment (P1-P5, P11, P13, P16, P18)."""
        t = at or core.stamp()
        veh = {"kind": s.get("vkind") or "car", "ev": s.get("vev") or 0}
        rate = self.rate_for(veh)
        end = s["exit_at"] or t
        eff = end
        if s["paid_at"] and not s["exit_at"]:
            eff = s["paid_at"] if core.minutes_between(s["paid_at"], t) <= core.PAY_WINDOW else t       # P11
        free_min = int(self.db.value("SELECT free_minutes FROM validations WHERE id = ?", [s["validation_id"]], 0)) if s["validation_id"] else 0
        parking, overstay = 0.0, 0.0
        if s["source"] == "permit":
            parking = 0.0
        elif s["source"] == "reservation" and s["reservation_id"]:
            r = self.db.row("SELECT * FROM reservations WHERE id = ?", [s["reservation_id"]])
            if r and eff > r["ends"] and core.minutes_between(r["ends"], eff) > core.OVERSTAY_AFTER:
                overstay = core.OVERSTAY_FEE
                parking = core.parking_fee(r["ends"], eff, rate["hourly"], rate["daily_cap"], rate["night_cap"], s["multiplier"], free_min)
        else:
            parking = core.parking_fee(s["entry_at"], eff, rate["hourly"], rate["daily_cap"], rate["night_cap"], s["multiplier"], free_min)
        ev = self.db.row("SELECT COALESCE(SUM(cost),0) AS c, COALESCE(SUM(idle_fee),0) AS i FROM ev_sessions WHERE session_id = ? AND stopped <> ''", [s["id"]]) or {"c": 0, "i": 0}
        running = self.db.row("SELECT e.*, c.kw, c.price_kwh FROM ev_sessions e JOIN ev_chargers c ON c.id = e.charger_id WHERE e.session_id = ? AND e.stopped = ''", [s["id"]])
        live_ev = 0.0
        if running:
            live_ev = self._ev_totals(running, t)["cost"] + self._ev_totals(running, t)["idle"]
        total = round(parking + overstay + float(ev["c"]) + float(ev["i"]) + live_ev, 2)
        due = round(max(0.0, total - float(s["paid"])), 2)
        mins = core.minutes_between(s["entry_at"], end)
        return {"minutes": mins, "duration": core.fmt_duration(mins), "parking": parking, "overstay": overstay, "ev": round(float(ev["c"]) + float(ev["i"]) + live_ev, 2), "total": total, "paid": float(s["paid"]),
                "due": due, "free_minutes": free_min, "multiplier": s["multiplier"], "rate": rate["hourly"], "cap": rate["daily_cap"],
                "leave_by": self._leave_by(s)}

    @staticmethod
    def _leave_by(s: dict[str, Any]) -> str:
        p = core.parse(s["paid_at"]) if s["paid_at"] and not s["exit_at"] else None
        return core.stamp(p + timedelta(minutes=core.PAY_WINDOW)) if p else ""

    def session(self, sid: int) -> dict[str, Any]:
        s = self.session_row(sid)
        s["quote"] = self.quote(s)
        s["validation"] = self.db.row("SELECT * FROM validations WHERE id = ?", [s["validation_id"]]) if s["validation_id"] else None
        s["ev_sessions"] = self.db.rows("SELECT e.*, c.label AS charger FROM ev_sessions e JOIN ev_chargers c ON c.id = e.charger_id WHERE e.session_id = ? ORDER BY e.id DESC", [sid])
        s["payments"] = self.db.rows("SELECT * FROM payments WHERE session_id = ? ORDER BY id", [sid])
        s["violations"] = self.db.rows("SELECT * FROM violations WHERE session_id = ?", [sid])
        return s

    def sessions(self, status: str = "", text: str = "", user: int = 0, limit: int = 200) -> list[dict[str, Any]]:
        where, args = ["1=1"], []
        if status == "inside":
            where.append("s.status IN ('open','paid')")
        elif status:
            where.append("s.status = ?")
            args.append(status)
        if text:
            where.append("(s.plate LIKE ? OR s.ticket LIKE ?)")
            args += [f"%{self.norm_plate(text)}%", f"%{text.upper()}%"]
        if user:
            where.append("v.owner_id = ?")
            args.append(user)
        rows = self.db.rows("SELECT s.id, s.ticket, s.plate, s.entry_at, s.exit_at, s.status, s.source, s.fee, s.paid, s.vehicle_id, b.label AS bay, l.code AS level, l.color AS level_color, u.name AS owner FROM sessions s LEFT JOIN bays b ON b.id = s.bay_id "
                            "LEFT JOIN levels l ON l.id = b.level_id LEFT JOIN vehicles v ON v.id = s.vehicle_id LEFT JOIN users u ON u.id = v.owner_id WHERE " + " AND ".join(where) + " ORDER BY s.entry_at DESC LIMIT ?", [*args, limit])
        for r in rows:
            full = self.session_row(r["id"])
            q = self.quote(full)
            r["minutes"], r["duration"], r["total"], r["due"] = q["minutes"], q["duration"], q["total"], q["due"]
        return rows

    # ------------------------------------------------------------ payment and exit
    def apply_validation(self, actor: int, sid: int, code: str) -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only staff can stamp a validation.")
        s = self.session_row(sid)
        self.need(s["status"] in ("open", "paid"), "That session is closed.")
        self.need(not s["validation_id"], "This session already has a validation.", "P13")
        v = self.db.row("SELECT * FROM validations WHERE code = ?", [code.strip().upper()])
        self.need(v is not None, "Unknown validation code.", "P13")
        assert v is not None
        self.need(v["expires"] >= core.stamp()[:10], "That validation has expired.", "P13")
        self.need(not v["used"], "That validation was already used.", "P13")
        self.db.update("validations", v["id"], {"used": 1})
        self.db.update("sessions", sid, {"validation_id": v["id"]})
        self.log(actor, "validation", s["plate"], f"{v['merchant']} {min(v['free_minutes'], core.MAX_VALIDATION)} min")
        return self.session(sid)

    def pay_session(self, actor: int, sid: int, method: str, amount: float | None = None) -> dict[str, Any]:
        s = self.session_row(sid)
        staff = self.is_staff(actor)
        self.need(staff or s["owner_id"] == actor, "That is not your vehicle.")
        self.need(s["status"] in ("open", "paid"), "That session is closed.")
        q = self.quote(s)
        self.need(q["due"] > 0.009, "Nothing to pay right now.")
        if method == "cash":
            self.need(staff, "Cash is taken by an attendant.")
        pay_by = actor if not staff or not s["owner_id"] else (s["owner_id"] if method == "wallet" else actor)
        if method == "wallet":
            self.need(bool(s["owner_id"]), "Walk-up vehicles have no wallet.")
            pay_by = s["owner_id"]
        pid = self._charge(pay_by, q["due"], method, "parking", session_id=sid, attendant_id=actor if staff else None)
        self.db.update("sessions", sid, {"paid": round(float(s["paid"]) + q["due"], 2), "paid_at": core.stamp(), "status": "paid", "fee": q["total"]})
        self.log(actor, "payment", s["plate"], f"{method} {q['due']:.2f}")
        return {"payment_id": pid, "session": self.session(sid)}

    def exit_vehicle(self, actor: int, data: dict[str, Any]) -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only the gate attendant can let a vehicle out.")
        key = str(data.get("plate") or data.get("ticket") or "")
        gate_id = int(data.get("gate_id") or self.db.value("SELECT id FROM gates WHERE kind = 'exit' AND status <> 'offline' ORDER BY lane LIMIT 1", [], 0))
        s = self.db.row("SELECT * FROM sessions WHERE status IN ('open','paid') AND (plate = ? OR ticket = ?)", [self.norm_plate(key), key.upper()])
        self.need(s is not None, "No open session for that plate or ticket.")
        assert s is not None
        gate = self.db.row("SELECT * FROM gates WHERE id = ?", [gate_id])
        self.need(gate is not None and gate["kind"] == "exit", "Pick an exit gate.")
        full = self.session_row(s["id"])
        running = self.db.row("SELECT id FROM ev_sessions WHERE session_id = ? AND stopped = ''", [s["id"]])
        if running:
            self.stop_charge(actor, running["id"])
            full = self.session_row(s["id"])
        q = self.quote(full)
        if q["due"] > 0.009:
            self._gate_event(gate_id, s["plate"], "denied", f"Payment due {q['due']:.2f}", s["id"])
            self.need(False, f"Payment of ${q['due']:.2f} is due before the vehicle can leave.", "P11")
        now = core.stamp()
        self.db.update("sessions", s["id"], {"exit_at": now, "status": "closed", "fee": q["total"]})
        if s["bay_id"]:
            self.db.update("bays", s["bay_id"], {"state": "free"})
        if s["reservation_id"]:
            self.db.update("reservations", s["reservation_id"], {"status": "completed"})
        self._gate_event(gate_id, s["plate"], "ok", "exit", s["id"])
        self.log(actor, "exit", s["plate"], f"{q['duration']} ${q['total']:.2f}")
        self._wake_waitlist(s["bay_id"])
        return self.session(s["id"])

    def lost_ticket(self, actor: int, plate: str, note: str, method: str = "cash") -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only an attendant can handle a lost ticket.", "P12")
        self.need(len(note.strip()) >= 5, "Write down the ID you checked.", "P12")
        s = self.db.row("SELECT * FROM sessions WHERE status IN ('open','paid') AND plate = ?", [self.norm_plate(plate)])
        self.need(s is not None, "No vehicle with that plate is inside.")
        assert s is not None
        full = self.session_row(s["id"])
        rate = self.rate_for({"kind": full["vkind"], "ev": full["vev"]})
        q = self.quote(full)
        amount = round(max(rate["lost_ticket"], q["total"]) - float(s["paid"]), 2)
        self.need(amount > 0, "Nothing to charge.")
        self._charge(actor, amount, method if method in ("cash", "card") else "cash", "lost_ticket", session_id=s["id"], attendant_id=actor)
        self.db.update("sessions", s["id"], {"paid": round(float(s["paid"]) + amount, 2), "paid_at": core.stamp(), "status": "paid", "fee": round(max(rate["lost_ticket"], q["total"]), 2), "note": "Lost ticket: " + note.strip()})
        self.log(actor, "lost_ticket", s["plate"], f"${amount:.2f}")
        return self.session(s["id"])

    # ------------------------------------------------------------ EV charging (P16)
    def _ev_totals(self, e: dict[str, Any], at: str) -> dict[str, Any]:
        kw, price = float(e.get("kw") or 7.4), float(e.get("price_kwh") or 0.35)
        need_kwh = 60.0 * max(0, int(e["target_pct"]) - 20) / 100.0
        hours = core.minutes_between(e["started"], at) / 60.0
        kwh = min(need_kwh, kw * hours)
        done = core.stamp(core.parse(e["started"]) + timedelta(hours=need_kwh / kw)) if core.parse(e["started"]) else ""        # type: ignore[operator]
        idle = core.idle_fee(done, at) if kwh >= need_kwh - 0.01 and at > done else 0.0
        return {"kwh": round(kwh, 2), "cost": core.energy_cost(kwh, price), "idle": idle, "done_at": done if kwh >= need_kwh - 0.01 else ""}

    def chargers(self) -> list[dict[str, Any]]:
        rows = self.db.rows("SELECT c.*, b.label AS bay, l.code AS level, l.color AS level_color FROM ev_chargers c JOIN bays b ON b.id = c.bay_id JOIN levels l ON l.id = b.level_id ORDER BY l.code, c.label")
        for c in rows:
            e = self.db.row("SELECT e.*, s.plate FROM ev_sessions e JOIN sessions s ON s.id = e.session_id WHERE e.charger_id = ? AND e.stopped = ''", [c["id"]])
            c["session"] = None
            if e:
                tot = self._ev_totals({**e, "kw": c["kw"], "price_kwh": c["price_kwh"]}, core.stamp())
                e.update(tot)
                c["session"] = e
                c["status"] = "idle" if tot["done_at"] else "charging"
        return rows

    def start_charge(self, actor: int, sid: int, target_pct: int = 80) -> dict[str, Any]:
        s = self.session_row(sid)
        self.need(self.is_staff(actor) or s["owner_id"] == actor, "That is not your vehicle.")
        self.need(s["status"] in ("open", "paid"), "That session is closed.")
        self.need(bool(s["vev"]), "Only electric vehicles can charge.", "P16")
        self.need(s["bay_kind"] == "ev", "Park in an EV bay first.", "P16")
        self.need(20 < int(target_pct) <= 100, "Choose a target between 21 and 100 percent.")
        ch = self.db.row("SELECT * FROM ev_chargers WHERE bay_id = ?", [s["bay_id"]])
        self.need(ch is not None and ch["status"] == "available", "The charger is not available.", "P16")
        assert ch is not None
        self.need(not self.db.value("SELECT 1 FROM ev_sessions WHERE session_id = ? AND stopped = ''", [sid], 0), "Charging has already started.")
        eid = self.db.insert("ev_sessions", {"charger_id": ch["id"], "session_id": sid, "started": core.stamp(), "target_pct": int(target_pct)})
        self.db.update("ev_chargers", ch["id"], {"status": "charging"})
        self.log(actor, "ev.start", s["plate"], f"to {target_pct}%")
        return self.db.row("SELECT * FROM ev_sessions WHERE id = ?", [eid]) or {}

    def stop_charge(self, actor: int, eid: int) -> dict[str, Any]:
        e = self.db.row("SELECT e.*, c.kw, c.price_kwh, s.plate, s.vehicle_id FROM ev_sessions e JOIN ev_chargers c ON c.id = e.charger_id JOIN sessions s ON s.id = e.session_id WHERE e.id = ?", [eid])
        self.need(e is not None, "Charging session not found.")
        assert e is not None
        self.need(not e["stopped"], "Charging has already stopped.")
        owner = self.db.value("SELECT owner_id FROM vehicles WHERE id = ?", [e["vehicle_id"]], 0)
        self.need(self.is_staff(actor) or owner == actor, "That is not your vehicle.")
        now = core.stamp()
        tot = self._ev_totals(e, now)
        self.db.update("ev_sessions", eid, {"stopped": now, "kwh": tot["kwh"], "cost": tot["cost"], "idle_fee": tot["idle"], "done_at": tot["done_at"]})
        self.db.update("ev_chargers", e["charger_id"], {"status": "available"})
        self.log(actor, "ev.stop", e["plate"], f"{tot['kwh']} kWh")
        return self.db.row("SELECT * FROM ev_sessions WHERE id = ?", [eid]) or {}

    # ------------------------------------------------------------ gates
    def gates(self) -> list[dict[str, Any]]:
        rows = self.db.rows("SELECT * FROM gates ORDER BY kind, lane")
        for g in rows:
            g["today"] = self.db.value("SELECT COUNT(*) FROM gate_events WHERE gate_id = ? AND at >= ?", [g["id"], core.stamp()[:10] + " 00:00"], 0)
            g["denied"] = self.db.value("SELECT COUNT(*) FROM gate_events WHERE gate_id = ? AND result = 'denied' AND at >= ?", [g["id"], core.stamp()[:10] + " 00:00"], 0)
        return rows

    def gate_events(self, limit: int = 60) -> list[dict[str, Any]]:
        return self.db.rows("SELECT e.*, g.name AS gate, g.kind FROM gate_events e JOIN gates g ON g.id = e.gate_id ORDER BY e.id DESC LIMIT ?", [limit])

    def set_gate(self, actor: int, gid: int, status: str) -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only staff can change a gate.")
        self.need(status in ("online", "offline", "open_hold"), "Unknown gate status.")
        self.db.update("gates", gid, {"status": status})
        self.log(actor, "gate." + status, str(gid))
        return {"ok": True}

    # ------------------------------------------------------------ violations (P17)
    def violations(self, status: str = "") -> list[dict[str, Any]]:
        return self.db.rows("SELECT v.*, u.name AS attendant FROM violations v LEFT JOIN users u ON u.id = v.attendant_id" + (" WHERE v.status = ?" if status else "") + " ORDER BY v.at DESC LIMIT 200", [status] if status else [])

    def add_violation(self, actor: int, plate: str, kind: str, fine: float, note: str = "") -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only staff can issue a fine.")
        plate = self.norm_plate(plate)
        self.need(len(plate) >= 3, "Type the plate number.")
        self.need(kind in ("wrong_bay", "no_ticket", "overstay", "blocking", "ev_no_charge", "damage"), "Choose a violation type.")
        self.need(5 <= float(fine) <= 200, "A fine is 5 to 200 dollars.")
        s = self.db.row("SELECT id FROM sessions WHERE plate = ? AND status IN ('open','paid')", [plate])
        vid = self.db.insert("violations", {"session_id": s["id"] if s else None, "plate": plate, "kind": kind, "fine": round(float(fine), 2), "at": core.stamp(), "note": note, "attendant_id": actor})
        veh = self.db.row("SELECT owner_id FROM vehicles WHERE plate = ?", [plate])
        if veh and veh["owner_id"]:
            self.notify(veh["owner_id"], "Parking fine issued", f"{kind.replace('_', ' ')}: ${float(fine):.2f}", "d/fines")
            since = core.stamp(core.now() - timedelta(days=30))
            n = self.db.value("SELECT COUNT(*) FROM violations v JOIN vehicles x ON x.plate = v.plate WHERE x.owner_id = ? AND v.status = 'open' AND v.at >= ?", [veh["owner_id"], since], 0)
            if n >= 3:
                self.db.update("users", veh["owner_id"], {"blocked": 1})
                self.notify(veh["owner_id"], "Reservations paused", "Three unpaid fines in 30 days. Pay them to book again.", "d/fines")
        self.log(actor, "violation", plate, f"{kind} ${float(fine):.2f}")
        return self.db.row("SELECT * FROM violations WHERE id = ?", [vid]) or {}

    def settle_violation(self, actor: int, vid: int, waive: bool = False, method: str = "card") -> dict[str, Any]:
        v = self.db.row("SELECT * FROM violations WHERE id = ?", [vid])
        self.need(v is not None, "Fine not found.")
        assert v is not None
        self.need(v["status"] == "open", "That fine is closed.")
        if waive:
            self.need(self.is_staff(actor), "Only staff can waive a fine.")
            self.need(v["fine"] <= core.WAIVE_LIMIT or self.is_manager(actor), "Only a manager can waive a fine over $20.", "P17")
            self.db.update("violations", vid, {"status": "waived"})
        else:
            veh = self.db.row("SELECT owner_id FROM vehicles WHERE plate = ?", [v["plate"]])
            payer = veh["owner_id"] if veh and veh["owner_id"] and method == "wallet" else actor
            self._charge(payer, v["fine"], method, "fine", attendant_id=actor if self.is_staff(actor) else None)
            self.db.update("violations", vid, {"status": "paid"})
        owner = self.db.value("SELECT owner_id FROM vehicles WHERE plate = ?", [v["plate"]], 0)
        if owner:
            since = core.stamp(core.now() - timedelta(days=30))
            n = self.db.value("SELECT COUNT(*) FROM violations v JOIN vehicles x ON x.plate = v.plate WHERE x.owner_id = ? AND v.status = 'open' AND v.at >= ?", [owner, since], 0)
            if n < 3:
                self.db.update("users", owner, {"blocked": 0})
        self.log(actor, "violation." + ("waive" if waive else "pay"), v["plate"], f"${v['fine']:.2f}")
        return self.db.row("SELECT * FROM violations WHERE id = ?", [vid]) or {}

    # ------------------------------------------------------------ incidents (P19, P20)
    def incidents(self, status: str = "") -> list[dict[str, Any]]:
        return self.db.rows("SELECT i.*, l.code AS level, b.label AS bay, u.name AS reporter FROM incidents i LEFT JOIN levels l ON l.id = i.level_id LEFT JOIN bays b ON b.id = i.bay_id LEFT JOIN users u ON u.id = i.reporter_id"
                            + (" WHERE i.status = ?" if status else "") + " ORDER BY CASE i.status WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END, i.opened DESC LIMIT 200", [status] if status else [])

    def add_incident(self, actor: int, data: dict[str, Any]) -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only staff can log an incident.")
        desc = str(data.get("description", "")).strip()
        self.need(len(desc) >= 8, "Describe what happened (8 characters or more).")
        sev = str(data.get("severity") or "low")
        self.need(sev in ("low", "medium", "high"), "Severity is low, medium or high.")
        bay_id = int(data["bay_id"]) if data.get("bay_id") else None
        level_id = int(data["level_id"]) if data.get("level_id") else None
        if bay_id:
            level_id = level_id or self.db.value("SELECT level_id FROM bays WHERE id = ?", [bay_id], None)
        iid = self.db.insert("incidents", {"kind": str(data.get("kind") or "other"), "level_id": level_id, "bay_id": bay_id, "reporter_id": actor, "severity": sev, "description": desc, "opened": core.stamp()})
        if bay_id and data.get("take_out"):
            self.set_bay_state(actor, bay_id, "out_of_service")
        self.log(actor, "incident.new", str(iid), sev)
        return self.db.row("SELECT * FROM incidents WHERE id = ?", [iid]) or {}

    def set_incident(self, actor: int, iid: int, status: str) -> dict[str, Any]:
        self.need(self.is_staff(actor), "Only staff can change an incident.")
        self.need(status in ("open", "in_progress", "resolved"), "Unknown status.")
        self.db.update("incidents", iid, {"status": status, "resolved": core.stamp() if status == "resolved" else ""})
        self.log(actor, "incident." + status, str(iid))
        return {"ok": True}

    # ------------------------------------------------------------ housekeeping sweep
    def sweep(self) -> dict[str, int]:
        """No-shows (P6), expired permits, abandoned vehicles (P20)."""
        now = core.stamp()
        n_ns = n_ab = 0
        for r in self.db.rows("SELECT * FROM reservations WHERE status = 'booked'"):
            lo, hi = core.hold_window(r["starts"])
            if now > hi and now <= r["ends"] or now > r["ends"]:
                if now > hi:
                    self.db.update("reservations", r["id"], {"status": "no_show"})
                    keep = min(core.BOOKING_FEE, r["price"])
                    back = round(r["price"] - keep, 2)
                    if back > 0:
                        self._refund(r["customer_id"], back, "No-show refund " + r["code"])
                    self.notify(r["customer_id"], "Reservation missed", f"{r['code']} was not used. The ${keep:.2f} booking fee is kept.", "d/reservations")
                    n_ns += 1
        self.db.run("UPDATE permits SET status = 'expired' WHERE status = 'active' AND ends < ?", [now[:10]])
        for s in self.db.rows("SELECT * FROM sessions WHERE status IN ('open','paid')"):
            if core.is_abandoned(s["entry_at"]) and not self.db.value("SELECT 1 FROM incidents WHERE kind = 'abandoned' AND description LIKE ?", [f"%{s['plate']}%"], 0):
                self.db.insert("incidents", {"kind": "abandoned", "level_id": self.db.value("SELECT level_id FROM bays WHERE id = ?", [s["bay_id"]], None), "bay_id": s["bay_id"], "reporter_id": None,
                                             "severity": "medium", "description": f"Vehicle {s['plate']} has been inside since {s['entry_at']}.", "opened": now})
                n_ab += 1
        return {"no_shows": n_ns, "abandoned": n_ab}

    # ------------------------------------------------------------ waiting list
    def waitlist(self) -> list[dict[str, Any]]:
        return self.db.rows("SELECT w.*, u.name, v.plate, l.code AS level FROM waitlist w JOIN users u ON u.id = w.user_id LEFT JOIN vehicles v ON v.id = w.vehicle_id LEFT JOIN levels l ON l.id = w.level_id WHERE w.status = 'waiting' ORDER BY w.created")

    def join_waitlist(self, uid: int, vehicle_id: int, level_id: int = 0) -> dict[str, Any]:
        veh = self.vehicle(vehicle_id)
        self.need(veh["owner_id"] == uid, "That is not your vehicle.")
        self.need(not self.db.value("SELECT 1 FROM waitlist WHERE user_id = ? AND vehicle_id = ? AND status = 'waiting'", [uid, vehicle_id], 0), "You are already on the waiting list.")
        wid = self.db.insert("waitlist", {"user_id": uid, "vehicle_id": vehicle_id, "level_id": level_id or None, "kind": veh["kind"], "created": core.stamp()})
        return self.db.row("SELECT * FROM waitlist WHERE id = ?", [wid]) or {}

    def _wake_waitlist(self, bay_id: int | None) -> None:
        if not bay_id:
            return
        bay = self.db.row("SELECT * FROM bays WHERE id = ?", [bay_id])
        if not bay:
            return
        for w in self.db.rows("SELECT * FROM waitlist WHERE status = 'waiting' ORDER BY created"):
            veh = self.db.row("SELECT * FROM vehicles WHERE id = ?", [w["vehicle_id"]]) if w["vehicle_id"] else None
            if veh and core.bay_accepts(bay["kind"], veh["kind"], bool(veh["ev"]), False) is None and bay["kind"] in ("standard", "compact", "motorcycle", "van", "ev"):
                self.db.update("waitlist", w["id"], {"status": "notified"})
                self.notify(w["user_id"], "A bay is free", "A bay just opened up. Come in now or reserve it.", "d/find")
                return
