"""JSON routes of the ParkSense web app.

The signed-in person comes from the session the server validated for this request
(``ui.auth``), never from a value the request carries.
"""

from __future__ import annotations

from typing import Any, Callable

from logic import policy
from logic.exceptions import IdentityError
from logic.hub import ParkSenseHub
from ui.auth import OK, Identity, Sessions

Route = Callable[[dict, dict], Any]


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def build_routes(hub: ParkSenseHub, auth: Sessions) -> dict[str, Route]:
    def who(q: dict) -> Identity:
        """The person this request is, from the session the server validated."""
        return auth.identity(q.get("_auth", ""))

    def me(q: dict) -> int:
        """This app's users.id for the signed-in person, or 0 when there is none."""
        ident = who(q)
        return int(ident.user["id"]) if ident.user else 0

    def signed_in(fn: Route) -> Route:
        """No route runs without a signed-in person, whatever the route itself checks."""
        def inner(q: dict, b: dict) -> Any:
            ident = who(q)
            if ident.status != OK:
                raise IdentityError(ident.status)
            return fn(q, b)
        return inner

    def guarded(path: str, fn: Route) -> Route:
        def inner(q: dict, b: dict) -> Any:
            hub.need(policy.permits(hub.role_of(me(q)), path), policy.refusal(path))
            return fn(q, b)
        return inner

    def own_session(q: dict, b: dict) -> dict[str, Any]:
        s = hub.session(_int(q.get("id", b.get("id"))))
        hub.need(hub.is_staff(me(q)) or s.get("owner_id") == me(q), "That is not your vehicle.")
        return s

    def own_reservation(q: dict, b: dict) -> dict[str, Any]:
        r = hub.reservation(_int(q.get("id", b.get("id"))))
        hub.need(hub.is_staff(me(q)) or r["customer_id"] == me(q), "That is not your reservation.")
        return r

    def sign_out(q: dict) -> dict[str, Any]:
        auth.forget(q.get("_auth", ""))
        return {"ok": True}

    def pay(q: dict, b: dict) -> Any:
        amount = b.get("amount")
        return hub.pay_session(me(q), _int(b.get("id")), str(b.get("method", "card")), float(amount) if amount not in (None, "") else None)

    routes: dict[str, Route] = {
        "/api/whoami": lambda q, b: hub.signed_in_person(me(q)),
        "/api/signout": lambda q, b: sign_out(q),
        "/api/lookups": lambda q, b: hub.lookups(),
        "/api/search": lambda q, b: hub.search(q.get("q", "")),
        # drivers
        "/api/driver/home": lambda q, b: hub.driver_home(me(q)),
        "/api/levels": lambda q, b: hub.levels_overview(),
        "/api/level/map": lambda q, b: hub.level_map(_int(q.get("id"))),
        "/api/wallet": lambda q, b: hub.wallet(me(q)),
        "/api/wallet/topup": lambda q, b: hub.topup(me(q), float(b.get("amount") or 0)),
        "/api/vehicles": lambda q, b: hub.my_vehicles(me(q)),
        "/api/vehicle/add": lambda q, b: hub.add_vehicle(me(q), b),
        "/api/vehicle/remove": lambda q, b: hub.remove_vehicle(me(q), _int(b.get("id"))),
        "/api/promo/check": lambda q, b: hub.check_promo(q.get("code", "")) or {"percent": 0},
        # no kind means every kind the vehicle may take (P9); the page sends one when the driver picks it
        "/api/bays/available": lambda q, b: hub.available_bays(_int(q.get("level")), q.get("kind", ""), q.get("starts", ""), q.get("ends", ""), _int(q.get("vehicle"))),
        "/api/reserve/price": lambda q, b: hub.price_reservation(hub.vehicle(_int(q.get("vehicle"))), q.get("starts", ""), q.get("ends", ""), hub.check_promo(q.get("promo", ""))),
        "/api/reserve": lambda q, b: hub.reserve(me(q), b),
        "/api/reservations": lambda q, b: hub.reservations(me(q), q.get("status", "")),
        "/api/reservation": own_reservation,
        "/api/reservation/cancel": lambda q, b: hub.cancel_reservation(me(q), _int(b.get("id"))),
        "/api/permits/mine": lambda q, b: hub.permits(me(q)),
        "/api/permit/buy": lambda q, b: hub.buy_permit(me(q), b),
        "/api/my/sessions": lambda q, b: hub.sessions(user=me(q), limit=100),
        "/api/session": own_session,
        "/api/session/pay": pay,
        "/api/charge/start": lambda q, b: hub.start_charge(me(q), _int(b.get("id")), _int(b.get("target"), 80)),
        "/api/charge/stop": lambda q, b: hub.stop_charge(me(q), _int(b.get("id"))),
        "/api/fines/mine": lambda q, b: hub.my_fines(me(q)),
        "/api/fine/pay": lambda q, b: hub.settle_violation(me(q), _int(b.get("id")), False, str(b.get("method", "card"))),
        "/api/waitlist/join": lambda q, b: hub.join_waitlist(me(q), _int(b.get("vehicle_id")), _int(b.get("level_id"))),
        "/api/notifications": lambda q, b: hub.notifications(me(q)),
        "/api/notifications/read": lambda q, b: hub.read_notifications(me(q)),
        # attendants
        "/api/console": lambda q, b: hub.console(me(q)),
        "/api/bay/state": lambda q, b: hub.set_bay_state(me(q), _int(b.get("id")), b.get("state", "")),
        "/api/level/open": lambda q, b: hub.set_level_open(me(q), _int(b.get("id")), bool(b.get("open"))),
        "/api/gate/entry": lambda q, b: hub.entry(me(q), b),
        "/api/gate/exit": lambda q, b: hub.exit_vehicle(me(q), b),
        "/api/gate/set": lambda q, b: hub.set_gate(me(q), _int(b.get("id")), b.get("status", "")),
        "/api/gates": lambda q, b: {"gates": hub.gates(), "events": hub.gate_events(80)},
        "/api/sessions": lambda q, b: hub.sessions(q.get("status", ""), q.get("q", ""), 0, 300),
        "/api/session/validate": lambda q, b: hub.apply_validation(me(q), _int(b.get("id")), b.get("code", "")),
        "/api/session/lost": lambda q, b: hub.lost_ticket(me(q), b.get("plate", ""), b.get("note", ""), b.get("method", "cash")),
        "/api/chargers": lambda q, b: hub.chargers(),
        "/api/violations": lambda q, b: hub.violations(q.get("status", "")),
        "/api/violation/add": lambda q, b: hub.add_violation(me(q), b.get("plate", ""), b.get("kind", ""), float(b.get("fine") or 0), b.get("note", "")),
        "/api/violation/settle": lambda q, b: hub.settle_violation(me(q), _int(b.get("id")), bool(b.get("waive")), str(b.get("method", "cash"))),
        "/api/incidents": lambda q, b: hub.incidents(q.get("status", "")),
        "/api/incident/add": lambda q, b: hub.add_incident(me(q), b),
        "/api/incident/status": lambda q, b: hub.set_incident(me(q), _int(b.get("id")), b.get("status", "")),
        "/api/waitlist": lambda q, b: hub.waitlist(),
        "/api/validations": lambda q, b: hub.validations(),
        "/api/shifts": lambda q, b: hub.shifts(),
        "/api/shift/start": lambda q, b: hub.start_shift(me(q), b.get("post", "Entry"), float(b.get("cash") or 0)),
        "/api/shift/close": lambda q, b: hub.close_shift(me(q), _int(b.get("id")), float(b.get("cash") or 0)),
        "/api/permits": lambda q, b: hub.permits(0),
        "/api/permit/status": lambda q, b: hub.set_permit(me(q), _int(b.get("id")), b.get("status", "")),
        # managers
        "/api/dashboard": lambda q, b: hub.dashboard(),
        "/api/reports": lambda q, b: hub.reports(),
        "/api/activity": lambda q, b: hub.activity(),
        "/api/people": lambda q, b: hub.people(q.get("q", "")),
        "/api/user/flag": lambda q, b: hub.set_user_flag(me(q), _int(b.get("id")), b.get("field", ""), _int(b.get("value"))),
        # the link to a sign-in identity only; creating the identity needs a privileged key this app never holds
        "/api/user/signin": lambda q, b: (hub.unlink_sign_in(me(q), _int(b.get("id"))) if b.get("unlink")
                                          else hub.link_sign_in(me(q), _int(b.get("id")), str(b.get("auth_uid", "")))),
        "/api/rates": lambda q, b: hub.db.rows("SELECT * FROM rates ORDER BY id"),
        "/api/rates/save": lambda q, b: hub.save_rates(me(q), b.get("rows", [])),
        "/api/rules": lambda q, b: hub.rules(),
        "/api/rule/save": lambda q, b: hub.save_rule(me(q), b),
        "/api/promos": lambda q, b: hub.promos(),
        "/api/promo/save": lambda q, b: hub.save_promo(me(q), b),
        "/api/settings/save": lambda q, b: hub.save_settings(me(q), b),
    }
    # the role rule goes on first and the session check wraps around it, so a request
    # with no session is refused as a missing sign-in rather than as a wrong role
    for path in [p for p in routes if policy.level_for(p)]:
        routes[path] = guarded(path, routes[path])
    for path in list(routes):
        routes[path] = signed_in(routes[path])
    return routes
