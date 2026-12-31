"""Budget versus need (F-228, D-34, D-60, D-61): how much of the water the zones need the budget covers, and
the budgets that would meet all of it (the full budget) or a set part of it (the good budget).

**The need** is the integration's own rules with money off: the simulator (core/sim.py) with budget care No limit.
The due marks, the dose band, the holds, the rest nights, the window, the tank and the absolute maximum stay;
the controller's own limits are not counted. The care selected doesn't change it. **Covered** is what was
delivered and what the money left will pay, by the same rules with the money on and the care selected.

- **This billing month so far:** the need replayed on the recorded hours from the month's first day (from the
  dryness and the rest nights kept then, `state.MonthOpen`) until now, against the runs booked since.
- **This billing month projected:** the same replay to the month's end, against the runs booked plus what a
  second run waters from tonight on, with the money left. The days left are calm, with the month's normal ET0
  and its normal rain (`budget.rain_normal`, if set) spread over the hours; an hour the forecast reaches has
  the forecast's rain. Rain ahead never holds a night in it.
- **In a dry run** nothing is booked and the zones never get wetter, so its nights on paper add up to nothing
  real. Covered is then what Live would have watered: a second run too, but from the moment Dry run was chosen
  (`state.dry_from`), or from the month's record when the month was never Live.
- **A normal year:** each of the 12 billing months from this one, from the normals: kc x ET0 x days, less the
  normal rain, as litres; at most what the window, the tank and the absolute maximum let through. Covered: what
  each month's ceiling, less the margin, pays through the tariff; when the 12 months would cost more than the
  yearly ceiling, every month's money is cut in the same proportion. Without `rain_normal` it is an upper bound.
- **The budgets:** the cost of each normal month's need (or of `budget.good_pct` of its litres) on top of the
  house's usual month, through the tariff's steps; the dearest month of each season and the year's sum, each
  grossed up by the margin: figures to type in.
- **Limited by:** what cuts the month's coverage, ranked by the litres that lifting it alone would give
  back (`_gains`, `limits`).

A zone's covered water counts up to its own need, so one zone's plenty never hides another's shortfall.
Nothing here changes a setting. Pure: the caller hands in all it reads (`Ask`); a run takes seconds, so it
belongs off the event loop."""
from __future__ import annotations

import dataclasses
import datetime as dt
import math
from dataclasses import dataclass, field
from typing import Callable, Iterable

from . import budget, coverage, events, sim, tariff, water
from . import night as night_mod
from . import state as S
from .messages import Join, Message, cents, figure, money
from .model import Care, Mode, Settings, Supply, SupplyType, Window, WindowEnd
from .warn import Warn

HOUR = dt.timedelta(hours=1)
MISSING_MAX = 0.2           # more of the hours so far than this without a value: coverage unknown
CAUSE_NIGHTS = 14           # the last nights of the replay a cause is looked for in ...
CAUSE_MIN = 3               # ... on at least this many of them, and on more than half of those that owed water
CAUSES = ("window", "wind", "tank", "night_max")  # not money: each has a repair
LIMITS = ("budget", "year", "lost_price", "care", "lost_nights", "short_nights", *CAUSES, "missing_data")
CALM = sim.Minute(0.0, 0.0, False, 0.0)
NAMED_MIN = 0.01            # a limit that gives back less than this part of the need isn't named
NO_LIMIT = 1e9              # a budget or a maximum lifted
EPS = 1e-6


@dataclass(frozen=True)
class Ask:
    """All a run reads, gathered on the event loop."""

    settings: Settings
    state: S.State
    now: dt.datetime                                    # local, aware
    tz: dt.tzinfo
    sun: night_mod.SunTable
    hours: tuple[S.Hour, ...] | None = None             # recorded from the month's record on; None: the past
                                                        # rain isn't kept (no gauge), so no replay
    minute: Callable[[dt.datetime], sim.Minute] = lambda _t: CALM     # the recorded hours' weather
    forecast: tuple[tuple[dt.datetime, float | None, float | None], ...] = ()    # (hour, mm, probability %)
    raining_set: bool = False


