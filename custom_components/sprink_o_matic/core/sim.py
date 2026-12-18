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
  they would in Live. `Accounting.DRY_RUN` books as the integration's dry run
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

from . import budget, clock, tariff, water
from . import night as night_mod
from . import state as S
from . import tank as tank_mod
from .model import Mode, Settings

HOURLY_AT_MINUTE = 12           # the hourly balance (const.HOURLY_AT_MINUTE in the integration)
NEW_DAY = dt.time(0, 0, 10)               # the new day's wall-clock time
NEW_DAY_AT = dt.timedelta(seconds=10)    # 00:00:10
MINUTE_AT = dt.timedelta(seconds=30)     # every minute at :30
MINUTE = dt.timedelta(minutes=1)
HOUR = dt.timedelta(hours=1)
SIM = "sim"                     # the ledger's source for a simulated run booked as real


class Accounting(enum.StrEnum):
    LIVE = "live"               # booked as real: the dryness, memory and money follow (S-1)
    DRY_RUN = "dry_run"         # booked as the integration's dry run: nothing credited


class Event(enum.IntEnum):
    """What Home Assistant's timers do, in the order they fire within a minute."""

    HOURLY = 0                  # hh:12:00 the hours up to the last complete one
    WINDOW = 1                  # the window's start: decide and begin the night
    NEW_DAY = 2                 # 00:00:10 the extreme counter, the billing month
    MINUTE = 3                  # hh:mm:30 the tank's minute, then the night's step


@dataclass(frozen=True)
class Minute:
    """The weather a night reads at a minute. None = unknown, as from an unavailable sensor."""

    wind_kmh: float | None = None           # as read; the night waits on its 10-minute mean
    gust_kmh: float | None = None
    raining: bool | None = None


@dataclass(frozen=True)
class Inputs:
    hours: tuple[S.Hour, ...]                                   # station hours, any order; gaps allowed
    minute: Callable[[dt.datetime], Minute]                     # the weather at a minute
    forecast: Callable[[dt.datetime], float | None]             # rain ahead (mm, 48 h) from a window's start
    sunrise: Callable[[dt.date], dt.datetime | None]            # the morning's sunrise for a night


@dataclass(frozen=True)
class Gaps:
    """A day's station hours (local day) that weren't there or lacked a value."""

    missing: int = 0            # no row at all
    et0_filled: int = 0         # no temperature, humidity or wind: ET0 from the month's normal
    rain_unknown: int = 0       # no rain value: counted as no rain
    solar_missing: int = 0      # no solar value: counted as darkness by the balance


@dataclass(frozen=True)
class Day:
    date: dt.date
    deficits_mm: dict[str, float]           # at the day's end
    past_due: frozenset[str]                # zones at or past their due mark at the day's end
    litres: dict[str, float]                # that night's passes
    cost: float                             # what that night's water adds to the bill
    night: night_mod.Summary | None         # that night: verdicts, reasons, passes, waits, stop, trace
    gaps: Gaps = Gaps()


@dataclass(frozen=True)
class Totals:
    litres: dict[str, float] = field(default_factory=dict)
    cost: float = 0.0
    days_past_due: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    days: tuple[Day, ...]
    state: S.State

    @property
    def totals(self) -> Totals:
        zones = {k for d in self.days for k in d.deficits_mm}
        return Totals({z: sum(d.litres.get(z, 0.0) for d in self.days) for z in sorted(zones)},
                      sum(d.cost for d in self.days),
                      {z: sum(z in d.past_due for d in self.days) for z in sorted(zones)})


# ---- inputs -------------------------------------------------------------------------------------

def _key(t: dt.datetime) -> int:
    return int(t.timestamp()) // 3600


def minutes_from_hours(hours: list[S.Hour] | tuple[S.Hour, ...]) -> Callable[[dt.datetime], Minute]:
    """Each minute reads its hour: the mean wind is both the 10-minute mean and the gust (S-2), and an
    hour with rain is raining (S-3). A missing hour is unknown, which the night reads as windy."""
    by = {_key(h.start): h for h in hours}

    def minute(now: dt.datetime) -> Minute:
        h = by.get(_key(now))
        if h is None:
            return Minute()
        return Minute(h.wind_kmh, h.wind_kmh, None if h.rain_mm is None else h.rain_mm > 0)
    return minute


