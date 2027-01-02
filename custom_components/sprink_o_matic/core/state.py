"""Everything the integration keeps between restarts, and the pure steps that
change it. The HA layer only reads inputs, calls these, saves the result and
shows it; every rule lives here and is tested without HA.

    hours(state, settings, [Hour, ...], tz)       the hourly balance (live and catch-up)
    book(state, settings, zone, end, minutes, source)   a valve run, from any source
    tank_minute / tank_full                       the reckoned tank
    new_day(state, settings, today)               extreme state, closing billing months
    probes(state, settings, readings, now, rain)  the soil probes' hourly step (F-221)
    used(state, settings, zone)                   the dryness used: the balance, blended with the probes
    preview(state, settings, night, inputs)       tonight's verdicts (Off shows them only)
    apply_night(state, settings, night, actions, source)   what a night step changes in the state
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import math
from dataclasses import dataclass, field
from typing import Any

from . import balance, budget, clock, et0, planner, rain, tariff, water
from . import dryness as dryness_mod
from . import failed as failed_mod
from . import force as force_mod
from . import gone as gone_mod
from . import guard as guard_mod
from . import limit as limit_mod
from . import meter as meter_mod
from . import night as night_mod
from . import recap as recap_mod
from . import tank as tank_mod
from . import warn as warn_mod
from .budget import ClosedMonth, ExtremeState, Run
from .messages import Message, figure
from .model import Care, Mode, Settings, Supply, SupplyType, shortest_pass
from .night import NightState, Summary
from .planner import ZoneMemory
from .trace import NightTrace
from .trace import step as tstep

RAIN_GAP_HOURS = 2          # more unknown-rain hours than this in the last 24: rain unknown
RAIN_DAYS_KEPT = 9          # the panel shows seven, up to yesterday's or today's (home.py)
STATION_DAYS_KEPT = 31      # the station's daily record kept for the forecast's scale (limit.SCALE_DAYS)
STATION_DAY_HOURS = 20      # a day with fewer hours of temperature isn't used for the scale
LEDGER_DAYS = 400           # runs kept: 13 months
NIGHTS_KEPT = 30
LONGEST_NIGHT = dt.timedelta(days=2)    # a plan steps no further, minute by minute, whatever its window's end
FORECAST_RECORD_SHORT_H = 24    # a forecast record younger than this: the trace says it is short
PAST_DAYS = 90              # a soil probe learns from this many days of its past
SPIN_UP_DAYS = 30           # a new install runs the balance over this many days of history
CATCH_UP_DAYS = 30          # hours missed longer ago than this fill from the monthly normal


@dataclass(frozen=True)
class Hour:
    """One station hour, from the recorder's hourly statistics."""

    start: dt.datetime                  # aware
    t_c: float | None = None
    rh_pct: float | None = None
    wind_kmh: float | None = None
    solar_wm2: float | None = None
    p_kpa: float | None = None
    rain_mm: float | None = None        # None = unknown
    rained: tuple[dt.datetime, dt.datetime] | None = None   # when in it the gauge first and last rose, if it was read


@dataclass(frozen=True)
class MonthOpen:
    """Where the billing month's replay starts (F-228): the balance and the rest nights as the month opened, or
    as the record began (an install, or an update, inside the month)."""

    day: dt.date
    deficits: dict[str, float] = field(default_factory=dict)
    last_hour: dt.datetime | None = None
    memory: dict[str, ZoneMemory] = field(default_factory=dict)
    at: dt.datetime | None = None       # the very moment, when it was a change of mode (`dry_from`)


@dataclass(frozen=True)
class State:
    installed: dt.date
    mode: Mode = Mode.OFF
    care: Care = Care.NORMAL
    paused: frozenset[str] = frozenset()
    skip: frozenset[str] = frozenset()
    deficits: dict[str, float] = field(default_factory=dict)
    last_hour: dt.datetime | None = None          # start of the last hour applied
    filled_hours: tuple[dt.datetime, ...] = ()     # last 24 h: ET0 from the normal table
    rain_gaps: tuple[dt.datetime, ...] = ()        # last 24 h: rain unknown
    gaps: tuple[tuple[dt.datetime, str], ...] = ()  # last 24 h: (hour, input) missing, for the alerts (F-224)
    water_l: dict[str, float] = field(default_factory=dict)   # all-time litres per zone
    runs: tuple[Run, ...] = ()
    closed: tuple[ClosedMonth, ...] = ()
    month_start: dt.date | None = None
    tank: tank_mod.Tank = field(default_factory=tank_mod.Tank)
    learned: dict[str, water.Learned] = field(default_factory=dict)      # each zone's measured flow (F-214)
    meters: meter_mod.Meters = field(default_factory=dict)               # the water meters' counters
    extreme: ExtremeState = field(default_factory=ExtremeState)
    memory: dict[str, ZoneMemory] = field(default_factory=dict)
    night: NightState = field(default_factory=NightState)
    nights: tuple[Summary, ...] = ()
    basis: Basis | None = None                  # what the night was decided from, to decide its rest (`replan`)
    dry_tank: tank_mod.Tank | None = None       # a dry-run night's own tank: what it would have drawn
    plan: Plan | None = None                    # the next night as it looks now (until it begins)
    # rain from the forecast (F-223): the latest forecast figure for each hour the balance hasn't used yet
    forecast_rain: tuple[tuple[dt.datetime, float], ...] = ()
    forecast_since: dt.datetime | None = None   # the first hour recorded; earlier hours aren't counted
    # soil probes (F-221): each probe's memory by entity, each zone's watch, the probes' dryness now (mm, by
    # zone, only while usable and calibrated), the part of the trust it has (by zone; not there: all of it) and the
    # last 24 h of rain they know a soaking by
    probe_memory: dict[str, dryness_mod.Memory] = field(default_factory=dict)
    probe_watch: dict[str, dryness_mod.Watch] = field(default_factory=dict)
    probe_now: dict[str, float] = field(default_factory=dict)
    probe_sure: dict[str, float] = field(default_factory=dict)
    probe_rain: tuple[tuple[dt.datetime, float], ...] = ()
    # Live: each valve we opened, by zone, until it has closed (core/guard.py)
    ours: dict[str, guard_mod.Ours] = field(default_factory=dict)
    # ... and by its entity, each given up without ever reporting on: a late opening is still ours to pay
    late: dict[str, guard_mod.Late] = field(default_factory=dict)
    # force irrigate (F-233): 'tonight' pressed, for the night it names, until that night begins
    forced: force_mod.Force | None = None
    # the station's last days (local dates): (day, ET0 mm, highest °C, lowest °C, hours with a temperature),
    # to scale a forecast's Hargreaves ET0 to the station (F-200, D-58)
    station_days: tuple[tuple[dt.date, float, float, float, int], ...] = ()
    # the rain the balance was given, by local day (mm), for the panel's last days (D-73)
    rain_days: tuple[tuple[dt.date, float], ...] = ()
    # the last rains the balance was given: when each ended, and its mm (`rain.add`, D-95)
    rains: tuple[tuple[dt.datetime, float], ...] = ()
    # the month's money gone (F-230): this billing month's notices
    gone: gone_mod.Gone = field(default_factory=gone_mod.Gone)
    # the dismissed warnings (D-62), by key, and when the weekly reminder last went (None: not started)
    dismissed: dict[str, warn_mod.Dismissed] = field(default_factory=dict)
    weekly_last: dt.datetime | None = None
    # budget versus need (F-228): where this month's replay starts, and the month its statement was logged for
    opened: MonthOpen | None = None
    dry_from: MonthOpen | None = None   # the same, as Dry run was chosen: what is real ends there (`dry_from`)
    need_said: dt.date | None = None
    names: dict[str, str] = field(default_factory=dict)     # every zone's name, kept once it is removed (D-92)
    # the mode to go back to once the stored settings can be used again (D-93), and the settings and inputs that last
    # could; and the parts of this state that couldn't be read (core/stored.py), until the person has seen it
    held: Mode | None = None
    options: dict[str, Any] = field(default_factory=dict)
    lost: tuple[str, ...] = ()
    failed: failed_mod.Failure | None = None    # what stops the nights (F-236), until one works
    # what the summary of the month says and nothing else keeps (F-234)
    recap: recap_mod.Tallies = field(default_factory=recap_mod.Tallies)

    @property
    def rain_known(self) -> bool:
        return len(self.rain_gaps) <= RAIN_GAP_HOURS


@dataclass(frozen=True)
class Plan:
    """The next night as decided and simulated now: nothing is saved by it. A forced one (F-233) splits its
    cost: what the month's money pays, and the extra past it (D-49)."""

    at: dt.datetime
    summary: Summary
    cost: float | None          # what the plan would add to this month's bill; None: a lost price (F-061)
    budget_cost: float | None = 0.0    # of it, paid by the month's money
    extra_cost: float | None = 0.0     # of it, past the money: booked as extra
    budget_l: dict[str, float] = field(default_factory=dict)    # per zone, delivered from the month's money
    extra_l: dict[str, float] = field(default_factory=dict)     # per zone, delivered past it
    start: dt.datetime | None = None    # when its night would begin


