"""Money: the billing month, ceilings, the one pool, backing off, 'extreme'.

All money is irrigation's extra on the water bill (tariff.extra). Every
ceiling is planned to (1 - margin) of its value. No limit lifts every money
limit and nothing else. All zones draw from one pool (F-202, D-27).
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

from . import tariff, water
from .model import Budget, Care, Extreme, Settings, Tariff, Zone

# ---- the ledger ----------------------------------------------------------------

@dataclass(frozen=True)
class Run:
    """One valve run, booked when the valve closes (or on paper in a dry run)."""

    when: dt.datetime           # start
    zone: str
    minutes: float
    litres: float | None        # the zone's; None: flow unknown when it ran
    source: str                 # 'auto' | 'manual' | 'program' | 'dry_run'
    estimated: bool = False     # litres from an estimated flow
    night: dt.date | None = None    # the watering night it belongs to (F-220); None: booked before 2027
    metered_l: float | None = None  # what its meter counted (F-214); None: no meter measured it
    extra_l: float = 0.0            # a forced night's litres past its budget (F-233): extra, kept apart (D-49)

    @property
    def real(self) -> bool:
        return self.source != "dry_run"

    @property
    def billed_l(self) -> float | None:
        """The water it is charged for (`water.billed`)."""
        return water.billed(self.litres, self.metered_l, self.estimated)

    @property
    def end(self) -> dt.datetime:
        return self.when + dt.timedelta(minutes=self.minutes)

    @property
    def outside(self) -> bool:
        """Someone else's (F-213): watering done, and not ours to pay for."""
        return self.source == "manual"

    @property
    def watering_night(self) -> dt.date:
        """The night it counts for: the one it was booked to, else (an older run) its start's date."""
        return self.night if self.night is not None else self.when.date()


NO_BILL = 1e9                   # no month of irrigation costs this; a litre at a lost price's old stand-in did


@dataclass(frozen=True)
class ClosedMonth:
    start: dt.date
    total_m3: float
    irrigation_m3: float
    cost: float | None          # irrigation's extra that month; None: a price it needed was lost
    estimated: bool = False     # the house's m3 was not metered, or some litres come from an estimated flow
    metered_m3: float | None = None     # what the supply's meter counted

    def __post_init__(self):
        """One stored under 0, or beyond any bill, came from a lost price (F-061): not known either."""
        if self.cost is not None and not 0 <= self.cost < NO_BILL:
            object.__setattr__(self, "cost", None)

    def priced(self, t: Tariff) -> float | None:
        """Its cost; one not known then, by the tariff as it is now (its m3 are known). None while that can't say."""
        return self.cost if self.cost is not None else tariff.extra(self.total_m3, self.irrigation_m3, t)


@dataclass(frozen=True)
class MonthUse:
    """What the current billing month has seen so far."""

    irrigation_l: dict[str, float] = field(default_factory=dict)  # real runs per zone
    metered_total_m3: float | None = None    # the supply meter since the month started; None = no meter
    estimated: bool = False                  # some litres come from an estimated flow
    extra_l: float = 0.0                     # booked as extra (D-49): not the month's, and not the house's either
    outside_l: float = 0.0                   # someone else's watering (D-66): the house's water, not irrigation's
    ours_l: dict[str, float] = field(default_factory=dict)  # what we gave each zone, its extra included (D-72)
    by_flow: frozenset[str] = frozenset()    # ... the zones some of it is estimated for: no meter counted it
    outside_by_flow: bool = False            # some of someone else's is


def month_use(runs: list[Run], start: dt.date, end: dt.date, metered_total_m3: float | None = None) -> MonthUse:
    """The month's normal irrigation: what is booked as extra (D-49) and what someone else watered (D-66) are
    left out, so neither ever counts against the month's limit or the 12-month ceiling."""
    used: dict[str, float] = {}
    ours: dict[str, float] = {}
    by_flow: set[str] = set()
    estimated, extra_l, outside_l, outside_by_flow = False, 0.0, 0.0, False
    for r in runs:
        if r.real and r.billed_l and start <= r.when.date() < end:
            estimated |= r.estimated
            if r.outside:
                outside_l += r.billed_l
                outside_by_flow |= r.estimated
                continue
            used[r.zone] = used.get(r.zone, 0.0) + r.billed_l - r.extra_l
            ours[r.zone] = ours.get(r.zone, 0.0) + r.billed_l
            by_flow |= {r.zone} if r.estimated else set()
            extra_l += r.extra_l
    return MonthUse(used, metered_total_m3, estimated, extra_l, outside_l, ours, frozenset(by_flow), outside_by_flow)


def house_m3(use: MonthUse, b: Budget) -> float:
    """The house's month: what the supply meter saw less the irrigation and its extra, never under its usual
    month (D-63): early in the month the meter has seen only part of it. Without a meter, the usual month. What
    someone else watered comes on top (D-66): irrigation doesn't pay it, but the bill's blocks count it."""
    watered_m3 = (sum(use.irrigation_l.values()) + use.extra_l + use.outside_l) / 1000
    return max((use.metered_total_m3 or 0.0) - watered_m3, b.expected_house_m3) + use.outside_l / 1000


