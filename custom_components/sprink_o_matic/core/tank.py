"""The tank's count (F-070, F-227): only with a tank (`supply.type: tank`); an unlimited supply has none.

The count is set, each minute, by the best way that works (`minute`), the level sensor first, then the fill
flow sensor, then the fixed rate; a stale or untrusted one hands over to the next, which carries on from the
last good figure (`calculated`):
- a level sensor (`read_level`): each new report sets the count; booked runs still come off between
  reports. Not trusted for the rest of the night once zones ran LEVEL_FROZEN_RUN_MIN minutes and it didn't move;
- a fill flow sensor (`read_fill`): while it reads at or over the refill rate the tank is filling and its
  litres are added (F-073's refill watch); a refill that flowed and then stopped, the sensor still
  available, is full;
- the fixed rate (`assume_fill`): the float opens once its band is gone and the tank fills at `fill_lpm`
  until full.
Also full by the 'Tank full' button; minus every booked run (minutes x flow). 'available' leaves the reserve
and the house's assumed draw since the count was last known (full, or a level report). Never known = empty.

A cycle runs from one 'full' to the next. Closing it compares the refill
with what was booked: with a supply meter before the tank (F-073) that gives a flow for water.learn (only on
clean cycles) and the 'far more water than booked' watchdog. `close_cycle` returns the
cycle's figures together with the fresh tank, so the figures can't be read
after they were cleared.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
from dataclasses import dataclass, field

from .model import TankSettings
from .water import MIN_FLOW_LPM, MIN_RUN_MINUTES

HOUSE_MAX_SHARE = 0.25
SUSPICIOUS_MIN_L = 300.0
REFILL_SHARE = 0.5         # a supply meter's refills bring at least this share of what was booked out ...
REFUSED_MAX = 3            # ... but after this many nights of refused ones, the next fills the tank all the same
LEVEL_FROZEN_RUN_MIN = 10.0    # zones ran this long and the level didn't move: not trusted that night (Q-55)


class Source(enum.StrEnum):
    """What set the count this minute (F-227)."""

    LEVEL = "level"
    FLOW = "flow"
    RATE = "rate"
    NONE = "none"          # no way works: the count only changes by booked runs and the 'Tank full' button


class CycleCheck(enum.StrEnum):
    OK = "ok"
    NO_ZONE_RAN = "no_zone_ran"
    SEVERAL_ZONES_RAN = "several_zones_ran"
    TOO_SHORT = "too_short"
    HOUSE_SHARE_TOO_BIG = "house_share_too_big"
    BELOW_MIN_FLOW = "below_min_flow"
    ABOVE_PUMP_MAX = "above_pump_max"
    IN_PIECES = "in_pieces"          # several refills, the first of them too small to tell from the house's use
    VALVE_OPEN = "valve_open"        # a zone ran as the refill before it, or its own, ended: part of a run is missing


@dataclass(frozen=True)
class Tank:
    estimate_l: float = 0.0
    full_at: dt.datetime | None = None
    cycle_minutes: dict[str, float] = field(default_factory=dict)
    cycle_booked_l: float = 0.0
    cycle_inflow_l: float = 0.0
    filling: bool = False            # a refill is under way: from the fill flow sensor, or assumed
    known_at: dt.datetime | None = None  # the count was last known: full, or a level report (None: see full_at)
    source: Source = Source.NONE     # what sets the count now
    calculated: bool = False         # a better way is set but stale or untrusted: carrying on without it
    fill_lpm: float | None = None    # the fill flow sensor's reading while it fills
    level_seen: float | None = None  # the level sensor's last reading, litres
    level_at: dt.datetime | None = None  # ... and when it was reported
    level_moved_at: dt.datetime | None = None  # when its reading last changed
    ran_min: float = 0.0             # minutes zones ran since the level last moved
    level_frozen: bool = False       # the level didn't move while zones ran: not trusted until the next night
    watch: RefillWatch = field(default_factory=lambda: RefillWatch())
    cut: bool = False                # a valve was open as this cycle began: it has part of a run
    cycle: Cycle | None = None       # the last cycle a refill closed
    overdue: bool = False            # a supply meter's refill was refused since: it may have been full
    refused: int = 0                 # nights in a row it wasn't counted full when it should have been (REFUSED_MAX)
    refused_tonight: bool = False    # ... and this night is counted


def known(t: Tank) -> dt.datetime | None:
    """When the count was last known: a level report or full."""
    return t.known_at or t.full_at


def house_draw_l(t: Tank, now: dt.datetime, s: TankSettings) -> float:
    if not s.house_on_tank or known(t) is None:
        return 0.0
    return s.house_lph * max((now - known(t)).total_seconds(), 0.0) / 3600


def available_l(t: Tank, now: dt.datetime, s: TankSettings) -> float:
    """What a watering may use now."""
    if known(t) is None:
        return 0.0
    keep = (s.reserve_l if s.house_on_tank else 0.0) + house_draw_l(t, now, s)
    return max(t.estimate_l - keep, 0.0)


def book(t: Tank, zone: str, minutes: float, litres: float | None, end: dt.datetime | None = None) -> Tank:
    """A run of `minutes` that ended at `end` (None: counted whole). With a level sensor, only the part of the
    run after the level last moved comes off the count (a report that moved already saw the rest; one that
    didn't move saw none of it), and only those minutes count towards its freeze test."""
    used = litres or 0.0
    mins = dict(t.cycle_minutes)
    mins[zone] = mins.get(zone, 0.0) + minutes

    def after(since: dt.datetime | None) -> float:
        if end is None or since is None:
            return minutes
        return min(max((end - since).total_seconds() / 60, 0.0), minutes)

    unseen = after(t.level_moved_at)
    off = used * unseen / minutes if minutes > 0 else used
    return dataclasses.replace(t, estimate_l=max(t.estimate_l - off, 0.0), cycle_minutes=mins,
                               cycle_booked_l=t.cycle_booked_l + used, ran_min=t.ran_min + unseen)


def inflow(t: Tank, litres: float, s: TankSettings) -> Tank:
    return dataclasses.replace(t, estimate_l=min(t.estimate_l + litres, s.capacity_l),
                               cycle_inflow_l=t.cycle_inflow_l + litres)


def level_l(t: Tank, now: dt.datetime, s: TankSettings) -> float:
    """The reckoned water in the tank, house draw included."""
    return max(t.estimate_l - house_draw_l(t, now, s), 0.0)


def assume_fill(t: Tank, now: dt.datetime, minutes: float, s: TankSettings) -> Tank:
    """`minutes` more of the float's assumed behaviour (nothing measures the refill)."""
    if s.float_band_l is None or not s.fill_lpm or known(t) is None:
        return t
    filling = t.filling or s.capacity_l - level_l(t, now, s) >= s.float_band_l
    if not filling:
        return t
    litres = s.fill_lpm * minutes
    if level_l(t, now, s) + litres >= s.capacity_l:
        return full(t, now, s)
    return dataclasses.replace(t, estimate_l=t.estimate_l + litres, cycle_inflow_l=t.cycle_inflow_l + litres,
                               filling=True)


def full(t: Tank, now: dt.datetime, s: TankSettings) -> Tank:
    """Known full now; a new cycle starts. The sensors' own memory (the level's, the refill watch) stays."""
    return dataclasses.replace(Tank(estimate_l=s.capacity_l, full_at=now, known_at=now), source=t.source,
                               calculated=t.calculated, level_seen=t.level_seen, level_at=t.level_at,
                               level_moved_at=t.level_moved_at,
                               ran_min=t.ran_min, level_frozen=t.level_frozen, watch=t.watch, cycle=t.cycle,
                               refused=t.refused, refused_tonight=t.refused_tonight)


# ---- the sensors (F-227) -----------------------------------------------------------------------

def read_level(t: Tank, litres: float, reported_at: dt.datetime, s: TankSettings) -> Tank:
    """A fresh level reading, in litres. A new report sets the count (the house's draw counts from it); the
    same report again changes nothing, so the runs booked since still come off. When zones ran
    LEVEL_FROZEN_RUN_MIN minutes and the level didn't move, it is frozen: not trusted until the next night."""
    moved = t.level_seen is None or litres != t.level_seen
    if not moved and t.ran_min >= LEVEL_FROZEN_RUN_MIN:
        return dataclasses.replace(t, level_frozen=True)
    t = dataclasses.replace(t, ran_min=0.0 if moved else t.ran_min, source=Source.LEVEL, calculated=False,
                            level_moved_at=reported_at if moved else t.level_moved_at)
    if reported_at == t.level_at:
        return t
    return dataclasses.replace(t, estimate_l=min(max(litres, 0.0), s.capacity_l), known_at=reported_at,
                               level_seen=litres, level_at=reported_at, refused=0, overdue=False)


def read_fill(t: Tank, lpm: float, now: dt.datetime, s: TankSettings, *, count: bool = True,
              shared: bool = False, running: bool = False) -> Tank:
    """A minute of the fill flow sensor, in L/min (F-073's refill watch): a refill starts once it reads at or
    over the refill rate for `refill_min_minutes` minutes (their litres count) and ends at the first minute
    under it; the tank is then full, and its cycle closed (`running`: with a valve open). With `count` false (a
    level sensor counts) it only says whether it is filling.

    `shared`: the flow is a supply meter's, which sees the house too. While the refills since the tank was last
    full add up to less than REFILL_SHARE of what was booked out, each is refused, as the house's own use: its
    litres are taken back. But a zone's estimate over twice its real flow makes every real refill look small, and
    a tank never counted full again would stop the watering: after REFUSED_MAX nights in a row the figures aren't
    believed, and a refill fills the tank until one brings enough again. A night counts once, however many it
    refused, and the last one's are all refused: the tank may really not be filling, and the warning must be up
    for a day before the count goes on."""
    w, event, refill_l = refill_minute(t.watch, lpm, s)
    if count and event == "start":
        t = inflow(t, sum(w.recent), s)
    elif count and w.active:
        t = inflow(t, lpm, s)
    if count and event == "end":
        small = shared and t.cycle_inflow_l < REFILL_SHARE * t.cycle_booked_l
        trusted = t.refused < REFUSED_MAX or t.refused == REFUSED_MAX and t.refused_tonight
        if small:
            t = dataclasses.replace(t, refused=t.refused + (not t.refused_tonight), refused_tonight=True,
                                    overdue=True)
        elif t.cycle_booked_l:                                       # nothing booked out says nothing
            t = dataclasses.replace(t, refused=0)
        if small and trusted:
            t = dataclasses.replace(t, estimate_l=max(t.estimate_l - refill_l, 0.0))
        else:
            cycle, t = close_cycle(t, now, refill_l, s, running=running)
            t = dataclasses.replace(t, cycle=cycle)
    return dataclasses.replace(t, watch=w, filling=w.active, fill_lpm=lpm if w.active else None,
                               **({"source": Source.FLOW} if count else {}))


def minute(t: Tank, now: dt.datetime, s: TankSettings, *, level: tuple[float, dt.datetime] | None = None,
           fill: float | None = None, level_set: bool = False, fill_set: bool = False,
           fill_shared: bool = False, running: bool = False) -> Tank:
    """A minute of the tank: the best way that works sets the count (F-227). `level` is the level sensor's
    fresh reading (litres, when reported) and `fill` the fill flow sensor's (L/min): None when not set, stale
    or unavailable; `level_set` and `fill_set` say whether they are set, so a fallback is marked `calculated`.
    `fill_shared`: see `read_fill`. `running`: a valve is open, or its run isn't booked yet."""
    if level is not None and not t.level_frozen:
        t = read_level(t, level[0], level[1], s)
        if not t.level_frozen:
            return read_fill(t, fill, now, s, count=False) if fill is not None else \
                dataclasses.replace(t, watch=RefillWatch(), filling=False, fill_lpm=None)
    if fill is not None:
        return dataclasses.replace(read_fill(t, fill, now, s, shared=fill_shared, running=running),
                                   calculated=level_set)
    t = dataclasses.replace(t, watch=RefillWatch(), fill_lpm=None)     # unavailable: no 'full' from it
    if t.source is Source.FLOW:
        t = dataclasses.replace(t, filling=False)
    if s.fill_lpm:
        t = assume_fill(t, now, 1, s)
    return dataclasses.replace(t, source=Source.RATE if s.fill_lpm else Source.NONE,
                               calculated=level_set or fill_set)


def new_night(t: Tank, waited: bool = False, empty: bool = False) -> Tank:
    """A night begins: a level frozen last night is trusted again, and counts its run minutes afresh. It counts as
    a refused one, a refill or not, when the tank still isn't counted full since a refused refill, or when the
    night before `waited` for it and nothing filled it since: it has runs booked, or it is still `empty`, down to
    its reserve by the house's assumed use alone. A tank counted at its reserve waters nothing, so if it holds more
    than that (an estimate or `house_lph` too high) no refill ever comes to be judged. It isn't counted full by
    itself: it may really be empty (the owner's, F-073)."""
    missed = t.overdue or waited and (t.cycle_booked_l > 0 or empty)
    return dataclasses.replace(t, level_frozen=False, ran_min=0.0, refused=t.refused + missed, refused_tonight=missed)


@dataclass(frozen=True)
class Cycle:
    refill_l: float
    booked_l: float
    house_l: float
    zone: str | None
    flow_lpm: float | None      # the zone's flow if the cycle is clean, for water.learn
    check: CycleCheck
    surplus_l: float            # refill - booked - house
    suspicious: bool            # far more water than booked


def close_cycle(t: Tank, now: dt.datetime, refill_l: float, s: TankSettings, *, running: bool = False
                ) -> tuple[Cycle, Tank]:
    """A refill of `refill_l`, the cycle's last, just ended: the cycle's figures (with the refills refused before
    it, which teach no flow), and the tank, full, with a new cycle. `running`: a
    valve is open, or its run isn't booked yet, so neither this cycle nor the next has the whole of that run."""
    last_l, refill_l = refill_l, max(t.cycle_inflow_l, refill_l)
    house = house_draw_l(t, now, s)
    ran = {z: m for z, m in t.cycle_minutes.items() if m > 0}
    zone = next(iter(ran)) if len(ran) == 1 else None
    flow = (refill_l - house) / ran[zone] if zone else None
    if running or t.cut:
        check = CycleCheck.VALVE_OPEN
    elif refill_l > last_l:
        check = CycleCheck.IN_PIECES
    elif not ran:
        check = CycleCheck.NO_ZONE_RAN
    elif zone is None:
        check = CycleCheck.SEVERAL_ZONES_RAN
    elif ran[zone] < MIN_RUN_MINUTES:
        check = CycleCheck.TOO_SHORT
    elif refill_l <= 0 or house > HOUSE_MAX_SHARE * refill_l:
        check = CycleCheck.HOUSE_SHARE_TOO_BIG
    elif flow < MIN_FLOW_LPM:
        check = CycleCheck.BELOW_MIN_FLOW
    elif flow > s.pump_max_lpm:
        check = CycleCheck.ABOVE_PUMP_MAX
    else:
        check = CycleCheck.OK
    surplus = refill_l - t.cycle_booked_l - house
    cycle = Cycle(refill_l, t.cycle_booked_l, house, zone, flow if check is CycleCheck.OK else None, check,
                  surplus, surplus > max(SUSPICIOUS_MIN_L, t.cycle_booked_l / 2))
    return cycle, dataclasses.replace(full(t, now, s), cut=running)


# ---- refill detection from the mains meter's flow, minute by minute ----------------------

@dataclass(frozen=True)
class RefillWatch:
    recent: tuple[float, ...] = ()   # last minutes' inflow, L/min
    active: bool = False
    litres: float = 0.0              # of the refill in progress


def refill_minute(w: RefillWatch, lpm: float, s: TankSettings) -> tuple[RefillWatch, str | None, float]:
    """Feed one minute of mains flow. Returns (watch, event, litres of a refill that ended).

    A refill starts once `refill_min_minutes` minutes in a row are at or over
    the refill rate (their litres count), and ends at the first minute under it.
    """
    n = s.refill_min_minutes
    recent = (w.recent + (lpm,))[-n:]
    at_rate = lpm >= s.refill_lpm
    if w.active:
        if at_rate:
            return RefillWatch(recent, True, w.litres + lpm), None, 0.0
        return RefillWatch(recent), "end", w.litres
    if len(recent) == n and all(v >= s.refill_lpm for v in recent):
        return RefillWatch(recent, True, sum(recent)), "start", 0.0
    return RefillWatch(recent), None, 0.0
