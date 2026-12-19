"""Money: the billing month, ceilings, shares, backing off, 'extreme'.

All money is irrigation's extra on the water bill (tariff.extra). Every
ceiling is planned to (1 - margin) of its value. YOLO lifts every money
limit and nothing else.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

from . import tariff
from .model import Budget, Care, Extreme, Settings, Zone

LAST_WEEK_DAYS = 7


# ---- the ledger ----------------------------------------------------------------

@dataclass(frozen=True)
class Run:
    """One valve run, booked when the valve closes (or on paper in a dry run)."""

    when: dt.datetime           # start
    zone: str
    minutes: float
    litres: float | None        # None: flow unknown when it ran
    source: str                 # 'auto' | 'manual' | 'program' | 'dry_run'
    estimated: bool = False     # litres from an estimated flow
    night: dt.date | None = None    # the watering night it belongs to (F-220); None: booked before 2027
    extra_l: float = 0.0            # a forced night's litres past its budget (F-233): extra, kept apart (D-49)

    @property
    def real(self) -> bool:
        return self.source != "dry_run"

    @property
    def watering_night(self) -> dt.date:
        """The night it counts for: the one it was booked to, else (an older run) its start's date."""
        return self.night if self.night is not None else self.when.date()


@dataclass(frozen=True)
class ClosedMonth:
    start: dt.date
    total_m3: float
    irrigation_m3: float
    cost: float                 # irrigation's extra that month
    estimated: bool = False     # the house's m3 was not metered


@dataclass(frozen=True)
class MonthUse:
    """What the current billing month has seen so far."""

    irrigation_l: dict[str, float] = field(default_factory=dict)  # real runs per zone
    metered_total_m3: float | None = None    # mains meter since the month started; None = no meter
    estimated: bool = False                  # some litres come from an estimated flow


def month_use(runs: list[Run], start: dt.date, end: dt.date, metered_total_m3: float | None = None) -> MonthUse:
    """The month's normal irrigation: what is booked as extra (D-49) is left out, so it never counts against
    the month's limit or the 12-month ceiling."""
    used: dict[str, float] = {}
    estimated = False
    for r in runs:
        if r.real and r.litres and start <= r.when.date() < end:
            used[r.zone] = used.get(r.zone, 0.0) + r.litres - r.extra_l
            estimated |= r.estimated
    return MonthUse(used, metered_total_m3, estimated)


def booking_cost(before: list[Run] | tuple[Run, ...], run: Run, settings: Settings) -> float:
    """What `run` added to its billing month's bill, after the runs `before` it: the house at its
    planned month, by the tariff. A dry run, or one without litres, adds nothing."""
    if not run.real or not run.litres:
        return 0.0
    start, end = billing_month(run.when.date(), settings.budget.reading_day)
    m3 = sum(month_use(list(before), start, end).irrigation_l.values()) / 1000
    return tariff.added(settings.budget.expected_house_m3, m3, run.litres, settings.tariff)


def extra(runs: list[Run] | tuple[Run, ...], start: dt.date, end: dt.date, settings: Settings
          ) -> tuple[float, float]:
    """(cost, litres) of the month's extra (D-49, F-233): the litres past a forced night's budget, priced on
    top of the month's normal irrigation (the house at its planned month), so they pay the higher steps."""
    litres = sum(r.extra_l for r in runs if r.real and r.litres and start <= r.when.date() < end)
    if not litres:
        return 0.0, 0.0
    m3 = sum(month_use(list(runs), start, end).irrigation_l.values()) / 1000
    return tariff.added(settings.budget.expected_house_m3, m3, litres, settings.tariff), litres


def extra_months(runs: list[Run] | tuple[Run, ...], today: dt.date, settings: Settings, months: int = 12
                 ) -> list[tuple[dt.date, float, float]]:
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


def ceiling(start: dt.date, b: Budget) -> float:
    return b.summer if start.month in b.summer_months else b.winter


# ---- what is left ----------------------------------------------------------------

@dataclass(frozen=True)
class Money:
    start: dt.date
    days_left: int
    ceiling: float
    effective: float            # ceiling less margin
    house_m3: float
    estimated: bool             # the house's m3 or some litres are estimated
    irrigation_m3: float
    spent: float                # this month
    spent_12: float             # this month + the 11 closed before it
    cap: float                  # what irrigation may cost in all this month
    limited_by: str             # 'month' | '12_months' | 'yolo'
    allowance_l: float          # litres still affordable, both zones
    shares: dict[str, float]
    zone_left_l: dict[str, float]

    @property
    def yolo(self) -> bool:
        return self.limited_by == "yolo"


def shares(settings: Settings, *, extreme_on: bool, paused: frozenset[str]) -> dict[str, float]:
    raw = {z.key: 0.0 if z.key in paused
           else (z.share_extreme if extreme_on and z.share_extreme is not None else z.share)
           for z in settings.zones}
    total = sum(raw.values())
    return {k: (v / total if total else 0.0) for k, v in raw.items()}


