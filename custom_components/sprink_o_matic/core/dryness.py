"""Dryness from soil probes (F-221, D-26, D-41, D-50, D-98): the probes make the own balance better.

One setting, the trust (0-100 %): whenever a zone has usable, calibrated probes,
(a probe whose line is still young has a part of it, `Probe.sure`)

    dryness used = trust x what the probes say + (1 - trust) x the own balance

and the balance alone otherwise. The balance runs on its own and is never corrected by the probes; the
blend is made where the dryness is read (state.used). Everything else is built in, not a setting:

- a probe's reading (%, on its own scale) becomes mm by a line, learned from the soil as it dries against the own
  balance (core/line.py); the zone's typed soaked (0 mm) and dry (its due mark) readings win over it;
- a reading is usable when it is fresh, not stuck, not a spike and not on a low battery; the value used is
  the median of the readings over the last hour; several probes in a zone give the median of the usable;
- a probe may be another integration's water balance instead (`Kind.BALANCE`, Q-37): already in mm, so it
  needs no line; everything after the conversion is the same;
- missing rain figures don't stop a zone whose probes, of either kind, count and alone say it is due
  (`due_alone`, Q-90);
- no usable probe for a day, or probes and balance far apart for three days, tells the user; nothing stops.

The starting values below are to be checked at trust 0 (D-41). Pure: readings, times and the balance are
passed in.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import math
import statistics
from dataclasses import dataclass
from typing import Callable

from . import line as line_mod
from .model import Zone


class Kind(enum.StrEnum):
    MOISTURE = "moisture"       # a soil moisture, in %: mm by its line
    BALANCE = "balance"         # another integration's water balance, in mm (Q-37): no points


# a reading older than this is stale; a water balance may be worked out once a day
MAX_AGE = {Kind.MOISTURE: dt.timedelta(minutes=180), Kind.BALANCE: dt.timedelta(hours=26)}
# unchanged this long ...
STUCK_AFTER = {Kind.MOISTURE: dt.timedelta(hours=24), Kind.BALANCE: dt.timedelta(hours=48)}
STUCK_MOVED_MM = 3.0                    # ... while the balance moved more than this: stuck
SPIKE_POINTS = 10.0                     # one step of more than this, with no rain or watering: a spike
SOAK_RAIN_MM = 20.0                     # rain in 24 h that soaks a zone (with the balance full)
# rain that went unknown counts as a doubt this long: about what a zone takes to dry from full to its cap in summer, by
# when the balance and the soil are both dry, whatever fell. In a cool season they may still differ by then (D-98)
ADRIFT_FOR = dt.timedelta(days=7)
FULL_MM = 0.5                           # the balance at or under this is full
DRAINED = dt.timedelta(hours=24)        # rain or watering has drained away after this: the soil only dries from here
WET_RAIN_MM = 0.2                       # rain at or above this in an hour is a wet hour
LOST_AFTER = dt.timedelta(hours=24)     # no usable probe this long: tell the user
DRY_DAYS_MOST = 30                      # a line further ahead than this has no day said
APART_MM = 8.0                          # probes and balance further apart than this ...
APART_AFTER = dt.timedelta(days=3)      # ... this long: tell the user


class Status(enum.StrEnum):
    USED = "used"
    LEARNING = "learning"           # usable, but without a line yet
    FLAT = "flat"                   # usable, but it hardly changes as the soil dries: it can't tell
    UNSTEADY = "unsteady"           # usable, but its readings fit no line
    NO_READING = "no_reading"
    STALE = "stale"
    STUCK = "stuck"
    SPIKE = "spike"
    BATTERY = "battery"             # its battery is low


@dataclass(frozen=True)
class Reading:
    """What Home Assistant read of one probe: its readings of the last hour (time, % or, a balance, mm), oldest
    first, and when it last reported (None: never)."""

    entity: str
    samples: tuple[tuple[dt.datetime, float], ...]
    reported: dt.datetime | None
    battery_low: bool = False
    kind: Kind = Kind.MOISTURE


@dataclass(frozen=True)
class Memory:
    """One probe's own memory: the dry-downs its line comes from, and how long its value has stood still."""

    now: line_mod.Down | None = None        # the dry-down under way
    downs: tuple[line_mod.Down, ...] = ()   # those before it
    last: float | None = None               # its last reading as it came, for the size of its steps
    told: tuple[line_mod.Kind, ...] = ()    # what the log has said of its line: each once
    past_kc: float | None = None            # the crop coefficient its past was read with; None: not read yet
    steady: float | None = None             # its value, unchanged since `steady_since`
    steady_since: dt.datetime | None = None
    steady_mm: float | None = None          # the balance then