def new(settings: Settings, now: dt.datetime, fill_sensor: bool = False) -> State:
    """A fresh install. The balance starts full SPIN_UP_DAYS ago and catches
    up on history; the money starts at zero today (12 months from install).
    With a tank refilled by its float, a fixed fill rate or a fill flow sensor (`fill_sensor`), the tank
    starts full too: the float keeps it so between waterings, and the flow says nothing until the next refill.
    With a level sensor, its first report sets it."""
    start = clock.hour(now) - dt.timedelta(days=SPIN_UP_DAYS, hours=1)
    tank = tank_mod.full(tank_mod.Tank(), now, settings.tank) if starts_full(settings, fill_sensor) \
        else tank_mod.Tank()
    return State(installed=now.date(), deficits={z.key: 0.0 for z in settings.zones}, last_hour=start, tank=tank)


def rain_ahead(hours: list[tuple[dt.datetime, float | None, float | None]], start: dt.datetime,
               span_h: int = budget.RAIN_AHEAD_DAYS * 24) -> float | None:
    """Forecast rain over the next `span_h` hours from (time, mm, probability %)
    rows, each weighted by its probability (none given = certain). None when
    the forecast doesn't reach that far."""
    end = start + dt.timedelta(hours=span_h)
    rows = [(t, mm or 0.0, 100.0 if p is None else p) for t, mm, p in hours if start <= t < end]
    if not rows or max(t for t, _, _ in rows) < end - dt.timedelta(hours=span_h // 2):
        return None
    return sum(rain.effective(mm * p / 100) for _, mm, p in rows)


# ---- the hourly balance -----------------------------------------------------------------------

def hours(state: State, settings: Settings, rows: list[Hour], tz: dt.tzinfo) -> State:
    """Apply station hours after `last_hour`, in order. Missing ET0 inputs fill
    the hour from the month's normal; missing rain counts as no rain and marks
    the hour as a gap."""
    deficits, last = dict(state.deficits), state.last_hour
    filled, gaps, lacks = list(state.filled_hours), list(state.rain_gaps), list(state.gaps)
    days, rained = {d[0]: list(d) for d in state.station_days}, dict(state.rain_days)
    rains = state.rains
    for h in sorted(rows, key=lambda r: r.start):
        if last is not None and h.start <= last:
            continue
        e = _et0(settings, h, tz)
        measured = e is not None
        if e is None:
            e = et0.normal_hour(settings.budget.et0_normal, h.start.astimezone(tz).month)
            filled.append(h.start)
        if measured and h.t_c is not None:          # only measured hours scale Hargreaves (F-200)
            local = h.start.astimezone(tz).date()
            d = days.setdefault(local, [local, 0.0, h.t_c, h.t_c, 0])
            d[1], d[2], d[3], d[4] = d[1] + e, max(d[2], h.t_c), min(d[3], h.t_c), d[4] + 1
        if h.rain_mm is None:
            gaps.append(h.start)
        elif h.rain_mm > 0:
            local = h.start.astimezone(tz).date()
            rained[local] = rained.get(local, 0.0) + h.rain_mm
            rains = rain.add(rains, *(h.rained or (h.start, h.start + dt.timedelta(hours=1))), h.rain_mm)
        lacks += [(h.start, key) for key in missing(settings, h, tz)]
        for z in settings.zones:
            deficits[z.key] = balance.hour(deficits.get(z.key, 0.0), z, et0_mm=e,
                                           rain_mm=rain.effective(h.rain_mm or 0.0, et0_mm=e))
        last = h.start
    if last is None:
        return state
    since = last - dt.timedelta(hours=23)
    kept = tuple(tuple(d) for _, d in sorted(days.items())[-STATION_DAYS_KEPT:])
    oldest = last.astimezone(tz).date() - dt.timedelta(days=RAIN_DAYS_KEPT - 1)
    return dataclasses.replace(state, deficits=deficits, last_hour=last, station_days=kept,
                               rain_days=tuple(d for d in sorted(rained.items()) if d[0] >= oldest), rains=rains,
                               forecast_rain=tuple((t, mm) for t, mm in state.forecast_rain if t > last),
                               filled_hours=tuple(x for x in filled if x >= since),
                               rain_gaps=tuple(x for x in gaps if x >= since),
                               gaps=tuple(x for x in lacks if x[0] >= since))


def missing(settings: Settings, h: Hour, tz: dt.tzinfo) -> tuple[str, ...]:
    """The station inputs the hour lacks, by the balance's rule: solar missing with the sun down is 0, not
    a gap (F-224). In the alerts' order."""
    found = (("temperature", h.t_c), ("humidity", h.rh_pct), ("wind", h.wind_kmh),
             ("solar", _solar(settings, h, tz)), ("rain", h.rain_mm))
    return tuple(key for key, v in found if v is None)


def gap_inputs(state: State, rain: bool = False) -> tuple[str, ...]:
    """The station inputs missing in the last 24 h, most often first (`rain`: the rain instead)."""
    keys = [k for _, k in state.gaps if (k == "rain") is rain]
    order = ("temperature", "humidity", "wind", "solar", "rain")
    return tuple(sorted(set(keys), key=lambda k: (-keys.count(k), order.index(k))))


def record_forecast(state: State, hours: dict[dt.datetime, float | None],
                    attempt: dt.datetime | None = None) -> State:
    """Keep the forecast's rain for these hours, a fresher figure replacing an older one; an unknown one
    isn't kept. Hours the balance has already used are dropped. The record begins at the first `attempt`
    (the hour it was tried), read or not: a forecast never read leaves gaps from then on, not 0 mm."""
    kept = dict(state.forecast_rain) | {t: mm for t, mm in hours.items() if mm is not None}
    if state.last_hour is not None:
        kept = {t: mm for t, mm in kept.items() if t > state.last_hour}
    since = state.forecast_since
    if since is None and (kept or attempt):
        since = min([*kept, *([attempt] if attempt else [])])
    return dataclasses.replace(state, forecast_rain=tuple(sorted(kept.items())), forecast_since=since)


def forecast_rain(state: State, start: dt.datetime) -> float | None:
    """The rain of the hour starting at `start` with the forecast as the source: the recorded figure;
    None (a gap, F-008) when it is missing; 0 before the record began, so a new record doesn't hold
    the first night (Q-93)."""
    if state.forecast_since is None or start < state.forecast_since:
        return 0.0
    return dict(state.forecast_rain).get(start)


def forecast_record_short(state: State, now: dt.datetime) -> bool:
    """Less than a day of the forecast's record: the balance's rain is partly not counted."""
    return state.forecast_since is None or now - state.forecast_since < dt.timedelta(hours=FORECAST_RECORD_SHORT_H)


def _solar(settings: Settings, h: Hour, tz: dt.tzinfo) -> float | None:
    """The hour's solar reading; a missing one with the sun down is 0 (F-224)."""
    if h.solar_wm2 is None and et0.ra_hour(settings.site, (h.start + dt.timedelta(minutes=30)).astimezone(tz)) == 0:
        return 0.0
    return h.solar_wm2


def hours_due(last_hour: dt.datetime, now: dt.datetime) -> tuple[list[Hour], tuple[dt.datetime, dt.datetime]] | None:
    """The station hours due at `now` after `last_hour`: those older than CATCH_UP_DAYS come empty (the
    month's normal fills them), the rest as a range (first, last, in UTC, inclusive) to read. None: none due.
    Up to 2026.12.11 `last_hour` could be between two of the recorder's hours, where no figure is: it is put on one."""
    hour = dt.timedelta(hours=1)
    last, first = clock.hour(now) - hour, clock.hour(last_hour) + hour
    if first > last:
        return None
    start = max(first, last - dt.timedelta(days=CATCH_UP_DAYS))
    return [Hour(first + i * hour) for i in range(round((start - first) / hour))], (start, last)


def _et0(settings: Settings, h: Hour, tz: dt.tzinfo) -> float | None:
    """The hour's ET0, or None when an input is missing (then the month's normal fills it). A missing solar
    reading in daylight isn't a dark hour (F-224); with the sun down it is 0 anyway, so it isn't a gap."""
    mid = (h.start + dt.timedelta(minutes=30)).astimezone(tz)
    solar = _solar(settings, h, tz)
    if None in (h.t_c, h.rh_pct, h.wind_kmh, solar):
        return None
    return et0.et0_hour(site=settings.site, when_mid=mid, t_c=h.t_c, rh_pct=h.rh_pct, wind_ms=h.wind_kmh / 3.6,
                        solar_wm2=solar, p_kpa=h.p_kpa)


# ---- valve runs --------------------------------------------------------------------------------

def book(state: State, settings: Settings, zone: str, end: dt.datetime, minutes: float, source: str,
         night: dt.date | None = None, measured: water.Measured | None = None) -> State:
    """A valve run that just ended, whoever opened it. `measured`: what the meter that measures the zone's runs
    says (None: none does, or a dry run); water.run makes the zone's litres of it (None: its flow is unknown),
    and what it teaches. The money takes `water.billed`, the tank the more of the two, so that a low
    meter never makes it look fuller than it is. `night` is the watering night it belongs to (F-220,
    `watering_night`); without one, its start's date."""
    had = state.learned.get(zone, water.Learned())
    used_, learned = water.run(had, water.flow(settings, settings.zone(zone), state.learned), minutes, measured,
                               water.bounds(settings, settings.zone(zone)))
    if learned != had:
        state = dataclasses.replace(state, learned={**state.learned, zone: learned})
    drawn = used_.billed_l
    n = state.night                        # a forced night's run (F-233): its budget first, the rest extra (D-49)
    extra = 0.0
    if source not in ("manual", "dry_run") and drawn and n.force and n.night == night and zone in n.budget_l:
        paid = min(drawn, n.budget_l[zone])
        extra = drawn - paid
        state = dataclasses.replace(state, night=dataclasses.replace(
            n, budget_l={**n.budget_l, zone: n.budget_l[zone] - paid}))
    run = Run(end - dt.timedelta(minutes=minutes), zone, minutes, used_.litres, source, used_.estimated, night=night,
              metered_l=used_.metered_l, extra_l=extra)
    return _booked(_marked(state, run), settings, run, end)


def _marked(state: State, run: Run) -> State:
    """The night a run of ours belongs to says "about" as the books do (D-74): a meter silent since its last run leaves
    a flow that was measured, and litres that weren't. The night's last run is booked after its summary is kept."""
    if run.outside or not run.estimated or not run.litres:
        return state
    return dataclasses.replace(
        state, night=night_mod.by_run(state.night, run),
        nights=tuple(night_mod.by_run(n, run) for n in state.nights))


def _booked(state: State, settings: Settings, run: Run, end: dt.datetime) -> State:
    """The run in the ledger, off the tank and off the dryness."""
    zone, minutes, litres, drawn = run.zone, run.minutes, run.litres, run.billed_l
    keep = end - dt.timedelta(days=LEDGER_DAYS)
    state = dataclasses.replace(state, runs=tuple(r for r in state.runs if r.when >= keep) + (run,))
    if run.real and run.billed_l and state.month_start and run.when.date() < state.month_start:
        state = _reclose(state, settings, run.when.date())   # began before the month's turn: that month's
    if not run.real:
        if state.dry_tank is None:
            return state
        return dataclasses.replace(state, dry_tank=tank_mod.book(state.dry_tank, zone, minutes, litres))
    out = drawn and max(drawn, litres or 0.0)
    state = dataclasses.replace(state, tank=tank_mod.book(state.tank, zone, minutes, out, end),
                                dry_tank=state.dry_tank and tank_mod.book(state.dry_tank, zone, minutes, out))
    # it counts as a watering once that day's runs add up to a minimum dose (a test run doesn't)
    z, day = settings.zone(zone), run.watering_night
    if sum(r.litres or 0 for r in state.runs if r.zone == zone and r.real and r.watering_night == day) \
            >= z.dose_min_mm * z.area_m2:
        state = dataclasses.replace(state, memory=planner.remember_watered(state.memory, zone, day))
    if not litres:
        return state                       # minutes counted; litres unknown (the tank is then unsure)
    return dataclasses.replace(state, deficits=balance.credit(state.deficits, settings, zone, litres),
                               water_l={**state.water_l, zone: state.water_l.get(zone, 0.0) + litres})


def book_outside(state: State, settings: Settings, zone: str, end: dt.datetime, minutes: float, *,
                 night: dt.date | None = None, measured: water.Measured | None = None) -> tuple[State, list]:
    """A run someone else did: booked like any other, at no cost (D-66), then off what the night under way still
    owes (F-213)."""
    return _off_tonight(book(state, settings, zone, end, minutes, "manual", night=night, measured=measured), settings)


def book_late(state: State, settings: Settings, zone: str, end: dt.datetime, minutes: float, *,
              night: dt.date | None = None, measured: water.Measured | None = None) -> tuple[State, list]:
    """A run of ours that is no pass of the night under way: one an earlier night had let go of. Booked as ours,
    then counted in what this night gives (D-66)."""
    return _off_tonight(book(state, settings, zone, end, minutes, "auto", night=night, measured=measured), settings)


def replay_outside(state: State, settings: Settings, run: Run) -> State:
    """A run someone else did, as it was booked then, in a replay (F-228)."""
    return _off_tonight(_booked(state, settings, run, run.end), settings)[0]


def _off_tonight(state: State, settings: Settings) -> tuple[State, list]:
    run, names = state.runs[-1], {z.key: z.name for z in settings.zones}
    new, actions = (night_mod.outside if run.outside else night_mod.late)(state.night, run, names)
    return dataclasses.replace(state, night=new), actions


# ---- the water meters (F-214) --------------------------------------------------------------------

def without_unused_meters(state: State, settings: Settings, entities: dict) -> State:
    """The meters' state kept only for those still set: a zone nothing measures any more goes back to its
    estimate. The same state when nothing is to go."""
    ids = meter_mod.entities_of(entities)
    refills = meter_mod.SUPPLY in ids and meter_mod.before_tank(settings)
    meters = {k: m for k, m in state.meters.items() if k in ids}
    learned = {z: got for z, got in state.learned.items()
               if refills or meter_mod.measures(settings, ids, z) is not None}
    if (meters, learned) == (state.meters, state.learned):
        return state
    return dataclasses.replace(state, meters=meters, learned=learned)


# ---- the tank ----------------------------------------------------------------------------------

def tank_minute(state: State, settings: Settings, now: dt.datetime, *,
                level: tuple[float, dt.datetime] | None = None, fill: float | None = None,
                fill_at: dt.datetime | None = None, level_set: bool = False, fill_set: bool = False,
                fill_shared: bool = False, running: bool = False, down: bool = False,
                fill_down: bool = False) -> State:
    """A minute of the tank (F-227): the level sensor's fresh reading (litres, when reported) and the fill flow
    sensor's (L/min), None when not set, stale or unavailable (tank_mod.minute). No tank, nothing. A dry run's
    own tank is calculated only, from the fixed rate: a reading of the real tank would undo what it drew on
    paper. `fill_shared`: that flow is the supply meter's, which sees the house too. `running`: a valve
    is open, or its run isn't booked yet. `fill_at`: when the flow was reported (None: now). `down`: every
    sensor set is unavailable (`fill_down`: every fill flow one). With a supply meter before the tank, a refill that
    ended may teach the flow of the one zone that ran since the last (F-073)."""
    if not settings.has_tank:
        return state
    if tank_mod.known(state.tank) is None and starts_full(settings, fill_set):
        state = dataclasses.replace(state, tank=tank_mod.full(state.tank, now, settings.tank))   # a tank added later
    least_l = max((f.lpm for x in water.flows(settings, state.learned).values() if (f := water.usable(x))),
                  default=0.0) * shortest_pass(settings.waits.run_min) if level_set or fill_set else 0.0
    t = tank_mod.minute(state.tank, now, settings.tank, level=level, fill=fill, fill_at=fill_at,
                        level_set=level_set, fill_set=fill_set, fill_shared=fill_shared, running=running,
                        down=down, fill_down=fill_down, least_l=least_l)
    if t.cycle is not state.tank.cycle:
        state = _learn_from_refill(state, settings, t.cycle)
    d = state.dry_tank and tank_mod.assume_fill(state.dry_tank, now, 1, on_paper(settings, t).tank)
    if (t, d) != (state.tank, state.dry_tank):
        state = dataclasses.replace(state, tank=t, dry_tank=d)
    n = state.night                                          # its summary names these, over or not by then
    if n.phase not in (night_mod.Phase.IDLE, night_mod.Phase.DONE):
        fallback, ignored = n.tank_fallback or in_fallback(state, settings), n.tank_ignored or t.ignored is not None
        if (fallback, ignored) != (n.tank_fallback, n.tank_ignored):
            state = dataclasses.replace(state, night=dataclasses.replace(n, tank_fallback=fallback,
                                                                         tank_ignored=ignored))
    return state


def _learn_from_refill(state: State, settings: Settings, c: tank_mod.Cycle | None) -> State:
    if c is None or c.flow_lpm is None or not meter_mod.before_tank(settings) or meter_mod.SUPPLY not in state.meters \
            or c.zone in state.meters or c.zone not in {z.key for z in settings.zones}:
        return state
    return dataclasses.replace(state, learned={
        **state.learned, c.zone: water.learn(state.learned.get(c.zone, water.Learned()), c.flow_lpm)})


def replayed(settings: Settings) -> Settings:
    """The settings a replay goes by: its tank must refill, and the sensors that count a real one aren't replayed
    (F-227). With a fixed fill rate it does. With none it would empty once and never water again, so it is left
    out: an unlimited supply."""
    if not settings.has_tank or settings.tank_refills:
        return settings
    return dataclasses.replace(settings, supply=Supply(SupplyType.UNLIMITED))


def held_low(settings: Settings, t: tank_mod.Tank) -> Settings:
    """The settings a plan goes by where the real tank `t` holds though it has a fill rate, its level having failed low
    (`tank_mod.last_low`): it isn't refilled there either."""
    if not (settings.has_tank and tank_mod.held(t) and t.silence.told and settings.tank.fill_lpm):
        return settings
    return dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=None))


