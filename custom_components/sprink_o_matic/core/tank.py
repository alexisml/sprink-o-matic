"""The reckoned tank: no level sensor, so it keeps count.

- full when a refill ends (mains meter) or by the 'Tank full' button;
- minus every booked run (minutes x flow);
- plus inflow while a refill lasts: measured by a supply meter, or, without
  one, assumed (`assume_fill`): the float opens once its band is gone and
  the tank fills at `fill_lpm` until full;
- 'available' leaves the reserve and the house's assumed draw since the
  tank was last known full. Never seen full = empty.

A cycle runs from one 'full' to the next. Closing it compares the refill
with what was booked: that gives a flow sample for water.learn (only on
clean cycles) and the 'far more water than booked' watchdog. `close_cycle` returns the
cycle's figures together with the fresh tank, so the figures can't be read
after they were cleared.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
from dataclasses import dataclass, field

from .model import TankSettings
from .water import MIN_FLOW_LPM, MIN_RUN_MINUTES

HOUSE_MAX_SHARE = 0.25
SUSPICIOUS_MIN_L = 300.0


class CycleCheck(enum.StrEnum):
    OK = "ok"
    NO_ZONE_RAN = "no_zone_ran"
    SEVERAL_ZONES_RAN = "several_zones_ran"
    TOO_SHORT = "too_short"
    HOUSE_SHARE_TOO_BIG = "house_share_too_big"
    BELOW_MIN_FLOW = "below_min_flow"
    ABOVE_PUMP_MAX = "above_pump_max"


@dataclass(frozen=True)
class Tank:
    estimate_l: float = 0.0
    full_at: dt.datetime | None = None
    cycle_minutes: dict[str, float] = field(default_factory=dict)
    cycle_booked_l: float = 0.0
    cycle_inflow_l: float = 0.0
    filling: bool = False            # an assumed refill is under way


def house_draw_l(t: Tank, now: dt.datetime, s: TankSettings) -> float:
    if not s.house_on_tank or t.full_at is None:
        return 0.0
    return s.house_lph * max((now - t.full_at).total_seconds(), 0.0) / 3600


def available_l(t: Tank, now: dt.datetime, s: TankSettings) -> float:
    """What a watering may use now."""
    if t.full_at is None:
        return 0.0
    keep = (s.reserve_l if s.house_on_tank else 0.0) + house_draw_l(t, now, s)
    return max(t.estimate_l - keep, 0.0)


def book(t: Tank, zone: str, minutes: float, litres: float | None) -> Tank:
    used = litres or 0.0
    mins = dict(t.cycle_minutes)
    mins[zone] = mins.get(zone, 0.0) + minutes
    return dataclasses.replace(t, estimate_l=max(t.estimate_l - used, 0.0), cycle_minutes=mins,
                               cycle_booked_l=t.cycle_booked_l + used)


def inflow(t: Tank, litres: float, s: TankSettings) -> Tank:
    return dataclasses.replace(t, estimate_l=min(t.estimate_l + litres, s.capacity_l),
                               cycle_inflow_l=t.cycle_inflow_l + litres)


def level_l(t: Tank, now: dt.datetime, s: TankSettings) -> float:
    """The reckoned water in the tank, house draw included."""
    return max(t.estimate_l - house_draw_l(t, now, s), 0.0)


def assume_fill(t: Tank, now: dt.datetime, minutes: float, s: TankSettings) -> Tank:
    """`minutes` more of the float's assumed behaviour (no supply meter)."""
    if s.float_band_l is None or not s.fill_lpm or t.full_at is None:
        return t
    filling = t.filling or s.capacity_l - level_l(t, now, s) >= s.float_band_l
    if not filling:
        return t
    litres = s.fill_lpm * minutes
    if level_l(t, now, s) + litres >= s.capacity_l:
        return full(t, now, s)
    return dataclasses.replace(t, estimate_l=t.estimate_l + litres, cycle_inflow_l=t.cycle_inflow_l + litres,
                               filling=True)


def full(t: Tank, now: dt.datetime, s: TankSettings) -> Tank:
    """Known full now; a new cycle starts."""
    return Tank(estimate_l=s.capacity_l, full_at=now)


@dataclass(frozen=True)
class Cycle:
    refill_l: float
    booked_l: float
    house_l: float
    zone: str | None
    flow_lpm: float | None      # the zone's flow if the cycle is clean, for water.learn
    check: CycleCheck
    surplus_l: float            # refill - booked - house
    suspicious: bool            # far more water than booked


def close_cycle(t: Tank, now: dt.datetime, refill_l: float, s: TankSettings) -> tuple[Cycle, Tank]:
    """A refill of `refill_l` just ended: the cycle's figures, and the tank, full, with a new cycle."""
    house = house_draw_l(t, now, s)
    ran = {z: m for z, m in t.cycle_minutes.items() if m > 0}
    zone = next(iter(ran)) if len(ran) == 1 else None
    flow = (refill_l - house) / ran[zone] if zone else None
    if not ran:
        check = CycleCheck.NO_ZONE_RAN
    elif zone is None:
        check = CycleCheck.SEVERAL_ZONES_RAN
    elif ran[zone] < MIN_RUN_MINUTES:
        check = CycleCheck.TOO_SHORT
    elif refill_l <= 0 or house > HOUSE_MAX_SHARE * refill_l:
        check = CycleCheck.HOUSE_SHARE_TOO_BIG
    elif flow < MIN_FLOW_LPM:
        check = CycleCheck.BELOW_MIN_FLOW
    elif flow > s.pump_max_lpm:
        check = CycleCheck.ABOVE_PUMP_MAX
    else:
        check = CycleCheck.OK
    surplus = refill_l - t.cycle_booked_l - house
    cycle = Cycle(refill_l, t.cycle_booked_l, house, zone, flow if check is CycleCheck.OK else None, check,
                  surplus, surplus > max(SUSPICIOUS_MIN_L, t.cycle_booked_l / 2))
    return cycle, full(t, now, s)


# ---- refill detection from the mains meter's flow, minute by minute ----------------------

@dataclass(frozen=True)
class RefillWatch:
    recent: tuple[float, ...] = ()   # last minutes' inflow, L/min
    active: bool = False
    litres: float = 0.0              # of the refill in progress


def refill_minute(w: RefillWatch, lpm: float, s: TankSettings) -> tuple[RefillWatch, str | None, float]:
    """Feed one minute of mains flow. Returns (watch, event, litres of a refill that ended).

    A refill starts once `refill_min_minutes` minutes in a row are at or over
    the refill rate (their litres count), and ends at the first minute under it.
    """
    n = s.refill_min_minutes
    recent = (w.recent + (lpm,))[-n:]
    at_rate = lpm >= s.refill_lpm
    if w.active:
        if at_rate:
            return RefillWatch(recent, True, w.litres + lpm), None, 0.0
        return RefillWatch(recent), "end", w.litres
    if len(recent) == n and all(v >= s.refill_lpm for v in recent):
        return RefillWatch(recent, True, sum(recent)), "start", 0.0
    return RefillWatch(recent), None, 0.0