@dataclass(frozen=True)
class Cover:
    """One horizon: litres per zone, the covered ones up to the zone's need."""

    need_l: dict[str, float]
    covered_l: dict[str, float]
    shortfall_mm: dict[str, float]
    shortfall_cost: float | None    # None: a price it needs is lost (F-061)

    @property
    def need(self) -> float:
        return sum(self.need_l.values())

    @property
    def covered(self) -> float:
        return sum(self.covered_l.values())

    @property
    def pct(self) -> int:
        """Whole percent, rounded down: 100 only when nothing is short. Nothing needed is covered."""
        return 100 if self.need <= EPS else math.floor(100 * self.covered / self.need + EPS)


@dataclass(frozen=True)
class Ceilings:
    """Budgets to type in. A season with no month is None, and so is one whose need costs a lost price (F-061)."""

    summer: float | None
    winter: float | None
    year: float | None

    def season(self, summer: bool) -> float | None:
        return self.summer if summer else self.winter


@dataclass(frozen=True)
class Limit:
    """Something that cuts the month's coverage: its key, of LIMITS, and the litres that lifting it alone
    would give back."""

    key: str
    litres: float


MISSING = (Limit("missing_data", 0.0),)             # the month is unknown


@dataclass(frozen=True)
class DayNeed:
    day: dt.date
    need_l: float
    covered_l: float


@dataclass(frozen=True)
class Need:
    as_of: dt.datetime
    month: dt.date                                      # the billing month's first day
    summer: bool                                        # it is one of the summer months
    year: Cover
    full: Ceilings
    good: Ceilings
    upper_bound: bool                                   # no normal rain set: the year's need is at most this
    since: dt.date | None = None                        # the month's record began that day (its first, usually)
    so_far: Cover | None = None
    projected: Cover | None = None
    problem: str | None = None                          # why the month is unknown: 'no_rain_history' |
                                                        # 'missing_hours'
    missing_hours: int = 0
    estimated: bool = True                              # normals, or estimated flows, are in the month
    on_paper: bool = False                              # a dry run: covered is what Live would have watered
    paper: tuple[budget.Run, ...] | None = None         # those waterings, to the month's end: one a zone and night
    limits: tuple[Limit, ...] = ()                      # what cuts the month's coverage, the most first (`limits`)
    care: Care = Care.NORMAL                            # the care the month was worked out with
    unlimited: bool = False                             # money sets no limit: it pays any amount, or care is No limit
    tank_left_out: bool = False                         # there is a tank, not counted in the month (S.replayed)
    days: tuple[DayNeed, ...] = field(default=())       # the month, day by day (diagnostics)

    @property
    def limited_by(self) -> tuple[str, ...]:
        return tuple(x.key for x in self.limits)


def cover(settings: Settings, need: dict[str, float], given: dict[str, float], house_m3: float) -> Cover:
    """`given` against `need`; the shortfall's cost comes on top of the covered water's."""
    zones = {z.key: z for z in settings.zones}
    need = {k: max(need.get(k, 0.0), 0.0) for k in zones}
    covered = {k: min(max(given.get(k, 0.0), 0.0), v) for k, v in need.items()}
    short = {k: v - covered[k] for k, v in need.items()}
    return Cover(need, covered, {k: v / zones[k].area_m2 if zones[k].area_m2 else 0.0 for k, v in short.items()},
                 tariff.added(house_m3, sum(covered.values()) / 1000, sum(short.values()), settings.tariff))


# ---- a normal year, and the budgets ---------------------------------------------------------------

def _months(settings: Settings, today: dt.date) -> list[tuple[dt.date, int]]:
    """The 12 billing months from this one: (first day, days)."""
    out, day = [], today
    for _ in range(12):
        start, end = budget.billing_month(day, settings.budget.reading_day)
        out.append((start, (end - start).days))
        day = end
    return out


def nights_read(settings: Settings, today: dt.date) -> list[dt.date]:
    """The nights whose window stands for each month's: its 15th. The caller's sun table must reach them."""
    return [dt.date(start.year, start.month, coverage.HOT_DAY) for start, _ in _months(settings, today)]


