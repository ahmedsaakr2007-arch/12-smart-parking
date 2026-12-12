"""Business rule tests for ParkSense (rules P1-P20 in logic/core.py). Each test seeds a fresh temporary database."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data import seed  # noqa: E402
from data.database import Database  # noqa: E402
from logic import core  # noqa: E402
from logic.exceptions import ValidationError  # noqa: E402
from logic.hub import ParkSenseHub  # noqa: E402

MANAGER, ATTENDANT, DRIVER = 1, 3, 9


class CoreRules(unittest.TestCase):
    def test_p1_grace_then_blocks(self):
        self.assertEqual(core.parking_fee("2026-01-05 10:00", "2026-01-05 10:14", 6, 40, 8), 0.0)
        self.assertEqual(core.parking_fee("2026-01-05 10:00", "2026-01-05 12:10", 6, 40, 8), 13.5)

    def test_p3_daily_cap(self):
        self.assertEqual(core.parking_fee("2026-01-05 07:00", "2026-01-05 23:00", 6, 40, 8), 40.0)

    def test_p4_night_cap(self):
        self.assertEqual(core.parking_fee("2026-01-05 21:00", "2026-01-06 06:00", 6, 40, 8), 8.0)

    def test_p2_surge_multiplier(self):
        self.assertEqual(core.surge_multiplier(50), 1.0)
        self.assertGreater(core.surge_multiplier(97), core.surge_multiplier(88))

    def test_validation_is_capped(self):
        full = core.parking_fee("2026-01-05 10:00", "2026-01-05 15:00", 6, 40, 8)
        free = core.parking_fee("2026-01-05 10:00", "2026-01-05 15:00", 6, 40, 8, 1.0, 600)
        self.assertEqual(round(full - free, 2), 18.0)

    def test_bay_rules(self):
        self.assertIsNotNone(core.bay_accepts("disabled", "car", False, False))
        self.assertIsNone(core.bay_accepts("disabled", "car", False, True))
        self.assertIsNotNone(core.bay_accepts("ev", "car", False, False))
        self.assertIsNone(core.bay_accepts("ev", "car", True, False))


class HubRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()

    def setUp(self):
        path = os.path.join(self.dir, "t.db")
        seed.seed(path)
        self.hub = ParkSenseHub(Database(path))
        self.db = self.hub.db

    def tearDown(self):
        self.db.close()

    def free_car_plate(self):
        return "ZZZ 0001"

    def test_entry_quote_pay_exit(self):
        s = self.hub.entry(ATTENDANT, {"plate": "zzz 0001", "kind": "car"})
        self.assertEqual(s["status"], "open")
        self.assertEqual(self.db.value("SELECT state FROM bays WHERE id = ?", [s["bay_id"]]), "occupied")
        with self.assertRaises(ValidationError):                      # P10 anti-passback
            self.hub.entry(ATTENDANT, {"plate": "ZZZ 0001"})
        self.db.update("sessions", s["id"], {"entry_at": core.stamp(core.now() - timedelta(minutes=130))})
        q = self.hub.session(s["id"])["quote"]
        self.assertGreater(q["due"], 0)
        with self.assertRaises(ValidationError):                      # P11 pay before leaving
            self.hub.exit_vehicle(ATTENDANT, {"plate": "ZZZ 0001"})
        self.hub.pay_session(ATTENDANT, s["id"], "cash")
        out = self.hub.exit_vehicle(ATTENDANT, {"plate": "ZZZ 0001"})
        self.assertEqual(out["status"], "closed")
        self.assertEqual(self.db.value("SELECT state FROM bays WHERE id = ?", [s["bay_id"]]), "free")

    def test_only_staff_open_the_gate(self):
        with self.assertRaises(ValidationError):
            self.hub.entry(DRIVER, {"plate": "QQQ 1111"})

    def test_offline_gate_denies(self):
        gid = self.db.value("SELECT id FROM gates WHERE status = 'offline' AND kind = 'entry'")
        with self.assertRaises(ValidationError):
            self.hub.entry(ATTENDANT, {"plate": "QQQ 2222", "gate_id": gid})

    def test_wallet_needs_funds(self):
        s = self.hub.entry(ATTENDANT, {"plate": "WLT 1234"})
        veh = self.db.value("SELECT id FROM vehicles WHERE plate = 'WLT 1234'")
        self.db.update("vehicles", veh, {"owner_id": DRIVER})
        self.db.update("users", DRIVER, {"wallet": 0})
        self.db.update("sessions", s["id"], {"entry_at": core.stamp(core.now() - timedelta(hours=3))})
        with self.assertRaises(ValidationError):
            self.hub.pay_session(DRIVER, s["id"], "wallet")

    def test_lost_ticket_charges_at_least_the_flat_fee(self):
        self.hub.entry(ATTENDANT, {"plate": "LST 0001"})
        with self.assertRaises(ValidationError):                      # P12 note required
            self.hub.lost_ticket(ATTENDANT, "LST 0001", "")
        out = self.hub.lost_ticket(ATTENDANT, "LST 0001", "Checked passport 123456")
        self.assertGreaterEqual(out["fee"], 60.0)

    def test_reserve_and_cancel_refund(self):
        veh = self.db.row("SELECT * FROM vehicles WHERE owner_id = ? AND kind = 'car' AND ev = 0", [DRIVER])
        assert veh is not None
        start = core.now() + timedelta(days=3)
        bays = self.hub.available_bays(0, "standard", core.stamp(start), core.stamp(start + timedelta(hours=2)), veh["id"])
        self.assertTrue(bays)
        self.db.update("users", DRIVER, {"wallet": 100})
        r = self.hub.reserve(DRIVER, {"vehicle_id": veh["id"], "bay_id": bays[0]["id"], "starts": core.stamp(start), "ends": core.stamp(start + timedelta(hours=2)), "method": "wallet"})
        self.assertEqual(r["status"], "booked")
        with self.assertRaises(ValidationError):                      # P8 double booking
            self.hub.reserve(DRIVER, {"vehicle_id": veh["id"], "bay_id": bays[0]["id"], "starts": core.stamp(start), "ends": core.stamp(start + timedelta(hours=1)), "method": "wallet"})
        before = self.db.value("SELECT wallet FROM users WHERE id = ?", [DRIVER])
        self.hub.cancel_reservation(DRIVER, r["id"])
        self.assertGreater(self.db.value("SELECT wallet FROM users WHERE id = ?", [DRIVER]), before)

    def test_other_driver_cannot_cancel(self):
        rid = self.db.value("SELECT id FROM reservations WHERE status = 'booked' AND customer_id <> ? LIMIT 1", [DRIVER])
        with self.assertRaises(ValidationError):
            self.hub.cancel_reservation(DRIVER, rid)

    def test_ev_charging_needs_ev_bay(self):
        bay = self.db.row("SELECT * FROM bays WHERE kind = 'ev' AND state = 'free' LIMIT 1")
        assert bay is not None
        self.db.run("UPDATE ev_chargers SET status = 'available' WHERE bay_id = ?", [bay["id"]])
        ev = self.db.row("SELECT * FROM vehicles WHERE ev = 1 AND id NOT IN (SELECT vehicle_id FROM sessions WHERE status IN ('open','paid') AND vehicle_id IS NOT NULL) AND id NOT IN (SELECT vehicle_id FROM reservations WHERE status = 'booked') LIMIT 1")
        assert ev is not None
        s = self.hub.entry(ATTENDANT, {"plate": ev["plate"], "charge": True})
        self.assertEqual(self.db.value("SELECT kind FROM bays WHERE id = ?", [s["bay_id"]]), "ev")
        e = self.hub.start_charge(ATTENDANT, s["id"], 90)
        self.assertEqual(e["target_pct"], 90)
        self.hub.stop_charge(ATTENDANT, e["id"])

    def test_non_ev_cannot_charge(self):
        s = self.hub.entry(ATTENDANT, {"plate": "ICE 7777"})
        with self.assertRaises(ValidationError):
            self.hub.start_charge(ATTENDANT, s["id"])

    def test_waiver_limit(self):
        v = self.hub.add_violation(ATTENDANT, "FIN 0001", "blocking", 60.0)
        with self.assertRaises(ValidationError):
            self.hub.settle_violation(ATTENDANT, v["id"], waive=True)
        self.hub.settle_violation(MANAGER, v["id"], waive=True)

    def test_rates_manager_only(self):
        rows = self.db.rows("SELECT * FROM rates")
        with self.assertRaises(ValidationError):
            self.hub.save_rates(ATTENDANT, rows)
        rows[0]["hourly"] = 7.0
        self.assertEqual(self.hub.save_rates(MANAGER, rows)[0]["hourly"], 7.0)

    def test_promo_validation(self):
        with self.assertRaises(ValidationError):
            self.hub.save_promo(MANAGER, {"code": "BIG", "percent": 90, "expires": "2027-01-01"})
        p = self.hub.save_promo(MANAGER, {"code": "NEWYEAR", "percent": 15, "expires": "2027-01-01"})
        self.assertEqual(p["percent"], 15)

    def test_event_rule_needs_valid_window(self):
        with self.assertRaises(ValidationError):
            self.hub.save_rule(MANAGER, {"name": "Test event", "multiplier": 1.4, "starts": "2026-12-05 18:00", "ends": "2026-12-05 10:00"})

    def test_shift_cash_variance(self):
        sh = self.hub.start_shift(5, "Entry", 100)
        out = self.hub.close_shift(5, sh["id"], 95)
        self.assertEqual(out["variance"], -5.0)

    def test_permit_purchase(self):
        veh = self.db.row("SELECT * FROM vehicles WHERE owner_id = ? AND id NOT IN (SELECT vehicle_id FROM permits WHERE status = 'active') LIMIT 1", [DRIVER])
        assert veh is not None
        self.db.update("users", DRIVER, {"wallet": 500})
        p = self.hub.buy_permit(DRIVER, {"vehicle_id": veh["id"], "method": "wallet"})
        self.assertEqual(p["status"], "active")

    def test_dashboard_and_reports_build(self):
        d = self.hub.dashboard()
        self.assertEqual(len(d["trend"]["revenue"]), 14)
        self.assertEqual(len(self.hub.reports()["duration"]), 5)

    def test_sweep_flags_abandoned(self):
        self.assertGreaterEqual(self.hub.sweep()["abandoned"] + self.db.value("SELECT COUNT(*) FROM incidents WHERE kind = 'abandoned'"), 1)


class BookingBayKinds(unittest.TestCase):
    """What the booking page may offer a vehicle, and why (P9, with the page's own list call).

    The page asks for free bays with no bay kind chosen and lets the driver narrow it; both
    answers have to be the bays the reservation will actually accept for that vehicle.
    """

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()

    def setUp(self):
        path = os.path.join(self.dir, "t.db")
        seed.seed(path)
        self.hub = ParkSenseHub(Database(path))
        self.db = self.hub.db
        start = core.now() + timedelta(days=3)
        self.starts, self.ends = core.stamp(start), core.stamp(start + timedelta(hours=2))

    def vehicle(self, where: str) -> dict:
        row = self.db.row("SELECT * FROM vehicles WHERE " + where + " LIMIT 1")
        assert row is not None, where
        return row

    def owner(self, veh: dict) -> dict | None:
        return self.db.row("SELECT * FROM users WHERE id = ?", [veh["owner_id"]]) if veh["owner_id"] else None

    def test_the_list_with_no_kind_chosen_is_every_kind_the_vehicle_may_take(self):
        for label, where in (("electric", "ev = 1"), ("motorcycle", "kind = 'motorcycle'"), ("van", "kind = 'van'"), ("car", "kind = 'car' AND ev = 0")):
            veh = self.vehicle(where)
            bays = self.hub.available_bays(0, "", self.starts, self.ends, veh["id"])
            self.assertTrue(bays, label)
            owner = self.owner(veh)
            allowed = set(core.eligible_bay_kinds(veh["kind"], bool(veh["ev"]), bool(owner and owner["disabled_permit"])))
            self.assertEqual({b["kind"] for b in bays}, allowed, label)

    def test_a_kind_the_vehicle_may_not_use_is_not_offered(self):
        car = self.vehicle("kind = 'car' AND ev = 0")
        self.assertNotIn("ev", {b["kind"] for b in self.hub.available_bays(0, "", self.starts, self.ends, car["id"])})
        for kind in ("ev", "motorcycle", "van"):
            self.assertEqual(self.hub.available_bays(0, kind, self.starts, self.ends, car["id"]), [], kind)

    def test_choosing_a_kind_narrows_the_list_to_that_kind(self):
        ev = self.vehicle("ev = 1")
        bays = self.hub.available_bays(0, "ev", self.starts, self.ends, ev["id"])
        self.assertTrue(bays)
        self.assertEqual({b["kind"] for b in bays}, {"ev"})
        for bay in bays[:3]:                                          # and each one books
            r = self.hub.reserve(ev["owner_id"], {"vehicle_id": ev["id"], "bay_id": bay["id"], "starts": self.starts, "ends": self.ends, "method": "card"})
            self.assertEqual(r["bay_kind"], "ev")
            self.hub.cancel_reservation(ev["owner_id"], r["id"])

    def test_my_cars_carries_the_kinds_each_car_may_book(self):
        moto = self.vehicle("kind = 'motorcycle' AND ev = 0")
        mine = self.hub.my_vehicles(moto["owner_id"])
        row = next(v for v in mine if v["id"] == moto["id"])
        self.assertEqual(row["kinds"], ["motorcycle"])
        for v in mine:
            self.assertEqual(v["kinds"], core.eligible_bay_kinds(v["kind"], bool(v["ev"]), bool(self.owner(v) and self.owner(v)["disabled_permit"])), v["plate"])


if __name__ == "__main__":
    unittest.main()
