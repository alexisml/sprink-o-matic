"""How a short night is split between the zones (F-201, D-29, D-58): weighted water-filling on dryness.

The zones taking part each bring their dryness *d* (mm), their need *n* (the dose, mm), their area, flow
and weight *w*. For a level *L* of 0 or more a zone gets *g* = *d* − *L* ÷ *w* mm, never under 0 and never
over its need or its own maximum for the night. So the zones end *L* ÷ *w* dry: equal weights end equally
dry, and a zone of weight 2 ends half as dry as one of weight 1. The level is the lowest that fits the
litres there are (tonight's limit, the money left, the absolute maximum: the smallest of them).

- **Enough for everyone:** when every need fits, each zone gets its need and the weights do nothing.
- **Minimum part (D-58):** a zone whose part is under its minimum dose drops out, the smallest part first,
  one zone at a time, and the level is found again without it; unless every part is under its minimum dose:
  then they all water, each at least one shortest pass, and a part under one shortest pass drops out.
- **Rounding (D-58):** passes are whole minutes. Each part is rounded down, and the minutes that frees go one
  at a time to the zone with the highest *w* × (*d* − mm given so far) that can still take a whole minute
  under its need, its own maximum and what there is. Ties go to the first zone in the list. No part is longer
  than a day: a flow far too small beside the others then costs no more turns than that, and a part whose
  least is longer drops out.

Pure: no clock, no settings; the planner hands it the zones and the room.
"""
from __future__ import annotations

import dataclasses
import heapq
import math
from dataclasses import dataclass, field

from .blocks import DAY_MIN

MIN_WEIGHT = 1e-6          # what a weight of 0 or less counts as
EPS = 1e-9


@dataclass(frozen=True)
class Part:
    """One zone taking part tonight."""

    zone: str
    dryness_mm: float           # d
    need_mm: float              # n: the dose (the dryness clamped to the zone's dose band)
    area_m2: float
    lpm: float
    weight: float = 1.0         # w
    min_dose_mm: float = 0.0
    cap_l: float = math.inf     # the zone's own maximum for the night (litres), when set

    @property
    def most_l(self) -> float:
        """The most it may get tonight: its need, at most its own maximum."""
        return min(self.need_mm * self.area_m2, self.cap_l)

    @property
    def filled_mm(self) -> float:
        """The dryness water-filling starts from: never under the need, so at level 0 a zone gets its need
        (a dose the band raised to its minimum is the zone's need, not more than it)."""
        return max(self.dryness_mm, self.need_mm)


@dataclass(frozen=True)
class Given:
    zone: str
    litres: float
    minutes: int | None         # whole minutes after rounding (None: enough for everyone, not rounded)
    mm: float
    left_mm: float              # its dryness after it: d − mm
    bound: str                  # 'need' | 'zone_max' | 'level' | 'dropped'
    offered_l: float = 0.0      # a dropped zone: the part it was offered before it dropped out

    @property
    def cut(self) -> bool:
        """Cut short: given less than its need by the split (F-207)."""
        return self.bound in ("level", "dropped")


@dataclass(frozen=True)
class Split:
    room_l: float               # what there was: the smallest of the limit, the money, the absolute maximum
    enough: bool                # every need fitted: the weights did nothing
    level: float | None         # the level L (None: enough for everyone)
    thin: bool = False          # every part was under its minimum dose: all water, each at least one pass
    given: dict[str, Given] = field(default_factory=dict)
    dropped: tuple[str, ...] = ()   # in the order they dropped out

    @property
    def litres(self) -> float:
        return sum(g.litres for g in self.given.values())


def _at(p: Part, level: float) -> float:
    """Litres a zone gets at `level`."""
    mm = min(max(p.filled_mm - level / p.weight, 0.0), p.most_l / p.area_m2)
    return mm * p.area_m2


def find_level(parts: list[Part], room_l: float) -> float:
    """The lowest level at which the parts fit `room_l`. Litres only fall as the level rises, so it is
    unique; bisection to well under a litre."""
    if sum(p.most_l for p in parts) <= room_l + EPS:
        return 0.0
    lo, hi = 0.0, max(p.weight * p.filled_mm for p in parts)
    for _ in range(100):
        mid = (lo + hi) / 2
        if sum(_at(p, mid) for p in parts) > room_l:
            lo = mid
        else:
            hi = mid
    return hi


