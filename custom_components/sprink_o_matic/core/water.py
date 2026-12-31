"""Where a zone's litres come from (F-021, F-214): one small interface for every water source.

A zone's flow is what its meter taught: the median L/min of its last runs, its normal rate. Until a run was
measured, and for a zone no meter measures, it is the estimate (`Zone.estimate_lpm`). Every litre, mm and
cost from an estimate is flagged as estimated. A zone without an estimate has no flow and is never watered.

A run is measured by a meter (core/meter.py says what it used and which meter that is), or, with a meter
before a tank, a refill teaches the flow (core/tank.close_cycle). `run` turns a measurement into the zone's
litres and what it teaches (D-63):
- the last WINDOW measured runs are kept, as L/min; their median is the normal rate;
- a run too far from it is an outlier (someone else drew water, a pipe burst): the zone is credited its
  normal rate x the minutes and the rate skips the run. The money still counts what the meter measured;
- CHANGED_RUNS outliers among the last CHANGED_OF: the flow itself changed. Learning restarts from them;
- a silent meter: the normal rate (or the estimate) x the minutes, marked estimated.

A meter can be wrong (a pulse factor, a unit, reports that come late), and nothing downstream can tell: minutes
are litres over the flow, so a flow read too low runs a zone too long. `bounds` says how far it is believed:
- never under the estimate / `meter_factor`, in the flow used and in what a run is credited. So a wrong meter
  stretches a watering, and brings the next one closer, by that factor at most;
- a zone without an estimate has nothing to tell a wrong meter by: its flow isn't known, and it isn't watered by
  itself (the owner's);
- over the most a zone can draw the reading is refused: the run counts as a silent one, its volume is not billed.
"""
from __future__ import annotations

import dataclasses
import enum
import math
import statistics
from dataclasses import dataclass

from .messages import figure
from .model import Settings, Zone
from .warn import Warn

MIN_RUN_MINUTES = 5.0     # a shorter run teaches nothing: the seconds at its ends weigh too much
MIN_FLOW_LPM = 1.0        # under this a meter isn't moving ...
MIN_FLOW_SHARE = 0.1      # ... or under this share of the estimate, when that is less (drip zones)
WINDOW = 20               # the runs the normal rate comes from
JUDGE_FROM = 5            # runs learned before any is judged
OUTLIER_MADS = 3.0        # further than this many scaled MADs from the median: an outlier
MAD_SCALE = 1.4826        # a median absolute deviation x this estimates a standard deviation
LEAST_SPREAD = 0.1        # ... but never closer than this share of the median (runs all alike: a MAD of 0)
CHANGED_RUNS, CHANGED_OF = 3, 5
SILENT_RUNS = 3           # silent runs in a row before it is said


class Source(enum.StrEnum):
    METER = "meter"
    ESTIMATE = "estimate"


@dataclass(frozen=True)
class Flow:
    lpm: float
    source: Source

    @property
    def estimated(self) -> bool:
        return self.source is Source.ESTIMATE


@dataclass(frozen=True)
class Rate:
    """A measured run, as L/min."""

    lpm: float
    outlier: bool = False


@dataclass(frozen=True)
class Changed:
    was: float
    now: float


@dataclass(frozen=True)
class Learned:
    """What a zone's measured runs taught."""

    runs: tuple[Rate, ...] = ()
    silent: int = 0                     # silent runs in a row
    changed: Changed | None = None      # the flow changed and learning restarted; until WINDOW runs again

    @property
    def rates(self) -> list[float]:
        return [r.lpm for r in self.runs if not r.outlier]

    @property
    def normal(self) -> float | None:
        return statistics.median(self.rates) if self.rates else None


@dataclass(frozen=True)
class Measured:
    """What the meter that measures a run says it used. None: not known, `silent` when that is the meter's
    fault (unavailable, or it didn't move)."""

    litres: float | None
    silent: bool = False


@dataclass(frozen=True)
class Used:
    """A run's water: the zone's litres (None: its flow is unknown), and what the meter really counted."""

    litres: float | None
    metered_l: float | None
    estimated: bool

    @property
    def billed_l(self) -> float | None:
        return billed(self.litres, self.metered_l, self.estimated)


def billed(litres: float | None, metered_l: float | None, estimated: bool) -> float | None:
    """The water a run is charged for: what the meter counted, an outlier's extra included (D-63), or its litres
    when none measured it. The one exception: a meter under its bound (its run is then estimated) isn't believed
    here either, so the more of the two counts (the owner's, D-63)."""
    if metered_l is None:
        return litres
    return max(metered_l, litres) if estimated else metered_l


# ---- a zone's flow -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Bounds:
    """How far a zone's meter is believed, in L/min."""

    still: float = MIN_FLOW_LPM         # under this it isn't moving
    least: float = 0.0                  # the lowest flow reckoned with
    high: float = math.inf              # above this it disagrees with the estimate
    most: float = math.inf              # above this no zone draws: not believed at all