def on_paper(settings: Settings, t: tank_mod.Tank) -> Settings:
    """The settings a dry run goes by, for its copy of the real tank `t`. No sensor sees what the copy draws, so with
    one set it goes by `replayed`, a silent one too: nothing really waters, so one that reports only its changes has
    nothing to say. Once it is unavailable the copy holds where Live's count does. Never for a night that opens
    valves."""
    if (held := held_low(settings, t)) is not settings:
        return held
    return replayed(settings) if tank_mod.sensed(t) and t.silence.down is None else settings


def tank_failure(state: State, settings: Settings) -> tuple[str, dt.datetime] | None:
    """The tank's sensor failed (tank_mod.sensor_watch): the warning's kind, and since when. `tank_assumed`:
    fallback mode, counted by its fill rate, and the pump can run dry if it isn't really filling; `tank_held`: no rate
    to go on by, or (`tank_held_low`) its level last read low, so nothing refills the count and the watering ends at
    the reserve. None when it works or merely has nothing to report, and in Off."""
    t = state.tank
    if t.silence.told is None or not settings.has_tank or state.mode is Mode.OFF:
        return None
    kind = "tank_assumed" if not tank_mod.held(t) else "tank_held_low" if settings.tank.fill_lpm else "tank_held"
    return kind, t.silence.told


