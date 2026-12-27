"""What happened this billing month: the summary notification (F-234, D-60).

At the month's end, or also at its middle (`notices.summary`): the waterings, the money against the month's
budget, how much of the need was covered (F-228) and anything unusual: the nights stopped, the alerts, the money
gone. It is an event on the bus (F-212, D-51), which the shipped blueprint or the owner's own automation sends;
never the built-in safety message (D-52).

The waterings and the money come from the booked runs; in a dry run, from the replay the coverage comes from
(F-228: what Live would have watered), so the two agree. What nothing else keeps for a whole month is counted in a
`Tally` as it happens, one for the month under way and one for the month that ended, until its summary goes."""
from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass, field

from . import budget
from .budget import ClosedMonth, Run
from .events import STOP_ALERTS, Event, normal_end
from .gone import Gone
from .messages import EN, Join, Message, Past, about, cents, money
from .model import Care, Settings

AT = dt.time(9, 0)          # sent at this local time: the month's last night is over, and nobody is asleep
MID, END = "mid", "end"


@dataclass(frozen=True)
class Tally:
    """A billing month's counts, from `since` on (the month's first day, or later when installed inside it)."""

    month: dt.date
    since: dt.date
    stopped: dict[str, int] = field(default_factory=dict)   # nights stopped before their normal end, by reason
    alerts: dict[str, int] = field(default_factory=dict)    # times each alert turned on, by its key
    pct: int | None = None          # the need covered, to the month's end, as last worked out (F-228)
    paper: tuple[Run, ...] | None = None    # a dry run's: the waterings `pct` was worked out from, to the month's end
    gone_at: dt.date | None = None  # the month's money was first seen gone (F-230)
    mid_used: bool = False          # the middle's moment has passed, sent or not


@dataclass(frozen=True)
class Tallies:
    now: Tally | None = None
    ended: Tally | None = None      # the month before, until its moment

    def of(self, month: dt.date) -> str | None:
        return next((n for n in ("now", "ended") if (t := getattr(self, n)) is not None and t.month == month), None)

    def change(self, month: dt.date, **changes) -> Tallies:
        """The tally of the billing month that begins on `month`, changed; another month's is nobody's."""
        name = self.of(month)
        return self if name is None else dataclasses.replace(
            self, **{name: dataclasses.replace(getattr(self, name), **changes)})


def _more(counts: dict[str, int], key: str) -> dict[str, int]:
    return {**counts, key: counts.get(key, 0) + 1}


# ---- counting ------------------------------------------------------------------------------------

def turn(t: Tallies, today: dt.date, reading_day: int) -> Tallies:
    """The tally of today's billing month, begun when there is none; the month before waits for its summary."""
    start, _ = budget.billing_month(today, reading_day)
    if t.now is None:
        return Tallies(Tally(start, today))
    if t.now.month == start:
        return t
    return Tallies(Tally(start, start), t.now)


def night(t: Tallies, day: dt.date, stopped: str | None, reading_day: int) -> Tallies:
    """The night of `day` is over: counted when it stopped before a normal end."""
    month, _ = budget.billing_month(day, reading_day)
    if normal_end(stopped) or (name := t.of(month)) is None:
        return t
    return t.change(month, stopped=_more(getattr(t, name).stopped, stopped))


def alert(t: Tallies, events: list[Event]) -> Tallies:
    """The alerts that turned on; a stopped night's own is counted as the night."""
    for e in events:
        if e.type == "alert_on" and t.now is not None and e.data["key"] not in STOP_ALERTS:
            t = dataclasses.replace(t, now=dataclasses.replace(t.now, alerts=_more(t.now.alerts, e.data["key"])))
    return t


def money_gone(t: Tallies, g: Gone, now: dt.datetime) -> Tallies:
    """The day the month's money was first seen gone, with F-230's notices off too; `now` is local. Kept here:
    the next month's first night clears it there."""
    if g.month is None or not (g.at or g.now) or (name := t.of(g.month)) is None or getattr(t, name).gone_at:
        return t
    return t.change(g.month, gone_at=(g.at.astimezone(now.tzinfo) if g.at else now).date())


def middle(month: dt.date, reading_day: int) -> dt.date:
    """The billing month's middle day: the 16th of a calendar month of 30 or 31 days, the 15th of February."""
    _, end = budget.billing_month(month, reading_day)
    return month + (end - month) // 2