def bounds(settings: Settings, zone: Zone) -> Bounds:
    pump = settings.tank.pump_max_lpm
    est = zone.estimate_lpm
    if est is None or est <= 0:
        return Bounds(most=pump)
    high = est * settings.meter_factor
    return Bounds(min(MIN_FLOW_LPM, est * MIN_FLOW_SHARE), est / settings.meter_factor, high, max(pump, high))


def usable(f: Flow | None) -> Flow | None:
    """A flow that can water, or None: 0 or less L/min waters nothing (and must never be divided by)."""
    return f if f is not None and f.lpm > 0 else None


def flow(settings: Settings, zone: Zone, learned: dict[str, Learned]) -> Flow | None:
    """The zone's flow now, or None without an estimate above 0, measured or not. One learned under the zone's
    bounds isn't believed: the bound is used, and is an estimate."""
    if zone.estimate_lpm is None or zone.estimate_lpm <= 0:
        return None
    if (got := learned.get(zone.key)) is not None and got.normal is not None:
        least = bounds(settings, zone).least
        return Flow(got.normal, Source.METER) if got.normal >= least else Flow(least, Source.ESTIMATE)
    return Flow(zone.estimate_lpm, Source.ESTIMATE)


def flows(settings: Settings, learned: dict[str, Learned]) -> dict[str, Flow | None]:
    return {z.key: flow(settings, z, learned) for z in settings.zones}


def litres(minutes: float, f: Flow | None) -> float | None:
    """Litres of a run; None when the flow is unknown."""
    return minutes * f.lpm if f else None


# ---- what a run used and teaches ------------------------------------------------------------------

def run(learned: Learned, f: Flow | None, minutes: float, got: Measured | None, b: Bounds) -> tuple[Used, Learned]:
    """A run of `minutes` at the zone's flow `f`, as its meter saw it (None: no meter measures it), which is
    believed within `b`."""
    reckoned = litres(minutes, f)
    if got is None:
        return Used(reckoned, None, f is not None and f.estimated), learned
    if minutes <= 0 or got.litres is None or not b.still <= got.litres / minutes <= b.most:
        strike = (got.silent or got.litres is not None) and minutes >= MIN_RUN_MINUTES
        return Used(reckoned, None, True), dataclasses.replace(learned, silent=learned.silent + strike)
    lpm = got.litres / minutes
    credit = learned.normal * minutes if is_outlier(learned, lpm) else got.litres
    used = Used(max(credit, b.least * minutes), got.litres, min(credit / minutes, lpm) < b.least)
    return used, dataclasses.replace(learn(learned, lpm) if minutes >= MIN_RUN_MINUTES else learned, silent=0)


def is_outlier(learned: Learned, lpm: float) -> bool:
    rates = learned.rates
    if len(rates) < JUDGE_FROM:
        return False
    normal = statistics.median(rates)
    mad = statistics.median(abs(r - normal) for r in rates)
    return abs(lpm - normal) > max(OUTLIER_MADS * MAD_SCALE * mad, LEAST_SPREAD * normal)


def learn(learned: Learned, lpm: float) -> Learned:
    """One more measured rate. When the flow changed, learning restarts from the outliers that told it."""
    runs = (*learned.runs, Rate(lpm, is_outlier(learned, lpm)))[-WINDOW:]
    odd = [r.lpm for r in runs[-CHANGED_OF:] if r.outlier]
    if len(odd) >= CHANGED_RUNS:
        fresh = dataclasses.replace(learned, runs=tuple(Rate(v) for v in odd))
        return dataclasses.replace(fresh, changed=Changed(learned.normal, fresh.normal))
    return dataclasses.replace(learned, runs=runs, changed=None if len(runs) == WINDOW else learned.changed)


def warnings(settings: Settings, learned: dict[str, Learned], metered: set[str]) -> list[Warn]:
    """The meters' dismissable warnings (D-62, D-63), per zone. `metered`: the zones a meter covers."""
    out = []
    for z in settings.zones:
        got = learned.get(z.key, Learned())
        if got.changed is not None:
            out.append(Warn("flow_changed", {"zone": z.name, "was": figure(got.changed.was, ".3g"),
                                             "now": figure(got.changed.now, ".3g")}, zone=z.key))
        if z.key in metered and not (z.estimate_lpm and z.estimate_lpm > 0):
            out.append(Warn("estimate_missing", {"zone": z.name}, zone=z.key))
        b = bounds(settings, z)
        if got.normal is not None and not b.least <= got.normal <= b.high:
            out.append(Warn("meter_off", {"zone": z.name, "measured": figure(got.normal, ".3g"),
                                          "least": figure(b.least, ".3g"), "most": figure(b.high, ".3g")}, zone=z.key))
        if got.silent >= SILENT_RUNS:
            out.append(Warn("meter_silent", {"zone": z.name, "runs": f"{got.silent}"}, zone=z.key))
    return out