def no_forecast(_start: dt.datetime) -> float | None:
    return None


def perfect_forecast(hours: list[S.Hour] | tuple[S.Hour, ...]) -> Callable[[dt.datetime], float | None]:
    """The rain that fell, as if foreseen exactly (S-4): the integration's own 48-hour rule on it."""
    rows = sorted((h.start, h.rain_mm, None) for h in hours)
    return lambda start: S.rain_ahead(rows, start)


def gaps(by: dict[int, S.Hour], day: dt.date, tz: dt.tzinfo) -> Gaps:
    """The local day's hours, from station hours keyed by `_key`."""
    start = dt.datetime.combine(day, dt.time(), tz)
    n = round((dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), tz) - start) / HOUR)
    rows = [by.get(_key(start) + i) for i in range(n)]
    return Gaps(sum(h is None for h in rows),
                sum(h is None or None in (h.t_c, h.rh_pct, h.wind_kmh) for h in rows),
                sum(h is None or h.rain_mm is None for h in rows),
                sum(h is None or h.solar_wm2 is None for h in rows))


# ---- the clock -----------------------------------------------------------------------------------

def events(start: dt.datetime, end: dt.datetime, window_start: dt.time):
    """The integration's timers from `start` to `end` (aware), in order, in `start`'s zone (S-6).

    - The per-minute step runs every real minute, at :30.
    - The hourly step follows the wall clock, at :12 (const.HOURLY_AT_MINUTE): in a repeated hour it comes
      twice (it is idempotent: the second finds the hour already counted), in a skipped hour not at all.
    - The window's start and the new day (00:00:10) come once a day at core/clock.py's instants, as the
      integration schedules them: a time the clock skips moves forward by the change, a repeated one comes
      once, at its first occurrence. The instants of every local date the range touches are collected
      first, so one that moved forward past midnight is still found."""
    tz = start.tzinfo
    m = start.astimezone(dt.UTC).replace(second=0, microsecond=0)
    last = end.astimezone(dt.UTC)
    first_day = m.astimezone(tz).date() - dt.timedelta(days=1)
    days = [first_day + dt.timedelta(days=i) for i in range((last.astimezone(tz).date() - first_day).days + 2)]
    window = {clock.at(d, dt.time(window_start.hour, window_start.minute), tz) for d in days}
    new_day = {clock.at(d, NEW_DAY, tz) for d in days}
    while m < last:
        if m.astimezone(tz).minute == HOURLY_AT_MINUTE:
            yield m, Event.HOURLY
        if m in window:
            yield m, Event.WINDOW
        if m + NEW_DAY_AT in new_day:
            yield m + NEW_DAY_AT, Event.NEW_DAY
        yield m + MINUTE_AT, Event.MINUTE
        m += MINUTE


# ---- a run ---------------------------------------------------------------------------------------

def start(settings: Settings, first: dt.date, tz: dt.tzinfo) -> S.State:
    """A new install at the first day's midnight, in Dry run (S-5)."""
    return dataclasses.replace(S.new(settings, dt.datetime.combine(first, dt.time(), tz)), mode=Mode.DRY_RUN)


