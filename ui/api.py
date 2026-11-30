"""JSON routes of the ParkSense web app. The signed-in person is passed as ?u=ID."""

from __future__ import annotations

from typing import Any, Callable

from logic.hub import ParkSenseHub

Route = Callable[[dict, dict], Any]


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def build_routes(hub: ParkSenseHub) -> dict[str, Route]:
    def me(q: dict, b: dict) -> int:
        return _int(q.get("u", b.get("u")), 0)

    def staff(fn: Route) -> Route:
        def inner(q: dict, b: dict) -> Any:
            hub.need(hub.is_staff(me(q, b)), "Only garage staff can open this.")
            return fn(q, b)
        return inner

    def manager(fn: Route) -> Route:
        def inner(q: dict, b: dict) -> Any:
            hub.need(hub.is_manager(me(q, b)), "Only managers can open this.")
            return fn(q, b)
        return inner

    def own_session(q: dict, b: dict) -> dict[str, Any]:
        s = hub.session(_int(q.get("id", b.get("id"))))
        hub.need(hub.is_staff(me(q, b)) or s.get("owner_id") == me(q, b), "That is not your vehicle.")
        return s

    def own_reservation(q: dict, b: dict) -> dict[str, Any]:
        r = hub.reservation(_int(q.get("id", b.get("id"))))
        hub.need(hub.is_staff(me(q, b)) or r["customer_id"] == me(q, b), "That is not your reservation.")
        return r

    def pay(q: dict, b: dict) -> Any:
        amount = b.get("amount")
        return hub.pay_session(me(q, b), _int(b.get("id")), str(b.get("method", "card")), float(amount) if amount not in (None, "") else None)

    routes: dict[str, Route] = {
        "/api/who": lambda q, b: hub.who(),
        "/api/lookups": lambda q, b: hub.lookups(),
        "/api/search": staff(lambda q, b: hub.search(q.get("q", ""))),
        # drivers
        "/api/driver/home": lambda q, b: hub.driver_home(me(q, b)),
        "/api/levels": lambda q, b: hub.levels_overview(),
        "/api/level/map": lambda q, b: hub.level_map(_int(q.get("id"))),
        "/api/wallet": lambda q, b: hub.wallet(me(q, b)),
        "/api/wallet/topup": lambda q, b: hub.topup(me(q, b), float(b.get("amount") or 0)),
        "/api/vehicles": lambda q, b: hub.my_vehicles(me(q, b)),
        "/api/vehicle/add": lambda q, b: hub.add_vehicle(me(q, b), b),
        "/api/vehicle/remove": lambda q, b: hub.remove_vehicle(me(q, b), _int(b.get("id"))),
        "/api/promo/check": lambda q, b: hub.check_promo(q.get("code", "")) or {"percent": 0},
        "/api/bays/available": lambda q, b: hub.available_bays(_int(q.get("level")), q.get("kind", "standard"), q.get("starts", ""), q.get("ends", ""), _int(q.get("vehicle"))),
        "/api/reserve/price": lambda q, b: hub.price_reservation(hub.vehicle(_int(q.get("vehicle"))), q.get("starts", ""), q.get("ends", ""), hub.check_promo(q.get("promo", ""))),
        "/api/reserve": lambda q, b: hub.reserve(me(q, b), b),
        "/api/reservations": lambda q, b: hub.reservations(me(q, b), q.get("status", "")),
        "/api/reservation": own_reservation,
        "/api/reservation/cancel": lambda q, b: hub.cancel_reservation(me(q, b), _int(b.get("id"))),
        "/api/permits/mine": lambda q, b: hub.permits(me(q, b)),
        "/api/permit/buy": lambda q, b: hub.buy_permit(me(q, b), b),
        "/api/my/sessions": lambda q, b: hub.sessions(user=me(q, b), limit=100),
        "/api/session": own_session,
        "/api/session/pay": pay,
        "/api/charge/start": lambda q, b: hub.start_charge(me(q, b), _int(b.get("id")), _int(b.get("target"), 80)),
        "/api/charge/stop": lambda q, b: hub.stop_charge(me(q, b), _int(b.get("id"))),
        "/api/fines/mine": lambda q, b: hub.my_fines(me(q, b)),
        "/api/fine/pay": lambda q, b: hub.settle_violation(me(q, b), _int(b.get("id")), False, str(b.get("method", "card"))),
        "/api/waitlist/join": lambda q, b: hub.join_waitlist(me(q, b), _int(b.get("vehicle_id")), _int(b.get("level_id"))),
        "/api/notifications": lambda q, b: hub.notifications(me(q, b)),
        "/api/notifications/read": lambda q, b: hub.read_notifications(me(q, b)),
        # attendants
        "/api/console": staff(lambda q, b: hub.console(me(q, b))),
        "/api/bay/state": staff(lambda q, b: hub.set_bay_state(me(q, b), _int(b.get("id")), b.get("state", ""))),
        "/api/level/open": staff(lambda q, b: hub.set_level_open(me(q, b), _int(b.get("id")), bool(b.get("open")))),
        "/api/gate/entry": staff(lambda q, b: hub.entry(me(q, b), b)),
        "/api/gate/exit": staff(lambda q, b: hub.exit_vehicle(me(q, b), b)),
        "/api/gate/set": staff(lambda q, b: hub.set_gate(me(q, b), _int(b.get("id")), b.get("status", ""))),
        "/api/gates": staff(lambda q, b: {"gates": hub.gates(), "events": hub.gate_events(80)}),
        "/api/sessions": staff(lambda q, b: hub.sessions(q.get("status", ""), q.get("q", ""), 0, 300)),
        "/api/session/validate": staff(lambda q, b: hub.apply_validation(me(q, b), _int(b.get("id")), b.get("code", ""))),
        "/api/session/lost": staff(lambda q, b: hub.lost_ticket(me(q, b), b.get("plate", ""), b.get("note", ""), b.get("method", "cash"))),
        "/api/chargers": staff(lambda q, b: hub.chargers()),
        "/api/violations": staff(lambda q, b: hub.violations(q.get("status", ""))),
        "/api/violation/add": staff(lambda q, b: hub.add_violation(me(q, b), b.get("plate", ""), b.get("kind", ""), float(b.get("fine") or 0), b.get("note", ""))),
        "/api/violation/settle": staff(lambda q, b: hub.settle_violation(me(q, b), _int(b.get("id")), bool(b.get("waive")), str(b.get("method", "cash")))),
        "/api/incidents": staff(lambda q, b: hub.incidents(q.get("status", ""))),
        "/api/incident/add": staff(lambda q, b: hub.add_incident(me(q, b), b)),
        "/api/incident/status": staff(lambda q, b: hub.set_incident(me(q, b), _int(b.get("id")), b.get("status", ""))),
        "/api/waitlist": staff(lambda q, b: hub.waitlist()),
        "/api/validations": staff(lambda q, b: hub.validations()),
        "/api/shifts": staff(lambda q, b: hub.shifts()),
        "/api/shift/start": staff(lambda q, b: hub.start_shift(me(q, b), b.get("post", "Entry"), float(b.get("cash") or 0))),
        "/api/shift/close": staff(lambda q, b: hub.close_shift(me(q, b), _int(b.get("id")), float(b.get("cash") or 0))),
        "/api/permits": staff(lambda q, b: hub.permits(0)),
        "/api/permit/status": manager(lambda q, b: hub.set_permit(me(q, b), _int(b.get("id")), b.get("status", ""))),
        # managers
        "/api/dashboard": manager(lambda q, b: hub.dashboard()),
        "/api/reports": manager(lambda q, b: hub.reports()),
        "/api/activity": manager(lambda q, b: hub.activity()),
        "/api/people": manager(lambda q, b: hub.people(q.get("q", ""))),
        "/api/user/flag": manager(lambda q, b: hub.set_user_flag(me(q, b), _int(b.get("id")), b.get("field", ""), _int(b.get("value")))),
        "/api/rates": staff(lambda q, b: hub.db.rows("SELECT * FROM rates ORDER BY id")),
        "/api/rates/save": manager(lambda q, b: hub.save_rates(me(q, b), b.get("rows", []))),
        "/api/rules": staff(lambda q, b: hub.rules()),
        "/api/rule/save": manager(lambda q, b: hub.save_rule(me(q, b), b)),
        "/api/promos": staff(lambda q, b: hub.promos()),
        "/api/promo/save": manager(lambda q, b: hub.save_promo(me(q, b), b)),
        "/api/settings/save": manager(lambda q, b: hub.save_settings(me(q, b), b)),
    }
    return routes
