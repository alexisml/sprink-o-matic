"""The water meters (F-214, D-63): what they counted, by the month and by the run.

A meter is a running total, a flow, or both; one may be on the supply (`SUPPLY`) and one on each zone. Each
sensor has a `Counter`: the litres it saw since it was first read.
- A total counts its differences. One that falls is a reset or a rollover: it counts on from 0. A small dip is
  noise, and a total that comes back within minutes to what it was hadn't reset.
- A total that rose by more than a pipe could deliver since it last moved (PIPE_MAX_LPM, and BURST_L more for
  reports that arrive together) misread: nothing is counted, it counts on from there, and the gap is remembered.
  Back in line with what it was, it goes on from that, and there was no gap.
- A flow holds until its next reading; while it can't be read, or says more than a pipe can deliver, nothing is
  added and the gap is remembered.
The total is taken where it says something, else the flow.

A run's litres are the difference between its valve's opening and its closing (`opened`, `closed`, `used`).
Zones run one at a time, so the supply's meter measures them too, except where a tank stands between.

Pure: the caller reads the sensors, in L and L/min."""
from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass
from typing import Any

from .model import Settings
from .water import Measured

SUPPLY = ""                             # the supply's meter, among the zones' (a zone's key is never empty)
RESET_UNDER = 0.9                       # a total under this share of its last reading was reset
PIPE_MAX_LPM = 500.0                    # no garden's or house's supply delivers more (30 m3/h)
BURST_L = 100.0                         # and this much more, at once: reports queued by the network
JUMP_L = 1000.0                         # a rise in one reading worth remembering what was before it
GLITCH = dt.timedelta(minutes=10)       # back to its old figure within this: it hadn't


@dataclass(frozen=True)
class Before:
    """A total before it fell or jumped: its reading, the litres counted, when it had last moved, and when it
    fell or jumped."""

    last: float
    litres: float
    at: dt.datetime
    until: dt.datetime
    gaps: int = 0

    def leads_to(self, value: float, now: dt.datetime) -> bool:
        """`value` is where the total would be now, had it gone on from here."""
        return value >= self.last and _can(value - self.last, self.at, now)


@dataclass(frozen=True)
class Counter:
    entity: str
    litres: float = 0.0                 # counted since it was first read
    month_from: float | None = None     # `litres` at the billing month's turn; None: added since
    last: float | None = None           # the last reading: L, or L/min
    at: dt.datetime | None = None       # a total: when it last moved; a flow: when it was read
    readable: bool = False
    gaps: int = 0                       # a flow: the times it stopped being readable; a total: it misread
    before: Before | None = None

    @property
    def month_l(self) -> float | None:
        return None if self.month_from is None else self.litres - self.month_from


@dataclass(frozen=True)
class Meter:
    total: Counter | None = None
    flow: Counter | None = None

    @property
    def month_l(self) -> float | None:
        """The litres of this billing month; None in the month it was added, of which it saw only a part."""
        return next((c.month_l for c in (self.total, self.flow) if c is not None and c.month_l is not None), None)


Meters = dict[str, Meter]               # by zone key, and SUPPLY
Reading = tuple[str, float | None]      # a sensor's entity and what it reads (None: nothing)


# ---- reading ---------------------------------------------------------------------------------------

def read(m: Meter | None, now: dt.datetime, *, total: Reading | None = None, flow: Reading | None = None) -> Meter:
    """The meter after a reading (None: that sensor isn't set). The same object when nothing changed."""
    m = m or Meter()
    new = Meter(_read(m.total, total, now, _total), _read(m.flow, flow, now, _flow))
    return m if new == m else new


def read_all(meters: Meters, now: dt.datetime, readings: dict[str, tuple[Reading | None, Reading | None]]) -> Meters:
    """Each meter set, after its (total, flow) as read now."""
    return {k: read(meters.get(k), now, total=total, flow=flow) for k, (total, flow) in readings.items()}


def _read(c: Counter | None, reading: Reading | None, now: dt.datetime, step) -> Counter | None:
    if reading is None:
        return None
    entity, value = reading
    return step(c if c is not None and c.entity == entity else Counter(entity), value, now)


def _total(c: Counter, value: float | None, now: dt.datetime) -> Counter:
    if value is None:
        return dataclasses.replace(c, readable=False)
    if c.last is None:
        return dataclasses.replace(c, last=value, at=now, readable=True)
    fell = value < c.last * RESET_UNDER
    if value <= c.last and not fell:                                    # still, or noise
        return dataclasses.replace(c, readable=True)
    rise = value if fell else value - c.last
    can = _can(rise, c.at, now)
    b, recent = c.before, c.before is not None and now - c.before.until <= GLITCH
    moved = dataclasses.replace(c, last=value, at=now, readable=True)
    if b is not None and b.leads_to(value, now) and (recent or fell or rise > JUMP_L):       # it had misread
        litres = b.litres + value - b.last
        return dataclasses.replace(moved, litres=litres if fell or recent else max(litres, c.litres), before=None,
                                   gaps=b.gaps)
    if (fell or not can or rise > JUMP_L) and not recent:
        moved = dataclasses.replace(moved, before=Before(c.last, c.litres, c.at, now, c.gaps))
    return dataclasses.replace(moved, litres=c.litres + rise) if can else \
        dataclasses.replace(moved, gaps=c.gaps + 1)


