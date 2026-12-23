"""The simulator: the integration's own core, run over many days on recorded or
made-up weather, without Home Assistant and without a valve (F-217).

    run(settings, inputs, first=, days=, tz=)   -> Result: one Day per date, and the final State

Nothing here decides anything: the balance, the planner, the night, the tank,
the ledger and the money are the same functions the integration calls. What
this module adds is the clock (`events`, Home Assistant's order of the day)
and the weather a night reads each minute (`Inputs`).

The choices it makes are open for the owner (S-1 to S-6), each in one place:

- S-1 `Accounting`: a simulated night runs on paper (a pass ends by the clock)
  and is booked as real, so the dryness, the memory and the money follow as
  they would in Live (`Accounting.AS_IF_WATERED`). `Accounting.DRY_RUN` books as the integration's dry run
  does (nothing credited), to compare with a recorded dry-run night.
- S-2, S-3 `minutes_from_hours`: an hour's mean wind is the night's 10-minute
  mean and its gust (gusts are rarely kept); an hour with rain is raining.
- S-4 `no_forecast` / `perfect_forecast`: Home Assistant keeps no past
  forecasts. A replay has none unless it asks for a perfect one.
- S-5 `start`: a new install's state on the first day: the balance spins up
  over the 30 days before it.
- S-6 `events`: wall-clock times, as Home Assistant's time triggers: a time
  that doesn't exist that day (clocks jump) doesn't fire, a repeated one
  fires twice.

Gaps in the weather are reported day by day (`Gaps`), never filled quietly.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
from dataclasses import dataclass, field
from typing import Callable

from . import balance, budget, clock, rain, tariff, water
from . import night as night_mod
from . import state as S
from .model import Care, Mode, Settings, Supply, SupplyType

MINUTE = dt.timedelta(minutes=1)
HOUR = dt.timedelta(hours=1)
NO_BAND_L = 1.0             # the float band of a tank with none set (`replayed`)
SIM = "sim"                     # the ledger's source for a simulated run booked as real


class Accounting(enum.StrEnum):
    AS_IF_WATERED = "as_if_watered"   # booked as real: the dryness, memory and money follow (S-1)
    DRY_RUN = "dry_run"         # booked as the integration's dry run: nothing credited


class Event(enum.IntEnum):
    """What Home Assistant's timers do, in the order they fire within a minute."""

    HOURLY = 0                  # hh:12:00 the hours up to the last complete one
    WINDOW = 1                  # a night's window starts: the night begins (its instant, F-220)
    NEW_DAY = 2                 # 00:00:10 the extreme counter, the billing month
    MINUTE = 3                  # hh:mm:30 the tank's minute, then the night's step


@dataclass(frozen=True)
class Minute:
    """The weather a night reads at a minute. None = unknown, as from an unavailable sensor."""

    wind_kmh: float | None = None           # as read; the night waits on its 10-minute mean
    gust_kmh: float | None = None
    raining: bool | None = None
    rain_mmh: float | None = None           # the rain measured now: the hour's total as a steady rate (D-35)
    wind_range: tuple[float, float] | None = None   # the hour's lowest and highest wind reading, if recorded


@dataclass(frozen=True)
class Inputs:
    hours: tuple[S.Hour, ...]                                   # station hours, any order; gaps allowed
    minute: Callable[[dt.datetime], Minute]                     # the weather at a minute
    forecast: Callable[[dt.datetime], float | None]             # rain ahead (mm, 48 h) from a window's start
    sun: Callable[[dt.date], night_mod.Sun]                     # a date's sunrise and sunset (F-220)
    raining_set: bool = True                                    # a 'raining' flag is set (D-35)
    rain_source: rain.Source = rain.Source.GAUGE                # where the hours' rain came from (F-223)