def run(settings: Settings, inputs: Inputs, *, first: dt.date, days: int, tz: dt.tzinfo,
        state: S.State | None = None, accounting: Accounting = Accounting.LIVE, traces: bool = True) -> Result:
    """`days` days from `first`, each in Home Assistant's order. Without a `state` it starts as a new
    install does, catching up on the station's hours at once; a given state just continues (its next
    hours come at :12). A night still running when the run ends counts what it has done so far.
    `traces=False` keeps each night's summary without its trace (a year of traces is several MB)."""
    if days < 0:
        raise ValueError("days must be 0 or more")
    by_hour = {_key(h.start): h for h in inputs.hours}
    st = state
    if st is None:                                                # Home Assistant starting: it catches up at once
        st = _hourly(start(settings, first, tz), settings, by_hour, dt.datetime.combine(first, dt.time(), tz), tz)
    litres: dict[dt.date, dict[str, float]] = {}
    cost: dict[dt.date, float] = {}
    nights: dict[dt.date, night_mod.Summary] = {}
    ends: list[tuple[dt.date, S.State]] = []
    source = SIM if accounting is Accounting.LIVE else "dry_run"
    wind: list[tuple[dt.datetime, float]] = []      # the night's readings, as the integration keeps them
    for i in range(days):
        day = first + dt.timedelta(days=i)
        a, b = dt.datetime.combine(day, dt.time(), tz), dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), tz)
        for t, kind in events(a, b, settings.window.start):
            now = t.astimezone(tz)
            if kind is Event.HOURLY:
                st = _hourly(st, settings, by_hour, now, tz)
            elif kind is Event.NEW_DAY:
                st = S.new_day(st, settings, now.date())
            elif kind is Event.WINDOW:
                window = night_mod.window(now.date(), settings.window, tz, inputs.sunrise(now.date()))
                st, _ = S.begin_night(st, settings, now.date(), window[1],
                                      S.Outlook(forecast_rain_mm=inputs.forecast(now)))
                if accounting is Accounting.LIVE:
                    st = dataclasses.replace(st, dry_tank=None)         # booked as real: the real tank
            else:
                st = S.tank_minute(st, settings, now)
                n = st.night
                if n.night is None or n.phase in (night_mod.Phase.IDLE, night_mod.Phase.DONE):
                    continue
                w = inputs.minute(now)
                wind = night_mod.wind_window(wind + ([(now, w.wind_kmh)] if w.wind_kmh is not None else []), now)
                tank = S.night_tank(st)
                snap = night_mod.Snapshot(
                    now=now, tank_available_l=tank_mod.available_l(tank, now, settings.tank),
                    tank_filling=tank.filling, wind_mean_kmh=night_mod.wind_mean(wind), gust_kmh=w.gust_kmh,
                    raining=w.raining)
                night, actions = night_mod.step(n, snap, settings, st.mode, water.flows(settings, st.learned))
                for x in actions:
                    if isinstance(x, night_mod.Book):
                        before = st
                        st = S.apply_night(st, settings, night, [x], source)
                        litres.setdefault(n.night, {})
                        litres[n.night][x.zone] = litres[n.night].get(x.zone, 0.0) + x.litres
                        cost[n.night] = cost.get(n.night, 0.0) + _cost(before, st, settings)
                    elif isinstance(x, night_mod.Finished):
                        nights[n.night] = x.summary if traces else _untraced(x.summary)
                st = S.apply_night(st, settings, night,
                                   [x for x in actions if not isinstance(x, night_mod.Book)], source)
                if not traces and st.nights and st.nights[-1].trace != night_mod.NightTrace():
                    st = dataclasses.replace(st, nights=st.nights[:-1] + (_untraced(st.nights[-1]),))
        ends.append((day, st))
    return Result(tuple(_day(d, s, settings, litres, cost, nights, by_hour, tz) for d, s in ends), st)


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


def _cost(before: S.State, after: S.State, settings: Settings) -> float:
    """What the last booking added to its billing month's bill, by the tariff; dry runs add nothing."""
    run = after.runs[-1]
    if not run.real or not run.litres:
        return 0.0
    m_start, m_end = budget.billing_month(run.when.date(), settings.budget.reading_day)
    m3 = sum(budget.month_use(list(before.runs), m_start, m_end).irrigation_l.values()) / 1000
    return tariff.added(settings.budget.expected_house_m3, m3, run.litres, settings.tariff)


def _day(day: dt.date, st: S.State, settings: Settings, litres, cost, nights, by_hour: dict[int, S.Hour],
         tz: dt.tzinfo) -> Day:
    deficits = {z.key: st.deficits.get(z.key, 0.0) for z in settings.zones}
    due = frozenset(z.key for z in settings.zones if deficits[z.key] >= z.due_mm)
    return Day(day, deficits, due, dict(litres.get(day, {})), cost.get(day, 0.0), nights.get(day),
               gaps(by_hour, day, tz))