def _planned(runs: list[Run] | tuple[Run, ...], start: dt.date, end: dt.date, settings: Settings
             ) -> tuple[float, float]:
    """(house m3, irrigation m3) of the month with `runs`, the house at its planned month."""
    use = month_use(list(runs), start, end)
    return house_m3(use, settings.budget), sum(use.irrigation_l.values()) / 1000


def booking_cost(before: list[Run] | tuple[Run, ...], run: Run, settings: Settings) -> float | None:
    """What `run` added to its billing month's bill, after the runs `before` it: the house at its
    planned month, by the tariff. A dry run, one without litres, or someone else's (D-66) adds nothing."""
    if not run.real or run.outside or not run.billed_l:
        return 0.0
    start, end = billing_month(run.when.date(), settings.budget.reading_day)
    return tariff.added(*_planned(before, start, end, settings), run.billed_l, settings.tariff)


def extra(runs: list[Run] | tuple[Run, ...], start: dt.date, end: dt.date, settings: Settings
          ) -> tuple[float | None, float]:
    """(cost, litres) of the month's extra (D-49, F-233): the litres past a forced night's budget, priced on
    top of the month's normal irrigation (the house at its planned month), so they pay the higher steps."""
    litres = sum(r.extra_l for r in runs if r.real and start <= r.when.date() < end)
    if not litres:
        return 0.0, 0.0
    return tariff.added(*_planned(runs, start, end, settings), litres, settings.tariff), litres


def extra_months(runs: list[Run] | tuple[Run, ...], today: dt.date, settings: Settings, months: int = 12
                 ) -> list[tuple[dt.date, float | None, float]]:
    """(start, cost, litres) of the extra in each of the last `months` billing months, this one first."""
    out, day = [], today
    for _ in range(months):
        start, end = billing_month(day, settings.budget.reading_day)
        out.append((start, *extra(runs, start, end, settings)))
        day = start - dt.timedelta(days=1)
    return out


# ---- the billing month -----------------------------------------------------------

def billing_month(day: dt.date, reading_day: int) -> tuple[dt.date, dt.date]:
    """(first day, first day of the next) of the billing month holding `day`."""
    if not 1 <= reading_day <= 28:
        raise ValueError("reading day must be 1-28")
    def on(y: int, m: int) -> dt.date:
        return dt.date(y, m, reading_day)
    start = on(day.year, day.month)
    if day < start:
        start = on(day.year - (day.month == 1), 12 if day.month == 1 else day.month - 1)
    nxt = on(start.year + (start.month == 12), 1 if start.month == 12 else start.month + 1)
    return start, nxt


def season(start: dt.date, b: Budget) -> str:
    """Which of the two budgets the billing month from `start` has: 'summer' or 'winter', as in `Budget`."""
    return "summer" if start.month in b.summer_months else "winter"


def ceiling(start: dt.date, b: Budget) -> float:
    return getattr(b, season(start, b))


# ---- what is left ----------------------------------------------------------------

RAIN_AHEAD_DAYS = 2             # the days whose forecast rain holds a night, and that `pace` counts on
DRY_SPELL = 1.2                 # Conservative counts on this many times the usual evaporation


@dataclass(frozen=True)
class Money:
    start: dt.date
    days_left: int
    ceiling: float
    effective: float            # ceiling less margin
    house_m3: float             # someone else's watering in it (D-66)
    estimated_by: tuple[str, ...]   # what makes it an estimate: 'house' (its usual month), 'flow' (some litres)
    irrigation_m3: float
    spent: float | None         # this month; None: the bill needs a lost price (F-061)
    spent_12: float | None      # this month + the 11 closed before it
    cap: float                  # what irrigation may cost in all this month
    limited_by: str             # 'month' | '12_months' | 'yolo'
    allowance_l: float          # litres still affordable: the one pool, every zone (F-202); inf: any amount
    outside_m3: float = 0.0     # what someone else watered: counted in no figure of the money
    estimated_12: bool = False  # any of the 12 months is an estimate

    @property
    def estimated(self) -> bool:
        return bool(self.estimated_by)

    @property
    def yolo(self) -> bool:
        return self.limited_by == "yolo"

    @property
    def left(self) -> float | None:
        """What is left of the cap; None with care No limit (there is none), or when what was spent isn't known."""
        return None if self.yolo or self.spent is None else max(self.cap - self.spent, 0.0)

    @property
    def unlimited(self) -> bool:
        """The money sets no limit: care No limit, or a tariff and a budget under which it pays any amount (F-061)."""
        return math.isinf(self.allowance_l)