def money(settings: Settings, today: dt.date, use: MonthUse, closed: list[ClosedMonth], *,
          care: Care, extreme_on: bool = False, paused: frozenset[str] = frozenset()) -> Money:
    b, t = settings.budget, settings.tariff
    start, nxt = billing_month(today, b.reading_day)
    days_left = (nxt - today).days
    irrigation_m3 = sum(use.irrigation_l.values()) / 1000
    if settings.mains_meter and use.metered_total_m3 is not None:
        actual = max(use.metered_total_m3 - irrigation_m3, 0.0)
        # plan against at least the house's usual month: early in the month
        # the meter has seen only part of it
        house, estimated = max(actual, b.expected_house_m3), False
    else:
        actual = house = b.expected_house_m3
        estimated = True
    estimated |= use.estimated
    spent = tariff.extra(actual + irrigation_m3, irrigation_m3, t)
    previous = sorted((m for m in closed if m.start < start), key=lambda m: m.start)[-11:]
    spent_12 = spent + sum(m.cost for m in previous)
    ceil_ = ceiling(start, b)
    effective = ceil_ * (1 - b.margin)
    room_12 = b.year * (1 - b.margin) - (spent_12 - spent)
    sh = shares(settings, extreme_on=extreme_on, paused=paused)
    if care is Care.YOLO:
        return Money(start, days_left, ceil_, effective, house, estimated, irrigation_m3, spent, spent_12,
                     math.inf, "yolo", math.inf, sh, {z.key: math.inf for z in settings.zones})
    cap, limited_by = (effective, "month") if effective <= room_12 else (max(room_12, 0.0), "12_months")
    allowance_l = tariff.m3_affordable(house, irrigation_m3, cap, t) * 1000
    whole_l = irrigation_m3 * 1000 + allowance_l
    left = {k: max(sh[k] * whole_l - use.irrigation_l.get(k, 0.0), 0.0) for k in sh}
    if days_left <= LAST_WEEK_DAYS:
        # the last week: what the others left, the first zone may use
        first = next((z.key for z in settings.zones if sh[z.key] > 0), None)
        if first:
            left[first] += sum(v for k, v in left.items() if k != first and sh[k] > 0)
    left = {k: min(v, allowance_l) for k, v in left.items()}
    return Money(start, days_left, ceil_, effective, house, estimated, irrigation_m3, spent, spent_12,
                 cap, limited_by, allowance_l, sh, left)


# ---- backing off -------------------------------------------------------------------

@dataclass(frozen=True)
class Pace:
    affordable: float           # waterings the zone's money still pays (inf in YOLO)
    asked: int                  # waterings the rest of the month asks for
    threshold: float            # tonight's due mark, mm (inf: no money)
    stretched: bool


def normal_dose_mm(zone: Zone) -> float:
    return min(zone.dose_max_mm, max(zone.dose_min_mm, zone.due_mm))


def pace(zone: Zone, deficit: float, *, b: Budget, care: Care, month: int, days_left: int,
         left_l: float, forecast_rain_mm: float = 0.0, forecast_days: int = 2, rest_nights: int = 1) -> Pace:
    """Compare what the rest of the month asks with what the money pays and,
    if short, raise tonight's due mark so the affordable waterings spread
    evenly over the days left (never past the floor). A zone waters at most once every rest nights + 1."""
    dose_mm = normal_dose_mm(zone)
    dose_l = dose_mm * zone.area_m2
    affordable = math.inf if math.isinf(left_l) or dose_l <= 0 else math.floor(left_l / dose_l)
    loss = zone.kc * b.et0_normal[month - 1] * (1.2 if care is Care.STRICT else 1.0)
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
        return Pace(0, asked, math.inf, True)
    more = loss * (days_left / affordable - days_left / asked)
    threshold = min(max(zone.due_mm + more, zone.due_mm), max(b.floor_mm, zone.due_mm))
    return Pace(affordable, asked, round(threshold, 1), threshold > zone.due_mm)


# ---- 'extreme' -------------------------------------------------------------------------

@dataclass(frozen=True)
class ExtremeState:
    on: bool = False
    run: int = 0                # days in a row past the mark (while off) or under it (while on)


def extreme_day(state: ExtremeState, deficit: float, ex: Extreme) -> ExtremeState:
    """Once a day: on after `days_in` days at or over `mm`, off after `days_out` below."""
    over = deficit >= ex.mm
    if not state.on:
        run = state.run + 1 if over else 0
        return ExtremeState(True, 0) if run >= ex.days_in else ExtremeState(False, run)
    run = state.run + 1 if not over else 0
    return ExtremeState(False, 0) if run >= ex.days_out else ExtremeState(True, run)