def tank_ignored(state: State, settings: Settings) -> str | None:
    """The level sensor is ignored since Tank full was pressed against it: the warning's kind, by what counts the tank
    instead: `tank_ignored` the fill rate, `_flow` the fill flow sensor, `_held` only the runs and the button; or
    `_again`: it seems to work. It is how the install stands, so in Off too."""
    t = state.tank
    if t.ignored is None or not settings.has_tank:
        return None
    if t.ignored.again:
        return "tank_ignored_again"
    if t.source is tank_mod.Source.FLOW or t.calculated:
        return "tank_ignored_flow"
    return "tank_ignored" if settings.tank.fill_lpm else "tank_ignored_held"


def in_fallback(state: State, settings: Settings) -> bool:
    """The tank's sensor failed, and its fill rate counts it."""
    failed = tank_failure(state, settings)
    return failed is not None and failed[0] == "tank_assumed"


def starts_full(settings: Settings, fill_sensor: bool) -> bool:
    """A tank never known is counted full (a new install, or a tank added to an unlimited supply) when its float
    is assumed (a fixed fill rate) or a fill flow sensor counts it: the float keeps it full between waterings, and
    the flow says nothing until the next refill. With a level sensor alone, its first report sets it."""
    return settings.has_tank and bool(settings.tank.fill_lpm or fill_sensor)


def tank_now(settings: Settings, t: tank_mod.Tank, now: dt.datetime) -> tuple[float, bool]:
    """What the night reads of the tank: the litres above its reserve, and whether it is refilling. An
    unlimited supply (no tank, F-227) never runs short: infinite, never refilling."""
    if not settings.has_tank:
        return math.inf, False
    return tank_mod.available_l(t, now, settings.tank), t.filling


def night_water(state: State, settings: Settings, now: dt.datetime) -> tuple[float, bool]:
    """What tonight's night reads of its tank, as `tank_now`. The one place that chooses: a dry run draws on its own
    copy, by the paper's rule; any other night on the real tank, never by that rule."""
    if state.night.dry_run and state.dry_tank:
        return tank_now(on_paper(settings, state.tank), state.dry_tank, now)
    return tank_now(settings, state.tank, now)


def tank_full(state: State, settings: Settings, now: dt.datetime, *, level: tuple[float, dt.datetime] | None = None,
              fill_set: bool = False) -> State:
    """'Tank full' pressed: counted full, with a level sensor until its next report; one that contradicts it is
    ignored (`tank_mod.pressed`). `level`, `fill_set`: as for `tank_minute`. No tank: nothing."""
    if not settings.has_tank:
        return state
    return dataclasses.replace(state, tank=tank_mod.pressed(state.tank, now, settings.tank, level=level,
                                                            fill_set=fill_set))


# ---- days and months ---------------------------------------------------------------------------

def with_names(state: State, settings: Settings) -> State:
    """The zones' names as they are now, and those of the zones removed as they last were."""
    return dataclasses.replace(state, names=state.names | {z.key: z.name for z in settings.zones})


def zone_names(state: State, settings: Settings) -> dict[str, str | Message]:
    """What to call each zone by key: those in the settings, in their order, then the removed ones, said to be so."""
    here = {z.key: z.name for z in settings.zones}
    return here | {k: Message("zone.removed", {"zone": name}) for k, name in state.names.items() if k not in here}


def zone_name(state: State, settings: Settings, key: str) -> str | Message:
    return zone_names(state, settings).get(key, key)


def without_removed_zones(state: State, settings: Settings) -> State:
    """The state with zones that are no longer in the settings (removed, or their key renamed) taken out,
    so nothing looks one up (D-92). Dropped: tonight's part of each (what it still owes, its verdict, a pass of
    it under way: `ours` still has its valve, which the guard closes), its dryness, memory,
    pause and skip, its meter and its learned flow. Kept: what happened (tonight's delivered litres, the booked
    runs and the money, last nights' summaries, the all-time litres). The same state when there are none."""
    keys = {z.key for z in settings.zones}
    zoned = (state.deficits, state.memory, state.learned, state.night.owed_l, state.night.verdicts,
             state.night.reasons, state.probe_now, state.probe_sure, state.probe_watch, state.meters)
    gone = ({k for d in zoned for k in d} | state.paused | state.skip) - keys - {meter_mod.SUPPLY}
    if state.night.watering and state.night.watering.zone not in keys:
        gone.add(state.night.watering.zone)
    if not gone:
        return state
    keep = lambda d: {k: v for k, v in d.items() if k in keys}       # noqa: E731
    n = state.night
    night = dataclasses.replace(
        n, owed_l=keep(n.owed_l), verdicts=keep(n.verdicts), reasons=keep(n.reasons),
        watering=None if n.watering and n.watering.zone in gone else n.watering,
        phase=night_mod.Phase.WAITING if n.watering and n.watering.zone in gone else n.phase,
        trace=n.trace.add(tstep("zone_removed", "info", "only zones in the settings",
                                text=f"no longer in the settings: {', '.join(sorted(gone))}",
                                zones=sorted(gone))) if n.night else n.trace)
    return dataclasses.replace(state, deficits=keep(state.deficits), memory=keep(state.memory),
                               learned=keep(state.learned),
                               meters={k: m for k, m in state.meters.items() if k in keys | {meter_mod.SUPPLY}},
                               paused=state.paused & keys, skip=state.skip & keys,
                               probe_now=keep(state.probe_now), probe_sure=keep(state.probe_sure),
                               probe_watch=keep(state.probe_watch), night=night)


def probe_key(zone: str, entity: str) -> str:
    """What a probe's memory goes by: its line is fitted to its zone's balance, so in two zones it has two."""
    return f"{zone}/{entity}"


def probe_memories(state: State, zone: str) -> dict[str, dryness_mod.Memory]:
    """The memory of each of the zone's probes, by entity."""
    at = probe_key(zone, "")
    return {k.removeprefix(at): m for k, m in state.probe_memory.items() if k.startswith(at)}


def without_unused_probes(state: State, probes: dict[str, list[str]]) -> State:
    """The probes' state kept only for what is still set (P1): `probes` is each zone's probe entities. A zone
    without probes has no probe value or watch; a probe taken off forgets its line. The same state when
    nothing is to go."""
    now = {z: v for z, v in state.probe_now.items() if probes.get(z)}
    sure = {z: v for z, v in state.probe_sure.items() if probes.get(z)}
    watch = {z: w for z, w in state.probe_watch.items() if probes.get(z)}
    had = state.probe_memory                    # up to 2026.12.11 by the probe alone
    memory = {k: m for z, ids in probes.items() for e in ids if (m := had.get(k := probe_key(z, e), had.get(e)))}
    if (now, sure, watch, memory) == (state.probe_now, state.probe_sure, state.probe_watch, state.probe_memory):
        return state
    return dataclasses.replace(state, probe_now=now, probe_sure=sure, probe_watch=watch, probe_memory=memory)