def split(parts: list[Part], room_l: float, shortest_min: float) -> Split:
    """Tonight's parts for `parts` (in the settings' order) within `room_l` litres. `shortest_min`: the
    shortest pass, whole minutes (model.shortest_pass)."""
    # a weight of 0 or less (the form refuses it; stored settings may hold one) counts as next to nothing,
    # so the zone still stays inside what there is
    parts = [p if p.weight > 0 else dataclasses.replace(p, weight=MIN_WEIGHT)
             for p in parts if p.area_m2 > 0 and p.lpm > 0]
    shortest = math.ceil(shortest_min - EPS)          # a run is whole minutes (blocks.lay drops a shorter one)
    room_l = max(room_l, 0.0)
    if sum(p.most_l for p in parts) <= room_l + EPS:
        return Split(room_l, True, None, given={p.zone: _given(p, p.most_l, None) for p in parts})
    active, dropped, thin = list(parts), {}, False
    while True:
        level = find_level(active, room_l)
        got = {p.zone: _at(p, level) for p in active}
        under = [p for p in active if got[p.zone] < p.min_dose_mm * p.area_m2 - EPS]
        if under and len(under) < len(active):
            out = min(under, key=lambda p: (got[p.zone] / p.area_m2, -active.index(p)))
        elif under:
            thin = True
            small = [p for p in active if got[p.zone] < shortest * p.lpm - EPS]
            if not small:
                break
            out = min(small, key=lambda p: (got[p.zone] / p.area_m2, -active.index(p)))
        else:
            break
        active.remove(out)
        dropped[out.zone] = got[out.zone]
        if not active:
            level = None
            break
    given, late, thin = _round(active, {p.zone: _at(p, level) for p in active} if active else {}, room_l,
                               shortest, thin)
    dropped |= late
    for z, offered in dropped.items():
        p = next(x for x in parts if x.zone == z)
        given[z] = Given(z, 0.0, 0, 0.0, p.dryness_mm, "dropped", offered)
    order = [p.zone for p in parts]
    return Split(room_l, False, level, thin, {z: given[z] for z in order if z in given},
                 tuple(z for z in order if z in dropped))


def _round(active: list[Part], litres: dict[str, float], room_l: float, shortest: int, thin: bool
           ) -> tuple[dict[str, Given], dict[str, float], bool]:
    """Whole minutes: each part rounded down; a part rounding took under its least (its minimum dose and one
    shortest pass; on a thin night one shortest pass) gets that least back if it fits. When some can't, the
    smallest of them drops out and the others try again; when none can, the thin rule applies. Then the spare
    minutes go one at a time to the weighted driest. Returns the parts, the zones dropped here (with their
    part) and whether the night ended thin."""
    active = list(active)
    minutes = {p.zone: math.floor(min(litres[p.zone] / p.lpm, DAY_MIN) + EPS) for p in active}
    used = sum(minutes[p.zone] * p.lpm for p in active)
    late: dict[str, float] = {}
    while active:
        fails = []
        for p in sorted(active, key=lambda p: (-p.weight * p.dryness_mm, active.index(p))):
            dose = min(p.min_dose_mm * p.area_m2 / p.lpm, DAY_MIN + 1)
            least = shortest if thin else max(shortest, math.ceil(dose - EPS))
            if minutes[p.zone] >= least:
                continue
            more = (least - minutes[p.zone]) * p.lpm
            if least <= DAY_MIN and used + more <= room_l + EPS and least * p.lpm <= p.most_l + EPS:
                minutes[p.zone], used = least, used + more
            else:
                fails.append(p)
        if not fails:
            break
        if not thin and len(fails) == len(active):        # every part under its dose: the thin rule
            thin = True
            continue
        out = min(fails, key=lambda p: (minutes[p.zone] * p.lpm / p.area_m2, -active.index(p)))
        late[out.zone] = litres[out.zone]
        used -= minutes.pop(out.zone) * out.lpm
        active.remove(out)

    def turn(i: int, p: Part) -> tuple[float, int]:
        return -p.weight * (p.dryness_mm - minutes[p.zone] * p.lpm / p.area_m2), i

    turns = [turn(i, p) for i, p in enumerate(active)]
    heapq.heapify(turns)
    while turns:                        # the driest first; one a minute no longer fits is out for good
        i = turns[0][1]
        p = active[i]
        n = minutes[p.zone] + 1
        if n > DAY_MIN or used + p.lpm > room_l + EPS or n * p.lpm > p.most_l + EPS:
            heapq.heappop(turns)
            continue
        minutes[p.zone] = n
        used += p.lpm
        heapq.heapreplace(turns, turn(i, p))
    out = {}
    for p in active:
        litres_ = minutes[p.zone] * p.lpm
        full = p.most_l - litres_ < p.lpm - EPS          # not a whole minute short of its most: it has it
        out[p.zone] = _given(p, litres_, minutes[p.zone], None if full else "level")
    return out, late, thin


def _given(p: Part, litres: float, minutes: int | None, bound: str | None = None) -> Given:
    mm = litres / p.area_m2
    if bound is None:
        bound = "zone_max" if p.cap_l < p.need_mm * p.area_m2 else "need"
    return Given(p.zone, litres, minutes, mm, p.dryness_mm - mm, bound)


def mean_flow(parts: list[tuple[float, float]]) -> float | None:
    """The zones' mean flow weighted by their weights (D-58): (L/min, weight) pairs. None without any."""
    total = sum(w for q, w in parts if q > 0 and w > 0)
    return sum(q * w for q, w in parts if q > 0 and w > 0) / total if total else None
