"""Dryness from soil probes (F-221, D-26, D-41, D-50): the probes make the own balance better.

One setting, the trust (0-100 %): whenever a zone has usable, calibrated probes,

    dryness used = trust x what the probes say + (1 - trust) x the own balance

and the balance alone otherwise. The balance runs on its own and is never corrected by the probes; the
blend is made where the dryness is read (state.used). Everything else is built in, not a setting:

- a probe's reading (%, on its own scale) becomes mm by two reference points, soaked (0 mm) and dry (the
  zone's due mark), typed in the zone's settings or learned from a soaking and the dry days after;
- a reading is usable when it is fresh, not stuck, not a spike and not on a low battery; the value used is
  the median of the readings over the last hour; several probes in a zone give the median of the usable;
- a probe may be another integration's water balance instead (`Kind.BALANCE`, Q-37): already in mm, so it has
  no reference points; everything after the conversion is the same;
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
import statistics
from dataclasses import dataclass

from .model import Zone


class Kind(enum.StrEnum):
    MOISTURE = "moisture"       # a soil moisture, in %: mm by two reference points
    BALANCE = "balance"         # another integration's water balance, in mm (Q-37): no points


# a reading older than this is stale; a water balance may be worked out once a day
MAX_AGE = {Kind.MOISTURE: dt.timedelta(minutes=180), Kind.BALANCE: dt.timedelta(hours=26)}
# unchanged this long ...
STUCK_AFTER = {Kind.MOISTURE: dt.timedelta(hours=24), Kind.BALANCE: dt.timedelta(hours=48)}
STUCK_MOVED_MM = 3.0                    # ... while the balance moved more than this: stuck
SPIKE_POINTS = 10.0                     # one step of more than this, with no rain or watering: a spike
SOAK_RAIN_MM = 20.0                     # rain in 24 h that soaks a zone (with the balance full)
FULL_MM = 0.5                           # the balance at or under this is full
SETTLE = dt.timedelta(hours=12)         # a soaking has settled after this with no rain or watering
SOAKED_KEEP = 5                         # the soaked point is the median of the last 5
WET_RAIN_MM = 0.2                       # rain at or above this in an hour is a wet hour
LOST_AFTER = dt.timedelta(hours=24)     # no usable probe this long: tell the user
APART_MM = 8.0                          # probes and balance further apart than this ...
APART_AFTER = dt.timedelta(days=3)      # ... this long: tell the user


class Status(enum.StrEnum):
    USED = "used"
    LEARNING = "learning"           # usable, but without both reference points yet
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
    """One probe's own memory: its learned points, and how long its value has stood still."""

    soaked: tuple[float, ...] = ()          # the last SOAKED_KEEP settled readings after a soaking
    dry: float | None = None                # the reading when the balance had dried by the due mark
    steady: float | None = None             # its value, unchanged since `steady_since`
    steady_since: dt.datetime | None = None
    steady_mm: float | None = None          # the balance then


@dataclass(frozen=True)
class Watch:
    """A zone's probes over time: the soaking being learned from, and what the user is told."""

    stepped_at: dt.datetime | None = None   # the last hourly step
    wet_at: dt.datetime | None = None       # the last rain or watering (any, paper too)
    soaking: dt.datetime | None = None      # a soaking seen, waiting to settle
    soak_mm: float | None = None            # the balance at the soaking
    drying: bool = False                    # soaked learned; waiting for the dry point
    usable_at: dt.datetime | None = None    # the last time a probe was usable
    watched_since: dt.datetime | None = None
    apart_since: dt.datetime | None = None
    lost: bool = False                      # no usable probe for LOST_AFTER: alert.probes_lost
    apart: bool = False                     # far apart for APART_AFTER: alert.probe_disagrees


@dataclass(frozen=True)
class Probe:
    """One probe as shown: its value, age, mm, points, and whether it was used and why not."""

    entity: str
    value: float | None
    age_min: float | None
    mm: float | None
    soaked: float | None
    dry: float | None
    status: Status
    kind: Kind = Kind.MOISTURE

    @property
    def learned(self) -> bool:
        """Its readings can be put in mm: both points are known, or it needs none."""
        return self.kind is Kind.BALANCE or None not in (self.soaked, self.dry)


@dataclass(frozen=True)
class Dryness:
    model_mm: float
    probe_mm: float | None      # the probes' value; None: no usable, calibrated probe
    trust: float                # the setting, 0..1
    trust_used: float           # what was applied: 0 without a probe value
    used_mm: float
    probes: tuple[Probe, ...]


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