def new_day(state: State, settings: Settings, today: dt.date) -> State:
    """Once a day after midnight: the extreme counter, and the billing month
    closes when a new one starts."""
    watch = next((z.key for z in settings.zones if z.watch_extreme), settings.zones[0].key if settings.zones else None)
    ex = state.extreme if watch is None else budget.extreme_day(state.extreme, used(state, settings, watch),
                                                                settings.extreme, today)
    start, _ = budget.billing_month(today, settings.budget.reading_day)
    closed, meters = state.closed, state.meters
    if state.month_start and start != state.month_start:
        closed = (closed + (_close(state, settings, state.month_start, start, metered_m3(state)),))[-13:]
        meters = meter_mod.turn(meters)
    opened = state.opened
    if opened is None or opened.day < start:
        opened = MonthOpen(today, dict(state.deficits), state.last_hour, dict(state.memory))
    return dataclasses.replace(state, extreme=ex, closed=closed, month_start=start, meters=meters, opened=opened)


def dry_from(state: State, mode: Mode, now: dt.datetime) -> MonthOpen | None:
    """`State.dry_from` once `mode` is chosen: from Dry run on, the month's replay stands for Live (F-228). Kept
    through Off, which waters nothing either; Live ends it."""
    if mode is Mode.LIVE:
        return None
    if mode is not Mode.DRY_RUN or state.mode is Mode.DRY_RUN or state.dry_from is not None:
        return state.dry_from
    return MonthOpen(now.date(), dict(state.deficits), state.last_hour, dict(state.memory), now)


def metered_m3(state: State) -> float | None:
    """What the supply's meter counted this billing month (F-214)."""
    m = state.meters.get(meter_mod.SUPPLY)
    return None if m is None or m.month_l is None else m.month_l / 1000


def _reclose(state: State, settings: Settings, day: dt.date) -> State:
    """A run that began before the billing month's turn and was booked after it (a pass across midnight,
    F-220): a run belongs to its start's date, so its closed month is worked out again with it (a metered month
    keeps what its meter counted)."""
    start, end = budget.billing_month(day, settings.budget.reading_day)
    closed = tuple(_close(state, settings, start, end, m.metered_m3) if m.start == start else m
                   for m in state.closed)
    return dataclasses.replace(state, closed=closed)


def _close(state: State, settings: Settings, start: dt.date, end: dt.date, metered_m3: float | None) -> ClosedMonth:
    use = budget.month_use(list(state.runs), start, end, metered_m3)
    irr = sum(use.irrigation_l.values()) / 1000
    house = budget.house_m3(use, settings.budget)
    return ClosedMonth(start, house + irr, irr, tariff.extra(house + irr, irr, settings.tariff),
                       estimated=metered_m3 is None or use.estimated, metered_m3=metered_m3)


def shown_plan(state: State) -> Plan | None:
    """The plan, while it is for a night that hasn't begun (shown in its place until then)."""
    p, n = state.plan, state.night
    return p if p and (n.night is None or p.summary.night > n.night) else None


PLAN_OLD = dt.timedelta(minutes=90)     # it is made again every hour: an older one wasn't (writer's default)


def plan_lost(state: State, now: dt.datetime, failed: bool) -> bool:
    """The next night's plan couldn't be made (`failed`), or is older than its hourly renewal allows."""
    p = shown_plan(state)
    return not night_mod.under_way(state.night) and (failed or p is not None and now - p.at > PLAN_OLD)


def month_use(state: State, settings: Settings, today: dt.date) -> budget.MonthUse:
    """What the billing month under way has used."""
    start, nxt = budget.billing_month(today, settings.budget.reading_day)
    return budget.month_use(list(state.runs), start, nxt, metered_m3(state))


def money(state: State, settings: Settings, today: dt.date) -> budget.Money:
    return budget.money(settings, today, month_use(state, settings, today), list(state.closed), care=state.care)


# ---- soil probes (F-221) -----------------------------------------------------------------------

def used(state: State, settings: Settings, zone: str) -> float:
    """The dryness used for `zone` (D-41): the own balance, blended with the probes' value by the trust when
    the probes have one. Made where it is read, so the balance never takes their word for its own."""
    return dryness_mod.blend(state.deficits.get(zone, 0.0), state.probe_now.get(zone),
                             trust_used(state, settings, zone) / 100)


def trust_used(state: State, settings: Settings, zone: str) -> float:
    """The trust the zone's probes have now (%): the setting, and a part of it while their lines are young (D-98)."""
    return settings.zone_setting(zone, "trust") * state.probe_sure.get(zone, 1.0) if zone in state.probe_now else 0.0


def carried(state: State, settings: Settings) -> dict[str, float]:
    """The zones whose probes carry them through missing rain figures (Q-90), and what those probes say (mm):
    not at trust 0, where they only observe, nor with a line still young: here they decide alone."""
    return {z: mm for z, mm in state.probe_now.items()
            if settings.zone_setting(z, "trust") > 0 and state.probe_sure.get(z, 1.0) >= 1}


def rain_held(state: State, settings: Settings) -> list[str]:
    """The zones that missing rain figures hold back now (F-008), whatever their dryness."""
    if state.rain_known:
        return []
    by_probes = carried(state, settings)
    return [z.key for z in settings.zones if z.key not in by_probes]


def dryness(state: State, settings: Settings, readings: dict[str, list[dryness_mod.Reading]],
            now: dt.datetime) -> dict[str, dryness_mod.Dryness]:
    """Each zone's probes as shown (its sensor): the balance, the probes, the trust, and each probe."""
    return {z: dryness_mod.assess(settings.zone(z), settings.zone_setting(z, "trust"), rs, probe_memories(state, z),
                                  state.probe_watch.get(z, dryness_mod.Watch()), state.deficits[z], now)
            for z, rs in readings.items() if z in state.deficits}


def used_all(state: State, settings: Settings) -> dict[str, float]:
    return {k: used(state, settings, k) for k in state.deficits}


def probes(state: State, settings: Settings, readings: dict[str, list[dryness_mod.Reading]], now: dt.datetime,
           rain: list[tuple[dt.datetime, float | None]], learn: bool = True, names: dict[str, str] | None = None
           ) -> tuple[State, list[Message]]:
    """The soil probes' step: hourly with `learn` (after the balance's hours, `rain` the hours just applied),
    and with `learn` off when tonight or the plan is decided (the probes' value now, nothing remembered).
    `readings`: each zone with probes set, its probes. A zone without probes is left alone. `names`: the
    probes' own, by entity."""
    readings = {z: r for z, r in readings.items() if z in state.deficits and r}
    if not readings:                    # no zone has probes (any more): nothing of them stays in the blend (P1)
        if not (state.probe_now or state.probe_watch):
            return state, []
        return dataclasses.replace(state, probe_now={}, probe_sure={}, probe_watch={}), []
    now_mm: dict[str, float] = {}       # only the zones with probes now have a probe value (P1)
    sure: dict[str, float] = {}
    if not learn:
        for z, rs in readings.items():
            d = dryness_mod.assess(settings.zone(z), settings.zone_setting(z, "trust"), rs, probe_memories(state, z),
                                   state.probe_watch.get(z, dryness_mod.Watch()), state.deficits[z], now)
            if d.probe_mm is not None:
                now_mm[z], sure[z] = d.probe_mm, d.sure
        return dataclasses.replace(state, probe_now=now_mm, probe_sure=sure), []
    since = now - dt.timedelta(hours=24)
    fell = [(t, mm or 0.0) for t, mm in rain]
    kept = tuple(x for x in (*state.probe_rain, *fell) if x[0] > since)
    rain_24 = sum(mm for _, mm in kept)
    memory, watches, out = dict(state.probe_memory), {z: w for z, w in state.probe_watch.items() if z in readings}, []
    for z, rs in readings.items():
        w = watches.get(z, dryness_mod.Watch())
        after = w.stepped_at or now - dt.timedelta(hours=1)
        ended = [r for r in state.runs if r.zone == z and after < r.end <= now]
        d, mine, w, news = dryness_mod.learn(
            settings.zone(z), settings.zone_setting(z, "trust"), rs, probe_memories(state, z), w, state.deficits[z],
            now, rain_mm=sum(mm for _, mm in fell), rain_24_mm=rain_24, watered=any(r.real for r in ended),
            rain_known=state.rain_known)
        watches[z] = w
        memory |= {probe_key(z, e): m for e, m in mine.items()}
        if d.probe_mm is not None:
            now_mm[z], sure[z] = d.probe_mm, d.sure
        out += [Message(f"log.probe_line.{p.line.kind}", {
            "zone": settings.zone(z).name, "probe": (names or {}).get(p.entity, p.entity),
            **({"soaked": figure(round(p.soaked, 1), "g"), "dry": figure(round(p.dry, 1), "g")}
               if p.line.counts else {})}) for p in news]
    return dataclasses.replace(state, probe_memory=memory, probe_watch=watches, probe_now=now_mm, probe_sure=sure,
                               probe_rain=kept), out