def normal_month(settings: Settings, month: int, days: int, window_min: float | None) -> dict[str, float]:
    """A normal month's need per zone, in litres, at most what can be delivered in it: what the window and the
    tank let through (coverage.check, on that month's average day) and the absolute maximum every night."""
    b = settings.budget
    et0, rain = b.et0_normal[month - 1], (b.rain_normal[month - 1] if b.rain_normal else 0.0)
    need = {z.key: max(z.kc * et0 * days - rain, 0.0) * z.area_m2 for z in settings.zones}
    most = settings.night_max_l * days
    flat = dataclasses.replace(settings, budget=dataclasses.replace(b, et0_normal=(et0,) * 12))
    if window_min is not None and et0 > 0 and (c := coverage.check(flat, window_min)) is not None and c.causes:
        let = min(c.window_pct, c.window_pct if c.tank_pct is None else c.tank_pct)      # not the whole percent shown
        most = min(most, let / 100 * sum(z.kc * et0 * days * z.area_m2 for z in settings.zones))
    total = sum(need.values())
    return need if total <= most + EPS else {k: v * most / total for k, v in need.items()}


def _year(ask: Ask) -> tuple[Cover, Ceilings, Ceilings]:
    s, b, t = ask.settings, ask.settings.budget, ask.settings.tariff
    today, house = ask.now.date(), b.expected_house_m3
    months = []
    for (start, days), night in zip(_months(s, today), nights_read(s, today), strict=True):
        w = night_mod.window(night, s.window, ask.tz, ask.sun)
        months.append((start, normal_month(s, start.month, days, None if w.problem else w.minutes)))

    def pays(money_: float) -> float:
        return tariff.m3_affordable(house, 0.0, money_, t) * 1000
    # no money gets past a lost price, though the bill beyond it may be known (`whole_block_from`)
    reach = pays(NO_LIMIT) + 1                          # m3_affordable rounds down to whole litres

    def cost(litres: float) -> float | None:
        return tariff.added(house, 0.0, litres, t) if litres <= reach else None

    def ceilings(part: float) -> Ceilings:
        costs = [(start, cost(part * sum(need.values()))) for start, need in months]
        up = 1 - b.margin

        def gross(costs: list[float | None], add: Callable) -> float | None:      # up to the cent, so it pays for it
            return None if not costs or None in costs else math.ceil(add(costs) / up * 100 - EPS) / 100
        seasons = {on: [c for start, c in costs if (start.month in b.summer_months) is on] for on in (True, False)}
        return Ceilings(gross(seasons[True], max), gross(seasons[False], max), gross([c for _, c in costs], sum))

    def spends(start: dt.date, litres: float) -> float:
        most, all_of_it = budget.ceiling(start, b) * (1 - b.margin), cost(litres)
        if all_of_it is None:                           # past a lost price: what the water up to it costs
            all_of_it = cost(pays(most))
        return min(most, all_of_it)

    paid = [spends(start, sum(need.values())) for start, need in months]
    room = b.year * (1 - b.margin)
    cut = min(room / sum(paid), 1.0) if sum(paid) > 0 else 1.0
    need_l = {z.key: 0.0 for z in s.zones}
    given, short_costs = dict(need_l), []
    for (_, need), money_ in zip(months, paid, strict=True):
        total = sum(need.values())
        litres = min(pays(money_ * cut), total)
        if litres > total - 1:                          # m3_affordable rounds down to whole litres
            litres = total
        for k, v in need.items():
            need_l[k] += v
            given[k] += v * litres / total if total else 0.0
        short_costs.append(tariff.added(house, litres / 1000, total - litres, t))
    return (dataclasses.replace(cover(s, need_l, given, house), shortfall_cost=cents(tariff.total(short_costs))),
            ceilings(1.0), ceilings(b.good_pct / 100))


# ---- the month: the replay with money off, and the days left with it on ---------------------------------

def _this_hour(now: dt.datetime) -> dt.datetime:
    return now.astimezone(dt.UTC).replace(minute=0, second=0, microsecond=0)


