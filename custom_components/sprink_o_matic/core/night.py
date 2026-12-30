"""The night as a pure state machine.

    begin(...)  at the window's start, from the planner's verdicts
    step(state, snapshot, settings, mode, flows) -> (state, actions)

`step` runs every minute (and on any change). Nothing waits inside it: all
it needs is in `NightState`, which the integration stores, so a restart
mid-night resumes from the same state. The controller times every run
(`Open` carries the minutes) and enforces its own limits; the night only
decides what to open next and keeps count. A night waters in several short
runs ('waterings'), each one valve for a few minutes.

Modes: OFF never runs a night (verdicts are only shown). DRY_RUN runs it on
paper: an `Open` is marked dry, its watering 'ends' by the clock and is
booked as a dry-run run. LIVE waits for the valve to report open, then
closed. A mode change mid-night ends the night.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import math
from dataclasses import dataclass, field
from typing import Callable

from . import blocks as blocks_mod
from . import clock
from . import rain as rain_mod
from .budget import Run
from .force import Force
from .messages import Message, Past, about
from .model import Mode, Settings, Waits, Window, shortest_pass
from .planner import Verdict
from .trace import NightTrace, Step, num
from .trace import step as tstep
from .water import Flow, usable

OPEN_TIMEOUT = dt.timedelta(minutes=2)   # a valve that hasn't reported open by then didn't open
CLOSED_FOR = dt.timedelta(minutes=1)     # off for less may be a report gone wrong for a moment: not closed yet
CLOSE_GRACE = dt.timedelta(minutes=2)    # past its end + this, our watering is closed by us (its own timer failed)
EARLY_MARGIN = dt.timedelta(minutes=1)   # closed more than this before its end: ended early (Q-96), not on time
CLOSE_RETRY = dt.timedelta(seconds=30)   # D-54: a close not reported is sent again this often,
CLOSE_RETRY_FOR = dt.timedelta(minutes=2)  # for this long after the first; then the night stops
PRESSED = "pressed"                      # what set the start of a window that is a 'now' (F-233)
WINDOW_MARGIN_MIN = 2                    # a watering must end this long before the window does
WIND_MEAN_MIN = 10                       # the wind wait looks at a 10-minute mean
LAST_RUN_TRUST_MIN = 2                   # the controller's 'last run' further off our own count: stale
UNREACHABLE_WAIT_MIN = 15       # built in, not a setting (D-42): the owner gave one number
OUTAGES_PER_NIGHT = 1           # a second outage stops the night (D-42)
OUTAGE_MIN_MIN = 2              # down this long before it counts: a blip waits, but isn't the night's outage
START_GRACE_MIN = 5             # after Home Assistant starts, its entities may be unknown this long


GAP = "zone_gap"                         # the short gap between zones inside a block (D-32)


class Phase(enum.StrEnum):
    IDLE = "idle"
    WAITING = "waiting"
    WATERING = "watering"
    REFILLING = "refilling"
    DONE = "done"


class Wait(enum.StrEnum):
    SOAK = "soak"            # the set wait after every block, so the water soaks in
    BUSY = "busy"            # a valve is open that this night didn't open (someone else is watering)
    PAUSE = "pause"          # a 'pause while on' entity (also cuts a running watering)
    HOLD = "hold"            # a 'wait while on' entity
    RAIN = "rain"
    WIND = "wind"
    TANK = "tank"
    UNREACHABLE = "unreachable"   # the controller can't be reached, or its fault sensors can't be read


HOLDS = frozenset(Wait) - {Wait.SOAK}       # what holds a night up: not the soak between passes, a part of watering


def held_min(waits_min: dict[str, int]) -> dict[str, int]:
    """Of a night's waits, those that held it up, an older release's too."""
    return {k: v for k, v in waits_min.items() if k != Wait.SOAK}


def held_by(waits_min: dict[str, int]) -> str | None:
    """What held the night up the longest."""
    return max(held := held_min(waits_min), key=held.get, default=None)


class Stop(enum.StrEnum):
    DEVICE_UNREACHABLE = "device_unreachable"    # past UNREACHABLE_WAIT_MIN, or a second outage
    VALVE_STUCK = "valve_stuck"
    DAILY_CAP = "daily_cap"
    VALVE_DID_NOT_OPEN = "valve_did_not_open"
    NO_TIME = "no_time"
    WINDOW_EMPTY = "window_empty"            # the window is empty tonight (F-220)
    NO_SUN_TIMES = "no_sun_times"            # no sunrise or sunset today, and no limit for that edge (F-220)
    WINDOW_CLOSED = "window_closed"          # still owed when the window ended (e.g. windy all night)
    FORCE_GAVE_UP = "force_gave_up"          # still owed `force.GIVES_UP_H` after 'now' was pressed (D-89)
    CUT = "cut"
    MODE_CHANGED = "mode_changed"
    ANOTHER_VALVE = "another_valve"          # F-211, D-53: Live, a valve we didn't open, in our pass or its gap
    VALVE_DID_NOT_CLOSE = "valve_did_not_close"   # D-54: no close report after CLOSE_RETRY_FOR of asking
    FAILED = "failed"                        # F-236: its steps fail on an error, and it can't go on


# ---- actions ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Open:
    zone: str
    valve: int
    minutes: int
    dry_run: bool


@dataclass(frozen=True)
class Close:
    zone: str
    valve: int


@dataclass(frozen=True)
class Book:
    """A dry-run watering, for the ledger. Live runs are booked when the valve
    reports closed, by the same path as manual runs."""

    zone: str
    when: dt.datetime
    minutes: float
    litres: float
    estimated: bool


@dataclass(frozen=True)
class Log:
    message: Message | Past


@dataclass(frozen=True)
class Finished:
    summary: "Summary"


Action = Open | Close | Book | Log | Finished


# ---- state --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Watering:
    zone: str
    valve: int
    start: dt.datetime
    minutes: int
    flow_lpm: float
    estimated: bool = False
    seen_open: bool = False
    closing: bool = False
    pause: Waits = Waits(soak_min=0.0)     # the pause rule after it (settings when it opened)
    closing_since: dt.datetime | None = None   # Live: the first close sent (D-54)
    close_sent: dt.datetime | None = None      # Live: the last close sent
    off_since: dt.datetime | None = None       # Live: read off before its end, at this step: closed if the next agrees

    @property
    def ends(self) -> dt.datetime:
        return self.start + dt.timedelta(minutes=self.minutes)


@dataclass(frozen=True)
class Pass:
    """One watering as it ran (or would have, in a dry run)."""

    zone: str
    start: dt.datetime
    minutes: float
    litres: float

    @property
    def end(self) -> dt.datetime:
        return self.start + dt.timedelta(minutes=self.minutes)


@dataclass(frozen=True)
class Summary:
    night: dt.date
    verdicts: dict[str, str]                 # zone -> planner.Why
    reasons: dict[str, Message]              # zone -> why, in words
    delivered_l: dict[str, float]
    short_l: dict[str, float]                # owed but not delivered
    waits_min: dict[str, int]
    stopped: str | None
    dry_run: bool
    estimated: bool                          # some litres, ours or not, came from an estimated flow
    passes: tuple[Pass, ...] = ()
    limits: dict[str, str] = field(default_factory=dict)    # zone -> Verdict.limit
    trace: NightTrace = NightTrace()
    force: str = ""                          # a forced night (F-233): its kind, else ""
    limit: dict = field(default_factory=dict)    # tonight's limit and split (F-200, planner.NightSplit.summary)
    outside_l: dict[str, float] = field(default_factory=dict)    # what someone else gave each zone meanwhile (F-213)
    tank_fallback: bool = False              # the tank's sensor failed during it: its fill rate counted (F-071)
    tank_ignored: bool = False               # its level sensor was ignored, by the Tank full button (F-071)
    by_flow: frozenset[str] = frozenset()            # the zones some of ours is by an estimated flow for ...
    outside_by_flow: frozenset[str] = frozenset()    # ... and some of someone else's (`by_estimate`)
    took: dt.date | None = None              # a forced 'now': the later night it used up too (D-89), which never begins


@dataclass(frozen=True)
class NightState:
    night: dt.date | None = None
    window_end: dt.datetime | None = None
    dry_run: bool = False
    verdicts: dict[str, str] = field(default_factory=dict)
    reasons: dict[str, Message] = field(default_factory=dict)
    owed_l: dict[str, float] = field(default_factory=dict)
    delivered_l: dict[str, float] = field(default_factory=dict)
    watering: Watering | None = None
    phase: Phase = Phase.IDLE
    reason: str = ""
    waits_min: dict[str, int] = field(default_factory=dict)
    pause_last_on: dt.datetime | None = None
    stopped: str | None = None
    estimated: bool = False
    by_flow: frozenset[str] = frozenset()            # as in `Summary`
    outside_by_flow: frozenset[str] = frozenset()
    passes: tuple[Pass, ...] = ()
    limits: dict[str, str] = field(default_factory=dict)
    trace: NightTrace = NightTrace()
    soak_until: dt.datetime | None = None    # the last pass's end + its pause (Waits.pause_after)
    soak_by: str = ""                        # what set that pause, in words
    outage_since: dt.datetime | None = None  # the controller can't be reached since then
    outages: int = 0                         # outages tonight that lasted OUTAGE_MIN_MIN
    outage_counted: bool = False             # the current outage has been counted
    down: tuple[str, ...] = ()               # every controller input that couldn't be read tonight (the alert)
    rain_ignored: bool = False               # the rain flag is on but no rain is measured (D-35)
    rain_measured_at: dt.datetime | None = None   # rain last measured then (held rain.HOLD_MIN minutes)
    order: tuple[str, ...] = ()              # the night's zone order (Q-52); empty: the settings' order
    block_min: float = 0.0                   # watering minutes in the block under way (F-204, D-43)
    block_zones: tuple[str, ...] = ()        # the zones that ran (or run) in it, each once (Q-61)
    gap_until: dt.datetime | None = None     # a block goes on: the next zone may open from then
    last_close: dt.datetime | None = None    # our last valve closed then (the soak counts from it, Q-64)
    watering_pause: Waits = Waits(soak_min=0.0)   # the last run's wait rules (settings when it opened)
    no_window: str = ""                      # F-220: no time tonight (a NoWindow); its first step stops it
    force: str = ""                          # a forced night (F-233): its kind ('force', 'full'), else ""
    pressed: bool = False                    # forced 'now': its end is the press's own, not the window's (D-89)
    ended: dt.datetime | None = None         # when it was over
    took: dt.date | None = None              # `Summary.took`
    limit: dict = field(default_factory=dict)       # tonight's limit and split (F-200), for the summary
    budget_l: dict[str, float] = field(default_factory=dict)   # forced: each zone's litres the month's money
                                             # still pays tonight; what is booked past it is extra (D-49)
    # runs closed before their end by something else (the controller's own limit, or by hand), Q-96: (zone,
    # minutes open, minutes planned); the alert shows the last until the next night begins
    ended_early: tuple[tuple[str, float, int], ...] = ()
    outside_l: dict[str, float] = field(default_factory=dict)  # litres someone else gave each zone since then (F-213)
    tank_fallback: bool = False                      # `Summary.tank_fallback`, so far (state.tank_minute)
    tank_ignored: bool = False                       # ... and `Summary.tank_ignored`
    wind_held: tuple[str, ...] = ()                  # the zones the wind held at the last run (F-035): said once


@dataclass(frozen=True)
class Snapshot:
    """What the night looks at, read fresh every tick."""

    now: dt.datetime
    tank_available_l: float
    controller_limit_min: float | None = None  # the controller's own per-run limit: information only
    tank_filling: bool = False               # a refill is under way: wait for a whole pass
    open_valves: frozenset[int] = frozenset()
    unbooked: bool = False                   # someone else's run has ended and isn't booked yet (F-213)
    timed_valves: frozenset[int] | None = None   # Live: valves whose controller times the run (a run-time number
                                                 # set); the others are closed by us at the pass's end. None: all
    wind_mean_kmh: float | None = None       # 10-min mean; None = unknown = windy
    gust_kmh: float | None = None
    raining: bool | None = None              # the station's flag; unknown is not a wait
    raining_set: bool = True                 # a 'raining' entity is set
    rain_gauge_set: bool = False             # a rain rate or daily total is set (D-35)
    rain_rate_mmh: float | None = None       # measured now (D-35): the rate, None if it can't be read
    rain_rise: tuple[float, float] | None = None   # the daily total's rise over the last hour (mm, minutes)
    rain_total_silent_min: float | None = None     # the daily total hasn't reported for this long (past its limit)
    pause_on: bool = False                   # any 'pause while on' entity is on
    hold_on: bool = False                    # any 'wait while on' entity is on
    controller_down: tuple[str, ...] = ()    # the controller inputs saying it can't be reached: offline, or
                                             # a set fault sensor that can't be read. Empty: reachable.
    started_at: dt.datetime | None = None    # when Home Assistant (the integration) started; None: long ago
    valve_stuck: bool = False
    daily_cap: bool = False


# ---- the window -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Sun:
    """A date's sunrise and sunset (aware), each None when the sun doesn't rise or set that day."""

    sunrise: dt.datetime | None = None
    sunset: dt.datetime | None = None


SunTable = Callable[[dt.date], Sun]          # the HA layer reads Home Assistant's; the core imports nothing


class NoWindow(enum.StrEnum):
    """Why a night has no time to water at all (F-220)."""

    EMPTY = "window_empty"                   # the end is at or before the start
    NO_SUN = "no_sun_times"                  # an edge's sun event doesn't happen that day and it has no limit


@dataclass(frozen=True)
class NightWindow:
    """Night `night`'s window, resolved (F-220): the night is named by the date of its start event.
    Instants are in UTC, so they compare safely in an hour the clocks repeat (core/clock.py).
    `start_by` and `end_by` say what set each edge: event, earliest, latest, next_night, or limit (no sun
    times that day: the limit alone); a 'now': PRESSED, and gives_up. `events` are the sun times used, for the trace."""

    night: dt.date
    start: dt.datetime | None
    end: dt.datetime | None
    start_by: str = "event"
    end_by: str = "event"
    events: tuple[tuple[str, dt.datetime], ...] = ()
    taken: bool = False                      # a forced 'now' used its night up (D-89, `state.uses_up`)

    @property
    def problem(self) -> NoWindow | None:
        if self.start is None or self.end is None:
            return NoWindow.NO_SUN
        return NoWindow.EMPTY if self.end <= self.start else None

    @property
    def minutes(self) -> float:
        return 0.0 if self.problem else (self.end - self.start).total_seconds() / 60


LONG_NIGHT = dt.timedelta(hours=16)         # a window longer than this is more a day than a night (C4)
LIMIT_NEAR = dt.timedelta(hours=12)          # a limit is the occurrence of its clock time nearest its edge


def _near(t: dt.datetime, time: dt.time, tz: dt.tzinfo) -> dt.datetime:
    """The occurrence of clock `time` nearest `t` (within 12 hours of it)."""
    day = t.astimezone(tz).date()
    return min((clock.at(day + dt.timedelta(days=i), time, tz) for i in (-1, 0, 1)), key=lambda x: abs(x - t))


def _start(night: dt.date, w: Window, tz: dt.tzinfo, sun: SunTable) -> tuple[dt.datetime | None, dt.datetime | None,
                                                                           str, tuple]:
    """(the start event, the start, what set it, the sun times used)."""
    e = w.start
    event, events = None, ()
    if e.at is not None and e.sun is None:
        event = clock.at(night, e.at, tz)
        # a time the clocks skip moves forward (clock.at); the end is looked for from its earlier reading,
        # or a window inside the skipped hour would run to the next day's end (an empty night instead)
        event = min(event, dt.datetime.combine(night, e.at, tzinfo=tz).replace(fold=1).astimezone(dt.UTC))
    elif e.sun in ("sunrise", "sunset") and e.at is None:
        event = getattr(sun(night), e.sun)
        events = ((e.sun, event),) if event is not None else ()
    if event is None:                                         # no sun that day (or an invalid edge)
        if e.earliest is None:
            return None, None, "limit", events
        start = clock.at(night, e.earliest, tz)
        return None, start, "limit", events
    start, by = clock.at(night, e.at, tz) if e.at is not None else event, "event"
    start += dt.timedelta(minutes=e.offset_min)
    if e.earliest is not None and start < (limit := _near(start, e.earliest, tz)):
        start, by = limit, "earliest"
    return event, start, by, events


def _end_event(anchor: dt.datetime, night: dt.date, e, tz: dt.tzinfo, sun: SunTable
               ) -> tuple[dt.datetime | None, tuple]:
    """The first end event after `anchor` (the start event): a clock time's next occurrence, or the next
    sunrise or sunset, day by day from the night's date. A sun event missing on a day before one is found
    is no sun: None."""
    if e.at is not None and e.sun is None:
        return clock.next_at(anchor, e.at, tz), ()
    if e.sun not in ("sunrise", "sunset") or e.at is not None:
        return None, ()
    for i in range(3):
        x = getattr(sun(night + dt.timedelta(days=i)), e.sun)
        if x is None:
            return None, ()
        if x > anchor:
            return x, ((e.sun, x),)
    return None, ()


def window(night: dt.date, w: Window, tz: dt.tzinfo, sun: SunTable) -> NightWindow:
    """Night `night`'s window by F-220's rules (D-25, D-40):
    - the start is its event plus the offset, moved forward to `earliest` if before it;
    - the end is the first end event after the start event, plus its offset, moved back to `latest` if
      after it; a limit is the occurrence of that clock time nearest the edge;
    - the end never runs into the next night's start;
    - no sun that day: an edge uses its limit alone (the start's `earliest` on the night's date, the end's
      first `latest` after the start); without a limit the night has no window (NoWindow.NO_SUN)."""
    event, start, start_by, events = _start(night, w, tz, sun)
    if start is None:
        return NightWindow(night, None, None, start_by, "limit", events)
    e = w.end
    end_event, more = _end_event(event or start, night, e, tz, sun)
    events += more
    if end_event is None:
        if e.latest is None:
            return NightWindow(night, start.astimezone(dt.UTC), None, start_by, "limit", events)
        end, end_by = clock.next_at(start, e.latest, tz), "limit"
    else:
        end, end_by = end_event + dt.timedelta(minutes=e.offset_min), "event"
        if e.latest is not None and end > (limit := _near(end, e.latest, tz)):
            end, end_by = limit, "latest"
    _, following, _, _ = _start(night + dt.timedelta(days=1), w, tz, sun)
    if following is not None and end > following > start:
        end, end_by = following, "next_night"
    return NightWindow(night, start.astimezone(dt.UTC), end.astimezone(dt.UTC), start_by, end_by, events)


def window_text(w: NightWindow, settings_window: Window, tz: dt.tzinfo) -> str:
    """How each edge was resolved, in words: "from 22:00 (sunset 20:00 + 120) to 05:26 (sunrise 05:56 - 30)"."""
    if w.problem is NoWindow.NO_SUN:
        return "no window tonight: no sunrise or sunset today, and no clock limit for that edge"

    def edge(t: dt.datetime, e, by: str, limit: dt.time | None) -> str:
        t_ = f"{t.astimezone(tz):%H:%M}"
        if by in ("earliest", "latest"):
            return f"{t_} ({by} {limit:%H:%M})"
        if by == "next_night":
            return f"{t_} (the next night's start)"
        if by == "limit":
            return f"{t_} (its limit: no {e.sun} today)"
        if e.sun is not None:
            ev = t - dt.timedelta(minutes=e.offset_min)
            off = f" {'+' if e.offset_min >= 0 else '-'} {abs(e.offset_min):g}" if e.offset_min else ""
            return f"{t_} ({e.sun} {ev.astimezone(tz):%H:%M}{off})"
        if e.offset_min:
            return f"{t_} ({e.at:%H:%M} {'+' if e.offset_min >= 0 else '-'} {abs(e.offset_min):g})"
        return t_
    text = (f"waters from {edge(w.start, settings_window.start, w.start_by, settings_window.start.earliest)} "
            f"to {edge(w.end, settings_window.end, w.end_by, settings_window.end.latest)}")
    return text + (": the window is empty tonight" if w.problem is NoWindow.EMPTY else "")


@dataclass(frozen=True)
class Year:
    """A window over a year of nights (the options flow's check, F-220)."""

    nights: int = 0
    empty: int = 0                  # no time at all (empty, or no sun times)
    short: int = 0                  # shorter than a minimum pass
    into_next: int = 0              # would run into the next night (cut back to its start)
    long: int = 0                   # longer than LONG_NIGHT: more a day than a night (the form warns)


def year(w: Window, tz: dt.tzinfo, sun: SunTable, first: dt.date, run_min: float, days: int = 366) -> Year:
    """Every night from `first` for `days` days."""
    empty = short = into = long = 0
    for i in range(days):
        r = window(first + dt.timedelta(days=i), w, tz, sun)
        if r.problem:
            empty += 1
        elif r.minutes < run_min + WINDOW_MARGIN_MIN:
            short += 1
        into += r.end_by == "next_night"
        long += r.minutes > LONG_NIGHT.total_seconds() / 60
    return Year(days, empty, short, into, long)


# ---- the machine ---------------------------------------------------------------------------

def begin(night: dt.date, window_end: dt.datetime | None, verdicts: dict[str, Verdict], mode: Mode,
          inputs: tuple[Step, ...] = (), *, flows: dict[str, Flow | None] | None = None,
          waits: Waits | None = None, window: NightWindow | None = None,
          window_text: str | None = None, force: Force | None = None,
          weights_of: dict[str, float] | None = None) -> NightState:
    """The window opens. In OFF the verdicts are kept for show and nothing is owed. With `flows` and
    `waits`, the trace's order step also lays out the night's blocks, calm and the tank allowing. With the
    resolved `window` (F-220) the window step says how each edge was set (`window_text`). A `force` (F-233)
    makes it a forced night: it doesn't wait for rain or wind, and it keeps each zone's budget part. `weights_of`:
    each zone's weight, for the order (Q-52)."""
    problem = window.problem if window is not None else None
    runs = mode is not Mode.OFF and problem is None
    pressed = window is not None and window.start_by == PRESSED
    until = f"until {window_end:%H:%M}" if window_end is not None else "no time tonight"
    extra = {} if window is None else {"start": window.start, "start_by": window.start_by,
                                       "end_by": window.end_by, **{k: v for k, v in window.events}}
    window = tstep("window", "info", f"a watering ends {WINDOW_MARGIN_MIN} min before the window does",
                   text=(f"{window_text} ({mode})" if window_text else f"the night may water {until} ({mode})")
                   + (f"; forced ({force.name}): no wait for rain or wind" if force else ""),
                   end=window_end, mode=mode, **extra)
    owed = {k: v.litres for k, v in verdicts.items() if v.owes and runs}
    weights = weights_of or {}
    order = blocks_mod.order({k: None if verdicts[k].deficit is None else weights.get(k, 1.0) * verdicts[k].deficit
                              for k in owed})
    split = next((v.night for v in verdicts.values() if v.night is not None), None)
    steps = inputs + (window,)
    laid = ()
    if order and flows is not None and waits is not None:
        laid = blocks_mod.lay([(k, owed[k], usable(flows.get(k)).lpm) for k in order if usable(flows.get(k))],
                              waits.block_max_min, waits.run_min)
    if order:
        steps += (tstep("order", "info", "zones in order of weighted remaining dryness (weight x dryness), the "
                        "driest first (Q-52); a zone's minutes stay together",
                        text="zone order tonight, the driest first: " + ", ".join(
                            f"{k} {num(verdicts[k].deficit, ' mm') if verdicts[k].deficit is not None else '?'}"
                            + (f" x {num(weights.get(k, 1.0))}" if weights.get(k, 1.0) != 1 else "")
                            for k in order) + (f"; {len(laid)} passes, calm and the tank allowing: "
                                               + _blocks_text(laid) if laid else ""),
                        order=order, blocks=len(laid)),)
    trace = NightTrace(steps, {k: v.trace for k, v in verdicts.items()})
    return NightState(night=night, window_end=window_end, dry_run=mode is Mode.DRY_RUN, order=order,
                      verdicts={k: str(v.why) for k, v in verdicts.items()},
                      reasons={k: v.text for k, v in verdicts.items()}, owed_l=owed,
                      limits={k: v.limit for k, v in verdicts.items()}, trace=trace,
                      phase=Phase.WAITING if runs or problem else Phase.IDLE,
                      no_window=problem.value if problem else "", force=str(force.kind) if force else "",
                      pressed=pressed,
                      budget_l={k: verdicts[k].budget_l for k in owed} if force else {},
                      limit=split.summary() | _parts(split, weights) if split is not None else {})


def _parts(split, weights: dict[str, float]) -> dict:
    """A short night's parts, each zone's weight and what the split gave it (F-201), kept in the night's
    summary: the panel shows the last short night, and only the newest night keeps its trace."""
    if split.split is None or split.split.enough:
        return {}
    return {"parts": {k: {"weight": weights.get(k, 1.0), "litres": round(g.litres), "left_mm": round(g.left_mm, 1),
                          "dropped": g.bound == "dropped"} for k, g in split.split.given.items()}}


def _blocks_text(laid) -> str:
    """The blocks in short, a repeated block once with its count: 'lawn 14 x8 | lawn 8 + verge 6'."""
    parts: list[list] = []
    for b in laid:
        words = " + ".join(f"{r.zone} {r.minutes}" for r in b)
        if parts and parts[-1][0] == words:
            parts[-1][1] += 1
        else:
            parts.append([words, 1])
    return " | ".join(w + (f" x{n}" if n > 1 else "") for w, n in parts)


def cut(state: NightState, now: dt.datetime, why: Stop = Stop.CUT, rule: str = "",
        **inputs) -> tuple[NightState, list[Action]]:
    """'Cut': our watering closed (a dry run's booked up to now), nothing more owed tonight."""
    if state.night is None or state.phase is Phase.DONE:
        return state, []
    acts: list[Action] = []
    if state.watering:
        if not state.dry_run:
            acts.append(Close(state.watering.zone, state.watering.valve))
        state, booked = _end_watering(state, now, book=state.dry_run)
        acts += booked
    state, more = _finish(state, why, now, rule, **inputs)
    return state, acts + more


def wind_window(samples, now: dt.datetime) -> list[tuple[dt.datetime, float]]:
    """The wind samples of the last WIND_MEAN_MIN minutes."""
    return [(t, v) for t, v in samples if now - t < dt.timedelta(minutes=WIND_MEAN_MIN)]


def wind_mean(samples) -> float | None:
    """Their mean; None (unknown = windy) when there are none."""
    return sum(v for _, v in samples) / len(samples) if samples else None


def run_minutes(reported: float | None, elapsed: float) -> float:
    """A valve run's minutes: the controller's 'last run minutes', unless it is absent or more than
    LAST_RUN_TRUST_MIN off our own count of the valve's open time (then it is stale: ours)."""
    return elapsed if reported is None or abs(reported - elapsed) > LAST_RUN_TRUST_MIN else reported


def by_estimate(night: NightState | Summary, zone: str | None = None, *, ours: bool = True, theirs: bool = False
                ) -> bool:
    """Whether a figure of the night's litres is an estimate, so "about" goes before it (D-74): one zone's, or with no
    `zone` the night's total; ours, someone else's (`theirs`), or both, as in what is still owed, which both came off.
    A total is one when any part of it is. The one rule for every sentence and page."""
    if night.estimated and not (night.by_flow or night.outside_by_flow):
        return True                                       # kept by 2026.12.6 or before, which didn't say whose
    zones = (night.by_flow if ours else frozenset()) | (night.outside_by_flow if theirs else frozenset())
    return bool(zones) if zone is None else zone in zones


def _with(zones: frozenset[str], zone: str, estimated: bool) -> frozenset[str]:
    return zones | {zone} if estimated else zones


def by_run[N: (NightState, Summary)](night: N, run: Run) -> N:
    """The night with its zone marked, when an estimated run of ours is one of its passes."""
    if night.night != run.watering_night or run.zone in night.by_flow or all(p.zone != run.zone for p in night.passes):
        return night
    return dataclasses.replace(night, estimated=True, by_flow=night.by_flow | {run.zone})


def under_way(state: NightState) -> bool:
    """A night has begun and isn't over."""
    return state.night is not None and state.phase not in (Phase.IDLE, Phase.DONE)


def needs(state: NightState) -> set[str]:
    """The zones tonight's night still needs: owed water, or a pass of it under way. Not to be removed from
    the settings until the night ends. None once it is done, or with no night."""
    if state.night is None or state.phase is Phase.DONE:
        return set()
    return {k for k, v in state.owed_l.items() if v > 0} | ({state.watering.zone} if state.watering else set())


def fault(read: bool | None) -> bool:
    """A controller fault sensor (valve stuck) is a fault only when it reads on. Unknown isn't a fault: it is
    an outage, which `controller_down` counts."""
    return read is True


def controller_down(read: dict[str, tuple[bool | None, ...]]) -> tuple[str, ...]:
    """Which controller inputs say it can't be reached (F-050, D-42), from what each *set* input reads
    (None: unknown, unavailable or missing; unset inputs are left out and count as fine):
    'online' anything but on, or a fault sensor that can't be read. A fault sensor that is on is a
    fault (a stop), not an outage.
    A zone's valve ('valve.<zone>') that can't be read counts the same (F-224): when the controller drops,
    its valves turn unavailable with it."""
    return tuple(key for key, values in read.items()
                 if (any(v is not True for v in values) if key == "device_online" else None in values))


def _reach(state: NightState, snap: Snapshot) -> tuple[NightState, bool]:
    """Track an outage of the controller; True when the night must stop: down for UNREACHABLE_WAIT_MIN, or
    a second outage tonight. An outage counts once it has lasted OUTAGE_MIN_MIN, so a blip only waits.
    Down within START_GRACE_MIN of a start-up isn't an outage yet (the entities may still be unknown); one
    already running keeps its stored start, so a restart in the middle doesn't reset it."""
    now = snap.now
    if not snap.controller_down:
        if state.outage_since is None:
            return state, False
        back = tstep("unreachable", "pass", "the controller can be reached", "back", now,
                     text=f"the controller is back after {(now - state.outage_since).total_seconds() / 60:.0f} "
                          "min", since=state.outage_since, counted=state.outage_counted)
        return dataclasses.replace(state, outage_since=None, outage_counted=False,
                                   trace=state.trace.add(back)), False
    if state.outage_since is None:
        if starting_up(snap):
            return state, False
    if new := tuple(k for k in snap.controller_down if k not in state.down):
        state = dataclasses.replace(state, down=state.down + new)
    if state.outage_since is None:
        state = dataclasses.replace(state, outage_since=now, outage_counted=False)
    if not state.outage_counted and now - state.outage_since >= dt.timedelta(minutes=OUTAGE_MIN_MIN):
        state = dataclasses.replace(state, outage_counted=True, outages=state.outages + 1)
        if state.outages > OUTAGES_PER_NIGHT:
            return state, True
    return state, now - state.outage_since >= dt.timedelta(minutes=UNREACHABLE_WAIT_MIN)


def starting_up(snap: Snapshot) -> bool:
    return snap.started_at is not None and snap.now - snap.started_at < dt.timedelta(minutes=START_GRACE_MIN)


def mode_ends(state: NightState, mode: Mode) -> bool:
    """A night under way ends in `mode`: in Off any does, a dry run's in Live, and a real one in Dry run."""
    return mode is Mode.OFF or (mode is Mode.DRY_RUN) != state.dry_run


def step(state: NightState, snap: Snapshot, settings: Settings, mode: Mode,
         flows: dict[str, Flow | None]) -> tuple[NightState, list[Action]]:
    if state.night is None or state.phase is Phase.DONE:
        return state, []
    now = snap.now
    if state.no_window:                          # F-220: no time tonight, in any mode
        return _finish(state, Stop(state.no_window), now, "a window with time in it (F-220)")
    if mode is Mode.OFF and state.phase is Phase.IDLE:
        return state, []                         # a night begun in OFF only shows its verdicts
    if mode_ends(state, mode):
        return cut(state, now, Stop.MODE_CHANGED)
    if snap.pause_on:
        state = dataclasses.replace(state, pause_last_on=now)
    fault = Stop.VALVE_STUCK if snap.valve_stuck else Stop.DAILY_CAP if snap.daily_cap else None
    if fault:                                    # a running pass ends as a cut ends it (counted, booked in dry run)
        close: list[Action] = []
        if w := state.watering:
            close = [] if state.dry_run else [Close(w.zone, w.valve)]
            state, booked = _end_watering(state, now, book=state.dry_run)
            close += booked
        state, more = _finish(state, fault, now, "no valve stuck, under the controller's daily cap",
                              valve_stuck=snap.valve_stuck, daily_cap=snap.daily_cap)
        return state, close + more
    down = snap.controller_down
    if not down:
        state, _ = _reach(state, snap)           # back: the outage ends
    acts: list[Action] = []
    if state.watering:
        if down and not state.dry_run:           # nothing can be done until it is back; then tend reads it
            return _unreachable(state, snap, [])
        state, acts = _tend(state, snap)         # a dry run's pass ends by the clock, reachable or not
        if state.phase is Phase.DONE:
            return state, acts
        if state.watering:
            return _unreachable(state, snap, acts) if down else (state, acts)
        drawn = sum(a.litres for a in acts if isinstance(a, Book))      # on paper it is booked after this step, and
        snap = dataclasses.replace(snap, tank_available_l=max(snap.tank_available_l - drawn, 0.0))   # the next run
                                                                        # may open in this one
    shortest = shortest_pass(settings.waits.run_min)
    for zone in settings.zones:                  # less than one pass left (in whole minutes): that zone is done
        flow, left = usable(flows.get(zone.key)), state.owed_l.get(zone.key, 0)
        if flow and 0 < left and blocks_mod.run_minutes(left, flow.lpm, math.inf) < shortest:
            state, more = _drop(state, zone.key, Message("night.drop_remainder",
                                                         {"zone": zone.name, "litres": f"{left:.0f}",
                                                          "estimated": about(flow.estimated or by_estimate(
                                                              state, zone.key, theirs=True), left)}),
                                tstep("remainder", "stop", "what is left must fill a minimum pass",
                                      f"{zone.key} done", now, text=f"{zone.name}: {left:.0f} L left is under a "
                                      f"{shortest:g}-min pass; that zone is done",
                                      owed_l=left, min_pass_l=shortest * flow.lpm))
            acts += more
    owed = any(v > 0 for v in state.owed_l.values())
    if now >= state.window_end or not owed:      # before any wait: a wait never carries a night past its end
        state, more = _finish(state, _late(state, Stop.WINDOW_CLOSED) if owed else None, now,
                              "still owed at the window's end" if owed else "nothing owed",
                              owed_l={k: v for k, v in state.owed_l.items() if v > 0})
        return state, acts + more
    if down:
        return _unreachable(state, snap, acts)
    state = _rain_measured(state, snap, settings)        # every step, a gap's included: rain read in a gap
    state = _rain_flag_ignored(state, snap, settings)    # holds the night when the gap ends
    if state.gap_until is not None and snap.open_valves and not state.dry_run:
        state, more = _finish(state, Stop.ANOTHER_VALVE, now, "no valve opens in the pass's gap that this "
                              "night didn't open (D-53)", open_valves=snap.open_valves)
        return state, acts + more                            # ours is closed: the gap starts on its report
    if state.gap_until is not None and now < state.gap_until:
        return dataclasses.replace(state, phase=Phase.WAITING, reason=GAP), acts
    wait = _wait(state, snap, settings)
    if wait is not None and state.gap_until is not None:      # a wait at the zone change ends the block (Q-64)
        state = _end_block(state, f"waits at the zone change: {wait[1].text.removeprefix('waits: ')}")
        wait = _wait(state, snap, settings)
    if wait is None:
        state, more = _next_watering(state, snap, settings, flows)
        return state, acts + more
    return _waiting(state, *wait), acts


def _unreachable(state: NightState, snap: Snapshot, acts: list[Action]) -> tuple[NightState, list[Action]]:
    """The controller can't be reached: stop when the outage has gone on too long, or is the second;
    otherwise a pass under way goes on (Live: it can't be told anything), and between passes the night waits."""
    now = snap.now
    state, stop = _reach(state, snap)
    if stop:
        state, more = cut(state, now, Stop.DEVICE_UNREACHABLE,
                          f"the controller back within {UNREACHABLE_WAIT_MIN} min, once a night",
                          controller_down=snap.controller_down, since=state.outage_since, outages=state.outages)
        return state, acts + more
    if state.watering:
        return state, acts
    since = (f"since {state.outage_since:%H:%M}" if state.outage_since
             else "since Home Assistant started")
    return _waiting(state, Wait.UNREACHABLE, tstep(
        "unreachable", "wait", f"the controller can be reached (waits up to {UNREACHABLE_WAIT_MIN} min, "
        "once a night)", at=now, controller_down=snap.controller_down, since=state.outage_since,
        starting_up=state.outage_since is None,
        text=f"waits: the controller can't be reached ({', '.join(snap.controller_down)}) {since}")), acts


def _waiting(state: NightState, wait: Wait, why: Step) -> NightState:
    """One more minute of `wait`; the trace keeps when each wait began."""
    waits = {**state.waits_min, wait: state.waits_min.get(wait, 0) + 1}
    phase = Phase.REFILLING if wait is Wait.TANK else Phase.WAITING
    trace = state.trace if state.reason == wait else state.trace.add(why)
    return dataclasses.replace(state, phase=phase, reason=str(wait), waits_min=waits, trace=trace)


def _next_zones(state: NightState, s: Settings) -> list[str]:
    """The zones the next run may be for, in the night's order: those still owed and, in a block under way, not in
    it yet (one closed early leaves its rest for later, Q-96)."""
    names = [z.key for z in s.zones]
    order = [k for k in state.order if k in names] + [k for k in names if k not in state.order]
    return [k for k in order if state.owed_l.get(k, 0) > 0 and (state.gap_until is None or k not in state.block_zones)]


def _wind_limits(s: Settings, key: str) -> tuple[float, float]:
    """A zone's wind limits, mean and gust: its own, else the general ones (F-035, D-50)."""
    return s.zone_setting(key, "wind_mean_kmh"), s.zone_setting(key, "gust_kmh")


def _windy(state: NightState, snap: Snapshot, s: Settings, key: str) -> bool:
    """Whether the wind holds this zone: over one of its limits, or unknown. Never on a forced night."""
    mean, gust = _wind_limits(s, key)
    return not state.force and (snap.wind_mean_kmh is None or snap.gust_kmh is None
                                or snap.wind_mean_kmh > mean or snap.gust_kmh > gust)


def _may_go(state: NightState, snap: Snapshot, s: Settings, zones: list[str]) -> list[str]:
    """Of the zones the next run may be for, in order, those the wind lets go now; none: the night waits for it. The
    one place that decides the order in the wind (F-035): a zone it holds is passed over, and a later one goes first
    (D-50)."""
    return [k for k in zones if not _windy(state, snap, s, k)]


def _wait(state: NightState, snap: Snapshot, s: Settings) -> tuple[Wait, Step] | None:
    """The first reason to wait, in order, with what it read. The wind is one only when it holds every zone the next
    run may be for."""
    w, now, last = s.waits, snap.now, state.pause_last_on
    zones = _next_zones(state, s)
    windy = bool(zones) and not _may_go(state, snap, s, zones)
    says, read = _wind_says(snap, s, zones)
    rain = (False, "a forced night doesn't wait for rain (F-233)", "", {}) if state.force else \
        _rain(snap, w, state.rain_measured_at)
    hm = lambda t: t.strftime("%H:%M") if t else "-"                    # noqa: E731
    checks = (
        (Wait.SOAK, bool(state.soak_until and now < state.soak_until),
         "after each pass: max(soak_min, soak_factor x the pass's watering minutes)",
         f"resting until {hm(state.soak_until)} (set by {state.soak_by})",
         {"until": state.soak_until, "soak_min": w.soak_min, "soak_factor": w.soak_factor}),
        (Wait.BUSY, bool(snap.open_valves) or snap.unbooked, "no valve open that this night didn't open",
         f"valve {', '.join(map(str, sorted(snap.open_valves)))} open (someone else watering)" if snap.open_valves
         else "someone else's run just ended, its litres not counted yet",
         {"open_valves": snap.open_valves}),
        (Wait.PAUSE, snap.pause_on or bool(last and now - last < dt.timedelta(minutes=w.pause_hold_min)),
         f"no pause entity on in the last {w.pause_hold_min:g} min",
         "a pause entity is on" if snap.pause_on else f"a pause entity was on until {hm(last)}",
         {"pause_on": snap.pause_on, "last_on": last}),
        (Wait.HOLD, snap.hold_on, "no 'wait while on' entity on", "a 'wait while on' entity is on",
         {"hold_on": snap.hold_on}),
        (Wait.RAIN, *rain),
        (Wait.WIND, windy, "10-min mean and gust under their limits (unknown = windy)",
         says, read),
    )
    on = [c for c in checks if c[1]]
    if not on:
        return None
    wait, _, rule, text, inputs = on[0]
    also = "; would also wait for: " + ", ".join(c[3] for c in on[1:]) if on[1:] else ""
    return wait, tstep(str(wait), "wait", rule, at=now, text=f"waits: {text}{also}", **inputs)


def _rain(snap: Snapshot, w, measured_at: dt.datetime | None = None) -> tuple[bool, str, str, dict]:
    """The rain wait (F-036, D-35, Q-76): a set flag counts only with rain measured, now or in the last
    rain.HOLD_MIN minutes; with no flag set, rain measured alone waits."""
    measured = rain_mod.held(rain_mod.measured(w.rain_min_mmh, snap.rain_rate_mmh, snap.rain_rise),
                             measured_at, snap.now)
    wait, says = rain_mod.raining_now(snap.raining_set, snap.raining, measured, snap.rain_gauge_set,
                                      snap.rain_total_silent_min)
    return (wait, f"not raining: rain measured at {num(w.rain_min_mmh)} mm/h or more (with a rain flag set, "
            "only while the flag is on too)",
            says, {"raining": snap.raining, "rate_mmh": snap.rain_rate_mmh,
                   "rise_mm": snap.rain_rise[0] if snap.rain_rise else None,
                   "rise_min": snap.rain_rise[1] if snap.rain_rise else None, "min_mmh": w.rain_min_mmh,
                   "measured_at": measured_at})


def _rain_measured(state: NightState, snap: Snapshot, s: Settings) -> NightState:
    """When rain was last measured, for the hold."""
    if rain_mod.measured(s.waits.rain_min_mmh, snap.rain_rate_mmh, snap.rain_rise):
        return dataclasses.replace(state, rain_measured_at=snap.now)
    return state


def _rain_flag_ignored(state: NightState, snap: Snapshot, s: Settings) -> NightState:
    """The trace notes each time the rain flag starts being ignored (on, nothing measured: the spray)."""
    wait, rule, says, inputs = _rain(snap, s.waits, state.rain_measured_at)
    ignored = bool(snap.raining) and not wait
    if ignored == state.rain_ignored:
        return state
    trace = state.trace.add(tstep("rain", "info", rule, at=snap.now, text=says, **inputs)) if ignored else state.trace
    return dataclasses.replace(state, rain_ignored=ignored, trace=trace)


def _wind_says(snap: Snapshot, s: Settings, zones: list[str]) -> tuple[str, dict]:
    """The wind and the zones' limits, as a text and as the trace's inputs; one pair of limits when the zones share
    it. A reading that can't be had is named (F-224)."""
    limits = {k: _wind_limits(s, k) for k in zones}
    wind, gust = num(snap.wind_mean_kmh), num(snap.gust_kmh)
    if len(set(limits.values())) == 1:
        mean, most = next(iter(limits.values()))
        text = f"wind {wind} km/h (limit {num(mean)}), gust {gust} (limit {num(most)})"
        read = {"wind_kmh": snap.wind_mean_kmh, "wind_limit_kmh": mean,
                "gust_kmh": snap.gust_kmh, "gust_limit_kmh": most}
    else:
        text = f"wind {wind} km/h, gust {gust} (limits: " + ", ".join(
            f"{k} {num(mean)} and {num(most)}" for k, (mean, most) in limits.items()) + ")"
        read = {"wind_kmh": snap.wind_mean_kmh, "gust_kmh": snap.gust_kmh, "limits_kmh": limits}
    unknown = [n for n, v in (("wind", snap.wind_mean_kmh), ("gust", snap.gust_kmh)) if v is None]
    return f"{' and '.join(unknown)} unknown (no reading counts as windy)" if unknown else text, read


def _next_watering(state: NightState, snap: Snapshot, s: Settings, flows: dict[str, Flow | None]
                   ) -> tuple[NightState, list[Action]]:
    """The next run: the next zone of the block under way, after the gap, or the first of a new block. Sized
    by `blocks.lay`, as the planner sizes them; then the tank and the window. A zone the wind holds is passed over: the
    next one it doesn't hold goes first, and it is tried again at the next zone change or block (F-035)."""
    names = {z.key: z for z in s.zones}
    going = state.gap_until is not None
    zones = _next_zones(state, s)
    pending = _may_go(state, snap, s, zones)
    first = pending[0] if pending else None
    if first is not None and usable(flows.get(first)) is None:    # 0 or less L/min: no flow, never divided by
        zone = names[first]
        return _drop(state, zone.key, Message("night.drop_no_flow", {"zone": zone.name}),
                     tstep("no_flow", "stop", "a flow is known", f"{zone.key} dropped", snap.now,
                           text=f"{zone.name}: no flow known, dropped for tonight"))
    w = s.waits
    owed = [(k, state.owed_l[k], usable(flows.get(k)).lpm) for k in pending if usable(flows.get(k)) is not None]
    laid = blocks_mod.lay(owed, w.block_max_min, w.run_min, used=state.block_min if going else 0.0,
                          done=state.block_zones if going else ())
    block = laid[0] if laid else ()
    min_run = shortest_pass(w.run_min)              # whole minutes: never under one
    if going and not block:
        return _end_block(state, "no zone left that fits what is left of the pass "
                          f"({num(w.block_max_min - state.block_min)} min)"), []
    if not block:
        return _no_time(state, snap.now, min_run)
    head = block[0]
    zone, flow = names[head.zone], usable(flows.get(head.zone))
    owed_l = state.owed_l[zone.key]
    run_l = head.litres
    no_tank = math.isinf(snap.tank_available_l)              # an unlimited supply (F-227): never short
    tank = dict(tank="no tank") if no_tank else dict(tank_l=snap.tank_available_l, filling=snap.tank_filling)
    if going and snap.tank_available_l < run_l:
        return _end_block(state, f"the tank ({snap.tank_available_l:.0f} L above its reserve) doesn't hold "
                          f"{zone.name}'s {run_l:.0f} L"), []
    need = run_l if going else sum(r.litres for r in block)
    if not going and snap.tank_available_l < need:
        # while it refills, wait for the whole block (Q-63); with no refill coming, take what is there
        if snap.tank_filling or snap.tank_available_l < min_run * flow.lpm:
            return _waiting(state, Wait.TANK, tstep(
                "tank", "wait", "the tank above its reserve holds the whole pass (or, with no refill "
                "coming, the shortest pass)", at=snap.now, need_l=need, min_pass_l=min_run * flow.lpm,
                text=f"waits: the tank has {snap.tank_available_l:.0f} L above its reserve, the pass needs "
                     f"{need:.0f} L" + (" and it is refilling" if snap.tank_filling else ""), **tank)), []
        run_l = min(run_l, snap.tank_available_l)
    room = _room(state, snap.now)
    minutes = math.floor(min(run_l / flow.lpm, room) + 1e-9)
    left_min = w.block_max_min - (state.block_min if going else 0.0)
    bound = ("window" if room * flow.lpm < run_l else "tank" if run_l < head.litres
             else "owed" if owed_l <= left_min * flow.lpm + 1e-9 else "block_max")
    if minutes < min_run:
        return _no_time(state, snap.now, min_run)
    wtr = Watering(zone.key, zone.valve, snap.now, minutes, flow.lpm, flow.estimated, pause=w)
    text = Message("night.open_dry_run" if state.dry_run else "night.open",
                   {"zone": zone.name, "valve": zone.valve, "minutes": minutes,
                    "litres": f"{minutes * flow.lpm:.0f}", "estimated": about(flow.estimated)})
    where = f"in a pass, {num(state.block_min)} of {num(w.block_max_min)} min used; " if going else ""
    run = tstep("pass", "run", "minutes = owed / flow, at most what is left of the longest pass (the gaps don't "
                "count), the tank (above reserve) and the window", f"{zone.key} {minutes} min, "
                f"{minutes * flow.lpm:.0f} L (set by {bound})", snap.now,
                text=f"{zone.name}: {minutes} min, {minutes * flow.lpm:.0f} L at {num(flow.lpm)} L/min, set by "
                     f"{bound} ({where}owed {owed_l:.0f} L, "
                     f"{'no tank' if no_tank else f'tank {snap.tank_available_l:.0f} L'}, "
                     f"{room:.0f} min of window left)",
                owed_l=owed_l, flow_lpm=flow.lpm, source="estimate" if flow.estimated else "meter",
                block_max_min=w.block_max_min, **({"block_used_min": state.block_min} if going else {}),
                controller_limit_min=snap.controller_limit_min, room_min=room, **tank)
    trace = state.trace
    over = tuple(zones[:zones.index(zone.key)])               # before it in the order: held by the wind
    if over and over != state.wind_held:                      # once, not before every run
        says, read = _wind_says(snap, s, over)
        trace = trace.add(tstep("wind", "info", "a zone the wind holds lets the next one it doesn't hold go first, and "
                                "is tried again at the next zone change or pass (F-035)", at=snap.now,
                                text=f"{', '.join(over)} waits for calm, {zone.key} goes first: {says}",
                                waiting=list(over), **read))
    state = dataclasses.replace(state, watering=wtr, phase=Phase.WATERING, reason=zone.key,
                                estimated=state.estimated or flow.estimated, trace=trace.add(run),
                                by_flow=_with(state.by_flow, zone.key, flow.estimated),
                                gap_until=None, block_min=state.block_min if going else 0.0,
                                block_zones=(state.block_zones if going else ()) + (zone.key,),
                                wind_held=over)
    return state, [Open(zone.key, zone.valve, minutes, state.dry_run), Log(text)]


def wake_at(state: NightState) -> dt.datetime | None:
    """When the night wants a step between the minute's ticks: the end of a zone gap; in Live, a pass's end
    (a valve without its own timer is closed then) and the next close to send while one isn't reported."""
    if state.phase is Phase.DONE:
        return None
    w = state.watering
    if w is None:
        return state.gap_until
    if state.dry_run:
        return None
    if w.closing and w.close_sent is not None and w.closing_since is not None:
        return min(w.close_sent + CLOSE_RETRY, w.closing_since + CLOSE_RETRY_FOR)
    return None if w.closing else w.ends


def wake(state: NightState, snap: Snapshot, settings: Settings, mode: Mode,
         flows: dict[str, Flow | None]) -> tuple[NightState, list[Action]]:
    """A step at `wake_at`, between the minute's ticks: a gap's end (gap_end), or Live's pass being closed
    or asked again. Nothing else is counted here: waits stay the minute's."""
    if state.watering is None:
        return gap_end(state, snap, settings, mode, flows)
    if state.dry_run or state.phase is Phase.DONE or mode is not Mode.LIVE:
        return state, []
    return _tend(state, snap)


def gap_end(state: NightState, snap: Snapshot, settings: Settings, mode: Mode,
            flows: dict[str, Flow | None]) -> tuple[NightState, list[Action]]:
    """A step at the end of a zone gap, between the minute's ticks: it opens the block's next zone, and
    otherwise changes nothing (a wait, or the block's end, is left to the minute)."""
    if state.gap_until is None or snap.now < state.gap_until or state.watering or state.phase is Phase.DONE:
        return state, []
    new, acts = step(state, snap, settings, mode, flows)
    if new.watering is not None and new.watering.start == snap.now and new.phase is not Phase.DONE:
        return new, acts
    if new.phase is Phase.DONE and new.stopped == Stop.ANOTHER_VALVE:   # D-53: at the gap's end, too
        return new, acts
    return state, []


def _end_block(state: NightState, why: str, *, say: bool = True) -> NightState:
    """The block ends: the long wait (the soak of its watering minutes, Q-60) counts from our last close.
    `say`: note it in the trace (not when it is simply full or nothing else is owed)."""
    at = state.last_close
    pause, by = state.watering_pause.pause_after(state.block_min) if state.block_min > 0 else (0.0, "")
    soak = (at + dt.timedelta(minutes=pause), by) if pause and at else (state.soak_until, state.soak_by)
    ends = tstep("block", "info", "a pass goes on while a zone fits what is left of it and nothing makes the "
                 "night wait", at=at, text=f"the pass ends after {num(state.block_min)} min ({why})",
                 block_min=state.block_min, zones=state.block_zones)
    trace = state.trace.add(ends) if say else state.trace
    return dataclasses.replace(state, gap_until=None, block_min=0.0, block_zones=(), soak_until=soak[0],
                               soak_by=soak[1], trace=trace)


def _tend(state: NightState, snap: Snapshot) -> tuple[NightState, list[Action]]:
    w, now = state.watering, snap.now
    if snap.pause_on and not w.closing:
        state = dataclasses.replace(state, trace=state.trace.add(
            tstep("pause", "stop", "a pause entity cuts a running pass", f"{w.zone} cut", now,
                  text=f"a pause entity cut the {w.zone} pass started {w.start:%H:%M}")))
    if state.dry_run:
        if snap.pause_on or now >= w.ends:
            return _end_watering(state, now, book=True)
        return state, []
    if w.valve not in snap.open_valves:
        # closed early, not by us: not a pause entity's own close, nor a valve unread just after a restart; and
        # only when it reads so twice, as one look may fall on a report that is off for a moment (CLOSED_FOR)
        closed = w.off_since or now
        if w.seen_open and not w.closing and not snap.pause_on and not starting_up(snap) \
                and closed < w.ends - EARLY_MARGIN:
            if w.off_since is None:
                return dataclasses.replace(state, watering=dataclasses.replace(w, off_since=now)), []
            return _ended_early(state, closed)
        if w.seen_open or w.closing:
            return _end_watering(state, closed)
        if now - w.start >= OPEN_TIMEOUT:
            state, more = _finish(dataclasses.replace(state, watering=None), Stop.VALVE_DID_NOT_OPEN, now,
                                  f"the valve reports open within {OPEN_TIMEOUT}", valve=w.valve)
            return state, [Close(w.zone, w.valve)] + more     # in case it opens late
        return state, []
    if not w.seen_open or w.off_since:
        w = dataclasses.replace(w, seen_open=True, off_since=None)
        state = dataclasses.replace(state, watering=w)
    if others := snap.open_valves - {w.valve}:              # F-211: someone else is watering: we give way
        state, more = _end_watering(state, now)
        state, fin = _finish(state, Stop.ANOTHER_VALVE, now, "no valve open that this night didn't open",
                             open_valves=others)
        return state, [Close(w.zone, w.valve)] + more + fin
    if w.closing:
        since = w.closing_since or now                     # a night stored before D-54: from now
        if now - since >= CLOSE_RETRY_FOR:
            state, more = _end_watering(state, now)
            state, fin = _finish(state, Stop.VALVE_DID_NOT_CLOSE, now,
                                 f"the valve reports closed within {CLOSE_RETRY_FOR} of asking", valve=w.valve)
            return state, [Close(w.zone, w.valve)] + more + fin
        if w.close_sent is not None and w.closing_since is not None and now - w.close_sent < CLOSE_RETRY:
            return state, []
        w = dataclasses.replace(w, closing_since=since, close_sent=now)
        return dataclasses.replace(state, watering=w), [Close(w.zone, w.valve)]     # still open: ask again
    timed = snap.timed_valves is None or w.valve in snap.timed_valves
    if snap.pause_on or now >= w.ends + (CLOSE_GRACE if timed else dt.timedelta(0)):
        msg = ([Log(Message("night.close_pause" if snap.pause_on else "night.close_overdue", {"valve": w.valve}))]
               if snap.pause_on or timed else [])
        return (dataclasses.replace(state, watering=dataclasses.replace(w, closing=True, closing_since=now,
                                                                         close_sent=now)),
                [Close(w.zone, w.valve)] + msg)
    return state, []


def closing(state: NightState, now: dt.datetime) -> NightState:
    """The pass under way is being closed before its end, not by its own step (F-236): the next step books it and goes
    on with the night, or asks again while the valve still reads open. Closing already: asked again now."""
    w = state.watering
    if w is None or state.dry_run:
        return state
    since = w.closing_since if w.closing and w.closing_since else now
    return dataclasses.replace(state, watering=dataclasses.replace(w, closing=True, closing_since=since,
                                                                   close_sent=now))


def _ended_early(state: NightState, now: dt.datetime) -> tuple[NightState, list[Action]]:
    """Q-96 (D-60): our run closed before its end, not by us: the controller's own limit, lower than ours, or
    by hand. The minutes it was open are booked (as any close), the trace and the logbook say so, an alert
    shows until the next night begins, and the block goes on with the next zone after the gap."""
    w = state.watering
    ran = max(0.0, (now - w.start).total_seconds() / 60)
    state = dataclasses.replace(state, ended_early=state.ended_early + ((w.zone, round(ran, 1), w.minutes),),
                                trace=state.trace.add(tstep(
                                    "ended_early", "info", "a run closes at its end, by its own timer or by us",
                                    f"{w.zone} closed after {ran:.0f} of {w.minutes} min", now,
                                    text=f"closed by the controller before its end: {w.zone} after {ran:.0f} of "
                                         f"{w.minutes} min (the controller's own limit, or by hand)")))
    state, acts = _end_watering(state, now, early=True)
    return state, [Log(Message("night.ended_early", {"valve": w.valve, "ran": f"{ran:.0f}",
                                                     "minutes": w.minutes})), *acts]


def _end_watering(state: NightState, now: dt.datetime, book: bool = False, early: bool = False
                  ) -> tuple[NightState, list[Action]]:
    """Our run ends (closed at `now`; a dry run's at its own end). The block goes on after the gap while
    the shortest pass fits what is left of it and another owed zone hasn't run in it; otherwise it ends. A run
    closed `early` (Q-96) leaves its zone's rest for a later block: the block goes on with the next zone."""
    w = state.watering
    closed = min(now, w.ends) if state.dry_run else now
    ran = max(0.0, min((now - w.start).total_seconds() / 60, w.minutes))
    litres = ran * w.flow_lpm
    owed = {**state.owed_l, w.zone: max(state.owed_l.get(w.zone, 0.0) - litres, 0.0)}
    done = {**state.delivered_l, w.zone: state.delivered_l.get(w.zone, 0.0) + litres}
    passes = state.passes + ((Pass(w.zone, w.start, ran, litres),) if ran > 0 else ())
    used = state.block_min + ran
    state = dataclasses.replace(state, watering=None, owed_l=owed, delivered_l=done, passes=passes,
                                phase=Phase.WAITING, reason="", block_min=used, last_close=closed,
                                watering_pause=w.pause)
    acts = [Book(w.zone, w.start, ran, litres, w.estimated)] if book else []
    shortest = shortest_pass(w.pause.run_min)
    done_here = blocks_mod.run_minutes(owed[w.zone], w.flow_lpm, math.inf) < shortest   # a remainder: dropped
    pending = [k for k in (state.order or tuple(owed)) if owed.get(k, 0) > 0 and not (k == w.zone and done_here)
               and not (early and k in state.block_zones)]
    nxt = pending[0] if pending else None           # the zones' minutes are laid end to end, in order
    if nxt is not None and nxt not in state.block_zones and w.pause.block_max_min - used >= shortest:
        return dataclasses.replace(state, gap_until=closed + dt.timedelta(seconds=w.pause.zone_gap_s)), acts
    return _end_block(state, "full, or the next minutes are this zone's or nobody's", say=False), acts


def outside(state: NightState, run: Run, names: dict[str, str]) -> tuple[NightState, list[Action]]:
    """Someone else's run was booked during the night (F-213, D-66): watering done, so what the zone was credited
    comes off what it is still owed tonight. It isn't ours, so it counts towards neither the night's limit nor a
    forced night's budget, and the other zones keep all of theirs."""
    if state.phase in (Phase.IDLE, Phase.DONE) or not run.litres:
        return state, []
    given = {**state.outside_l, run.zone: state.outside_l.get(run.zone, 0.0) + run.litres}
    had = state.owed_l.get(run.zone, 0.0)
    left = max(had - run.litres, 0.0)
    owed = {**state.owed_l, run.zone: left} if run.zone in state.owed_l else state.owed_l
    text = (f"someone else watered {run.zone} {num(run.minutes)} min, {run.litres:.0f} L: "
            + (f"{left:.0f} L still owed of {had:.0f} L" if had else "nothing was owed there")
            + "; not counted towards tonight's limit or the budget")
    trace = state.trace.add(tstep(
        "outside", "info", "someone else's water comes off what the zone is owed tonight; tonight's limit and the "
        "budget count only ours (F-213, D-66)", at=run.end, text=text,
        zone=run.zone, ran_min=run.minutes, litres_l=run.litres, estimated=run.estimated, owed_l=owed))
    said = Message("night.outside", {
        "zone": names.get(run.zone, run.zone), "litres": f"{run.litres:.0f}",
        "estimated": about(run.estimated),
        "left": _left(left, run.estimated or by_estimate(state, run.zone, theirs=True))})
    return dataclasses.replace(state, owed_l=owed, outside_l=given, estimated=state.estimated or run.estimated,
                               outside_by_flow=_with(state.outside_by_flow, run.zone, run.estimated),
                               trace=trace), [Log(said)]


def late(state: NightState, run: Run, names: dict[str, str]) -> tuple[NightState, list[Action]]:
    """A run of ours that an earlier night had let go of was booked during this one (D-66): ours, so it counts in what
    this night gives. It comes off what its zone is owed; when that takes the night past what there was to share
    (`room_l`), the last zones in the order get that much less."""
    if state.phase in (Phase.IDLE, Phase.DONE) or not run.litres:
        return state, []
    had = state.owed_l.get(run.zone, 0.0)
    left = max(had - run.litres, 0.0)
    owed = {**state.owed_l, run.zone: left} if run.zone in state.owed_l else dict(state.owed_l)
    done = {**state.delivered_l, run.zone: state.delivered_l.get(run.zone, 0.0) + run.litres}
    owed = _within(state.limit.get("room_l"), done, owed, state.order)
    left = owed.get(run.zone, 0.0)
    trace = state.trace.add(tstep(
        "late", "info", "a run of ours counts towards the limit, whichever night asked for it (D-66)", at=run.end,
        text=f"a late run of ours gave {run.zone} {num(run.minutes)} min, {run.litres:.0f} L: "
             f"{left:.0f} L still owed there of {had:.0f} L",
        zone=run.zone, ran_min=run.minutes, litres_l=run.litres, estimated=run.estimated, owed_l=owed))
    said = Message("night.late", {
        "zone": names.get(run.zone, run.zone), "litres": f"{run.litres:.0f}",
        "estimated": about(run.estimated),
        "left": _left(left, run.estimated or by_estimate(state, run.zone, theirs=True))})
    passes = state.passes + (Pass(run.zone, run.when, run.minutes, run.litres),)
    return dataclasses.replace(state, owed_l=owed, delivered_l=done, passes=passes, trace=trace,
                               estimated=state.estimated or run.estimated,
                               by_flow=_with(state.by_flow, run.zone, run.estimated)), [Log(said)]


def _within(room: float | None, done: dict[str, float], owed: dict[str, float], order: tuple[str, ...],
            running: Watering | None = None) -> dict[str, float]:
    """What is owed, once what was given and it fit in what there is to share tonight: the last zones in the order
    get that much less. Never less than what the pass `running` will give: it ends as planned."""
    floor = {running.zone: running.minutes * running.flow_lpm} if running else {}
    owed = {k: max(v, floor.get(k, 0.0)) for k, v in owed.items()} | {k: v for k, v in floor.items() if k not in owed}
    over = 0.0 if room is None else max(sum(done.values()) + sum(owed.values()) - room, 0.0)
    for zone in reversed(order):
        less = min(max(owed.get(zone, 0.0) - floor.get(zone, 0.0), 0.0), over)
        if less > 0:
            owed[zone], over = owed[zone] - less, over - less
    return owed


def replanned(state: NightState, was: dict[str, Verdict], now_is: dict[str, Verdict], end: dt.datetime,
              at: dt.datetime, weights: dict[str, float]) -> NightState:
    """The rest of the night after the settings changed (F-232, D-68). `was` and `now_is`: what the planner decides
    of the night as it began, by the old settings and by the new. Only a zone it decides otherwise changes: it is
    owed its new part less what it had tonight. The pass under way ends as planned. A zone new to the settings
    waits for the next night."""
    def litres(v: Verdict) -> float:
        return v.litres if v.owes else 0.0
    changed = {k: v for k, v in now_is.items() if k in was and litres(v) != litres(was[k])}
    if not changed and end == state.window_end:
        return state
    owed, order = dict(state.owed_l), state.order + tuple(k for k in changed if k not in state.order)
    split = next((v.night for v in now_is.values() if v.night is not None), None)
    limit = state.limit if split is None else split.summary() | _parts(split, weights)
    if changed:
        had = {k: state.delivered_l.get(k, 0.0) + state.outside_l.get(k, 0.0) for k in changed}
        owed |= {k: max(litres(v) - had[k], 0.0) for k, v in changed.items()}
        owed = _within(limit.get("room_l"), state.delivered_l, owed, order, state.watering)
    said = ", ".join(f"{k} {owed[k]:.0f} L still owed (was {state.owed_l.get(k, 0.0):.0f} L)" for k in changed)
    trace = state.trace.add(tstep(
        "settings", "info", "the settings changed: each zone they decide otherwise gets its new part, less what it had "
        "tonight; the pass under way ends as planned (D-68)", at=at, end=end, owed_l=owed,
        text=f"the settings changed: until {end:%H:%M}" + (f"; {said}" if said else "")))
    return dataclasses.replace(
        state, window_end=end, owed_l=owed, order=order, limit=limit,
        trace=dataclasses.replace(trace, zones=trace.zones | {k: v.trace for k, v in changed.items()}),
        verdicts=state.verdicts | {k: str(v.why) for k, v in changed.items()},
        reasons=state.reasons | {k: v.text for k, v in changed.items()},
        limits=state.limits | {k: v.limit for k, v in changed.items()},
        budget_l=state.budget_l | {k: max(v.budget_l - state.delivered_l.get(k, 0.0), 0.0)
                                   for k, v in changed.items()} if state.force else state.budget_l)


def _left(litres: float, estimated: bool) -> Message:
    return Message("night.outside_left", {"litres": f"{litres:.0f}", "estimated": about(estimated)}) if litres \
        else Message("night.outside_none")


def _drop(state: NightState, zone: str, message: Message, why: Step) -> tuple[NightState, list[Action]]:
    return dataclasses.replace(state, owed_l={**state.owed_l, zone: 0.0}, trace=state.trace.add(why)), [Log(message)]


def _late(state: NightState, why: Stop) -> Stop:
    """Why it stops with no time left: `why`, but for a 'now', which has its own."""
    return Stop.FORCE_GAVE_UP if state.pressed else why


def _room(state: NightState, now: dt.datetime) -> float:
    """The minutes a pass may still take."""
    return (state.window_end - now).total_seconds() / 60 - WINDOW_MARGIN_MIN


def _no_time(state: NightState, now: dt.datetime, min_run: int) -> tuple[NightState, list[Action]]:
    return _finish(state, _late(state, Stop.NO_TIME), now,
                   f"a pass of at least {min_run} min fits before the window ends", room_min=_room(state, now))


def _finish(state: NightState, stopped: Stop | None, now: dt.datetime, rule: str = "",
            **inputs) -> tuple[NightState, list[Action]]:
    text = f"stops ({stopped}): {rule}" if stopped else "done: nothing more owed"
    trace = state.trace.add(tstep("end", "stop" if stopped else "pass", rule, str(stopped or "done"), now,
                                  text=text, **inputs))
    summary = Summary(state.night, dict(state.verdicts), dict(state.reasons), dict(state.delivered_l),
                      {k: v for k, v in state.owed_l.items() if v > 0}, dict(state.waits_min),
                      str(stopped) if stopped else None, state.dry_run, state.estimated, state.passes,
                      dict(state.limits), trace, state.force, dict(state.limit), dict(state.outside_l),
                      state.tank_fallback, state.tank_ignored, state.by_flow, state.outside_by_flow)
    done = dataclasses.replace(state, owed_l={}, watering=None, phase=Phase.DONE, trace=trace,
                               reason=str(stopped or ""), stopped=str(stopped) if stopped else None, ended=now)
    acts: list[Action] = [Finished(summary)]
    if stopped:
        acts.insert(0, Log(Past(Message("night.stopped", {"reason": Message(f"stop.{stopped}")}))))
    return done, acts