def unread(state: State, settings: Settings, probes: dict[str, list[str]]) -> dict[str, list[str]]:
    """The probes whose past is still to be read (`probes_past`), by zone: a new one, one from before its past was
    read at all, and each of a zone whose crop coefficient has changed, as that changes what the past says."""
    return {z: new for z, ids in probes.items() if z in state.deficits and (new := [
        e for e in ids if (m := state.probe_memory.get(probe_key(z, e))) is None or m.past_kc != settings.zone(z).kc])}


def probes_past_from(state: State, now: dt.datetime) -> dt.datetime:
    """The first hour the probes' past is learned from: PAST_DAYS ago, and none that begins before the day after the
    install, as what watered the zones then isn't known."""
    installed = dt.datetime.combine(state.installed + dt.timedelta(days=1), dt.time(), now.tzinfo)
    begins = clock.hour(installed)
    return max(clock.hour(now) - dt.timedelta(days=PAST_DAYS),
               begins if begins == installed else begins + dt.timedelta(hours=1))


def probes_past(state: State, settings: Settings, unread: dict[str, list[str]], rows: list[Hour],
                past: dict[str, dict[dt.datetime, tuple[float, float, float]]], start: dt.datetime, tz: dt.tzinfo
                ) -> State:
    """The state with the lines of the `unread` probes learned from what the recorder kept: `rows`, the station's
    hours from SPIN_UP_DAYS before `start`, and `past`, each probe's hourly (mean, lowest, highest) reading. The
    balance is worked out again from the weather and the real waterings: its own sensor's past has the probes in it.
    What was learned of them before goes: the past has those days too. No `rows`: no past to learn from."""
    memory, watches, rows = dict(state.probe_memory), dict(state.probe_watch), sorted(rows, key=lambda h: h.start)
    hourly = [(h, et0.normal_hour(settings.budget.et0_normal, h.start.astimezone(tz).month) if e is None else e)
              for h in rows for e in (_et0(settings, h, tz),)]
    for z, ids in unread.items():
        zone, deficit, w = settings.zone(z), 0.0, dryness_mod.Watch(watched_since=start)
        runs = sorted((r for r in state.runs if r.zone == z and r.real), key=lambda r: r.end)
        new, seen = {e: dryness_mod.Memory() for e in ids}, {}
        last_24: list[float | None] = []
        for h, e in hourly:
            end = h.start + dt.timedelta(hours=1)
            deficit = balance.hour(deficit, zone, et0_mm=e, rain_mm=rain.effective(h.rain_mm or 0.0, et0_mm=e))
            ran = [r for r in runs if h.start < r.end <= end]
            for r in ran:
                deficit = balance.credit({z: deficit}, settings, z, r.litres or 0.0)[z]
            last_24 = [*last_24, h.rain_mm][-24:]
            w = dryness_mod.soil(w, deficit, end, rain_mm=h.rain_mm or 0.0, rain_24_mm=sum(x or 0.0 for x in last_24),
                                 watered=bool(ran), rain_known=last_24.count(None) <= RAIN_GAP_HOURS)
            for entity in ids:
                got = past.get(entity, {}).get(h.start) if h.start >= start else None
                step = None
                if got is not None:
                    mean, low, high = got
                    was = seen.get(entity)
                    moves = (high - low, *(() if was is None else (abs(low - was[1]), abs(high - was[2]))))
                    step = min((x for x in moves if x), default=None)
                    seen[entity] = got
                good = got is not None and 0 < got[1] and got[2] < 100
                new[entity] = dryness_mod.take(new[entity], zone, w, deficit, end, got[0] if good else None, step)
        for entity, m in new.items():
            had = memory.get(key := probe_key(z, entity), dryness_mod.Memory())
            memory[key] = dataclasses.replace(had, now=m.now, downs=m.downs, past_kc=zone.kc, told=())
        if rows:
            watches[z] = dataclasses.replace(watches.get(z, dryness_mod.Watch()), wet_at=w.wet_at or start, full=w.full,
                                             unknown_at=w.unknown_at)
    return dataclasses.replace(state, probe_memory=memory, probe_watch=watches)


# ---- tonight -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Outlook:
    """What the window's start reads besides the state."""

    forecast_rain_mm: float | None = None
    soil: dict[str, float | None] = field(default_factory=dict)
    rain_source: rain.Source | None = None
    rain_record_short: bool = False
    forecast_failed: bool = False      # set, but its call failed (F-224)
    ahead: limit_mod.Ahead = field(default_factory=limit_mod.Ahead)   # the evaporation and rain ahead (F-200)


@dataclass(frozen=True)
class Basis:
    """What night `State.night` was decided from, as it was then and as nothing else keeps it."""

    at: dt.datetime
    outlook: Outlook
    deficits: dict[str, float]
    probe_now: dict[str, float]
    memory: dict[str, ZoneMemory]
    skip: frozenset[str] = frozenset()
    force: force_mod.Force | None = None
    pressed: bool = False               # begun by 'now' (F-233), not by its window
    probe_sure: dict[str, float] = field(default_factory=dict)


def station_record(state: State, before: dt.date) -> list[tuple[dt.date, float, float, float]]:
    """The station's whole days before `before`, as limit.make_ahead takes them."""
    return [(d, e, tx, tn) for d, e, tx, tn, n in state.station_days if d < before and n >= STATION_DAY_HOURS]


def fallbacks(state: State, outlook: Outlook) -> dict[str, str]:
    """Each input on its fallback now, and which (F-224), for the trace."""
    keys = [k for _, k in state.gaps]
    count = {k: keys.count(k) for k in set(keys) | {"rain"}}
    out = {k: f"{count[k]} h of the last 24 from the month's normal" for k in gap_inputs(state)}
    if count["rain"]:
        out["rain"] = f"{count['rain']} h of the last 24 unknown (counted as no rain)"
    if outlook.forecast_failed:
        out["forecast"] = "unavailable: no rain hold"
    return out


def done_mm(state: State, settings: Settings, night: dt.date) -> dict[str, float]:
    """What each zone already had on night `night` (mm): its real runs, and in a dry run its paper ones. A
    forced watering (F-233) tops it up to the zone's maximum dose at most."""
    out: dict[str, float] = {}
    for r in state.runs:
        if r.watering_night == night and r.litres and (r.real or state.mode is Mode.DRY_RUN):
            out[r.zone] = out.get(r.zone, 0.0) + r.litres
    return {z.key: out[z.key] / z.area_m2 for z in settings.zones if z.key in out and z.area_m2 > 0}


def outside(state: State, night: dt.date) -> tuple[dict[str, float], frozenset[str]]:
    """What someone else gave each zone since last night began, before night `night` (F-213), and the zones some
    of it is estimated for."""
    out: dict[str, float] = {}
    runs = [r for r in state.runs
            if r.outside and r.litres and night - dt.timedelta(days=1) <= r.watering_night <= night]
    for r in runs:
        out[r.zone] = out.get(r.zone, 0.0) + r.litres
    return out, frozenset(r.zone for r in runs if r.estimated)


def own_watering(state: State, settings: Settings, night: dt.date) -> frozenset[str]:
    """The zones that night `night` watered (F-005: a minimum dose) without anyone else's water."""
    return frozenset(z.key for z in settings.zones if z.area_m2 > 0 and z.dose_min_mm * z.area_m2 <= sum(
        r.litres or 0.0 for r in state.runs if r.zone == z.key and r.real and not r.outside
        and r.watering_night == night))


def tonight(state: State, settings: Settings, night: dt.date, outlook: Outlook,
            force: force_mod.Force | None = None) -> planner.Tonight:
    theirs, estimated = outside(state, night)
    return planner.Tonight(night, used_all(state, settings), money(state, settings, night), care=state.care,
                           rain_known=state.rain_known, forecast_rain_mm=outlook.forecast_rain_mm,
                           soil=outlook.soil, rain_source=outlook.rain_source,
                           rain_record_short=outlook.rain_record_short, forecast_failed=outlook.forecast_failed,
                           fallbacks=fallbacks(state, outlook), skip=state.skip, paused=state.paused,
                           flows=water.flows(settings, state.learned), extreme=state.extreme.on,
                           probes={z: (state.deficits.get(z, 0.0), state.probe_now.get(z),
                                       trust_used(state, settings, z)) for z in state.probe_watch | state.probe_now},
                           carried=carried(state, settings),
                           force=force, done_mm=done_mm(state, settings, night) if force else {},
                           ahead=outlook.ahead, outside_l=theirs, outside_estimated=estimated,
                           own_watering=own_watering(state, settings, night - dt.timedelta(days=1)))


def forced_for(state: State, night: dt.date) -> force_mod.Force | None:
    """'Tonight' pressed for this night (F-233)."""
    f = force_mod.mark(state)
    return f if f is not None and f.night == night else None