@dataclass(frozen=True)
class Watch:
    """A zone's probes over time: what its soil is doing, and what the user is told."""

    stepped_at: dt.datetime | None = None   # the last hourly step
    wet_at: dt.datetime | None = None       # the last rain or real watering
    full: bool = False                      # heavy rain left the soil full, and only rain has wet it since
    unknown_at: dt.datetime | None = None   # rain went unknown: the balance may be off until a soaking, or ADRIFT_FOR
    usable_at: dt.datetime | None = None    # the last time a probe was usable
    watched_since: dt.datetime | None = None
    apart_since: dt.datetime | None = None
    lost: bool = False                      # no usable probe for LOST_AFTER: alert.probes_lost
    apart: bool = False                     # far apart for APART_AFTER: alert.probe_disagrees


@dataclass(frozen=True)
class Probe:
    """One probe as shown: its value, age, mm, its line at the two ends, and whether it was used and why not."""

    entity: str
    value: float | None
    age_min: float | None
    mm: float | None
    soaked: float | None            # the reading with the soil full, typed or by its line
    dry: float | None               # ... and with the zone dried to its due mark
    status: Status
    kind: Kind = Kind.MOISTURE
    line: line_mod.Line | None = None       # what it has learned; None: nothing yet
    sure: float = 0.0                       # the part of the trust it has: a young line has less

    @property
    def learned(self) -> bool:
        """Its readings can be put in mm: both ends are known, or it needs none."""
        return self.kind is Kind.BALANCE or None not in (self.soaked, self.dry)


@dataclass(frozen=True)
class Dryness:
    model_mm: float
    probe_mm: float | None      # the probes' value; None: no usable, calibrated probe
    trust: float                # the setting, 0..1
    trust_used: float           # what was applied: 0 without a probe value, a part of it for a young line
    used_mm: float
    probes: tuple[Probe, ...]
    sure: float = 1.0           # that part


def blend(model_mm: float, probe_mm: float | None, trust: float) -> float:
    """The dryness used: trust x the probes + (1 - trust) x the balance; the balance alone without probes."""
    return model_mm if probe_mm is None else trust * probe_mm + (1 - trust) * model_mm


def due_alone(probe_mm: float, zone: Zone) -> bool:
    """While rain is unknown, whether a zone its probes carry may water (Q-90): they must say it is due without
    our balance, which counts the missing hours as no rain and would water wet soil. Any kind of probe: another
    integration's water balance that missed the same rain says due as wrongly as ours."""
    return probe_mm >= zone.due_mm - 1e-9


def to_mm(theta: float, soaked: float, dry: float, zone: Zone) -> float:
    """A reading in mm of dryness: soaked is 0 (wetter is drainage, not storage), dry is the due mark, drier
    goes on along the same line up to the balance's cap."""
    mm = zone.due_mm * (soaked - theta) / (soaked - dry)
    return min(max(mm, 0.0), zone.cap_mm)


def balance_to_mm(v: float, zone: Zone) -> float:
    """A water balance in mm of dryness, within the own balance's range: positive is dry, or negative is when
    the zone says so. The other side is water to spare: 0."""
    return min(max(-v if zone.balance_negative_dry else v, 0.0), zone.cap_mm)


def learned_line(memory: Memory | None, zone: Zone) -> line_mod.Line | None:
    m = memory or Memory()
    return line_mod.fit((*m.downs, m.now) if m.now else m.downs, zone.due_mm)


def typed(zone: Zone) -> bool:
    """Both readings typed: nothing learned is needed."""
    return None not in (zone.soaked_pct, zone.dry_pct)


def points(zone: Zone, line: line_mod.Line | None) -> tuple[float | None, float | None]:
    """A probe's (soaked, dry): the zone's typed readings win, and its line gives what isn't typed. One typed alone
    sets the line's level, its slope stays."""
    soaked, dry = zone.soaked_pct, zone.dry_pct
    if line is None or not line.counts:
        return soaked, dry
    fall = line.slope * zone.due_mm
    if soaked is None:
        soaked = line.full if dry is None else dry + fall
    return soaked, soaked - fall if dry is None else dry


