"""Drivers: vehicles, reservations, permits, wallet and promo codes (P5-P8, P14, P15)."""

from __future__ import annotations

import random
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from logic import core
from logic.base import BaseMixin


class BookingMixin(BaseMixin):
    if TYPE_CHECKING:
        def sessions(self, status: str = "", text: str = "", user: int = 0, limit: int = 200) -> list[dict[str, Any]]: ...
        def session(self, sid: int) -> dict[str, Any]: ...
        def chargers(self) -> list[dict[str, Any]]: ...
        def levels_overview(self) -> list[dict[str, Any]]: ...
        def sweep(self) -> dict[str, int]: ...

    # ------------------------------------------------------------ money (P15)
    def _charge(self, uid: int, amount: float, method: str, kind: str = "parking", **links: Any) -> int:
        self.need(method in ("card", "wallet", "cash", "apple_pay"), "Choose a way to pay.")
        amount = round(float(amount), 2)
        self.need(amount > 0, "Nothing to pay.")
        if method == "wallet":
            u = self.user(uid)
            self.need(u["wallet"] + 1e-9 >= amount, f"The wallet has ${u['wallet']:.2f}. Top it up or pay by card.", "P15")
            bal = round(u["wallet"] - amount, 2)
            self.db.update("users", uid, {"wallet": bal})
            self.db.insert("wallet_tx", {"user_id": uid, "amount": -amount, "kind": kind, "note": "Paid " + kind.replace("_", " "), "at": core.stamp(), "balance": bal})
        return self.db.insert("payments", {"session_id": links.get("session_id"), "reservation_id": links.get("reservation_id"), "permit_id": links.get("permit_id"), "user_id": uid, "amount": amount,
                                           "method": method, "kind": kind, "at": core.stamp(), "ref": "PS" + "".join(random.choice("0123456789ABCDEF") for _ in range(8)), "attendant_id": links.get("attendant_id")})

    def _refund(self, uid: int, amount: float, note: str) -> None:
        u = self.user(uid)
        bal = round(u["wallet"] + amount, 2)
        self.db.update("users", uid, {"wallet": bal})
        self.db.insert("wallet_tx", {"user_id": uid, "amount": round(amount, 2), "kind": "refund", "note": note, "at": core.stamp(), "balance": bal})

    def topup(self, uid: int, amount: float) -> dict[str, Any]:
        amount = round(float(amount), 2)
        self.need(5 <= amount <= 500, "A top-up is 5 to 500 dollars.", "P15")
        u = self.user(uid)
        bal = round(u["wallet"] + amount, 2)
        self.db.update("users", uid, {"wallet": bal})
        self.db.insert("wallet_tx", {"user_id": uid, "amount": amount, "kind": "topup", "note": "Card top-up", "at": core.stamp(), "balance": bal})
        self.db.insert("payments", {"user_id": uid, "amount": amount, "method": "card", "kind": "topup", "at": core.stamp(), "ref": "TP" + str(random.randint(100000, 999999))})
        return self.wallet(uid)

    def wallet(self, uid: int) -> dict[str, Any]:
        u = self.user(uid)
        return {"balance": u["wallet"], "tx": self.db.rows("SELECT * FROM wallet_tx WHERE user_id = ? ORDER BY id DESC LIMIT 60", [uid])}

    # ------------------------------------------------------------ vehicles
    def my_vehicles(self, uid: int) -> list[dict[str, Any]]:
        rows = self.db.rows("SELECT * FROM vehicles WHERE owner_id = ? ORDER BY id", [uid])
        owner = self.db.row("SELECT * FROM users WHERE id = ?", [uid])
        for v in rows:
            v["inside"] = bool(self.db.value("SELECT 1 FROM sessions WHERE vehicle_id = ? AND status IN ('open','paid')", [v["id"]], 0))
            v["permit"] = self.db.row("SELECT p.*, l.code AS level FROM permits p LEFT JOIN levels l ON l.id = p.level_id WHERE p.vehicle_id = ? AND p.status = 'active'", [v["id"]])
            v["kinds"] = self.bay_kinds_for(v, owner)          # P9: the bay kinds this car may book
        return rows

    def add_vehicle(self, uid: int, data: dict[str, Any]) -> dict[str, Any]:
        plate = self.norm_plate(data.get("plate", ""))
        self.need(4 <= len(plate) <= 10, "A plate has 4 to 10 letters or digits.")
        kind = str(data.get("kind") or "car")
        self.need(kind in ("car", "motorcycle", "van", "ev"), "Choose a vehicle type.")
        have = self.db.row("SELECT * FROM vehicles WHERE plate = ?", [plate])
        if have is not None:
            self.need(have["owner_id"] is None, "That plate is registered to another account.")
            self.db.update("vehicles", have["id"], {"owner_id": uid})
            return self.vehicle(have["id"])
        vid = self.db.insert("vehicles", {"owner_id": uid, "plate": plate, "kind": "car" if kind == "ev" else kind, "ev": 1 if kind == "ev" else 0, "make": str(data.get("make", "")), "model": str(data.get("model", "")),
                                           "color": str(data.get("color", "")), "height_m": 2.0 if kind == "van" else 1.6})
        return self.vehicle(vid)

    def remove_vehicle(self, uid: int, vid: int) -> dict[str, Any]:
        v = self.vehicle(vid)
        self.need(v["owner_id"] == uid, "That is not your vehicle.")
        self.need(not self.db.value("SELECT 1 FROM sessions WHERE vehicle_id = ? AND status IN ('open','paid')", [vid], 0), "The vehicle is inside the garage.")
        self.need(not self.db.value("SELECT 1 FROM reservations WHERE vehicle_id = ? AND status = 'booked'", [vid], 0), "Cancel its reservations first.")
        self.db.update("vehicles", vid, {"owner_id": None})
        return {"ok": True}

    # ------------------------------------------------------------ promo (P14)
    def check_promo(self, code: str) -> dict[str, Any] | None:
        if not code.strip():
            return None
        p = self.db.row("SELECT * FROM promo_codes WHERE code = ?", [code.strip().upper()])
        self.need(p is not None and p["active"] == 1, "That promo code is not valid.", "P14")
        assert p is not None
        self.need(p["expires"] >= core.stamp()[:10], "That promo code has expired.", "P14")
        self.need(p["used"] < p["max_uses"], "That promo code has no uses left.", "P14")
        return p

    # ------------------------------------------------------------ reservations (P6-P9)
    def bay_kinds_for(self, vehicle: dict[str, Any], owner: dict[str, Any] | None) -> list[str]:
        """The bay kinds this vehicle may take (P9), read from the same rule the reservation checks.

        The booking page offers exactly these, so a driver is never shown a bay the
        reservation would then refuse, and never kept away from one it would accept.
        """
        return core.eligible_bay_kinds(vehicle["kind"], bool(vehicle["ev"]), bool(owner and owner["disabled_permit"]))

    def available_bays(self, level_id: int, kind: str, starts: str, ends: str, vehicle_id: int = 0) -> list[dict[str, Any]]:
        """Free bays for a window. ``kind`` empty means every bay kind the vehicle may take (P9).

        A kind the vehicle may not use is refused by the same rule, so an empty answer
        for it is the rule at work, not a missing filter.
        """
        self.need(core.parse(starts) is not None and core.parse(ends) is not None, "Use the format 2026-12-01 09:00.")
        veh = self.vehicle(vehicle_id) if vehicle_id else None
        owner = self.user(veh["owner_id"]) if veh and veh["owner_id"] else None
        busy = {r["bay_id"] for r in self.db.rows("SELECT bay_id, starts, ends FROM reservations WHERE status IN ('booked','arrived') AND starts < ? AND ends > ?", [ends, starts])}
        where, args = ["b.state <> 'out_of_service'", "l.open = 1"], []
        if level_id:
            where.append("b.level_id = ?")
            args.append(level_id)
        if kind:
            where.append("b.kind = ?")
            args.append(kind)
        rows = self.db.rows("SELECT b.*, l.code AS level, l.color AS level_color FROM bays b JOIN levels l ON l.id = b.level_id WHERE " + " AND ".join(where) + " ORDER BY l.code, b.row_no, b.col_no", args)
        soon = starts <= core.stamp(core.now() + timedelta(minutes=60))
        out = []
        for b in rows:
            if b["id"] in busy or (soon and b["state"] == "occupied"):
                continue
            if veh and core.bay_accepts(b["kind"], veh["kind"], bool(veh["ev"]), bool(owner and owner["disabled_permit"])):
                continue
            out.append(b)
        return out                      # every bay the vehicle may take: the garage itself is the only limit

    def price_reservation(self, vehicle: dict[str, Any], starts: str, ends: str, promo: dict[str, Any] | None) -> dict[str, float]:
        rate = self.rate_for(vehicle)
        base = core.parking_fee(starts, ends, rate["hourly"], rate["daily_cap"], rate["night_cap"], self.event_factor(starts))
        disc = round(base * promo["percent"] / 100.0, 2) if promo else 0.0
        return {"parking": base, "booking_fee": core.BOOKING_FEE, "discount": disc, "total": round(base - disc + core.BOOKING_FEE, 2)}

    def reserve(self, uid: int, data: dict[str, Any]) -> dict[str, Any]:
        u = self.user(uid)
        veh = self.vehicle(int(data.get("vehicle_id") or 0))
        self.need(veh["owner_id"] == uid, "That is not your vehicle.")
        self.need(not u["blocked"], "New reservations are paused until your fines are paid.", "P17")
        starts, ends = str(data.get("starts", "")), str(data.get("ends", ""))
        a, b = core.parse(starts), core.parse(ends)
        self.need(a is not None and b is not None, "Use the format 2026-12-01 09:00.")
        assert a is not None and b is not None
        self.need(a >= core.now() - timedelta(minutes=5), "A reservation cannot start in the past.", "P8")
        self.need(b - a >= timedelta(minutes=30), "The shortest reservation is 30 minutes.", "P8")
        self.need(b - a <= timedelta(days=7), "The longest reservation is 7 days.", "P8")
        bay = self.db.row("SELECT b.*, l.open FROM bays b JOIN levels l ON l.id = b.level_id WHERE b.id = ?", [int(data.get("bay_id") or 0)])
        self.need(bay is not None, "Choose a bay.")
        assert bay is not None
        self.need(bay["state"] != "out_of_service" and bay["open"] == 1, "That bay is not available.", "P19")
        reason = core.bay_accepts(bay["kind"], veh["kind"], bool(veh["ev"]), bool(u["disabled_permit"]))
        self.need(reason is None, reason or "", "P9")
        self.need(not self.db.value("SELECT 1 FROM reservations WHERE bay_id = ? AND status IN ('booked','arrived') AND starts < ? AND ends > ?", [bay["id"], ends, starts], 0), "That bay is booked for part of that time.", "P8")
        self.need(not self.db.value("SELECT 1 FROM reservations WHERE vehicle_id = ? AND status IN ('booked','arrived') AND starts < ? AND ends > ?", [veh["id"], ends, starts], 0), "This vehicle already has a reservation at that time.", "P8")
        promo = self.check_promo(str(data.get("promo", "")))
        price = self.price_reservation(veh, starts, ends, promo)
        method = str(data.get("method") or "card")
        code = "R" + "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
        rid = self.db.insert("reservations", {"code": code, "customer_id": uid, "vehicle_id": veh["id"], "bay_id": bay["id"], "starts": starts, "ends": ends, "price": price["total"], "discount": price["discount"],
                                              "promo_id": promo["id"] if promo else None, "created": core.stamp(), "note": str(data.get("note", ""))})
        try:
            self._charge(uid, price["total"], method, "reservation", reservation_id=rid)
        except Exception:
            self.db.run("DELETE FROM reservations WHERE id = ?", [rid])
            raise
        if promo:
            self.db.run("UPDATE promo_codes SET used = used + 1 WHERE id = ?", [promo["id"]])
        self.notify(uid, "Reservation confirmed", f"{code}: bay {bay['label']}, {starts} to {ends}.", "d/reservations")
        self.log(uid, "reserve", code, f"${price['total']:.2f}")
        return self.reservation(rid)

    def reservation(self, rid: int) -> dict[str, Any]:
        r = self.db.row("SELECT r.*, v.plate, v.kind AS vkind, b.label AS bay, b.kind AS bay_kind, l.code AS level, l.name AS level_name, l.color AS level_color, u.name AS customer FROM reservations r JOIN vehicles v ON v.id = r.vehicle_id "
                        "JOIN bays b ON b.id = r.bay_id JOIN levels l ON l.id = b.level_id JOIN users u ON u.id = r.customer_id WHERE r.id = ?", [rid])
        self.need(r is not None, "Reservation not found.")
        assert r is not None
        r["cancel_fee"] = core.cancel_fee(r["price"], r["starts"]) if r["status"] == "booked" else 0.0
        r["hold_from"], r["hold_to"] = core.hold_window(r["starts"])
        return r

    def reservations(self, uid: int = 0, status: str = "") -> list[dict[str, Any]]:
        where, args = ["1=1"], []
        if uid:
            where.append("r.customer_id = ?")
            args.append(uid)
        if status == "upcoming":
            where.append("r.status = 'booked'")
        elif status:
            where.append("r.status = ?")
            args.append(status)
        rows = self.db.rows("SELECT r.id FROM reservations r WHERE " + " AND ".join(where) + " ORDER BY r.starts DESC LIMIT 200", args)
        return [self.reservation(x["id"]) for x in rows]

    def cancel_reservation(self, uid: int, rid: int) -> dict[str, Any]:
        r = self.reservation(rid)
        self.need(r["customer_id"] == uid or self.is_manager(uid), "That is not your reservation.")
        self.need(r["status"] == "booked", "Only a booked reservation can be cancelled.")
        keep = core.cancel_fee(r["price"], r["starts"])
        self._refund(r["customer_id"], round(r["price"] - keep, 2), f"Refund {r['code']}" + (f" (kept ${keep:.2f})" if keep else ""))
        self.db.update("reservations", rid, {"status": "canceled"})
        if r["promo_id"]:
            self.db.run("UPDATE promo_codes SET used = MAX(0, used - 1) WHERE id = ?", [r["promo_id"]])
        self.log(uid, "reservation.cancel", r["code"], f"kept ${keep:.2f}")
        return self.reservation(rid)

    # ------------------------------------------------------------ permits (P5)
    def permits(self, uid: int = 0) -> list[dict[str, Any]]:
        return self.db.rows("SELECT p.*, v.plate, l.code AS level, l.color AS level_color, u.name AS owner FROM permits p JOIN vehicles v ON v.id = p.vehicle_id JOIN users u ON u.id = p.owner_id LEFT JOIN levels l ON l.id = p.level_id"
                            + (" WHERE p.owner_id = ?" if uid else "") + " ORDER BY p.ends DESC LIMIT 300", [uid] if uid else [])

    def buy_permit(self, uid: int, data: dict[str, Any]) -> dict[str, Any]:
        veh = self.vehicle(int(data.get("vehicle_id") or 0))
        self.need(veh["owner_id"] == uid, "That is not your vehicle.")
        months = int(data.get("months") or 1)
        self.need(1 <= months <= 12, "A permit lasts 1 to 12 months.")
        level_id = int(data["level_id"]) if data.get("level_id") else None
        self.need(not self.db.value("SELECT 1 FROM permits WHERE vehicle_id = ? AND status = 'active'", [veh["id"]], 0), "That vehicle already has an active permit.")
        base = float(self.setting("permit_price", "180"))
        factor = 1.0 + (0.1 if level_id and self.db.value("SELECT zone FROM levels WHERE id = ?", [level_id], "") == "premium" else 0)
        price = round(base * months * factor * (0.9 if months >= 6 else 1.0), 2)
        start = core.now().date()
        end = start + timedelta(days=30 * months)
        pid = self.db.insert("permits", {"owner_id": uid, "vehicle_id": veh["id"], "level_id": level_id, "kind": "monthly", "starts": start.isoformat(), "ends": end.isoformat(), "price": price})
        try:
            self._charge(uid, price, str(data.get("method") or "card"), "permit", permit_id=pid)
        except Exception:
            self.db.run("DELETE FROM permits WHERE id = ?", [pid])
            raise
        self.log(uid, "permit.buy", veh["plate"], f"${price:.2f}")
        return self.db.row("SELECT * FROM permits WHERE id = ?", [pid]) or {}

    def set_permit(self, actor: int, pid: int, status: str) -> dict[str, Any]:
        p = self.db.row("SELECT * FROM permits WHERE id = ?", [pid])
        self.need(p is not None, "Permit not found.")
        assert p is not None
        self.need(self.is_manager(actor) or p["owner_id"] == actor, "That is not your permit.")
        self.need(status in ("canceled", "suspended", "active"), "Unknown status.")
        self.need(status == "canceled" or self.is_manager(actor), "Only a manager can suspend or restore a permit.")
        self.db.update("permits", pid, {"status": status})
        self.log(actor, "permit." + status, str(pid))
        return {"ok": True}

    # ------------------------------------------------------------ driver home
    def driver_home(self, uid: int) -> dict[str, Any]:
        self.sweep()
        u = self.user(uid)
        inside = [self.session(s["id"]) for s in self.db.rows("SELECT s.id FROM sessions s JOIN vehicles v ON v.id = s.vehicle_id WHERE v.owner_id = ? AND s.status IN ('open','paid')", [uid])]
        chargers = {c["id"]: c for c in self.chargers()}
        for s in inside:
            s["charger"] = next((c for c in chargers.values() if c["session"] and c["session"]["session_id"] == s["id"]), None)
        return {"user": {k: u[k] for k in ("id", "name", "wallet", "tier", "blocked", "disabled_permit")}, "inside": inside, "upcoming": self.reservations(uid, "upcoming")[::-1][:4], "vehicles": self.my_vehicles(uid),
                "fines": self.db.rows("SELECT v.* FROM violations v JOIN vehicles x ON x.plate = v.plate WHERE x.owner_id = ? AND v.status = 'open'", [uid]),
                "history": self.sessions(status="closed", user=uid, limit=5), "levels": self.levels_overview(), "occupancy": self.occupancy_pct(), "multiplier": core.surge_multiplier(self.occupancy_pct(), self.event_factor())}

    def my_fines(self, uid: int) -> list[dict[str, Any]]:
        return self.db.rows("SELECT v.* FROM violations v JOIN vehicles x ON x.plate = v.plate WHERE x.owner_id = ? ORDER BY v.at DESC", [uid])

    def notifications(self, uid: int) -> list[dict[str, Any]]:
        return self.db.rows("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 60", [uid])

    def read_notifications(self, uid: int) -> dict[str, Any]:
        self.db.run("UPDATE notifications SET read = 1 WHERE user_id = ?", [uid])
        return {"ok": True}