@dataclass(frozen=True)
class Gaps:
    """A day's station hours (local day) that weren't there or lacked a value."""

    missing: int = 0            # no row at all
    et0_filled: int = 0         # an ET0 input missing (solar by day), or no row: ET0 from the month's normal
    rain_unknown: int = 0       # no rain value: counted as no rain
    solar_missing: int = 0      # no solar value by day (part of et0_filled); with the sun down it is 0, no gap


@dataclass(frozen=True)
class Day:
    date: dt.date
    deficits_mm: dict[str, float]           # at the day's end
    past_due: frozenset[str]                # zones at or past their due mark at the day's end
    litres: dict[str, float]                # the runs that started that day (a run belongs to its start's date)
    cost: float | None                      # what those runs add to the bill, as the money counts them
    night: night_mod.Summary | None         # that night: verdicts, reasons, passes, waits, stop, trace
    gaps: Gaps = Gaps()
    assumed: frozenset[str] = frozenset()   # what its night decided inside an hour, which hours don't keep


@dataclass(frozen=True)
class Totals:
    litres: dict[str, float] = field(default_factory=dict)
    cost: float | None = 0.0
    days_past_due: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    days: tuple[Day, ...]
    state: S.State

    @property
    def totals(self) -> Totals:
        zones = {k for d in self.days for k in d.deficits_mm}
        return Totals({z: sum(d.litres.get(z, 0.0) for d in self.days) for z in sorted(zones)},
                      tariff.total(d.cost for d in self.days),
                      {z: sum(z in d.past_due for d in self.days) for z in sorted(zones)})


class Stopped(Exception):
    """The run was asked to stop (Home Assistant stopping, the entry unloading, a deadline)."""


# ---- inputs -------------------------------------------------------------------------------------

def _key(t: dt.datetime) -> int:
    return int(t.timestamp()) // 3600


def minutes_from_hours(hours: list[S.Hour] | tuple[S.Hour, ...], gusts: dict[dt.datetime, float] | None = None,
                       winds: dict[dt.datetime, tuple[float, float]] | None = None
                       ) -> Callable[[dt.datetime], Minute]:
    """Each minute reads its hour: the hour's mean wind as read each minute; the gust is the hour's
    recorded maximum (`gusts`, by the hour's start) or, without one, the mean wind (S-2, C-4); an hour
    with rain is raining (S-3), its total the rain measured as a steady rate (D-35); `winds`, the hour's
    lowest and highest wind reading, only say how sure that is (`assumed`). A missing hour is unknown,
    which the night reads as windy."""
    by = {_key(h.start): h for h in hours}
    peak = {_key(t): v for t, v in (gusts or {}).items()}
    span = {_key(t): v for t, v in (winds or {}).items()}

    def minute(now: dt.datetime) -> Minute:
        h = by.get(_key(now))
        if h is None:
            return Minute()
        return Minute(h.wind_kmh, peak.get(_key(now), h.wind_kmh), None if h.rain_mm is None else h.rain_mm > 0,
                      h.rain_mm, span.get(_key(now)))
    return minute


def snapshot(inputs: Inputs, settings: Settings, st: S.State, at: dt.datetime,
             wind: list[tuple[dt.datetime, float]]) -> night_mod.Snapshot:
    """What the night reads at `at`: that instant's weather (as Home Assistant reads its sensors when a step
    fires, on the minute's tick or between ticks), the wind's mean over its window, and the tank."""
    w, tank = inputs.minute(at), S.night_tank(st)
    return night_mod.Snapshot(
        now=at, tank_available_l=(t := S.tank_now(settings, tank, at))[0], tank_filling=t[1],
        wind_mean_kmh=night_mod.wind_mean(wind), gust_kmh=w.gust_kmh, raining=w.raining,
        raining_set=inputs.raining_set, rain_rate_mmh=w.rain_mmh,
        rain_gauge_set=inputs.rain_source is rain.Source.GAUGE)