def value(r: Reading) -> float | None:
    """The median of the last hour's readings."""
    return statistics.median(v for _, v in r.samples) if r.samples else None


def status(r: Reading, memory: Memory | None, model_mm: float, now: dt.datetime, wet: bool) -> Status:
    """Whether a reading is usable, and if not why. `wet`: rain or watering in the last hour. A balance has no
    range or spikes of its own: it may step by a day's worth, and 0 is a full soil."""
    v, moisture = value(r), r.kind is Kind.MOISTURE
    if v is None or r.reported is None or moisture and not 0 <= v <= 100:     # a percentage (P2)
        return Status.NO_READING
    if now - r.reported > MAX_AGE[r.kind]:
        return Status.STALE
    if r.battery_low:
        return Status.BATTERY
    if moisture and v in (0, 100):
        return Status.STUCK
    m = memory or Memory()
    if m.steady == v and m.steady_since is not None and now - m.steady_since >= STUCK_AFTER[r.kind] \
            and abs(model_mm - (m.steady_mm or 0.0)) > STUCK_MOVED_MM:
        return Status.STUCK
    rows = [x for _, x in r.samples]
    if moisture and not wet and any(abs(b - a) > SPIKE_POINTS for a, b in zip(rows, rows[1:])):
        return Status.SPIKE
    return Status.USED


def assess(zone: Zone, trust_pct: float, readings: list[Reading], memory: dict[str, Memory], watch: Watch,
           model_mm: float, now: dt.datetime) -> Dryness:
    """The zone's dryness now from its probes and the balance."""
    wet = watch.wet_at is not None and now - watch.wet_at <= dt.timedelta(hours=1)
    shown, counted = [], []
    for r in readings:
        mem = memory.get(r.entity)
        st, v, mm, sure = status(r, mem, model_mm, now, wet), value(r), None, 0.0
        line, soaked, dry = None, None, None
        if r.kind is Kind.MOISTURE:
            line = learned_line(mem, zone)
            soaked, dry = points(zone, line)
        if st is Status.USED:
            if r.kind is Kind.BALANCE:
                mm, sure = balance_to_mm(v, zone), 1.0
            elif soaked is None or dry is None:
                st = {line_mod.Kind.FLAT: Status.FLAT, line_mod.Kind.UNSTEADY: Status.UNSTEADY}.get(
                    line and line.kind, Status.LEARNING)
            elif soaked <= dry:
                st = Status.LEARNING
            else:
                mm, sure = to_mm(v, soaked, dry, zone), 1.0 if typed(zone) else line.sure
        if mm is not None:
            counted.append((mm, sure))
        age = None if r.reported is None else round((now - r.reported).total_seconds() / 60, 1)
        shown.append(Probe(r.entity, v, age, mm, soaked, dry, st, r.kind, line, sure))
    probe_mm = statistics.median(mm for mm, _ in counted) if counted else None
    sure = statistics.fmean(x for _, x in counted) if counted else 1.0
    trust = trust_pct / 100
    used_trust = trust * sure if counted else 0.0
    return Dryness(model_mm, probe_mm, trust, used_trust, blend(model_mm, probe_mm, used_trust), tuple(shown), sure)


def usable(p: Probe) -> bool:
    """It reads well, whether or not its reading says anything yet."""
    return p.status in (Status.USED, Status.LEARNING, Status.FLAT, Status.UNSTEADY)


# ---- learning a probe's line (core/line.py), an hour at a time ---------------------------------------------