def begin_night(state: State, settings: Settings, night: dt.date, window_end: dt.datetime | None,
                outlook: Outlook, *, window: night_mod.NightWindow | None = None,
                tz: dt.tzinfo | None = None) -> State:
    """The window opens: decide, and start the night in the current mode. The
    switch 'skip tonight' is spent once it has been read. A night is its date: a second start for the
    night already begun (the window's start in the hour that repeats as clocks go back) changes nothing.
    With the resolved `window` (F-220) the trace says how its edges were set, and a night with no time at
    all (an empty window, or no sun times) gets its verdicts and stops at its first step with that reason."""
    if state.night.night == night:
        return state
    return _begin(state, settings, night, window_end, outlook, window=window, tz=tz, force=forced_for(state, night))


def begin_forced(state: State, settings: Settings, w: night_mod.NightWindow, outlook: Outlook,
                 force: force_mod.Force, tz: dt.tzinfo | None = None) -> State:
    """'Now' (F-233): a forced night begins at once, as night `w.night` (the watering night it is in, already
    begun or not), from `w.start` (now) to `w.end` (when it gives up). Refused before this (force.refused)
    while a night is under way."""
    return _begin(state, settings, w.night, w.end, outlook, window=w, tz=tz, force=force)


def _begin(state: State, settings: Settings, night: dt.date, window_end: dt.datetime | None, outlook: Outlook,
           *, window: night_mod.NightWindow | None, tz: dt.tzinfo | None,
           force: force_mod.Force | None) -> State:
    t = tonight(state, settings, night, outlook, force)
    verdicts, memory = planner.decide(settings, t, state.memory)
    if state.mode is Mode.OFF:
        memory = state.memory            # a preview teaches the planner nothing
    end = window_end if window_end is not None else (window.end or window.start) if window else None
    if end is not None and tz is not None:
        end = clock.local(end, tz)                      # kept as local time, as before F-220
    window = local_window(window, tz)                  # and so shown in the trace
    ns = night_mod.begin(night, end, verdicts, state.mode, planner.inputs(settings, t, verdicts),
                         flows=water.flows(settings, state.learned), waits=settings.waits,
                         window=window, window_text=None if force or window is None or tz is None
                         else night_mod.window_text(window, settings.window, tz), force=force,
                         weights_of={z.key: z.weight for z in settings.zones})
    dry = state.tank if state.mode is Mode.DRY_RUN else None
    skip = state.skip if force and state.forced is not force else frozenset()     # 'now' leaves tonight's skip
    start, nxt = budget.billing_month(night, settings.budget.reading_day)
    gone = gone_mod.check(settings, state.gone, night=night, at=window.start if window else None,
                          mode=state.mode, care=state.care, m=t.money, dryness=t.deficits, paused=state.paused,
                          extra_l=budget.extra(state.runs, start, nxt, settings)[1], forced=force is not None)
    waited = night_mod.Wait.TANK in state.night.waits_min and not state.night.dry_run    # on paper: its own tank
    at = window.start if window else end
    empty = at is not None and tank_mod.available_l(state.tank, at, settings.tank) <= 0
    basis = Basis(window.start, outlook, state.deficits, state.probe_now, state.memory, state.skip, force,
                  pressed=force is not None and state.forced is not force, probe_sure=state.probe_sure
                  ) if window and window.start else None
    return dataclasses.replace(state, night=ns, basis=basis, memory=memory, skip=skip, dry_tank=dry, plan=None,
                               forced=_unspent(state.forced, night), gone=gone,
                               tank=tank_mod.new_night(state.tank, waited, empty))


def replanned_end(state: State, was: Settings, settings: Settings, now: dt.datetime, tz: dt.tzinfo,
                  sun: night_mod.SunTable) -> dt.datetime | None:
    """When the night under way ends if the settings change from `was` now: None when the new window isn't open."""
    n, b = state.night, state.basis
    if b is None or b.pressed or settings.window == was.window:
        return n.window_end
    return next((clock.local(w.end, tz) for i in (-1, 0, 1) if not (
        w := night_mod.window(n.night + dt.timedelta(days=i), settings.window, tz, sun)).problem
        and w.start <= now < w.end), None)


def replan(state: State, was: Settings, settings: Settings, now: dt.datetime, tz: dt.tzinfo,
           sun: night_mod.SunTable) -> State:
    """The settings change from `was` while a night is under way: the rest of it by the new ones (F-232, D-68). The
    planner decides the night as it began twice, by each, and `night.replanned` takes over what differs, so a setting
    that decides nothing tonight moves nothing. The end is that of the window open now; when none is, the night ends."""
    n, b = state.night, state.basis
    if b is None or not night_mod.under_way(n) or n.no_window:
        return state
    end = replanned_end(state, was, settings, now, tz, sun) or clock.local(now, tz)

    def decided(s: Settings) -> dict[str, planner.Verdict]:
        began = dataclasses.replace(           # its zones are these settings': one may be gone since, or new
            state, deficits={z.key: b.deficits.get(z.key, 0.0) for z in s.zones}, probe_now=b.probe_now,
            probe_sure=b.probe_sure, skip=b.skip, runs=tuple(r for r in state.runs if r.end <= b.at))
        return planner.decide(s, tonight(began, s, n.night, b.outlook, b.force), b.memory)[0]
    old, new = decided(was), decided(settings)
    night = night_mod.replanned(n, old, new, end, clock.local(now, tz), {z.key: z.weight for z in settings.zones})
    return state if night is n else dataclasses.replace(state, night=night)


def local_window(w: night_mod.NightWindow | None, tz: dt.tzinfo | None) -> night_mod.NightWindow | None:
    """A resolved window's instants in local time (they resolve in UTC), as a night and a plan show them."""
    if w is None or tz is None:
        return w
    return dataclasses.replace(w, start=w.start and clock.local(w.start, tz), end=w.end and clock.local(w.end, tz))


def _last_begun(state: State) -> dt.date | None:
    """The latest night begun, or used up by the forced 'now' before it."""
    return state.night.took or state.night.night


def begun(state: State, night: dt.date) -> bool:
    """Night `night` has begun (or a later one has), or won't: nights begin in date order."""
    return (last := _last_begun(state)) is not None and last >= night


def night_due(state: State, settings: Settings, now: dt.datetime, tz: dt.tzinfo,
              sun: night_mod.SunTable) -> night_mod.NightWindow | None:
    """The night to begin now (F-220): one not begun whose window is open, so a start missed while Home
    Assistant was down is begun late, inside the window (Q-19). Last night's first (a window across
    midnight still open), then tonight's, then tomorrow's (a start moved to the evening before by a
    negative offset), passing over a night already begun. A night not begun whose start is still to come
    holds the later ones back, so each night begins once and in order: a night with no time today never
    takes the place of last night's, still to come. A night with no time at all begins at its start (an
    empty window, or no sun to end it) or on its date (no start either; or the day after, next in line, when
    the night before ran over a whole day), and stops at once. One that a forced 'now' used up comes as `taken`: it is
    for `take`, not to begin. None while a night is under way."""
    if state.night.night is not None and state.night.phase not in (night_mod.Phase.IDLE, night_mod.Phase.DONE):
        return None
    d = now.astimezone(tz).date()
    for night in (d - dt.timedelta(days=1), d, d + dt.timedelta(days=1)):
        if begun(state, night):
            if night == _last_begun(state) and not (w := night_mod.window(night, settings.window, tz, sun)).problem \
                    and now < w.end:
                return None                          # its window is still open (in Off, a night sits idle)
            continue
        w = night_mod.window(night, settings.window, tz, sun)
        if w.start is not None and now < w.start:
            return None                              # an earlier night still to come holds the later back
        if w.problem is not None:                    # no time: it stops at once, at its start or on its date
            if now < w.start + dt.timedelta(days=1) if w.start is not None else night == d or (
                    night < d and state.night.night == night - dt.timedelta(days=1)):
                return w
        elif uses_up(state.night, w):
            return dataclasses.replace(w, taken=True)
        elif now < w.end:
            return w
    return None


def uses_up(n: NightState, w: night_mod.NightWindow) -> bool:
    """The forced 'now' that is over used up the night of window `w`, which had opened meanwhile (D-89): it was stopped,
    whatever stopped it, for no stop lets another night water a minute later; or it left no time for a pass. One that
    gave up is over when its 6 hours are, and a margin: the night would take its alert away before anyone sees it."""
    if not n.pressed or n.ended is None:
        return False
    margin = dt.timedelta(minutes=night_mod.WINDOW_MARGIN_MIN)
    if n.stopped == night_mod.Stop.FORCE_GAVE_UP:
        return n.window_end + margin >= w.start
    return n.ended >= w.start and (n.stopped is not None or w.end - n.ended < margin + dt.timedelta(minutes=1))


def take(state: State, night: dt.date) -> State:
    """The night that the last one, a forced 'now', used up: it never begins, and what was set for it is spent, as by
    any night that begins. The forced one stays the last night, so what it says stays until the next begins."""
    return dataclasses.replace(
        state, night=dataclasses.replace(state.night, took=night), plan=None, skip=frozenset(),
        nights=state.nights[:-1] + tuple(dataclasses.replace(n, took=night) if n.night == state.night.night else n
                                         for n in state.nights[-1:]),
        forced=_unspent(state.forced, night))


