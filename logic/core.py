"""Pure business rules of ParkSense (no database here, so they are easy to test).

Rules P1-P20 live next to the code that enforces them:
  P1  the first 15 minutes are free; after that parking is billed in 15 minute blocks at the hourly rate of the vehicle kind
  P2  surge: at 85 % occupancy the rate rises 25 %, at 95 % it rises 50 %; an active event rule multiplies it again; the factor is locked at entry
  P3  the fee of one calendar day never passes the daily cap
  P4  a stay that begins after 20:00 and ends before 06:00 never passes the night cap
  P5  a driver with an active permit for that level and plate parks free on that level
  P6  a reservation holds its bay from 15 minutes before it starts to 30 minutes after; later it becomes a no-show and the booking fee is kept
  P7  a reservation is cancelled for free until 2 hours before it starts; later 50 % of its price is kept
  P8  a reservation is 30 minutes to 7 days long, cannot start in the past and cannot overlap another one on the same bay or the same vehicle
  P9  a bay only takes the vehicle it is made for: EV bays EVs, disabled bays holders of a disabled permit, motorcycle bays motorcycles, van bays vans
  P10 a plate can have one open session only (anti-passback) and the vehicle must fit the level height
  P11 a vehicle leaves only when the session is paid in full; after paying there are 15 minutes to reach the gate, later the extra time is billed
  P12 a lost ticket costs the lost-ticket fee or the computed fee, whichever is higher; only an attendant can issue it
  P13 a merchant validation gives free minutes (at most 180), once per session, before it expires
  P14 a promo code takes 5 to 50 % off a reservation while it is valid and has uses left
  P15 the wallet is topped up with 5 to 500 dollars, pays only up to its balance and receives refunds
  P16 EV charging needs an EV bay and a session; energy is billed per kWh and a charger left plugged in 10 minutes after it is done costs an idle fee per minute
  P17 a fine over 20 dollars can be waived by a manager only; three unpaid fines in 30 days block new reservations
  P18 staying more than 15 minutes after a reservation ended adds an overstay penalty
  P19 an out-of-service bay is never assigned; a level closes only when no vehicle is inside
  P20 a vehicle inside for more than 14 days opens an abandoned vehicle incident
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

FMT = "%Y-%m-%d %H:%M"
GRACE_MIN = 15
BLOCK_MIN = 15
SURGE_85, SURGE_95 = 1.25, 1.5
HOLD_BEFORE, HOLD_AFTER = 15, 30
FREE_CANCEL_HOURS = 2
BOOKING_FEE = 3.0
OVERSTAY_AFTER, OVERSTAY_FEE = 15, 15.0
PAY_WINDOW = 15
MAX_VALIDATION = 180
IDLE_GRACE, IDLE_PER_MIN = 10, 0.40
WAIVE_LIMIT = 20.0
ABANDON_DAYS = 14
KINDS = ["car", "motorcycle", "van", "ev"]
BAY_KINDS = ["standard", "ev", "disabled", "motorcycle", "compact", "van"]
BAY_COLORS = {"free": "#009D00", "occupied": "#135AFF", "reserved": "#E39A12", "out_of_service": "#71787D"}
KIND_COLORS = {"standard": "#135AFF", "ev": "#0E9F8E", "disabled": "#7B4BC4", "motorcycle": "#D9480F", "compact": "#3A6EA5", "van": "#8A6D3B"}


def now() -> datetime:
    return datetime.now().replace(second=0, microsecond=0)


def stamp(dt: datetime | None = None) -> str:
    return (dt or now()).strftime(FMT)


def parse(text: str) -> datetime | None:
    try:
        return datetime.strptime(text, FMT) if text else None
    except ValueError:
        return None


def minutes_between(a: str, b: str) -> int:
    x, y = parse(a), parse(b)
    if x is None or y is None:
        return 0
    return max(0, int((y - x).total_seconds() // 60))


def surge_multiplier(occupancy_pct: float, event_factor: float = 1.0) -> float:
    """P2."""
    base = SURGE_95 if occupancy_pct >= 95 else SURGE_85 if occupancy_pct >= 85 else 1.0
    return round(base * max(1.0, event_factor), 3)


def _day_chunks(a: datetime, b: datetime) -> list[tuple[datetime, datetime]]:
    chunks, cur = [], a
    while cur < b:
        nxt = min(b, (cur + timedelta(days=1)).replace(hour=0, minute=0))
        chunks.append((cur, nxt))
        cur = nxt
    return chunks


def is_night_stay(a: datetime, b: datetime) -> bool:
    """P4: begins after 20:00 and ends before 06:00 next morning."""
    if a.hour < 20 or b <= a:
        return False
    return b <= (a + timedelta(days=1)).replace(hour=6, minute=0)


def parking_fee(entry: str, exit_: str, hourly: float, daily_cap: float, night_cap: float, multiplier: float = 1.0, free_minutes: int = 0) -> float:
    """P1, P3, P4 (P2 comes in as multiplier, P13 as free minutes)."""
    a, b = parse(entry), parse(exit_)
    if a is None or b is None or b <= a:
        return 0.0
    total = int((b - a).total_seconds() // 60)
    if total <= GRACE_MIN:
        return 0.0
    free_left = min(MAX_VALIDATION, max(0, free_minutes))
    fee = 0.0
    for s, e in _day_chunks(a, b):
        mins = int((e - s).total_seconds() // 60)
        use = min(free_left, mins)
        free_left -= use
        blocks = math.ceil((mins - use) / BLOCK_MIN) if mins - use > 0 else 0
        fee += min(blocks * hourly / 4.0 * multiplier, daily_cap)
    if is_night_stay(a, b):
        fee = min(fee, night_cap)
    return round(fee, 2)


def cancel_fee(price: float, starts: str, at: datetime | None = None) -> float:
    """P7."""
    s = parse(starts)
    t = at or now()
    if s is None or s - t >= timedelta(hours=FREE_CANCEL_HOURS):
        return 0.0
    return round(price * 0.5, 2)


def hold_window(starts: str) -> tuple[str, str]:
    """P6."""
    s = parse(starts) or now()
    return stamp(s - timedelta(minutes=HOLD_BEFORE)), stamp(s + timedelta(minutes=HOLD_AFTER))


def windows_overlap(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    return a_start < b_end and b_start < a_end


def bay_accepts(bay_kind: str, vehicle_kind: str, is_ev: bool, disabled_permit: bool) -> str | None:
    """P9: returns the reason when the bay does not take the vehicle."""
    if bay_kind == "ev":
        return None if is_ev else "That bay is for electric vehicles."
    if bay_kind == "disabled":
        return None if disabled_permit else "That bay needs a disabled parking permit."
    if bay_kind == "motorcycle":
        return None if vehicle_kind == "motorcycle" else "That bay is for motorcycles."
    if bay_kind == "van":
        return None if vehicle_kind == "van" else "That bay is for vans."
    if vehicle_kind in ("motorcycle", "van"):
        return "Use a bay made for this vehicle."
    return None


def eligible_bay_kinds(vehicle_kind: str, is_ev: bool, disabled_permit: bool) -> list[str]:
    """P9 read the other way: the bay kinds this vehicle may take.

    The answer comes from bay_accepts itself, so the page, the list and the reservation
    all read one rule and cannot drift apart.
    """
    return [k for k in BAY_KINDS if bay_accepts(k, vehicle_kind, is_ev, disabled_permit) is None]


def idle_fee(done_at: str, stopped: str) -> float:
    """P16."""
    mins = minutes_between(done_at, stopped)
    return round(max(0, mins - IDLE_GRACE) * IDLE_PER_MIN, 2) if done_at else 0.0


def energy_cost(kwh: float, price_kwh: float) -> float:
    return round(kwh * price_kwh, 2)


def is_abandoned(entry: str, at: datetime | None = None) -> bool:
    """P20."""
    e = parse(entry)
    return e is not None and ((at or now()) - e).days >= ABANDON_DAYS


def fmt_duration(minutes: float) -> str:
    m = int(round(minutes))
    if m < 60:
        return f"{m}m"
    h, r = divmod(m, 60)
    if h < 48:
        return f"{h}h {r}m"
    return f"{h // 24}d {h % 24}h"
