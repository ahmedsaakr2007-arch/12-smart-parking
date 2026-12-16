"""Who may do what. Role rules only.

A pure decision over a role name and an action name: no database, no HTTP, and no
idea who the caller is. The app takes the signed-in person from the request itself,
so this file decides what a named person may do. It cannot decide who that person is,
and nothing here is a sign-in.

An action that is not listed needs no role. A listed action needs at least the rank
shown, and a role this file does not know is refused everything.
"""

from __future__ import annotations

DRIVER = 0
STAFF = 1
MANAGER = 2

ROLE_RANK = {"driver": DRIVER, "attendant": STAFF, "manager": MANAGER}

# action -> the lowest role rank that may run it
ACTIONS: dict[str, int] = {
    "/api/search": STAFF,
    "/api/console": STAFF,
    "/api/bay/state": STAFF,
    "/api/level/open": STAFF,
    "/api/gate/entry": STAFF,
    "/api/gate/exit": STAFF,
    "/api/gate/set": STAFF,
    "/api/gates": STAFF,
    "/api/sessions": STAFF,
    "/api/session/validate": STAFF,
    "/api/session/lost": STAFF,
    "/api/chargers": STAFF,
    "/api/violations": STAFF,
    "/api/violation/add": STAFF,
    "/api/violation/settle": STAFF,
    "/api/incidents": STAFF,
    "/api/incident/add": STAFF,
    "/api/incident/status": STAFF,
    "/api/waitlist": STAFF,
    "/api/validations": STAFF,
    "/api/shifts": STAFF,
    "/api/shift/start": STAFF,
    "/api/shift/close": STAFF,
    "/api/permits": STAFF,
    "/api/rates": STAFF,
    "/api/rules": STAFF,
    "/api/promos": STAFF,
    "/api/permit/status": MANAGER,
    "/api/dashboard": MANAGER,
    "/api/reports": MANAGER,
    "/api/activity": MANAGER,
    "/api/people": MANAGER,
    "/api/user/flag": MANAGER,
    "/api/user/signin": MANAGER,
    "/api/rates/save": MANAGER,
    "/api/rule/save": MANAGER,
    "/api/promo/save": MANAGER,
    "/api/settings/save": MANAGER,
}

REFUSALS = {
    STAFF: "Only garage staff can open this.",
    MANAGER: "Only managers can open this.",
}


def level_for(action: str) -> int:
    """The lowest role rank this action needs; DRIVER (no role needed) when it is not listed."""
    return ACTIONS.get(action, DRIVER)


def at_least(role: str | None, level: int) -> bool:
    """Whether a role reaches a rank. A missing or unknown role reaches nothing."""
    return ROLE_RANK.get(str(role or ""), -1) >= level


def permits(role: str | None, action: str) -> bool:
    """Whether a role may run an action."""
    return at_least(role, level_for(action))


def refusal(action: str) -> str:
    """The message a refusal for this action carries."""
    return REFUSALS.get(level_for(action), "Only garage staff can open this.")