def due(t: Tallies, now: dt.datetime, reading_day: int) -> str | None:
    """The summary whose moment has come and wasn't used. The caller uses it up whatever the setting, so turning
    it on later sends nothing from before. One missed while Home Assistant was off goes when it is back."""
    def come(day: dt.date) -> bool:
        return now >= dt.datetime.combine(day, AT, now.tzinfo)
    if t.now is None:
        return None
    if t.ended is not None and come(t.now.month):
        return END
    mid = middle(t.now.month, reading_day)
    return MID if not t.now.mid_used and come(mid) else None


def used(t: Tallies, which: str) -> Tallies:
    return dataclasses.replace(t, ended=None) if which == END else t.change(t.now.month, mid_used=True)


def wanted(which: str, choice: str, t: Tallies, reading_day: int) -> bool:
    """The setting asks for it. No middle summary in a month begun past its middle: it would be a few days'."""
    if which == END:
        return choice != "off"
    return choice == "mid_and_month_end" and t.now.since <= middle(t.now.month, reading_day)


# ---- the summary ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class ZoneUse:
    zone: str
    nights: int
    litres: float
    estimated: bool = False     # some of them, by an estimated flow


@dataclass(frozen=True)
class Recap:
    which: str
    first: dt.date
    last: dt.date
    tally: Tally
    zones: tuple[ZoneUse, ...]
    on_paper: bool              # a dry run's month: what Live would have watered and cost
    spent: float | None         # None: a price it needs is lost (F-061), or `replayed` is False
    cap: float | None           # None: no limit (YOLO)
    extra: float | None         # forced past the month's money (F-233); None: a price it needs is lost
    replayed: bool = True       # False: a dry run's month that couldn't be, so it has no figures
    estimated: bool = False     # the money, as `Money.estimated`
    outside_l: float = 0.0      # what someone else watered (F-213, D-66): in no other figure
    outside_estimated: bool = False
    tank_left_out: bool = False     # its coverage is worked out, and by a replay without the tank (F-228)

    @property
    def empty(self) -> bool:
        """Nothing watered, stopped or raised: with the mode Off too, there is nothing to say."""
        return not (self.zones or self.outside_l or self.tally.stopped or self.tally.alerts)


def build(settings: Settings, which: str, t: Tallies, today: dt.date, *, runs: tuple[Run, ...],
          closed: tuple[ClosedMonth, ...], metered_m3: float | None, care: Care) -> Recap:
    """The month so far (MID, up to yesterday's last night and this morning) or the month that ended (END).
    `metered_m3`: the month under way's, by the supply's meter; the month that ended has its own in `closed`.
    With the coverage known, the month is on paper when the coverage is, and takes its waterings. Unknown, a month
    of paper nights alone has no figures: added up they say too much, as a dry run never lowers the dryness.
    Someone else's water (D-66) is told apart: not ours, nor paid; the bill's blocks count it as the house's."""
    tally = t.ended if which == END else t.now
    start, end = budget.billing_month(tally.month, settings.budget.reading_day)
    last = end - dt.timedelta(days=1) if which == END else today
    if which == END:
        metered_m3 = next((c.metered_m3 for c in closed if c.start == start), None)
    month = [r for r in runs if start <= r.when.date() < end and r.litres]
    ours = [r for r in month if not r.outside]
    theirs = [dataclasses.replace(r, extra_l=0.0) for r in month if r.outside]
    real = [r for r in ours if r.real]
    on_paper = tally.paper is not None if tally.pct is not None else bool(ours) and not real
    mine = [r for r in tally.paper or () if which == END or r.when < dt.datetime.combine(today, AT, r.when.tzinfo)] \
        if on_paper else real
    zones = tuple(ZoneUse(z.key, len({r.watering_night for r in got}), sum(r.litres for r in got),
                          any(r.estimated for r in got))
                  for z in settings.zones if (got := [r for r in mine if r.zone == z.key]))
    use = budget.month_use(list(runs), start, end, metered_m3)
    if on_paper:                                        # the paper water on top of the house's month, not in its meter
        house = budget.house_m3(use, settings.budget)
        use = budget.month_use(mine, start, end, house + sum(r.litres for r in mine) / 1000)
    m = budget.money(settings, last, use, list(closed), care=care)
    first = start if any(r.when.date() < tally.since for r in (*month, *mine)) else max(start, tally.since)
    replayed = not on_paper or tally.paper is not None
    return Recap(which, first, last, tally, zones, on_paper, m.spent if replayed else None,
                 None if m.yolo else m.cap, budget.extra([*mine, *theirs], start, end, settings)[0], replayed,
                 m.estimated, sum(r.litres for r in theirs), any(r.estimated for r in theirs),
                 tally.pct is not None and (on_paper or which == MID)
                 and settings.has_tank and not settings.tank_refills)