def assumed(w: Minute, before: Minute, settings: Settings) -> frozenset[str]:
    """What a night's minute decides inside an hour that hours don't keep, so the replay assumed it.
    - rain: rain in this hour or the one before (the real rule reads the rain of the last minutes, and the
      flag when one is set; a replay has the hour's total, and the flag as on whenever it rained; with no
      flag, measured rain alone decides, Q-76);
    - wind: the hour's recorded lowest and highest readings straddle the limit, or aren't known (every
      10-minute mean lies between them, so on one side the replay decided as the night would)."""
    w_ = settings.waits
    rain = any(m.rain_mmh for m in (w, before))
    wind = w.wind_kmh is not None and (w.wind_range is None or w.wind_range[0] <= w_.wind_mean_kmh < w.wind_range[1])
    return frozenset(k for k, on in (("rain", rain), ("wind", wind)) if on)


def no_forecast(_start: dt.datetime) -> float | None:
    return None


def perfect_forecast(hours: list[S.Hour] | tuple[S.Hour, ...]) -> Callable[[dt.datetime], float | None]:
    """The rain that fell, as if foreseen exactly (S-4): the integration's own 48-hour rule on it."""
    rows = sorted((h.start, h.rain_mm, None) for h in hours)
    return lambda start: S.rain_ahead(rows, start)


def gaps(by: dict[int, S.Hour], day: dt.date, tz: dt.tzinfo, settings: Settings) -> Gaps:
    """The local day's hours, from station hours keyed by `_key`, counted by the balance's own rule
    (state.missing)."""
    start = dt.datetime.combine(day, dt.time(), tz)
    n = round((dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), tz) - start) / HOUR)
    lacks = [None if h is None else S.missing(settings, h, tz) for h in (by.get(_key(start) + i) for i in range(n))]
    et0_inputs = {"temperature", "humidity", "wind", "solar"}
    return Gaps(sum(m is None for m in lacks),
                sum(m is None or bool(et0_inputs & set(m)) for m in lacks),
                sum(m is None or "rain" in m for m in lacks),
                sum(m is not None and "solar" in m for m in lacks))


# ---- the clock -----------------------------------------------------------------------------------

def events(start: dt.datetime, end: dt.datetime, starts=()):
    """The integration's timers from `start` to `end` (aware), in order, in `start`'s zone (S-6).

    - A night begins at its window's start, an instant of `starts` (F-220: the runtime's timer at it).
    - The per-minute step runs every real minute, at :30; it also begins a night whose window is open
      and whose start was missed (F-220: `state.night_due`; in a simulation, never).
    - The hourly step follows the wall clock, at :12 (clock.HOURLY_AT_MINUTE): in a repeated hour it comes
      twice (it is idempotent: the second finds the hour already counted), in a skipped hour not at all.
    - The new day (00:00:10) comes once a day at core/clock.py's instant, as the integration schedules
      it: a time the clock skips moves forward by the change, a repeated one comes once, at its first
      occurrence. The instants of every local date the range touches are collected first, so one that
      moved forward past midnight is still found."""
    tz = start.tzinfo
    m = start.astimezone(dt.UTC).replace(second=0, microsecond=0)
    last = end.astimezone(dt.UTC)
    first_day = m.astimezone(tz).date() - dt.timedelta(days=1)
    days = [first_day + dt.timedelta(days=i) for i in range((last.astimezone(tz).date() - first_day).days + 2)]
    new_day = {clock.at(d, clock.NEW_DAY_AT, tz) for d in days}
    second = dt.timedelta(seconds=clock.MINUTE_AT_SECOND)
    late = dt.timedelta(seconds=clock.NEW_DAY_AT.second)                # the new day's seconds past its minute
    opens: dict[dt.datetime, list[dt.datetime]] = {}
    for s in starts:
        u = s.astimezone(dt.UTC)
        opens.setdefault(u.replace(second=0, microsecond=0), []).append(u)
    while m < last:
        now = [(m, Event.HOURLY)] if m.astimezone(tz).minute == clock.HOURLY_AT_MINUTE else []
        now += [(s, Event.WINDOW) for s in opens.get(m, ()) if start <= s < end]
        if m + late in new_day:
            now.append((m + late, Event.NEW_DAY))
        now.append((m + second, Event.MINUTE))
        yield from sorted(now)
        m += MINUTE


