"""Demo data for ParkSense: a 5-level city garage with 30 days of history, built relative to today."""

from __future__ import annotations

import os
import random
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import Database  # noqa: E402
from logic import core  # noqa: E402

FIRST = ["Ahmed", "Omar", "Youssef", "Karim", "Mostafa", "Hassan", "Tarek", "Khaled", "Mahmoud", "Ali", "Sara", "Mona", "Nour", "Laila", "Dina", "Salma", "Hana", "Yasmin", "Rania", "Heba", "Amira", "Farah", "Nadia", "Reem", "Maya", "Jana", "Lina", "Mariam", "Aya", "Noha", "Daniel", "Emma", "Liam", "Olivia", "Noah", "Sofia", "Lucas", "Mia", "Ethan", "Chloe"]
LAST = ["Hassan", "Farouk", "Nabil", "Haddad", "Mostafa", "Sabry", "Rizk", "Tawfik", "Reyes", "Brooks", "Nguyen", "Khalil", "Mansour", "Fahmy", "Saleh", "Amin", "Gamal", "Zaki", "Ismail", "Soliman", "Adel", "Kamal", "Lotfy", "Yassin", "Bakr", "Schmidt", "Rossi", "Silva", "Patel", "Kim"]
MAKES = [("Toyota", "Corolla", 1.45), ("Honda", "Civic", 1.42), ("Hyundai", "Tucson", 1.65), ("Kia", "Sportage", 1.67), ("Nissan", "Sunny", 1.47), ("Ford", "Focus", 1.48), ("BMW", "X3", 1.68), ("Mazda", "CX-5", 1.68), ("Skoda", "Octavia", 1.47), ("Chevrolet", "Cruze", 1.46)]
EVS = [("Tesla", "Model 3", 1.44), ("Tesla", "Model Y", 1.62), ("Hyundai", "Ioniq 5", 1.6), ("Nissan", "Leaf", 1.55), ("Kia", "EV6", 1.55), ("BYD", "Atto 3", 1.67)]
COLORS = ["White", "Black", "Silver", "Blue", "Red", "Grey", "Green"]
MERCHANTS = ["Harbor Cinema", "City Mall", "Corner Cafe", "Grand Hotel", "Fresh Market", "Lotus Spa", "Bookworm", "Sushi Bar", "Dental Plus", "Gym One"]
FINES = [("wrong_bay", 40.0), ("no_ticket", 25.0), ("overstay", 30.0), ("blocking", 60.0), ("ev_no_charge", 35.0), ("damage", 150.0)]
INCIDENTS = [("Broken light", "low", "A light is out near the stairs."), ("Oil spill", "medium", "Oil on the floor, needs cleaning."), ("Scratched car", "medium", "A driver reports a scratch on a parked car."),
             ("Barrier stuck", "high", "The exit barrier does not lift."), ("Sensor fault", "low", "A bay sensor shows the wrong state."), ("Flooded ramp", "high", "Water on the ramp after the rain."), ("Lift out of order", "medium", "The east lift is stopped."), ("Suspicious activity", "high", "Someone is trying car doors.")]
PLATE_L = "ABCDEFGHJKLMNPRSTUVXYZ"