def _day(d: dt.date) -> Message:
    return Message("recap.day", {"day": d.day, "month": Message(f"month.{d.month}")})


def _named(t: Tally) -> tuple[dict[str, str], dict[str, str]]:
    """The message that names each stop and each alert the month counted."""
    return {k: f"stop.{k}" for k in t.stopped}, {k: f"recap.{k}" for k in t.alerts}


def unnamed(t: Tally) -> list[str]:
    """The counted stops and alerts this version has no name for: one counted by a newer release, before going back."""
    return [k for names in _named(t) for k, name in names.items() if name not in EN]


def _counted(key: str, name: str, n: int) -> Message | Join | str:
    """`key`, by its `name`; one without a name by the key's own words, for it must not cost the whole summary."""
    said = Message(name) if name in EN else key.rpartition(".")[2].replace("_", " ")
    return Join((said, f" ({n})"), "nothing") if n > 1 else said


def _used(r: Recap, names: dict[str, str], paper: str) -> list[Message]:
    """The waterings and the money."""
    zones = Join(tuple(
        Message("recap.zone_once" if z.nights == 1 else "recap.zone",
                {"zone": names.get(z.zone, z.zone), "nights": z.nights, "litres": f"{z.litres:.0f}",
                 "estimated": about(z.estimated)}) for z in r.zones))
    estimated = about(r.estimated, r.spent)
    return [Message(f"recap.watered{paper}", {"zones": zones}) if r.zones
            else Message("recap.none_ours" if r.outside_l else "recap.none"),
            Message("recap.cost_unknown") if r.spent is None
            else Message(f"recap.cost{paper}", {"spent": money(r.spent), "cap": money(r.cap), "estimated": estimated})
            if r.cap is not None
            else Message(f"recap.cost_yolo{paper}", {"spent": money(r.spent), "estimated": estimated})]


def message(r: Recap, names: dict[str, str]) -> Join:
    """The summary in a few plain sentences."""
    t, paper = r.tally, "_paper" if r.on_paper else ""
    stops, alerts = _named(t)
    out = [Message(f"recap.{r.which}", {"first": _day(r.first), "last": _day(r.last)})]
    if not r.replayed:
        out.append(Message("recap.paper_unknown"))
    else:
        out += _used(r, names, paper)
    if r.outside_l:
        out.append(Message("recap.outside", {"litres": f"{r.outside_l:.0f}",
                                             "estimated": about(r.outside_estimated)}))
    if r.extra or r.extra is None and r.spent is not None:      # with neither known, the cost has said why
        out.append(Message("recap.extra", {"extra": money(r.extra), "estimated": about(r.estimated, r.extra)}))
    if t.pct is not None:
        out.append(Message(f"recap.covered_{r.which}", {"pct": min(t.pct, 100)}))
    if r.tank_left_out:
        out.append(Message("need.tank_left_out"))
    if t.gone_at:
        out.append(Message("recap.gone", {"day": _day(t.gone_at)}))
    if t.stopped:
        out.append(Past(Message("recap.stopped", {"reasons": Join(tuple(
            _counted(k, stops[k], n) for k, n in t.stopped.items()))})))
    if t.alerts:
        out.append(Message("recap.alerts", {"alerts": Join(tuple(
            _counted(k, alerts[k], n) for k, n in t.alerts.items()))}))
    if not (t.gone_at or t.stopped or t.alerts):
        out.append(Message("recap.calm"))
    return Join(tuple(out), "space")


def event(r: Recap, names: dict[str, str]) -> Event:
    """`summary` on the bus. `on_paper` rather than `dry_run`: that word is a night's own mode in the others."""
    t = r.tally
    return Event("summary", {
        "period": r.which, "start": r.first.isoformat(), "end": r.last.isoformat(), "on_paper": r.on_paper,
        "zones": {z.zone: {"nights": z.nights, "litres": round(z.litres, 1)} for z in r.zones},
        "outside_l": round(r.outside_l, 1),
        "spent": cents(r.spent), "cap": cents(r.cap), "extra": cents(r.extra),
        "coverage_pct": t.pct, "budget_gone_on": t.gone_at and t.gone_at.isoformat(),
        "nights_stopped": dict(t.stopped), "alerts": dict(t.alerts)}, message(r, names))