def _unspent(forced: force_mod.Force | None, night: dt.date) -> force_mod.Force | None:
    """'Tonight' is spent when its night begins."""
    return None if forced is None or forced.night is None or forced.night <= night else forced


def regular_after(state: State, settings: Settings, now: dt.datetime, tz: dt.tzinfo, sun: night_mod.SunTable) -> bool:
    """A forced 'now' is under way and the next night's window isn't open yet: stopped now, that night goes on."""
    if not (state.night.pressed and night_mod.under_way(state.night)):
        return False
    start = next_night(now, settings, tz, sun, state).start
    return start is None or now < start


def booked_to(state: State, opened: dt.datetime, start: dt.datetime, settings: Settings, tz: dt.tzinfo,
              sun: night_mod.SunTable) -> dt.date:
    """The night a run of ours belongs to: the last one, when its valve opened since that began, whatever the clock says
    (a forced 'now' waters past the next window's opening, D-89); else, as anyone's, the clock's."""
    n, b = state.night.night, state.basis
    return n if n is not None and b is not None and opened >= b.at else watering_night(start, settings, tz, sun)


def next_night(now: dt.datetime, settings: Settings, tz: dt.tzinfo, sun: night_mod.SunTable,
               state: State | None = None) -> night_mod.NightWindow:
    """The next night (F-220): the first whose window hasn't ended, and that hasn't begun nor been used up."""
    d = now.astimezone(tz).date()
    for i in range(-1, 3):
        night = d + dt.timedelta(days=i)
        if state is not None and begun(state, night):
            continue
        w = night_mod.window(night, settings.window, tz, sun)
        if state is not None and w.problem is None and uses_up(state.night, w):
            continue
        if w.problem is night_mod.NoWindow.NO_SUN:
            ends = dt.datetime.combine(night + dt.timedelta(days=1), dt.time(), tz)    # it begins on its date
        else:
            ends = max(w.start, w.end)                     # an empty window "ends" at its start
        if ends > now:
            return w
    return night_mod.window(d + dt.timedelta(days=3), settings.window, tz, sun)


def watering_night(when: dt.datetime, settings: Settings, tz: dt.tzinfo, sun: night_mod.SunTable) -> dt.date:
    """The night a run at `when` belongs to (F-220, Q-18): the one whose window start is the latest at or
    before it. With a window from 00:05 that is the calendar date (from 00:05); with one from 22:00, a run
    at 18:00 belongs to the night before."""
    d = when.astimezone(tz).date()
    for i in (1, 0, -1, -2):
        night = d + dt.timedelta(days=i)
        start = night_mod.window(night, settings.window, tz, sun).start
        if start is not None and start <= when:
            return night
    return d


def simulate(settings: Settings, verdicts: dict[str, planner.Verdict], *, start: dt.datetime | None,
             end: dt.datetime | None, tank: tank_mod.Tank, flows: dict,
             wind=lambda _t: 0.0, inputs: tuple = (), window: night_mod.NightWindow | None = None,
             tz: dt.tzinfo | None = None, force: force_mod.Force | None = None) -> tuple[Summary, dt.datetime]:
    """A dry-run night minute by minute on the reckoned tank (the float's
    assumed refill and the house's draw), calm unless `wind` gives a mean
    km/h by minute. Returns its summary and the minute it ended. A `window` with no time at all stops at
    once with its reason (F-220)."""
    night = window.night if window is not None else start.date()
    text = night_mod.window_text(window, settings.window, tz) if window is not None and tz is not None \
        and not force else None
    if start and end:
        end = min(end, start + LONGEST_NIGHT)
    ns = night_mod.begin(night, end or start, verdicts, Mode.DRY_RUN, inputs, flows=flows, waits=settings.waits,
                         window=window, window_text=text, force=force,
                         weights_of={z.key: z.weight for z in settings.zones})
    now, summary = start or dt.datetime.combine(night, dt.time(), tz or dt.UTC), None

    def shown(t: dt.datetime) -> dt.datetime:              # by the clocks as they are then, if they change meanwhile
        return clock.local(t, tz) if tz is not None else t

    def apply(acts) -> None:
        nonlocal tank, summary
        for a in acts:
            if isinstance(a, night_mod.Book):
                tank = tank_mod.book(tank, a.zone, a.minutes, a.litres)
            elif isinstance(a, night_mod.Finished):
                summary = a.summary

    while ns.phase is not night_mod.Phase.DONE:
        if settings.has_tank:
            tank = tank_mod.assume_fill(tank, now, 1, settings.tank)
        available, filling = tank_now(settings, tank, now)
        snap = night_mod.Snapshot(now=now, tank_available_l=available,
                                  tank_filling=filling, wind_mean_kmh=wind(now),
                                  gust_kmh=0.0)
        ns, acts = night_mod.step(ns, snap, settings, Mode.DRY_RUN, flows)
        apply(acts)
        if (gap := night_mod.wake_at(ns)) is not None and now < gap < now + dt.timedelta(minutes=1):
            ns, acts = night_mod.gap_end(ns, dataclasses.replace(
                snap, now=shown(gap), tank_available_l=tank_now(settings, tank, gap)[0]), settings, Mode.DRY_RUN, flows)
            apply(acts)
        now = shown(now + dt.timedelta(minutes=1))
    return summary, now - dt.timedelta(minutes=1)


def plan(state: State, settings: Settings, now: dt.datetime,
         window: tuple[dt.datetime, dt.datetime] | night_mod.NightWindow, outlook: Outlook,
         tz: dt.tzinfo | None = None, force: force_mod.Force | None = None) -> Plan:
    """What the next night would do if it began now: the planner's verdicts
    (its memory untouched) run through `simulate` on today's tank, calm: in Dry run by the dry run's rule, else as
    Live counts it now, without the refills a sensor will only see later. A resolved window (F-220) with no
    time at all gives a plan that says so, with the verdicts and no passes. With `force` (F-233), or 'tonight'
    pressed for that night, it is decided by the force rules: the same calculation a forced night makes, so
    a force sensor shows what the press would do."""
    w = window if isinstance(window, night_mod.NightWindow) else night_mod.NightWindow(
        window[0].date(), window[0], window[1])
    w = local_window(w, tz)
    force = force or forced_for(state, w.night)
    t = tonight(state, settings, w.night, outlook, force)
    verdicts, _ = planner.decide(settings, t, state.memory)
    by = on_paper(settings, state.tank) if state.mode is Mode.DRY_RUN else held_low(settings, state.tank)
    summary, _ = simulate(by, verdicts, start=w.start, end=w.end, tank=state.tank,
                          flows=water.flows(settings, state.learned),
                          inputs=planner.inputs(settings, t, verdicts), window=w, tz=tz, force=force)
    m = money(state, settings, w.night)
    got = summary.delivered_l
    paid = {k: min(v, verdicts[k].budget_l) if force else v for k, v in got.items()}
    over = {k: v - paid[k] for k, v in got.items()}
    cost = tariff.added(m.house_m3, m.irrigation_m3, sum(got.values()), settings.tariff)
    budget_cost = tariff.added(m.house_m3, m.irrigation_m3, sum(paid.values()), settings.tariff)
    extra_cost = None if cost is None or budget_cost is None else cost - budget_cost
    return Plan(now, summary, cost, budget_cost, extra_cost, paid, over, w.start)


def now_window(state: State, settings: Settings, now: dt.datetime, tz: dt.tzinfo,
               sun: night_mod.SunTable) -> night_mod.NightWindow:
    """'Now' (F-233): the forced night's window. It is the watering night `now` is in (a later night already
    begun stays its own), from now until it gives up, whatever the settings' window does meanwhile (D-89)."""
    night = watering_night(now, settings, tz, sun)
    if state.night.night is not None and state.night.night > night:
        night = state.night.night
    return night_mod.NightWindow(night, now, now + dt.timedelta(hours=force_mod.GIVES_UP_H),
                                 start_by=night_mod.PRESSED, end_by="gives_up")


def remember_night(state: State, summary: Summary) -> State:
    """Keep the last NIGHTS_KEPT nights; only the newest keeps its trace (the store stays small)."""
    older = tuple(dataclasses.replace(n, trace=NightTrace()) for n in state.nights)
    return dataclasses.replace(state, nights=(older + (summary,))[-NIGHTS_KEPT:])


def apply_night(state: State, settings: Settings, night: NightState, actions: list, source: str) -> State:
    """A night's new state and what its actions change in the kept state: a Book is a run under `source`
    (the integration's dry run books "dry_run"; the simulator, as Live would, books as real), a Finished
    night is kept. Open, Close and Log change nothing here: they are the HA layer's to carry out."""
    new = dataclasses.replace(state, night=night)
    for a in actions:
        if isinstance(a, night_mod.Book):
            new = book(new, settings, a.zone, a.when + dt.timedelta(minutes=a.minutes), a.minutes, source,
                       night=night.night)
        elif isinstance(a, night_mod.Finished):
            new = remember_night(new, a.summary)
    return new