def _to_come(ask: Ask, end: dt.datetime) -> list[S.Hour]:
    """The hours from this one to `end`: no reading, so the balance takes the month's normal ET0 (F-003); the
    forecast's rain, weighted by its probability, or the normal rain spread evenly."""
    b = ask.settings.budget
    ahead = {t.astimezone(dt.UTC): (mm or 0.0) * (100.0 if p is None else p) / 100 for t, mm, p in ask.forecast}
    out, h = [], _this_hour(ask.now)
    while h < end:
        day = h.astimezone(ask.tz).date()
        month_days = ((day.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - day.replace(day=1)).days
        normal = b.rain_normal[day.month - 1] / month_days / 24 if b.rain_normal else 0.0
        out.append(S.Hour(h, rain_mm=ahead.get(h, normal)))
        h += HOUR
    return out


def opened(state: S.State, today: dt.date, reading_day: int) -> S.MonthOpen:
    """The month's record; without one (just updated), it begins now."""
    o = state.opened
    if o is not None and o.day >= budget.billing_month(today, reading_day)[0]:
        return o
    return S.MonthOpen(today, state.deficits, state.last_hour, state.memory)


def first_hour(state: S.State, now: dt.datetime, reading_day: int) -> dt.datetime:
    """The first hour a replay needs recorded: the one after the month's record."""
    o = opened(state, now.date(), reading_day)
    return o.last_hour + HOUR if o.last_hour is not None else _this_hour(now)


def _began(rec: S.MonthOpen, tz: dt.tzinfo) -> dt.datetime:
    """The moment the record holds: its day's midnight; on the day of an install or an update, the end of the
    last hour in its balance; the very moment Dry run was chosen. What came before is in its dryness already."""
    if rec.at is not None:
        return rec.at.astimezone(tz)
    midnight = dt.datetime.combine(rec.day, dt.time(), tz)
    return midnight if rec.last_hour is None else max(midnight, (rec.last_hour + HOUR).astimezone(tz))


def _lacking(ask: Ask, since: dt.datetime) -> tuple[int, int]:
    """(hours without every value, hours) from `since` until now."""
    by = {h.start.astimezone(dt.UTC): h for h in ask.hours or ()}
    h, last = since.astimezone(dt.UTC), _this_hour(ask.now)
    lacks = n = 0
    while h < last:
        n += 1
        lacks += h not in by or bool(S.missing(ask.settings, by[h], ask.tz))
        h += HOUR
    return lacks, n


def _past(st: S.State, settings: Settings, at: dt.datetime, tz: dt.tzinfo, sun: night_mod.SunTable) -> S.State:
    """The night whose window opened by `at` is done: a run from that day's midnight doesn't water it again."""
    night = S.watering_night(at, settings, tz, sun)
    start = night_mod.window(night, settings.window, tz, sun).start
    if start is None or start > at:
        return st
    return dataclasses.replace(st, night=dataclasses.replace(st.night, night=night, phase=night_mod.Phase.DONE))


def _month(ask: Ask, stop: Callable[[], bool], spare: Callable[[], bool]) -> dict:
    now, tz = ask.now, ask.tz
    if ask.hours is None:
        return {"problem": "no_rain_history", "limits": MISSING}
    today = now.date()
    start, end = budget.billing_month(today, ask.settings.budget.reading_day)
    rec = opened(ask.state, today, ask.settings.budget.reading_day)
    began = _began(rec, tz)
    lacks, hours = _lacking(ask, began)
    if lacks > MISSING_MAX * hours:
        return {"problem": "missing_hours", "missing_hours": lacks, "since": rec.day, "limits": MISSING}
    now_ = S.money(ask.state, ask.settings, today)          # a meter's figure stands for the usual month; someone
    house = now_.house_m3                                   # else's water is in it, and the replays add their own
    s = S.replayed(dataclasses.replace(
        ask.settings, budget=dataclasses.replace(ask.settings.budget, expected_house_m3=house - now_.outside_m3)))
    zones = {z.key for z in s.zones}                        # a run may be on one removed since
    midnight = dt.datetime.combine(end, dt.time(), tz)
    edge = _this_hour(now)
    rows = [h for h in ask.hours if h.start < edge] + _to_come(ask, midnight.astimezone(dt.UTC) + HOUR)
    inputs = sim.Inputs(tuple(rows), lambda t: ask.minute(t) if t < edge else CALM, sim.no_forecast, ask.sun,
                        raining_set=ask.raining_set)

    def begin(day: dt.date, care: Care, done_by: dt.datetime, **kept) -> S.State:
        st = dataclasses.replace(sim.start(s, day, tz, care), paused=ask.state.paused,
                                 learned=ask.state.learned, month_start=start, **kept)
        return _past(st, s, done_by, tz, ask.sun)

    def dry(kept: dict[str, float]) -> dict[str, float]:         # a zone added or renamed since: from full
        return {z.key: kept.get(z.key, 0.0) for z in s.zones}

    def replay(care: Care, s: Settings = s, given: dict | None = None, frm: S.MonthOpen = rec,
               stop: Callable[[], bool] = stop) -> sim.Result:                     # the month, from a record
        at = _began(frm, tz)                                # booked by then, and someone else's since (D-66)
        booked = tuple(r for r in ask.state.runs if r.real and (r.end <= at if r.outside else r.when < at))
        theirs = tuple(r for r in ask.state.runs if r.outside and r.end > at and r.zone in zones)
        return sim.run(s, inputs, first=frm.day, days=(end - frm.day).days, tz=tz, traces=False, stop=stop,
                       given=given, outside=theirs, state=begin(
                           frm.day, care, at, deficits=dry(frm.deficits), last_hour=frm.last_hour,
                           memory=dict(frm.memory), runs=booked, closed=ask.state.closed))

    asks = replay(Care.YOLO)
    on_paper = ask.state.mode is Mode.DRY_RUN
    real, cut = _ours(ask.state.runs, began), now
    if on_paper:                                        # real until Dry run was chosen, then what Live would have
        frm = _dry_from(ask.state, rec, tz)             # watered, with the same money
        cut = _began(frm, tz)
        real = _ours(real, until=cut)
        pays = replay(ask.state.care, frm=frm)
        booked = real + _ours(pays.state.runs, cut, now)
    else:                                               # what was delivered, and what the money left will water
        booked = real
        pays = sim.run(s, inputs, first=today, days=(end - today).days, tz=tz, traces=False, stop=stop, state=begin(
            today, ask.state.care, now, deficits=dry(ask.state.deficits), last_hour=ask.state.last_hour,
            memory=dict(ask.state.memory), runs=ask.state.runs, closed=ask.state.closed))
    to_come = _ours(pays.state.runs, now)

    def by_zone(runs) -> dict[str, float]:
        out: dict[str, float] = {}
        for r in runs:
            out[r.zone] = out.get(r.zone, 0.0) + (r.litres or 0.0)
        return out

    by_day: dict[dt.date, float] = {}
    for r in (*booked, *to_come):
        on = r.when.astimezone(tz).date()
        by_day[on] = by_day.get(on, 0.0) + (r.litres or 0.0)
    projected = cover(s, asks.totals.litres, by_zone((*booked, *to_come)), house)
    lost = {night: tuple(r for r in real if r.watering_night == night and r.zone in zones)
            for night in _lost(ask, began, cut)}
    money_ = S.money(pays.state, s, today)              # the month's, once its last night has watered
    others = tuple(causes(s, [d for d in asks.days if d.date < today], water.flows(s, ask.state.learned)))
    short = projected.need - projected.covered
    gains = None
    try:
        gains = _gains(s, ask.state.care, projected.need, short, sum(by_day.values()), money_, lost, others,
                       lambda care, s_, given: sum(r.litres or 0.0 for r in _ours(replay(
                           care, s_, given, stop=lambda: stop() or not spare()).state.runs, began)))
    except sim.Stopped:
        if stop():
            raise                                       # else no time for them on this machine: ranked without
    found = limits(projected.need, short, money_, others, gains, bool(lost), _purse(s, money_, short))
    return {"since": rec.day, "missing_hours": lacks, "on_paper": on_paper,
            "paper": _by_night((*booked, *to_come)) if on_paper else None,
            "so_far": cover(s, by_zone(_ours(asks.state.runs, began, now)), by_zone(booked), house),
            "projected": projected, "limits": found, "unlimited": money_.unlimited,
            "days": tuple(DayNeed(d.date, round(sum(d.litres.values()), 1), round(by_day.get(d.date, 0.0), 1))
                          for d in asks.days)}


def _by_night(runs: tuple[budget.Run, ...]) -> tuple[budget.Run, ...]:
    """The passes of one zone in one night as one run, for the month's summary to keep (F-234)."""
    out: dict[tuple, budget.Run] = {}
    for r in runs:
        had = out.get(k := (r.watering_night, r.zone))
        out[k] = budget.Run(r.when, r.zone, r.minutes, r.litres or 0.0, r.source, r.estimated,
                            night=r.watering_night, extra_l=r.extra_l) if had is None else dataclasses.replace(
            had, minutes=had.minutes + r.minutes, litres=had.litres + (r.litres or 0.0),
            extra_l=had.extra_l + r.extra_l)
    return tuple(out.values())


def causes(settings: Settings, days: list[sim.Day], flows: dict[str, water.Flow | None]) -> dict[str, float]:
    """What other than money keeps the need out of reach, on a money-off replay's days. Of the last
    CAUSE_NIGHTS nights that owed water, more than half (and at least CAUSE_MIN) ended short, and a zone they
    left short was past its due mark on average since: a night caught up by the next one is no cause.

    A short night's cause: the absolute maximum, when it cut the night; else the tank or the wind, when it is the
    larger part of what was missing: waiting for it was at least half of the night's waiting (the soaks aside), and
    at least half as long as watering what was missing takes, at the zones' flows; else the window (the soaks and
    the waits for rain are part of it). Returns each cause of at least a third of the short nights, with
    its share of them."""
    owed = [d for d in days if d.night is not None and (d.night.delivered_l or d.night.short_l)][-CAUSE_NIGHTS:]
    found: dict[str, int] = {}
    zones: set[str] = set()
    short = 0
    for d in owed:
        n = d.night
        left = {k for k, v in n.short_l.items() if v > EPS}
        cut = bool(n.limit.get("reached_max"))
        if not cut and not (left and events.normal_end(n.stopped)):
            continue
        short += 1
        zones |= left or set(n.limit.get("parts", {}))
        wait = night_mod.held_min(n.waits_min)
        missing = sum(v / f.lpm for k, v in n.short_l.items() if (f := water.usable(flows.get(k))) is not None)
        least = max(missing, sum(wait.values())) / 2
        waited = (w for w in (night_mod.Wait.TANK, night_mod.Wait.WIND) if wait.get(w) and wait[w] >= least)
        why = "night_max" if cut else str(next(waited, "window"))
        found[why] = found.get(why, 0) + 1
    if short < CAUSE_MIN or short * 2 <= len(owed):
        return {}
    after = [d for d in days if d.date >= owed[0].date]
    behind = any(sum(d.deficits_mm.get(z.key, 0.0) for d in after) / len(after) >= z.due_mm
                 for z in settings.zones if z.key in zones)
    return {c: n / short for c, n in found.items() if n * 3 >= short} if behind else {}


def _lifted(s: Settings, key: str) -> Settings:
    """The settings without one limit."""
    if key in ("budget", "year"):
        free = {"year": NO_LIMIT} if key == "year" else {"summer": NO_LIMIT, "winter": NO_LIMIT}
        return dataclasses.replace(s, budget=dataclasses.replace(s.budget, **free))
    if key == "window":                                 # from its start until just before the next one's
        a = s.window.start
        return dataclasses.replace(s, window=Window(a, WindowEnd(a.at, a.sun, a.offset_min - 30, latest=None)))
    if key == "wind":                                   # the general limits and every zone's own
        return dataclasses.replace(
            s, waits=dataclasses.replace(s.waits, wind_mean_kmh=NO_LIMIT, gust_kmh=NO_LIMIT),
            zones=tuple(dataclasses.replace(z, wind_mean_kmh=None, gust_kmh=None) for z in s.zones))
    if key == "tank":
        return dataclasses.replace(s, supply=Supply(SupplyType.UNLIMITED))
    return dataclasses.replace(s, night=dataclasses.replace(s.night, max_l=NO_LIMIT))


def _gains(s: Settings, care: Care, need_l: float, short_l: float, got_l: float, money_: budget.Money,
           lost: dict[dt.date, tuple[budget.Run, ...]], others: tuple[str, ...],
           water_l: Callable[[Care, Settings, dict], float]) -> dict[str, float]:
    """What each limit costs the month: the litres a replay of all of it, with the money on, waters without that
    limit (`water_l`), less those it waters with them all. The nights lost stay lost in it (`lost`), except to
    measure them. `short_nights`: the replay with every limit on, less all the month really gets (`got_l`, a
    zone's water past its need too, as in the replay); it needs no replay of its own. Each replay takes as long as
    the need's, so only a limit that can matter gets one: at most seven and the one they are compared with, and none
    when nothing is short."""
    least = NAMED_MIN * need_l
    unspent = min(money_.allowance_l, short_l)
    lifts: dict[str, tuple[Care, Settings, dict]] = {}
    unpriced = {}
    if short_l - unspent >= max(least, EPS):
        key = _purse(s, money_, short_l)
        if key == "lost_price":                         # nothing to replay: what it would let the money pay for
            unpriced[key] = short_l - unspent           # can't be worked out, only what the money doesn't
        else:
            lifts[key] = (care, _lifted(s, key), lost)
    if unspent >= max(least, EPS) and care not in (Care.NO_BRAKES, Care.YOLO):
        lifts["care"] = (Care.NO_BRAKES, s, lost)
    if lost and short_l >= max(least, EPS):
        lifts["lost_nights"] = (care, s, {})
    lifts |= {k: (care, _lifted(s, k), lost) for k in others}
    if not lifts:
        return unpriced
    base = water_l(care, s, lost)
    gains = {k: max(water_l(*how) - base, 0.0) for k, how in lifts.items()}
    less = base - got_l                                 # the nights that ran gave less than their replay
    return unpriced | gains | ({"short_nights": less} if less > 0 else {})


def _purse(s: Settings, money_: budget.Money, short_l: float) -> str:
    """What bounds the month's money: a lost price (F-061), when more of the shortfall is water no budget would
    pay for than water a larger one would; else the ceiling."""
    if s.tariff.lost:
        any_l = tariff.m3_affordable(money_.house_m3, money_.irrigation_m3, NO_LIMIT, s.tariff) * 1000
        if short_l - any_l > any_l - money_.allowance_l:
            return "lost_price"
    return _ceiling(money_)


def _ceiling(money_: budget.Money) -> str:
    return "year" if money_.limited_by == "12_months" else "budget"


def limits(need_l: float, short_l: float, money_: budget.Money, others: tuple[str, ...],
           gains: dict[str, float] | None, lost: bool = False, purse: str | None = None) -> tuple[Limit, ...]:
    """What cuts the month's coverage, the one that cuts most first. The one place that decides it: the statement,
    the nightly warning and its repair all read this.

    Ranked by the litres that lifting each one alone would give back (`gains`; equal ones in LIMITS' order). One
    under NAMED_MIN of the need isn't named; `others` (the window, the wind, the tank, the absolute maximum, from
    `causes`) always are, since each has a warning. When none reaches that and the month is still short (two limits that
    only give water back together, or no time to measure: None), the money decides: it is the budget's or the year's
    when what is left of it at the month's end wouldn't pay for half of the shortfall. Else it is the nights': the
    lost ones' only if nothing was measured and some were `lost`, or the ones that ran gave less than they should."""
    least = max(NAMED_MIN * need_l, EPS)
    got = {k: v if k in CAUSES else min(v, short_l) for k, v in (gains or {}).items() if v >= least}
    if not got and short_l >= least:
        unspent = min(money_.allowance_l, short_l)
        nights = "lost_nights" if lost and gains is None else "short_nights"
        got = {nights: unspent} if unspent > short_l / 2 else {purse or _ceiling(money_): short_l - unspent}
    got |= {k: (gains or {}).get(k, 0.0) for k in others}
    return tuple(sorted((Limit(k, round(v, 1)) for k, v in got.items()),
                        key=lambda x: (-x.litres, LIMITS.index(x.key))))


def _ours(runs: Iterable[budget.Run], since: dt.datetime | None = None,
          until: dt.datetime | None = None) -> list[budget.Run]:
    """The real runs begun in that time that are ours: someone else's lowered the need instead (D-66)."""
    return [r for r in runs if r.real and not r.outside
            and (since is None or r.when >= since) and (until is None or r.when < until)]


def _dry_from(state: S.State, rec: S.MonthOpen, tz: dt.tzinfo) -> S.MonthOpen:
    """Where a dry run's replay starts: where Dry run was chosen, or the month's record when that is later."""
    d = state.dry_from
    return d if d is not None and _began(d, tz) > _began(rec, tz) else rec


def _lost(ask: Ask, since: dt.datetime, until: dt.datetime) -> list[dt.date]:
    """The nights that opened in that time with no Live night run to its normal end; one that owed nothing has its
    summary too. One older than the nights kept isn't known, so it isn't counted."""
    kept = ask.state.nights
    ran = {d for n in kept if not n.dry_run and events.normal_end(n.stopped) for d in (n.night, n.took)}
    oldest = kept[0].night if len(kept) >= S.NIGHTS_KEPT else dt.date.min
    out, night = [], since.date()
    while night <= until.date() + dt.timedelta(days=1):         # its window may open the evening before
        start = night_mod.window(night, ask.settings.window, ask.tz, ask.sun).start
        if start is not None and since <= start < until and night >= oldest and night not in ran:
            out.append(night)
        night += dt.timedelta(days=1)
    return out


def work_out(ask: Ask, stop: Callable[[], bool] = lambda: False, spare: Callable[[], bool] = lambda: True) -> Need:
    """The whole answer. `stop` is asked before each hour replayed; the run then raises sim.Stopped. `spare`: there
    is still time for the replays that only rank the limits; without them the answer is the same but their order."""
    b = ask.settings.budget
    start, _ = budget.billing_month(ask.now.date(), b.reading_day)
    year, full, good = _year(ask)
    return Need(as_of=ask.now, month=start, summer=start.month in b.summer_months, year=year, full=full, good=good,
                upper_bound=b.rain_normal is None, care=ask.state.care,
                tank_left_out=ask.settings.has_tank and not ask.settings.tank_refills, **_month(ask, stop, spare))


# ---- in words ----------------------------------------------------------------------------------------

def statement(settings: Settings, n: Need) -> Message | None:
    """The plain statement (D-60, Q-75), never an alert; None while the month is unknown. 'By design' only when
    the month's budget is what cuts most and is under the full one; `hint` says what does (D-64)."""
    if n.projected is None:
        return None
    pct, b = n.projected.pct, settings.budget
    if pct >= 100:
        return Message(("need.unlimited_deliverable" if n.limits else "need.unlimited") if n.unlimited else
                       "need.deliverable" if n.limits else "need.covered")
    full, good = n.full.season(n.summer), n.good.season(n.summer)
    if n.limited_by[:1] != ("budget",) or full is None or good is None or full <= budget.ceiling(n.month, b):
        return Message("need.on_course", {"pct": pct})
    return Message("need.by_design", {"pct": pct, "full": money(full), "good_pct": figure(b.good_pct, "g"),
                                      "good": money(good)})


def hint(settings: Settings, n: Need) -> Message | None:
    """Beside the statement (D-64): the limit that cuts most, whose setting it is and where to change it, and the
    others by name; and that the tank isn't counted, when it isn't. None when there is nothing to say."""
    note = Message("need.tank_left_out") if n.tank_left_out and n.projected else None
    if not n.limits:
        return note
    first, *others = n.limited_by
    said = Message(f"need.limit.{n.problem or first}", {
        "budget": money(budget.ceiling(n.month, settings.budget)), "year": money(settings.budget.year),
        "care": Message(f"care.{n.care.value}"), "max_l": figure(settings.night_max_l), "hours": n.missing_hours})
    if others:
        said = Message("need.limit_and", {
            "first": said, "others": Join(tuple(Message(f"need.limit_name.{k}") for k in others), "comma")})
    return Message("need.said", {"statement": said, "hint": note}) if note else said


def warnings(n: Need | None, settled: tuple[str, ...] = ()) -> list[Warn]:
    """The nightly warning (D-60, Q-73; D-61): one per cause, so dismissing one doesn't hide another. `settled`:
    the causes the settings' coverage warning already stands for, dismissed or not; those stay quiet (D-65)."""
    return [Warn(f"need_{c}") for c in CAUSES if n and c in n.limited_by and c not in settled]


def rows(c: Cover | None) -> dict | None:
    """A horizon for an attribute."""
    return c and {"need_l": round(c.need), "covered_l": round(c.covered), "coverage_pct": c.pct,
                  "shortfall_l": round(c.need - c.covered), "shortfall_cost": cents(c.shortfall_cost),
                  "shortfall_mm": {k: round(v, 1) for k, v in c.shortfall_mm.items()}}


def summary(n: Need) -> dict:
    """For the diagnostics: the figures, and the month day by day."""
    return {"as_of": n.as_of.isoformat(timespec="minutes"), "since": n.since and n.since.isoformat(),
            "problem": n.problem, "missing_hours": n.missing_hours, "tank_left_out": n.tank_left_out,
            "limits": {x.key: x.litres for x in n.limits},
            "month_so_far": rows(n.so_far), "month_projected": rows(n.projected), "normal_year": rows(n.year),
            "full": dataclasses.asdict(n.full), "good": dataclasses.asdict(n.good),
            "days": [{"day": d.day.isoformat(), "need_l": d.need_l, "covered_l": d.covered_l} for d in n.days]}