# ---- a run ---------------------------------------------------------------------------------------

def replayed(settings: Settings) -> Settings:
    """The settings a replay goes by: its tank must refill, and the sensors that count a real one aren't replayed
    (F-227). With a fixed fill rate it refills at that rate, as soon as anything is drawn when no float band is
    set. With none it would empty once and never water again, so it is left out: an unlimited supply."""
    if not settings.has_tank:
        return settings
    if not settings.tank_refills:
        return dataclasses.replace(settings, supply=Supply(SupplyType.UNLIMITED))
    if settings.tank.float_band_l is not None:
        return settings
    return dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, float_band_l=NO_BAND_L))


def start(settings: Settings, first: dt.date, tz: dt.tzinfo, care: Care = Care.NORMAL) -> S.State:
    """A new install at the first day's midnight, in Dry run (S-5), in the given care."""
    return dataclasses.replace(S.new(settings, dt.datetime.combine(first, dt.time(), tz)),
                               mode=Mode.DRY_RUN, care=care)


def run(settings: Settings, inputs: Inputs, *, first: dt.date, days: int, tz: dt.tzinfo,
        state: S.State | None = None, accounting: Accounting = Accounting.AS_IF_WATERED, traces: bool = True,
        stop: Callable[[], bool] = lambda: False, care: Care = Care.NORMAL,
        given: dict[dt.date, tuple[budget.Run, ...]] | None = None,
        outside: tuple[budget.Run, ...] = ()) -> Result:
    """`days` days from `first`, each in Home Assistant's order. Without a `state` it starts as a new
    install does, catching up on the station's hours at once; a given state just continues (its next
    hours come at :12). A night still running when the run ends counts what it has done so far.
    `traces=False` keeps each night's summary without its trace (a year of traces is several MB).
    `stop` is asked before each day and each hour in it; when it says so the run raises Stopped (an executor job
    can't be cancelled). `care` is a fresh start's; a given state keeps its own.
    `given`: nights that are not simulated: the zones got these runs instead, or none (F-228's lost nights).
    `outside`: someone else's runs, each booked once it ended (D-66): watering done, in no day's litres or cost."""
    if days < 0:
        raise ValueError("days must be 0 or more")
    by_hour = {_key(h.start): h for h in inputs.hours}
    st = state
    if st is None:                                                # Home Assistant starting: it catches up at once
        st = _hourly(start(settings, first, tz, care), settings, by_hour,
                     dt.datetime.combine(first, dt.time(), tz), tz)
        st = _before_the_range(st, settings, dt.datetime.combine(first, dt.time(), tz), tz, inputs)
    elif (w := st.night.watering) is not None and w.start.microsecond:
        # a night under way (one across midnight, F-220), taken from Home Assistant, whose timers fire a few ms
        # after their second: its running pass is put on the second, as the simulator's own ticks are, or
        # it would end a tick late
        st = dataclasses.replace(st, night=dataclasses.replace(
            st.night, watering=dataclasses.replace(w, start=w.start.replace(microsecond=0))))
    if st.probe_now or st.probe_watch or st.meters:     # no probe (F-221) or meter (F-214) readings here: the
        st = dataclasses.replace(st, probe_now={}, probe_watch={}, meters={})    # balance alone, the flows learned
    litres: dict[dt.date, dict[str, float]] = {}
    cost: dict[dt.date, float | None] = {}
    nights: dict[dt.date, night_mod.Summary] = {}
    guessed: dict[dt.date, frozenset[str]] = {}
    ends: list[tuple[dt.date, S.State]] = []
    source = SIM if accounting is Accounting.AS_IF_WATERED else "dry_run"
    wind = _wind_before(inputs, st, dt.datetime.combine(first, dt.time(), tz))   # as the integration keeps them
    theirs = sorted(outside, key=lambda r: r.end, reverse=True)
    for i in range(days):
        if stop():
            raise Stopped
        day = first + dt.timedelta(days=i)
        a, b = dt.datetime.combine(day, dt.time(), tz), dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), tz)
        starts = {w.start for d in (day - dt.timedelta(days=1), day, day + dt.timedelta(days=1))
                  if (w := night_mod.window(d, settings.window, tz, inputs.sun)).start is not None}

        def begin(due: night_mod.NightWindow, now: dt.datetime) -> None:
            nonlocal st
            if given and due.night in given:
                st = _as_given(st, settings, due.night, given[due.night])
                return
            at = due.start or now
            st = S.begin_night(st, settings, due.night, due.end, S.Outlook(
                forecast_rain_mm=inputs.forecast(at), rain_source=inputs.rain_source,
                soil={z.key: None for z in settings.zones}), window=due, tz=tz)    # no probe history
            if accounting is Accounting.AS_IF_WATERED:
                st = dataclasses.replace(st, dry_tank=None)         # booked as real: the real tank

        for t, kind in events(a, b, starts):
            now = t.astimezone(tz)
            while theirs and theirs[-1].end <= now:
                st = S.replay_outside(st, settings, theirs.pop())
            if kind is Event.HOURLY:
                if stop():
                    raise Stopped
                st = _hourly(st, settings, by_hour, now, tz)
            elif kind is Event.NEW_DAY:
                st = S.new_day(st, settings, now.date())
            elif kind is Event.WINDOW:
                if (due := S.night_due(st, settings, now, tz, inputs.sun)) is not None:
                    begin(due, now)
            else:
                st = S.tank_minute(st, settings, now)
                if (due := S.night_due(st, settings, now, tz, inputs.sun)) is not None:   # a start missed
                    begin(due, now)
                    continue                                    # its first step comes at the next minute
                n = st.night
                if n.night is None or n.phase in (night_mod.Phase.IDLE, night_mod.Phase.DONE):
                    continue
                w = inputs.minute(now)
                wind = night_mod.wind_window(wind + ([(now, w.wind_kmh)] if w.wind_kmh is not None else []), now)
                snap = snapshot(inputs, settings, st, now, wind)
                if any(v > n.delivered_l.get(z, 0.0) for z, v in n.owed_l.items()):     # water left to decide
                    guessed[n.night] = guessed.get(n.night, frozenset()) | assumed(
                        w, inputs.minute(now - HOUR), settings)
                flows = water.flows(settings, st.learned)

                def apply(night, actions) -> None:
                    nonlocal st
                    for x in actions:
                        if isinstance(x, night_mod.Book):
                            before = st
                            st = S.apply_night(st, settings, night, [x], source)
                            on = x.when.astimezone(tz).date()       # a run belongs to its start's date
                            litres.setdefault(on, {})
                            litres[on][x.zone] = litres[on].get(x.zone, 0.0) + x.litres
                            cost[on] = tariff.total((cost.get(on, 0.0),
                                                     budget.booking_cost(before.runs, st.runs[-1], settings)))
                        elif isinstance(x, night_mod.Finished):
                            nights[n.night] = x.summary if traces else _untraced(x.summary)
                    st = S.apply_night(st, settings, night,
                                       [x for x in actions if not isinstance(x, night_mod.Book)], source)
                    if not traces and st.nights and st.nights[-1].trace != night_mod.NightTrace():
                        st = dataclasses.replace(st, nights=st.nights[:-1] + (_untraced(st.nights[-1]),))

                apply(*night_mod.step(n, snap, settings, st.mode, flows))
                gap = night_mod.wake_at(st.night)          # a zone gap ends before the next minute (F-204)
                if gap is not None and now < gap < now + MINUTE:      # read at the gap's end, as HA does
                    apply(*night_mod.gap_end(st.night, snapshot(inputs, settings, st, gap, wind), settings, st.mode,
                                             flows))
        ends.append((day, st))
    return Result(tuple(_day(d, s, settings, litres, cost, nights, by_hour, tz, guessed.get(d, frozenset()))
                        for d, s in ends), st)