def soil(watch: Watch, model_mm: float, now: dt.datetime, *, rain_mm: float, rain_24_mm: float, watered: bool,
         rain_known: bool) -> Watch:
    """What the hour did to the zone's soil.

    - Rain or a real watering wets it. A dry run's watering wets nothing, and the balance knows it.
    - Rain unknown: the soil may be wetter than the balance says, and stays so until a soaking: a wet hour with the
      balance full, by SOAK_RAIN_MM in 24 h or by a real watering; at the latest for ADRIFT_FOR, as in a dry run no
      watering comes and such a rain can take months.
    - Only heavy rain says for sure that the soil was full: a watering fills it by the balance's own word."""
    w = watch
    if w.unknown_at is not None and now - w.unknown_at >= ADRIFT_FOR:
        w = dataclasses.replace(w, unknown_at=None)
    if rain_mm >= WET_RAIN_MM or watered:
        heavy, is_full = rain_24_mm >= SOAK_RAIN_MM, model_mm <= FULL_MM
        w = dataclasses.replace(w, wet_at=now, full=is_full and (heavy or w.full and not watered),
                                unknown_at=None if is_full and (heavy or watered) else w.unknown_at)
    return w if rain_known else dataclasses.replace(w, unknown_at=now, full=False)


def drying(zone: Zone, watch: Watch, model_mm: float, now: dt.datetime) -> bool:
    """Whether the hour belongs on a probe's line: the last water has drained away, and the balance says how dry the
    soil is. Past full it drains still; at its cap the balance stands while the soil dries on."""
    since = watch.wet_at or watch.watched_since
    return watch.unknown_at is None and since is not None and now - since >= DRAINED and 0 <= model_mm < zone.cap_mm


def take(m: Memory, zone: Zone, watch: Watch, model_mm: float, now: dt.datetime, pct: float | None,
         step: float | None) -> Memory:
    """A probe's memory after the hour. `pct`: its reading, None when it isn't usable; `step`: the smallest change
    seen in it."""
    if watch.wet_at == now or watch.unknown_at is not None: # the dry-down is over
        if m.now is None:
            return m
        return dataclasses.replace(m, now=None, downs=line_mod.keep(m.downs, m.now, zone.due_mm))
    if pct is None or not drying(zone, watch, model_mm, now):
        return m
    return dataclasses.replace(m, now=line_mod.add(m.now, now, model_mm, pct, step, watch.full))


def step_of(values: list[float]) -> float | None:
    """The smallest change between readings that follow one another; None: they are all the same."""
    return min((abs(b - a) for a, b in zip(values, values[1:]) if a != b), default=None)


def learn(zone: Zone, trust_pct: float, readings: list[Reading], memory: dict[str, Memory], watch: Watch,
          model_mm: float, now: dt.datetime, *, rain_mm: float, rain_24_mm: float, watered: bool,
          rain_known: bool = True) -> tuple[Dryness, dict[str, Memory], Watch, list[Probe]]:
    """The hourly step for one zone: what happened since the last step (`rain_mm` in the hours just applied,
    `rain_24_mm` in the last 24 h, a real run of the zone ended), then its probes. Returns its dryness, the probes'
    memory, the zone's watch, and the probes whose line has come to something the log hasn't told (`Memory.told`).
    A water balance (Kind.BALANCE) has no line to learn."""
    w = soil(dataclasses.replace(watch, watched_since=watch.watched_since or now), model_mm, now, rain_mm=rain_mm,
             rain_24_mm=rain_24_mm, watered=watered, rain_known=rain_known)
    d = assess(zone, trust_pct, readings, memory, w, model_mm, now)
    mem = dict(memory)
    for r, p in zip(readings, d.probes):
        m = mem.get(r.entity, Memory())
        if p.value is not None and p.value != m.steady:
            m = dataclasses.replace(m, steady=p.value, steady_since=now, steady_mm=model_mm)
        if p.kind is Kind.MOISTURE:
            seen = [v for _, v in r.samples]
            step = step_of(seen if m.last is None else [m.last, *seen])
            m = take(m, zone, w, model_mm, now, p.value if usable(p) else None, step)
            m = dataclasses.replace(m, last=seen[-1] if seen else m.last)
        mem[r.entity] = m
    d = assess(zone, trust_pct, readings, mem, w, model_mm, now)        # the hour just learned counts
    news = [] if typed(zone) else [p for p in d.probes if p.line and p.line.kind is not line_mod.Kind.UNCLEAR
                                   and p.line.kind not in mem[p.entity].told]
    for p in news:
        mem[p.entity] = dataclasses.replace(mem[p.entity], told=(*mem[p.entity].told, p.line.kind))
    usable_at = now if any(usable(p) for p in d.probes) else w.usable_at
    apart = d.probe_mm is not None and abs(d.probe_mm - model_mm) > APART_MM
    apart_since = (w.apart_since or now) if apart else None
    w = dataclasses.replace(w, stepped_at=now, usable_at=usable_at, apart_since=apart_since,
                            lost=now - (usable_at or w.watched_since) >= LOST_AFTER,
                            apart=apart_since is not None and now - apart_since >= APART_AFTER)
    return d, mem, w, news


