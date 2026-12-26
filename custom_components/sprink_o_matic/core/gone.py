"""The month's money is gone: a notification (F-230, D-38, D-46, D-60).

Checked at a window's start. It says so when the money left this billing month no longer pays one proper
watering (its normal dose) of the zone that is cheapest to water, or the month's spending has reached its
ceiling; while a zone is due tonight or will be before the month ends at the month's normal evaporation; and
while at least 2 nights of the billing month remain after tonight. At most twice a billing month, the second
only after money was added since the first (Q-83; writer's default: a forced night's extra past the budget, or
a higher ceiling). There is no guard against spending the month early (Q-81): this notice and Force full are
the answer. It is an event on the bus (F-212, D-51), which the shipped blueprint or the owner's own automation
sends; never the built-in safety message (D-52)."""
from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass

from .budget import Money, normal_dose_mm
from .messages import Join, Message, about, cents, mm, money
from .model import Care, Mode, Settings

MAX_A_MONTH = 2             # Q-83: "allow twice a month"
NIGHTS_AFTER = 2            # at least this many nights of the billing month after tonight; quiet in the last ones
ADDED_EPS = 0.005           # less than this added (a cent of cap, or a litre's fraction) is nothing added


@dataclass(frozen=True)
class ZoneEnd:
    """One zone in the notice: its dryness now, its due mark, and how dry it would be at the month's end
    without water, at the month's normal evaporation."""

    zone: str
    dryness_mm: float
    due_mm: float
    month_end_mm: float


@dataclass(frozen=True)
class Gone:
    """This billing month's notices: how many were sent, and the money when the last went (so a second waits
    for money added). `at`: when the first went, the summary's `budget_gone_at`. The last notice's figures
    stay for the event."""

    month: dt.date | None = None        # the billing month's first day
    sent: int = 0
    at: dt.datetime | None = None
    cap: float = 0.0                    # the month's cap when the last went
    extra_l: float = 0.0                # the month's litres past the budget (F-233) when the last went: litres,
                                        # since their cost rises with any later watering (the tariff's steps)
    spent: float | None = 0.0           # None: not known, a price of the tariff is lost (F-061)
    estimated: bool = True              # it is worked out, in part at least (`Money.estimated`)
    days_left: int = 0
    zones: tuple[ZoneEnd, ...] = ()
    # D-62: the money seen gone at the last window's start, whatever the notices: the repair stands while it is
    now: bool = False
    now_spent: float | None = 0.0
    now_estimated: bool = True
    now_cap: float = 0.0

    def this_month(self, start: dt.date) -> Gone:
        return self if self.month == start else Gone(month=start)


def _proper_l(settings: Settings, zones: list[str]) -> float | None:
    """Litres of the cheapest proper watering: the smallest normal dose x area among `zones`."""
    sizes = [normal_dose_mm(z) * z.area_m2 for z in settings.zones if z.key in zones and z.area_m2]
    return min(sizes) if sizes else None


def money_gone(settings: Settings, m: Money, zones: list[str]) -> bool:
    """The money left doesn't pay the cheapest zone's proper watering. The spending alone doesn't say it: at its
    cap, what comes next may still be free (F-061)."""
    proper = _proper_l(settings, zones)
    if proper is not None:
        return m.allowance_l < proper
    return (m.spent is None or m.spent >= m.cap) and not m.unlimited


def ends(settings: Settings, dryness: dict[str, float | None], zones: list[str], month: int,
         days_left: int) -> tuple[ZoneEnd, ...]:
    """Each zone's dryness now and at the month's end without water, at the month's normal evaporation."""
    et0 = settings.budget.et0_normal[month - 1]
    out = []
    for z in settings.zones:
        if z.key in zones and (d := dryness.get(z.key)) is not None:
            out.append(ZoneEnd(z.key, round(d, 1), z.due_mm, round(d + z.kc * et0 * days_left, 1)))
    return tuple(out)


def check(settings: Settings, gone: Gone, *, night: dt.date, at: dt.datetime | None, mode: Mode, care: Care, m: Money,
          dryness: dict[str, float | None], paused: frozenset[str], extra_l: float, forced: bool) -> Gone:
    """At a window's start: this month's notices, one more when tonight sends one. Nothing in Off (nothing
    is watered, nor spent), on a forced night (money was just added), with the setting off, or in YOLO. `at`:
    the window's start, kept as when the month's money was first seen gone. Whether the money is gone now is
    kept apart, notices or not, for the repair (D-62): not in Off or YOLO, nor on a forced night."""
    g = _seen(settings, gone.this_month(m.start), mode=mode, care=care, m=m, paused=paused, forced=forced)
    if mode is Mode.OFF or forced or care is Care.YOLO or not settings.budget.notify_gone:
        return g
    if g.sent >= MAX_A_MONTH or m.days_left - 1 < NIGHTS_AFTER:
        return g
    if g.sent and not (extra_l > g.extra_l + ADDED_EPS or m.cap > g.cap + ADDED_EPS):
        return g                                        # the second only after money was added since the first
    zones = [z.key for z in settings.zones if z.key not in paused and z.area_m2]
    if not money_gone(settings, m, zones):
        return g
    zs = ends(settings, dryness, zones, night.month, m.days_left)
    if not any(z.month_end_mm >= z.due_mm for z in zs):
        return g                                        # nothing is due, nor will be this month: quiet
    return dataclasses.replace(g, sent=g.sent + 1, at=g.at or at, cap=m.cap, extra_l=extra_l, spent=m.spent,
                               estimated=m.estimated, days_left=m.days_left, zones=zs)


def _seen(settings: Settings, g: Gone, *, mode: Mode, care: Care, m: Money, paused: frozenset[str],
          forced: bool) -> Gone:
    if forced:
        return g                                # a forced night says nothing new of the month's money: kept
    zones = [z.key for z in settings.zones if z.key not in paused and z.area_m2]
    now = mode is not Mode.OFF and care is not Care.YOLO and money_gone(settings, m, zones)
    return dataclasses.replace(g, now=now, now_spent=m.spent if now else 0.0, now_cap=m.cap if now else 0.0,
                               now_estimated=m.estimated)


def message(g: Gone, names: dict[str, str]) -> Message:
    """What the notice says (proposed wording, a writer's default)."""
    return Message("notify.budget_gone", {
        "spent": money(g.spent), "estimated": about(g.estimated, g.spent), "cap": money(g.cap), "days": g.days_left,
        "zones": Join(tuple(Message("notify.budget_gone.zone", {
            "zone": names.get(z.zone, z.zone), "dryness": mm(z.dryness_mm), "due": mm(z.due_mm),
            "month_end": mm(z.month_end_mm)}) for z in g.zones), "joiner")})


def data(g: Gone, url: str) -> dict:
    """The event's data: JSON-ready, the zones by key. `url`: the panel's Force full page, for a button."""
    return {"spent": cents(g.spent), "cap": round(g.cap, 2), "days_left": g.days_left, "sent": g.sent,
            "zones": {z.zone: {"dryness_mm": z.dryness_mm, "due_mm": z.due_mm, "month_end_mm": z.month_end_mm}
                      for z in g.zones},
            "url": url}