def _as_given(st: S.State, settings: Settings, night: dt.date, runs: tuple[budget.Run, ...]) -> S.State:
    """The night is done, with these runs: in the ledger and off the dryness."""
    dry = st.deficits
    for r in runs:
        dry = balance.credit(dry, settings, r.zone, r.litres or 0.0)
    return dataclasses.replace(st, runs=st.runs + runs, deficits=dry, night=dataclasses.replace(
        st.night, night=night, phase=night_mod.Phase.DONE))


def _before_the_range(st: S.State, settings: Settings, at: dt.datetime, tz: dt.tzinfo,
                      inputs: Inputs) -> S.State:
    """A fresh run starts at the first day's midnight, where last night's window may still be open (one
    across midnight, F-220). Home Assistant ran that night, or not, before the range: the run doesn't
    begin it, so it waters nothing the report doesn't show (Q-119). A night of the range already under
    way (a start moved to the evening before) is the range's: it is begun at once, late, and shown."""
    prev = S.watering_night(at, settings, tz, inputs.sun)
    w = night_mod.window(prev, settings.window, tz, inputs.sun)
    if w.start is None or w.start >= at or prev >= at.astimezone(tz).date():
        return st
    return dataclasses.replace(st, night=dataclasses.replace(st.night, night=prev, phase=night_mod.Phase.DONE))