def _can(litres: float, since: dt.datetime, now: dt.datetime) -> bool:
    """A pipe can have delivered this since then."""
    return litres <= BURST_L + PIPE_MAX_LPM * (now - since).total_seconds() / 60


def _flow(c: Counter, value: float | None, now: dt.datetime) -> Counter:
    if c.readable and c.last:
        c = dataclasses.replace(c, litres=c.litres + c.last * (now - c.at).total_seconds() / 60, at=now)
    if value is None or value > PIPE_MAX_LPM:
        return dataclasses.replace(c, readable=False, gaps=c.gaps + c.readable)
    value = max(value, 0.0)
    return c if c.readable and value == c.last else dataclasses.replace(c, last=value, at=now, readable=True)


def resumed(meters: Meters) -> Meters:
    """After a restart: a total catches up by itself; a flow wasn't watched meanwhile, so it left a gap."""
    return {k: dataclasses.replace(m, flow=m.flow and dataclasses.replace(
        m.flow, readable=False, gaps=m.flow.gaps + m.flow.readable)) for k, m in meters.items()}


def turn(meters: Meters) -> Meters:
    """The billing month turns: each counts it from here."""
    def from_here(c: Counter | None) -> Counter | None:
        return c and dataclasses.replace(c, month_from=c.litres)
    return {k: Meter(from_here(m.total), from_here(m.flow)) for k, m in meters.items()}


# ---- a run -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Span:
    """A valve's run as the meters saw it."""

    start: Meters
    alone: bool = True                  # no other valve was open meanwhile
    closed: bool = False
    end: Meters | None = None           # set when another valve opened before the run was booked


Spans = dict[tuple[str, dt.datetime], Span]     # the runs under way or not booked yet: (zone, when it opened)


def opened(spans: Spans, zone: str, at: dt.datetime, meters: Meters) -> Spans:
    """A valve opened. One still open shares the supply with it; one just closed ends here."""
    others = {k: (dataclasses.replace(s, end=s.end or meters) if s.closed else dataclasses.replace(s, alone=False))
              for k, s in spans.items()}
    return {**others, (zone, at): Span(meters, alone=all(s.closed for s in spans.values()))}


def closed(spans: Spans, zone: str, at: dt.datetime) -> Spans:
    """The run of `zone` begun `at` ended; it is read when it is booked, once its meter has reported."""
    return {k: dataclasses.replace(s, closed=True) if k == (zone, at) else s for k, s in spans.items()}


def used(span: Span | None, meters: Meters, key: str) -> Measured:
    """What meter `key` measured in a run. Not known, and no fault of the meter's, when its opening wasn't seen
    (a restart meanwhile), or two zones shared the supply's meter."""
    if span is None or (key == SUPPLY and not span.alone):
        return Measured(None)
    a, b = span.start.get(key, Meter()), (span.end or meters).get(key, Meter())
    litres = _between(a.total, b.total)
    if litres is None:
        litres = _between(a.flow, b.flow)
    return Measured(litres, silent=litres is None)


def _between(a: Counter | None, b: Counter | None) -> float | None:
    """The litres between two moments of one sensor; None when it can't tell, or stood still."""
    if a is None or b is None or a.entity != b.entity or a.gaps != b.gaps \
            or not (a.readable and b.readable) or b.litres <= a.litres:
        return None
    return b.litres - a.litres


# ---- which meters there are ----------------------------------------------------------------------------

def entities_of(entities: dict[str, Any]) -> dict[str, tuple[str | None, str | None]]:
    """The meters set in the inputs: each one's (total, flow) entities."""
    found = {SUPPLY: (entities.get("supply_total"), entities.get("supply_flow"))}
    found |= {z: (e.get("meter_total"), e.get("meter_flow")) for z, e in entities.get("zones", {}).items()}
    return {k: ids for k, ids in found.items() if any(ids)}


def measures(settings: Settings, meters: Meters, zone: str) -> str | None:
    """The meter that measures a run of `zone`: its own, else the supply's; None when neither can. One before a
    tank sees the refills, not the zones (F-073), and one whose place isn't given may be there."""
    if zone in meters:
        return zone
    return SUPPLY if SUPPLY in meters and (not settings.has_tank or settings.supply_meter == "pump") else None


def covers(meters: dict[str, Any], zone: str) -> bool:
    """`zone` has a meter that measures it, or that its flow could be learned from: its own or the supply's."""
    return zone in meters or SUPPLY in meters


def before_tank(settings: Settings) -> bool:
    return settings.has_tank and settings.supply_meter == "mains"


def fill_inputs(settings: Settings, entities: dict[str, Any]) -> tuple[str, ...]:
    """The inputs that read what flows into the tank, best first (F-227): its own sensor, then the flow of a
    supply meter before it."""
    keys = ("tank_fill", "supply_flow") if before_tank(settings) else ("tank_fill",)
    return tuple(k for k in keys if entities.get(k))