def money(settings: Settings, today: dt.date, use: MonthUse, closed: list[ClosedMonth], *, care: Care) -> Money:
    b, t = settings.budget, settings.tariff
    start, nxt = billing_month(today, b.reading_day)
    days_left = (nxt - today).days
    irrigation_m3 = sum(use.irrigation_l.values()) / 1000
    house, outside_m3 = house_m3(use, b), use.outside_l / 1000
    by = (*(("house",) if use.metered_total_m3 is None else ()), *(("flow",) if use.estimated else ()))
    spent = tariff.extra(house + irrigation_m3, irrigation_m3, t)
    previous = sorted((m for m in closed if m.start < start), key=lambda m: m.start)[-11:]
    costs = [m.priced(t) for m in previous]
    spent_12 = tariff.total((spent, *costs))
    estimated_12 = bool(by) or any(m.estimated and cost != 0 for m, cost in zip(previous, costs, strict=True))
    ceil_ = ceiling(start, b)
    effective = ceil_ * (1 - b.margin)
    room_12 = b.year * (1 - b.margin) - sum(c or 0.0 for c in costs)          # one not known holds nothing back
    if care is Care.YOLO:
        return Money(start, days_left, ceil_, effective, house, by, irrigation_m3, spent, spent_12,
                     math.inf, "yolo", math.inf, outside_m3, estimated_12)
    cap, limited_by = (effective, "month") if effective <= room_12 else (max(room_12, 0.0), "12_months")
    allowance_l = tariff.m3_affordable(house, irrigation_m3, cap, t) * 1000
    return Money(start, days_left, ceil_, effective, house, by, irrigation_m3, spent, spent_12,
                 cap, limited_by, allowance_l, outside_m3, estimated_12)


# ---- backing off -------------------------------------------------------------------

@dataclass(frozen=True)
class Pace:
    affordable: float           # waterings of every zone together the pool still pays (inf: no limit)
    asked: int                  # waterings the rest of the month asks for
    threshold: float            # tonight's due mark, mm (inf: no money)
    stretched: bool


def normal_dose_mm(zone: Zone) -> float:
    return min(zone.dose_max_mm, max(zone.dose_min_mm, zone.due_mm))


def pace(zone: Zone, deficit: float, *, b: Budget, care: Care, month: int, days_left: int,
         left_l: float, forecast_rain_mm: float = 0.0, forecast_days: int = RAIN_AHEAD_DAYS, rest_nights: int = 1,
         joint_l: float | None = None) -> Pace:
    """Compare what the rest of the month asks with what the money pays and,
    if short, raise tonight's due mark so the affordable waterings spread
    evenly over the days left (never past the floor). A zone waters at most once every rest nights + 1.
    `left_l`: the pool; `joint_l`: one proper watering of every zone not paused (F-202: pacing compares the
    pool with all zones' waterings together). Without it, this zone's own watering."""
    dose_mm = normal_dose_mm(zone)
    dose_l = joint_l if joint_l is not None else dose_mm * zone.area_m2
    affordable = math.inf if math.isinf(left_l) or dose_l <= 0 else math.floor(left_l / dose_l)
    loss = zone.kc * b.et0_normal[month - 1] * (DRY_SPELL if care is Care.STRICT else 1.0)
    rain = 0.0
    if care is not Care.STRICT:
        rain = forecast_rain_mm
        if care is Care.RELAXED and b.rain_normal:
            rain += b.rain_normal[month - 1] / 30 * max(days_left - forecast_days, 0)
    need = deficit + loss * days_left - rain - zone.due_mm
    asked = min(math.ceil(need / dose_mm), math.ceil(days_left / (rest_nights + 1))) if need > 0 else 0
    if care in (Care.NO_BRAKES, Care.YOLO) or affordable >= asked:
        return Pace(affordable, asked, zone.due_mm, False)
    if affordable == 0:
        if joint_l is not None and left_l >= dose_mm * zone.area_m2:     # the pool pays this zone, not all
            return Pace(0, asked, round(max(b.floor_mm, zone.due_mm), 1), True)
        return Pace(0, asked, math.inf, True)
    more = loss * (days_left / affordable - days_left / asked)
    threshold = min(max(zone.due_mm + more, zone.due_mm), max(b.floor_mm, zone.due_mm))
    return Pace(affordable, asked, round(threshold, 1), threshold > zone.due_mm)


# ---- 'extreme' -------------------------------------------------------------------------

@dataclass(frozen=True)
class ExtremeState:
    on: bool = False
    run: int = 0                # days in a row past the mark (while off) or under it (while on)
    since: dt.date | None = None    # the day it turned on, while on: its suggestion's spell (F-066, D-58)


def extreme_day(state: ExtremeState, deficit: float, ex: Extreme, today: dt.date | None = None) -> ExtremeState:
    """Once a day: on after `days_in` days at or over `mm`, off after `days_out` below."""
    over = deficit >= ex.mm
    if not state.on:
        run = state.run + 1 if over else 0
        return ExtremeState(True, 0, today) if run >= ex.days_in else ExtremeState(False, run)
    run = state.run + 1 if not over else 0
    return ExtremeState(False, 0) if run >= ex.days_out else ExtremeState(True, run, state.since)