def _wind_before(inputs: Inputs, st: S.State, at: dt.datetime) -> list[tuple[dt.datetime, float]]:
    """The wind readings the integration holds at `at`: with a night under way (one across midnight, F-220),
    those of its steps in the last WIND_MEAN_MIN minutes; none otherwise."""
    n = st.night
    if n.night is None or n.phase in (night_mod.Phase.IDLE, night_mod.Phase.DONE):
        return []
    second = dt.timedelta(seconds=clock.MINUTE_AT_SECOND)
    ticks = (at - dt.timedelta(minutes=k) + second for k in range(night_mod.WIND_MEAN_MIN, 0, -1))
    return night_mod.wind_window([(t, w) for t in ticks if (w := inputs.minute(t).wind_kmh) is not None], at)


def _hourly(st: S.State, settings: Settings, by_hour: dict[int, S.Hour], now: dt.datetime,
            tz: dt.tzinfo) -> S.State:
    """The station's complete hours since the last one applied, as the integration reads them
    (state.hours_due); a missing hour comes as an empty one, as from the recorder."""
    if (due := S.hours_due(st.last_hour, now)) is None:
        return st
    older, (first, last) = due
    rows = [by_hour.get(_key(first + i * HOUR)) or S.Hour(first + i * HOUR)
            for i in range(round((last - first) / HOUR) + 1)]
    return S.hours(st, settings, older + rows, tz)


def _untraced(s: night_mod.Summary) -> night_mod.Summary:
    return dataclasses.replace(s, trace=night_mod.NightTrace())


def _day(day: dt.date, st: S.State, settings: Settings, litres, cost, nights, by_hour: dict[int, S.Hour],
         tz: dt.tzinfo, guessed: frozenset[str]) -> Day:
    deficits = {z.key: st.deficits.get(z.key, 0.0) for z in settings.zones}
    due = frozenset(z.key for z in settings.zones if deficits[z.key] >= z.due_mm)
    return Day(day, deficits, due, dict(litres.get(day, {})), cost.get(day, 0.0), nights.get(day),
               gaps(by_hour, day, tz, settings), guessed)