def seed(path: str) -> None:
    if os.path.exists(path):
        os.remove(path)
    db = Database(path)
    db.init_schema()
    rnd = random.Random(12)
    now = core.now().replace(second=0, microsecond=0)

    def ts(minutes_ago: float) -> str:
        return core.stamp(now - timedelta(minutes=minutes_ago))

    for k, v in {"garage_name": "Harbor Street Garage", "permit_price": "180", "currency": "USD", "address": "12 Harbor Street"}.items():
        db.insert("settings", {"key": k, "value": v})

    # ---- people
    managers = [db.insert("users", {"name": n, "email": e, "phone": "+1 555 0100", "role": "manager", "title": t, "joined": ts(60 * 24 * 400)}) for n, e, t in [("Layla Haddad", "layla@parksense.test", "Garage manager"), ("Marcus Reyes", "marcus@parksense.test", "Operations lead")]]
    attendants = [db.insert("users", {"name": n, "email": n.split()[0].lower() + "@parksense.test", "phone": "+1 555 0111", "role": "attendant", "title": t, "joined": ts(60 * 24 * rnd.randint(100, 500))}) for n, t in
                  [("Omar Fahmy", "Entry attendant"), ("Sara Nabil", "Exit cashier"), ("Karim Sabry", "Floor patrol"), ("Dina Rizk", "Exit cashier"), ("Ethan Brooks", "Floor patrol"), ("Mona Tawfik", "Entry attendant")]]
    drivers: list[int] = []
    used = set()
    while len(drivers) < 110:
        name = f"{rnd.choice(FIRST)} {rnd.choice(LAST)}"
        if name in used:
            continue
        used.add(name)
        i = len(drivers)
        tier = "gold" if i % 9 == 0 else ("silver" if i % 4 == 0 else "standard")
        drivers.append(db.insert("users", {"name": name, "email": name.lower().replace(" ", ".") + "@mail.test", "phone": f"+1 555 {rnd.randint(1000, 9999)}", "role": "driver", "wallet": round(rnd.choice([0, 0, 12.5, 30, 45, 80, 120]) + 0.0, 2),
                                           "disabled_permit": 1 if i % 17 == 3 else 0, "tier": tier, "joined": ts(60 * 24 * rnd.randint(5, 700))}))
    demo = drivers[0]
    db.update("users", demo, {"name": "Nadia Ismail", "email": "nadia.ismail@mail.test", "wallet": 64.0, "tier": "gold"})

    # ---- levels and bays
    levels = [
        ("B1", "Basement 1 (Permit holders)", "permit", "#71787D", 1.95,
         "Ramp down on the left of the lobby. The barrier reads your permit plate; if it stays down, press the call button."),
        ("L1", "Level 1 (Visitors)", "general", "#135AFF", 2.1,
         "Second ramp on the right off Street 9. Take a ticket at the machine, then follow the green arrows to a free bay."),
        ("L2", "Level 2 (General)", "general", "#3A6EA5", 2.1,
         "Same ramp as Level 1, one floor up. The barrier opens on your plate; do not stop on the ramp."),
        ("L3", "Level 3 (EV and Premium)", "ev", "#0E9F8E", 2.0,
         "Barrier on the right of the ramp. Charge points are along the far wall; plug in before you leave the car."),
        ("RF", "Rooftop", "general", "#E39A12", 3.0,
         "Open-air top floor, 3.0 m clearance. The barrier is unmanned after 22:00; use the intercom post by the gate."),
    ]
    lid: dict[str, int] = {}
    for code, name, zone, color, h, entry in levels:
        lid[code] = db.insert("levels", {"code": code, "name": name, "zone": zone, "color": color, "height_m": h, "entry": entry})
    bay_rows: list[dict] = []
    for code, *_ in levels:
        for r in range(6):
            for c in range(10):
                n = r * 10 + c + 1
                kind = "standard"
                if c == 0 and r in (0, 1):
                    kind = "disabled"
                elif code == "L3" and r in (4, 5):
                    kind = "ev"
                elif code == "L3" and r == 0 and c in (1, 2, 3):
                    kind = "ev"
                elif code == "L1" and r == 5 and c >= 7:
                    kind = "motorcycle"
                elif code == "RF" and r == 5:
                    kind = "van" if c < 4 else "motorcycle" if c >= 8 else "standard"
                elif code in ("L2", "B1") and r == 5 and c >= 5:
                    kind = "compact"
                elif code == "L2" and r == 5 and c < 5:
                    kind = "van"
                state = "out_of_service" if (code, n) in (("L2", 24), ("L1", 33), ("RF", 41), ("L3", 15)) else "free"
                bid = db.insert("bays", {"level_id": lid[code], "label": f"{code}-{n:02d}", "kind": kind, "state": state, "row_no": r, "col_no": c})
                bay_rows.append({"id": bid, "kind": kind, "state": state, "level": code})
    db.update("levels", lid["B1"], {"open": 1})

    ev_bays = [b for b in bay_rows if b["kind"] == "ev"]
    chargers = []
    for i, b in enumerate(ev_bays):
        chargers.append(db.insert("ev_chargers", {"bay_id": b["id"], "label": f"EV-{i + 1:02d}", "kw": 22.0 if i % 4 == 0 else 7.4, "status": "fault" if i == 5 else "available", "price_kwh": 0.35}))

    # ---- rates, rules, gates, promos, validations
    for vk, h, dc, nc, lt in [("car", 6.0, 40.0, 8.0, 60.0), ("motorcycle", 3.0, 18.0, 5.0, 30.0), ("van", 9.0, 55.0, 14.0, 80.0), ("ev", 6.0, 40.0, 8.0, 60.0)]:
        db.insert("rates", {"vehicle_kind": vk, "hourly": h, "daily_cap": dc, "night_cap": nc, "lost_ticket": lt})
    nxt_sat = now + timedelta(days=(5 - now.weekday()) % 7 or 7)
    db.insert("rate_rules", {"name": "Busy garage (85 % full)", "kind": "surge", "threshold": 85, "multiplier": 1.25})
    db.insert("rate_rules", {"name": "Almost full (95 % full)", "kind": "surge", "threshold": 95, "multiplier": 1.5})
    db.insert("rate_rules", {"name": "Harbor Stadium concert", "kind": "event", "multiplier": 1.5, "starts": core.stamp(nxt_sat.replace(hour=17, minute=0)), "ends": core.stamp(nxt_sat.replace(hour=23, minute=59))})
    db.insert("rate_rules", {"name": "Christmas market", "kind": "holiday", "multiplier": 1.3, "starts": core.stamp(now + timedelta(days=12)), "ends": core.stamp(now + timedelta(days=14)), "active": 1})
    db.insert("rate_rules", {"name": "Marathon weekend (past)", "kind": "event", "multiplier": 1.4, "starts": ts(60 * 24 * 20), "ends": ts(60 * 24 * 19), "active": 0})
    gates = {}
    for kind, lane, st in [("entry", 1, "online"), ("entry", 2, "online"), ("entry", 3, "offline"), ("exit", 1, "online"), ("exit", 2, "online"), ("exit", 3, "online")]:
        gates[(kind, lane)] = db.insert("gates", {"name": f"{kind.title()} lane {lane}", "kind": kind, "lane": lane, "status": st})
    promos = [("WELCOME10", 10, 60, "First visit"), ("WEEKEND15", 15, 20, "Weekend booking"), ("EVFRIDAY", 20, 5, "EV drivers on Friday"), ("STAFF25", 25, 30, "Hospital staff"), ("SUMMER20", 20, 0, "Summer sale (ended)"), ("CITY5", 5, 90, "Newsletter")]
    pid = {}
    for code, pct, days, note in promos:
        pid[code] = db.insert("promo_codes", {"code": code, "percent": pct, "expires": core.stamp(now + timedelta(days=days))[:10] if days else ts(60 * 24 * 10)[:10], "max_uses": 200, "used": rnd.randint(2, 60), "note": note, "active": 1 if days else 0})
    val_ids = []
    for i, m in enumerate(MERCHANTS * 2):
        used_flag = 1 if i % 3 == 0 else 0
        val_ids.append(db.insert("validations", {"code": f"V{rnd.randint(100000, 999999)}", "merchant": m, "free_minutes": rnd.choice([60, 90, 120, 180]), "expires": core.stamp(now + timedelta(days=rnd.randint(-3, 20)))[:16], "used": used_flag}))

    # ---- vehicles
    vehicles: list[dict] = []
    plates = set()

    def plate() -> str:
        while True:
            p = "".join(rnd.choice(PLATE_L) for _ in range(3)) + str(rnd.randint(1000, 9999))
            if p not in plates:
                plates.add(p)
                return p

    for i, uid in enumerate(drivers):
        for k in range(2 if i % 3 == 0 else 1):
            ev = (i + k) % 4 == 0
            kind = "ev" if ev else ("motorcycle" if (i + k) % 23 == 5 else "van" if (i + k) % 29 == 7 else "car")
            make, model, h = rnd.choice(EVS if ev else MAKES)
            if kind == "motorcycle":
                make, model, h = "Yamaha", "MT-07", 1.1
            if kind == "van":
                make, model, h = "Ford", "Transit", 2.05
            v = {"owner_id": uid, "plate": plate(), "kind": kind, "make": make, "model": model, "color": rnd.choice(COLORS), "ev": 1 if ev else 0, "height_m": h}
            v["id"] = db.insert("vehicles", v)
            vehicles.append(v)
    for _ in range(80):                            # visitors without an account
        make, model, h = rnd.choice(MAKES)
        v = {"owner_id": None, "plate": plate(), "kind": "car", "make": make, "model": model, "color": rnd.choice(COLORS), "ev": 0, "height_m": h}
        v["id"] = db.insert("vehicles", v)
        vehicles.append(v)
    by_kind = lambda f: [v for v in vehicles if f(v)]  # noqa: E731
    rate = {r["vehicle_kind"]: r for r in db.rows("SELECT * FROM rates")}

    def fee_for(v: dict, a: str, b: str, mult: float, free: int = 0) -> float:
        r = rate["ev" if v["ev"] else v["kind"]]
        return core.parking_fee(a, b, r["hourly"], r["daily_cap"], r["night_cap"], mult, free)

    # ---- permits
    permit_veh = [v for v in vehicles if v["owner_id"] and v["kind"] == "car" and not v["ev"]][:22]
    permits = []
    for i, v in enumerate(permit_veh):
        ago = rnd.randint(2, 28)
        status = "expired" if i % 9 == 4 else "suspended" if i == 7 else "active"
        starts = (now - timedelta(days=ago + (40 if status == "expired" else 0))).date()
        ends = starts + timedelta(days=30)
        if status == "active":
            ends = (now + timedelta(days=rnd.randint(1, 26))).date()
        pidn = db.insert("permits", {"owner_id": v["owner_id"], "vehicle_id": v["id"], "level_id": lid["B1"], "kind": "monthly", "starts": starts.isoformat(), "ends": ends.isoformat(), "price": 180.0, "status": status})
        permits.append((pidn, v, status))
        db.insert("payments", {"permit_id": pidn, "user_id": v["owner_id"], "amount": 180.0, "method": rnd.choice(["card", "wallet", "apple_pay"]), "kind": "permit", "at": core.stamp(starts and now - timedelta(days=ago)), "ref": f"PS{rnd.randint(10 ** 7, 10 ** 8 - 1)}"})

    # ---- history: 30 days of closed sessions
    def hour_pick() -> int:
        return rnd.choices(range(24), weights=[1, 1, 1, 1, 1, 2, 4, 9, 12, 9, 6, 7, 9, 8, 6, 6, 8, 10, 7, 5, 4, 3, 2, 1])[0]

    anon = by_kind(lambda v: v["owner_id"] is None)
    owned = by_kind(lambda v: v["owner_id"] is not None)
    tickets: set[str] = set()

    def ticket() -> str:
        while True:
            t = "T" + str(rnd.randint(100000, 999999))
            if t not in tickets:
                tickets.add(t)
                return t

    attn_pay = attendants[1], attendants[3]
    for i in range(1500):
        day_off = rnd.randint(0, 29)
        base = (now - timedelta(days=day_off)).replace(hour=hour_pick(), minute=rnd.randint(0, 59))
        if base > now - timedelta(minutes=40):
            base -= timedelta(days=1)
        weekend = base.weekday() >= 5
        dur = rnd.choices([rnd.randint(20, 60), rnd.randint(60, 180), rnd.randint(180, 480), rnd.randint(480, 900), rnd.randint(1500, 3000)], weights=[18, 40, 22, 14 if not weekend else 8, 2])[0]
        end = base + timedelta(minutes=dur)
        if end > now - timedelta(minutes=5):
            end = now - timedelta(minutes=rnd.randint(5, 120))
            if end <= base + timedelta(minutes=20):
                continue
        v = rnd.choice(owned if rnd.random() < 0.6 else anon)
        src = "walkup"
        perm = None
        if rnd.random() < 0.12:
            pm = rnd.choice(permits)
            perm, v, src = pm[0], pm[1], "permit"
        bay = rnd.choice([b for b in bay_rows if b["state"] != "out_of_service" and (b["kind"] == "ev" if v["ev"] else b["kind"] in ("standard", "compact") if v["kind"] == "car" else b["kind"] == v["kind"])] or bay_rows)
        a, b = core.stamp(base), core.stamp(end)
        mult = 1.25 if rnd.random() < 0.06 else 1.0
        vid = rnd.choice(val_ids) if src == "walkup" and rnd.random() < 0.12 else None
        free = 60 if vid else 0
        fee = 0.0 if src == "permit" else fee_for(v, a, b, mult, free)
        sid = db.insert("sessions", {"ticket": ticket(), "vehicle_id": v["id"], "plate": v["plate"], "bay_id": bay["id"], "source": src, "permit_id": perm, "entry_at": a, "exit_at": b, "multiplier": mult, "fee": fee, "paid": fee,
                                     "paid_at": core.stamp(end - timedelta(minutes=rnd.randint(1, 10))), "status": "closed", "validation_id": vid, "attendant_id": rnd.choice(attendants[:2] + attendants[5:])})
        if fee > 0:
            method = rnd.choices(["card", "apple_pay", "wallet", "cash"], weights=[50, 18, 12, 20])[0]
            db.insert("payments", {"session_id": sid, "user_id": v["owner_id"], "amount": fee, "method": method, "kind": "parking", "at": b, "ref": f"PS{rnd.randint(10 ** 7, 10 ** 8 - 1)}",
                                   "attendant_id": rnd.choice(attn_pay) if method == "cash" else None})
        if v["ev"] and bay["kind"] == "ev" and rnd.random() < 0.7:
            kwh = round(rnd.uniform(6, 38), 1)
            cost = core.energy_cost(kwh, 0.35)
            es = db.insert("ev_sessions", {"charger_id": chargers[i % len(chargers)], "session_id": sid, "started": a, "stopped": core.stamp(base + timedelta(minutes=min(dur, 240))), "kwh": kwh, "cost": cost})
            db.insert("payments", {"session_id": sid, "user_id": v["owner_id"], "amount": cost, "method": "card", "kind": "ev", "at": b, "ref": f"PS{es:08d}"})

    # ---- reservations: history, canceled, no-show, upcoming
    def res_code() -> str:
        return "R" + "".join(rnd.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))

    std_bays = [b for b in bay_rows if b["kind"] == "standard" and b["state"] != "out_of_service" and b["level"] in ("L1", "L2", "RF")]
    res_ids = []
    for i in range(150):
        v = rnd.choice(owned)
        bay = rnd.choice(std_bays)
        st = rnd.choices(["completed", "canceled", "no_show"], weights=[80, 12, 8])[0]
        start = now - timedelta(days=rnd.randint(1, 29), hours=rnd.randint(0, 8))
        end = start + timedelta(hours=rnd.choice([1, 2, 3, 4, 6]))
        price = round(fee_for(v, core.stamp(start), core.stamp(end), 1.0) + core.BOOKING_FEE, 2)
        rid = db.insert("reservations", {"code": res_code(), "customer_id": v["owner_id"], "vehicle_id": v["id"], "bay_id": bay["id"], "starts": core.stamp(start), "ends": core.stamp(end), "price": price, "status": st, "created": core.stamp(start - timedelta(days=rnd.randint(0, 3), hours=3))})
        res_ids.append(rid)
        db.insert("payments", {"reservation_id": rid, "user_id": v["owner_id"], "amount": price, "method": rnd.choice(["card", "apple_pay", "wallet"]), "kind": "reservation", "at": core.stamp(start - timedelta(hours=5)), "ref": f"PS{rnd.randint(10 ** 7, 10 ** 8 - 1)}", "refunded": round(price - core.BOOKING_FEE, 2) if st == "no_show" else (price if st == "canceled" else 0)})
    taken: set[int] = set()
    upcoming = [(20, 90), (35, 120), (50, 180)] + [(60 * rnd.randint(4, 30), 60 * rnd.choice([2, 3, 4])) for _ in range(22)]
    for off, dur in upcoming:
        v = rnd.choice(owned)
        bay = rnd.choice([b for b in std_bays if b["id"] not in taken])
        taken.add(bay["id"])
        start = now + timedelta(minutes=off)
        end = start + timedelta(minutes=dur)
        code_p = rnd.choice([None, None, "WELCOME10", "WEEKEND15"])
        price = round(fee_for(v, core.stamp(start), core.stamp(end), 1.0) + core.BOOKING_FEE, 2)
        disc = round(price * (10 if code_p == "WELCOME10" else 15 if code_p else 0) / 100, 2)
        rid = db.insert("reservations", {"code": res_code(), "customer_id": v["owner_id"], "vehicle_id": v["id"], "bay_id": bay["id"], "starts": core.stamp(start), "ends": core.stamp(end), "price": round(price - disc, 2), "discount": disc,
                                         "promo_id": pid[code_p] if code_p else None, "status": "booked", "created": ts(rnd.randint(60, 3000))})
        db.insert("payments", {"reservation_id": rid, "user_id": v["owner_id"], "amount": round(price - disc, 2), "method": "card", "kind": "reservation", "at": ts(rnd.randint(30, 2900)), "ref": f"PS{rnd.randint(10 ** 7, 10 ** 8 - 1)}"})
    demo_v = next(v for v in vehicles if v["owner_id"] == demo)
    free_demo = rnd.choice([b for b in std_bays if b["id"] not in taken])
    s0 = now + timedelta(days=1, hours=2)
    rid = db.insert("reservations", {"code": "RDEMO42", "customer_id": demo, "vehicle_id": demo_v["id"], "bay_id": free_demo["id"], "starts": core.stamp(s0), "ends": core.stamp(s0 + timedelta(hours=3)), "price": 21.0, "status": "booked", "created": ts(120)})
    db.insert("payments", {"reservation_id": rid, "user_id": demo, "amount": 21.0, "method": "card", "kind": "reservation", "at": ts(120), "ref": "PSDEMO0042"})
    taken.add(free_demo["id"])

    # ---- right now: vehicles inside
    target = int(len([b for b in bay_rows if b["state"] != "out_of_service"]) * 0.62)
    busy = set()
    inside_v: set[int] = set()
    n_ev = 0
    for b in rnd.sample(bay_rows, len(bay_rows)):
        if len(busy) >= target:
            break
        if b["state"] == "out_of_service" or b["id"] in taken or b["level"] == "B1" and rnd.random() < 0.3:
            continue
        pool = [v for v in vehicles if v["id"] not in inside_v and ((v["ev"] if b["kind"] == "ev" else v["kind"] == b["kind"] and not v["ev"]) if b["kind"] in ("ev", "motorcycle", "van") else v["kind"] == "car" and not v["ev"])]
        if b["kind"] == "disabled":
            pool = [v for v in pool if v["owner_id"] in [r["id"] for r in db.rows("SELECT id FROM users WHERE disabled_permit = 1")]]
        if not pool:
            continue
        v = rnd.choice(pool)
        inside_v.add(v["id"])
        busy.add(b["id"])
        mins = int(rnd.choice([rnd.randint(8, 50), rnd.randint(50, 200), rnd.randint(150, 600)]))
        if len(busy) in (3, 40):
            mins = 60 * 24 * 15 + 90                               # one abandoned vehicle (P20)
        a = ts(mins)
        perm = next((p for p in permits if p[1]["id"] == v["id"] and p[2] == "active"), None)
        src = "permit" if perm else "walkup"
        status, paid, paid_at = "open", 0.0, ""
        fee = 0.0
        if src == "walkup" and rnd.random() < 0.2 and mins > 30:
            paid_at = ts(rnd.randint(1, 10))
            fee = fee_for(v, a, paid_at, 1.0)
            if fee > 0:
                status, paid = "paid", fee
        sid = db.insert("sessions", {"ticket": ticket(), "vehicle_id": v["id"], "plate": v["plate"], "bay_id": b["id"], "source": src, "permit_id": perm[0] if perm else None, "entry_at": a, "fee": fee, "paid": paid, "paid_at": paid_at if status == "paid" else "",
                                     "status": status, "attendant_id": rnd.choice([attendants[0], attendants[5]])})
        db.update("bays", b["id"], {"state": "occupied"})
        if status == "paid":
            db.insert("payments", {"session_id": sid, "user_id": v["owner_id"], "amount": paid, "method": "card", "kind": "parking", "at": paid_at, "ref": f"PS{rnd.randint(10 ** 7, 10 ** 8 - 1)}"})
        if b["kind"] == "ev" and n_ev < 5:
            ch = next(c for c, bb in zip(chargers, ev_bays) if bb["id"] == b["id"])
            if db.value("SELECT status FROM ev_chargers WHERE id = ?", [ch], "") == "available":
                n_ev += 1
                db.insert("ev_sessions", {"charger_id": ch, "session_id": sid, "started": ts(min(mins, rnd.randint(20, 150))), "target_pct": rnd.choice([80, 90, 100])})
                db.update("ev_chargers", ch, {"status": "charging"})
    db.update("bays", free_demo["id"], {"state": "free"})
    demo_in = db.row("SELECT id FROM vehicles WHERE owner_id = ? AND id NOT IN (SELECT vehicle_id FROM sessions WHERE status IN ('open','paid') AND vehicle_id IS NOT NULL) AND kind = 'car' AND ev = 0 LIMIT 1", [demo])
    if demo_in:
        fb = rnd.choice([b for b in db.rows("SELECT id, level_id FROM bays WHERE state = 'free' AND kind = 'standard'") if b["id"] not in taken])
        dv = db.row("SELECT * FROM vehicles WHERE id = ?", [demo_in["id"]]) or {}
        db.insert("sessions", {"ticket": "T482913", "vehicle_id": dv["id"], "plate": dv["plate"], "bay_id": fb["id"], "source": "walkup", "entry_at": ts(95), "status": "open", "attendant_id": attendants[0]})
        db.update("bays", fb["id"], {"state": "occupied"})

    # ---- gates, violations, incidents, shifts, waitlist, wallet, notifications, activity
    for i in range(36):
        kind = rnd.choice(["entry", "exit"])
        gid = gates[(kind, rnd.choice([1, 2]))]
        res = rnd.choices(["ok", "denied", "manual"], weights=[80, 12, 8])[0]
        reason = {"ok": "", "denied": rnd.choice(["Level full", "Vehicle too tall", "Plate not read", "Unpaid ticket"]), "manual": "Opened by attendant"}[res]
        db.insert("gate_events", {"gate_id": gid, "at": ts(rnd.randint(1, 600)), "plate": rnd.choice(vehicles)["plate"], "result": res, "reason": reason})
    for i in range(16):
        k, f = rnd.choice(FINES)
        st = rnd.choices(["open", "paid", "waived"], weights=[40, 45, 15])[0]
        db.insert("violations", {"plate": rnd.choice(vehicles)["plate"], "kind": k, "fine": f, "at": ts(rnd.randint(30, 60 * 24 * 20)), "status": st, "note": "", "attendant_id": attendants[2] if i % 2 else attendants[4]})
    for i, (k, sev, d) in enumerate(INCIDENTS + INCIDENTS[:4]):
        st = ["open", "in_progress", "resolved", "resolved"][i % 4]
        op = rnd.randint(30, 60 * 24 * 12)
        db.insert("incidents", {"kind": k, "level_id": lid[rnd.choice(["L1", "L2", "L3", "RF", "B1"])], "reporter_id": rnd.choice(attendants), "severity": sev, "description": d, "status": st, "opened": ts(op), "resolved": ts(op - 90) if st == "resolved" else ""})
    for a_i, att in enumerate(attendants):
        for d in range(1, 7):
            st = (now - timedelta(days=d)).replace(hour=7 + 8 * (a_i % 2), minute=0)
            cash_taken = float(db.value("SELECT COALESCE(SUM(amount),0) FROM payments WHERE method='cash' AND attendant_id = ? AND at >= ? AND at <= ?", [att, core.stamp(st), core.stamp(st + timedelta(hours=8))], 0.0))
            start_cash = 150.0
            db.insert("shifts", {"attendant_id": att, "starts": core.stamp(st), "ends": core.stamp(st + timedelta(hours=8)), "post": rnd.choice(["Entry", "Exit", "Floors"]), "cash_start": start_cash, "cash_end": round(start_cash + cash_taken + rnd.choice([0, 0, 0, -2.5, 1.0]), 2), "closed": 1})
        if a_i == 1:
            db.insert("shifts", {"attendant_id": att, "starts": ts(130), "ends": "", "post": "Exit", "cash_start": 150.0, "cash_end": 0, "closed": 0})
    for i in range(4):
        v = rnd.choice(owned)
        db.insert("waitlist", {"user_id": v["owner_id"], "vehicle_id": v["id"], "level_id": lid["L3"], "kind": "ev" if v["ev"] else "standard", "created": ts(rnd.randint(5, 200))})
    bal = 0.0
    for t_i in range(6):
        amt = rnd.choice([20, 30, 50])
        bal = round(bal + amt, 2)
        db.insert("wallet_tx", {"user_id": demo, "amount": float(amt), "kind": "topup", "note": "Top-up by card", "at": ts(60 * 24 * (20 - t_i * 3)), "balance": bal})
    for u in [demo, *drivers[1:8]]:
        for title, body, link in [("Reservation confirmed", "Your bay is ready at the time you chose.", "d/reservations"), ("Your permit ends soon", "Renew it to keep your Basement 1 bay.", "d/permits"), ("Charging finished", "Your EV is at the target level.", "d/home")]:
            db.insert("notifications", {"user_id": u, "title": title, "body": body, "link": link, "created": ts(rnd.randint(10, 4000)), "read": rnd.choice([0, 1])})
    for att in attendants[:3] + managers:
        db.insert("notifications", {"user_id": att, "title": "Level L3 is 90 % full", "body": "Think about sending drivers to the rooftop.", "link": "o/map", "created": ts(rnd.randint(10, 600)), "read": 0})
    for k in range(60):
        db.insert("activity_log", {"at": ts(rnd.randint(3, 9000)), "actor_id": rnd.choice(attendants + managers), "action": rnd.choice(["entry", "exit", "payment", "gate.open", "violation.add", "bay.state", "rates.save", "promo.new"]), "subject": rnd.choice(vehicles)["plate"], "detail": ""})
    db.connect().commit()
    db.close()


if __name__ == "__main__":
    seed(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "parksense.db"))
    print("Seeded")