def points(zone: Zone, memory: Memory | None) -> tuple[float | None, float | None]:
    """A probe's (soaked, dry): the zone's typed values win, else what this probe learned."""
    memory = memory or Memory()
    soaked = zone.soaked_pct if zone.soaked_pct is not None else (
        statistics.median(memory.soaked) if memory.soaked else None)
    dry = zone.dry_pct if zone.dry_pct is not None else memory.dry
    return soaked, dry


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
    shown, mms = [], []
    for r in readings:
        mem = memory.get(r.entity)
        st = status(r, mem, model_mm, now, wet)
        soaked, dry = points(zone, mem) if r.kind is Kind.MOISTURE else (None, None)
        v = value(r)
        mm = None
        if st is Status.USED:
            if r.kind is Kind.BALANCE:
                mm = balance_to_mm(v, zone)
            elif soaked is None or dry is None or soaked <= dry:
                st = Status.LEARNING
            else:
                mm = to_mm(v, soaked, dry, zone)
        if mm is not None:
            mms.append(mm)
        age = None if r.reported is None else round((now - r.reported).total_seconds() / 60, 1)
        shown.append(Probe(r.entity, v, age, mm, soaked, dry, st, r.kind))
    probe_mm = statistics.median(mms) if mms else None
    trust = trust_pct / 100
    used_trust = trust if probe_mm is not None else 0.0
    return Dryness(model_mm, probe_mm, trust, used_trust, blend(model_mm, probe_mm, used_trust), tuple(shown))


def usable(p: Probe) -> bool:
    return p.status in (Status.USED, Status.LEARNING)


def learn(zone: Zone, trust_pct: float, readings: list[Reading], memory: dict[str, Memory], watch: Watch,
          model_mm: float, now: dt.datetime, *, rain_mm: float, rain_24_mm: float, real_run: bool, any_run: bool,
          rain_known: bool = True) -> tuple[Dryness, dict[str, Memory], Watch, list[tuple[str, str, float]]]:
    """The hourly step for one zone: what happened since the last step (`rain_mm` in the hours just applied,
    `rain_24_mm` in the last 24 h, a run of the zone ended, a real one among them), then its probes. Returns
    its dryness, the probes' memory, the zone's watch, and the points learned (entity, "soaked"/"dry", %).

    - Rain or any run is a wet hour; one while drying ends the dry-down (no dry point from it). So do rain
      totals unknown (`rain_known`): the balance may be drier than the soil, and would teach a wet dry point.
    - A soaking: the balance full after SOAK_RAIN_MM of rain in 24 h, or after a real watering. Paper
      waterings (the dry run) never teach a point.
    - Settled (SETTLE with nothing wet since): each usable probe's reading is a soaked point.
    - Dried by the due mark since the soaking, with nothing wet: each usable probe's reading is its dry point.
    - A water balance (Kind.BALANCE) has no points to learn.
    """
    w = dataclasses.replace(watch, watched_since=watch.watched_since or now)
    if rain_mm >= WET_RAIN_MM or any_run:
        w = dataclasses.replace(w, wet_at=now, drying=False)
    if not rain_known:
        w = dataclasses.replace(w, drying=False)
    if model_mm <= FULL_MM and (rain_24_mm >= SOAK_RAIN_MM or real_run):
        w = dataclasses.replace(w, soaking=now, soak_mm=model_mm, drying=False)
    d = assess(zone, trust_pct, readings, memory, w, model_mm, now)
    mem = dict(memory)
    for r, p in zip(readings, d.probes):
        m = mem.get(r.entity, Memory())
        if p.value is not None and p.value != m.steady:
            m = dataclasses.replace(m, steady=p.value, steady_since=now, steady_mm=model_mm)
        mem[r.entity] = m
    learned: list[tuple[str, str, float]] = []
    good = [p for p in d.probes if usable(p) and p.kind is Kind.MOISTURE]
    if w.soaking is not None and w.wet_at is not None and now - w.wet_at >= SETTLE:
        for p in good:
            m = mem[p.entity]
            mem[p.entity] = dataclasses.replace(m, soaked=(m.soaked + (p.value,))[-SOAKED_KEEP:])
            learned.append((p.entity, "soaked", p.value))
        w = dataclasses.replace(w, soaking=None, drying=True)
    elif w.drying and w.soak_mm is not None and model_mm - w.soak_mm >= zone.due_mm:
        for p in good:
            mem[p.entity] = dataclasses.replace(mem[p.entity], dry=p.value)
            learned.append((p.entity, "dry", p.value))
        w = dataclasses.replace(w, drying=False)
    if learned:                                 # the points just learned count from this step on
        d = assess(zone, trust_pct, readings, mem, w, model_mm, now)
    usable_at = now if any(usable(p) for p in d.probes) else w.usable_at
    apart = d.probe_mm is not None and abs(d.probe_mm - model_mm) > APART_MM
    apart_since = (w.apart_since or now) if apart else None
    w = dataclasses.replace(w, stepped_at=now, usable_at=usable_at, apart_since=apart_since,
                            lost=now - (usable_at or w.watched_since) >= LOST_AFTER,
                            apart=apart_since is not None and now - apart_since >= APART_AFTER)
    return d, mem, w, learned