# ---- what a probe still waits for ------------------------------------------------------------------------

class Stage(enum.StrEnum):
    """Where a moisture probe is on the way to a line that has all of the trust."""

    SOAKING = "soaking"             # rain was unknown: waiting for a soaking, or for the day it no longer matters
    DRAINING = "draining"           # the last water is draining away
    DRYING = "drying"               # towards a first line
    CAP = "cap"                     # the balance is at its driest: nothing to learn until it is wet again
    UNCLEAR = "unclear"             # dried enough for one, but the reading hasn't fallen clearly
    FIRST = "first"                 # a first line, with a part of the trust
    FLAT = "flat"
    UNSTEADY = "unsteady"
    ORDER = "order"                 # both readings typed, equal or the wrong way round: no wait ends it


@dataclass(frozen=True)
class Wait:
    stage: Stage
    hours: int | None = None        # draining: the hours left
    dried_mm: float | None = None   # drying, unclear, first: the drying so far, of `of_mm` (draining: of that, later)
    of_mm: float | None = None
    by: dt.date | None = None       # drying: when it gets there if dry (None: can't say); soaking: at the latest
    sure: float | None = None       # first: the part of the trust it has
    off_mm: float | None = None     # unsteady: how far from its line its readings are
    step_mm: float | None = None    # flat: what one step of its reading is worth; None: it doesn't fall at all


def dry_on(left_mm: float, now: dt.datetime, loss: Callable[[dt.date], float]) -> dt.date | None:
    """The local day on which `left_mm` more have dried, at each day's `loss` (mm), today's for the hours left of it;
    None past DRY_DAYS_MOST. An estimate, to the day."""
    day = now.date()
    left_mm -= loss(day) * (24 - now.hour - now.minute / 60) / 24
    for _ in range(DRY_DAYS_MOST):
        if left_mm <= 1e-9:
            return day
        day += dt.timedelta(days=1)
        left_mm -= loss(day)
    return day if left_mm <= 1e-9 else None


def wait(zone: Zone, line: line_mod.Line | None, memory: Memory | None, watch: Watch, model_mm: float,
         now: dt.datetime, loss: Callable[[dt.date], float]) -> Wait | None:
    """What a moisture probe with this line waits for, as `learn` goes about it; None: nothing, its readings are typed
    or its line is settled. `now` is local; `loss`: the zone's evaporation of a day, mm."""
    Of = line_mod.Kind
    if typed(zone):
        return Wait(Stage.ORDER) if zone.soaked_pct <= zone.dry_pct else None
    if line is not None:
        so_far = {"dried_mm": line.dried_mm, "of_mm": line_mod.SETTLED * zone.due_mm}
        return {Of.FIRST: Wait(Stage.FIRST, sure=line.sure, **so_far), Of.UNCLEAR: Wait(Stage.UNCLEAR, **so_far),
                Of.FLAT: Wait(Stage.FLAT, step_mm=line.step_mm),
                Of.UNSTEADY: Wait(Stage.UNSTEADY, off_mm=line.off_mm)}.get(line.kind)
    if watch.unknown_at is not None:
        return Wait(Stage.SOAKING, by=(watch.unknown_at + ADRIFT_FOR).astimezone(now.tzinfo).date())
    of_mm = line_mod.FIRST * zone.due_mm
    since = watch.wet_at or watch.watched_since
    left = DRAINED if since is None else DRAINED - (now - since)
    if left > dt.timedelta():
        return Wait(Stage.DRAINING, hours=math.ceil(left / dt.timedelta(hours=1)), of_mm=of_mm)
    if model_mm >= zone.cap_mm:
        return Wait(Stage.CAP)
    begun = memory.now if memory else None
    dried = min(begun.span, of_mm) if begun else 0.0
    ends = (begun.low if begun else max(model_mm, 0.0)) + of_mm
    return Wait(Stage.DRYING, dried_mm=dried, of_mm=of_mm,
                by=dry_on(ends - model_mm, now, loss) if ends < zone.cap_mm else None)       # it goes no further
