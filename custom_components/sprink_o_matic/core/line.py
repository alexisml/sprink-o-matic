"""A soil probe's line (F-221, D-98): what its reading says in mm, learned from the soil as it dries.

    reading = full - slope x balance (mm)

Once rain has drained away, a probe's reading falls in step with what the soil loses, and the hourly balance knows
what that is. Each dry hour gives one point of the line; the hours between two rains are a dry-down. A dry-down is
kept as sums, not as readings, so the line costs a few numbers however long it is dry.

- The slope is the one inside the dry-downs, never between them: the balance may start each one a little off.
- Newer drying counts more: what is known halves with every HALVES x the due mark of drying after it, so a probe
  that was moved finds its line again.
- How sure the line is: how much drying is behind it. Scattered readings don't lower it (only too far from any line
  do they count for nothing): with the hour's own error in the balance, that left good probes half unheard.

Pure, and it knows nothing of rain: `dryness.learn` chooses the hours."""
from __future__ import annotations

import datetime as dt
import enum
import math
from dataclasses import dataclass

# parts of the zone's due mark, in mm of drying
FIRST = 0.25                # a first line, from one dry-down of this much
SETTLED = 0.75              # enough behind a line for all of its say
HALVES = 2.0                # older drying counts half after this much newer
KEPT = 0.125                # a dry-down shorter than this isn't kept
DOWNS = 20                  # dry-downs kept
FAR_MM = 4.0                # readings further than this from the line on average: it says nothing
PART_FULL = 0.1             # the say in the line's level of a dry-down that didn't begin with the soil full
FALLEN = 2                  # early, a line needs the reading to have fallen this many of its steps in one dry-down
STEP_MM = 2.0               # one step of the probe's reading worth more than this: too flat to tell


@dataclass(frozen=True)
class Down:
    """A dry-down in sums: of `n` hours, the balance (mm) and the reading (%)."""

    at: dt.datetime                 # its last hour
    n: int
    mm: float                       # their means
    pct: float
    mm2: float = 0.0                # the sums of the squares and products of what they are off their means
    both: float = 0.0
    pct2: float = 0.0
    low: float = 0.0                # the balance from .. to
    high: float = 0.0
    soaked: bool = False            # it began with the soil full, so the balance had nothing to be off by
    step: float | None = None       # the smallest change seen in the probe's reading; None: it never changed

    @property
    def span(self) -> float:
        return self.high - self.low


class Kind(enum.StrEnum):
    FIRST = "first"                 # a line that counts in part
    SETTLED = "settled"
    UNCLEAR = "unclear"             # the reading hasn't fallen clearly yet: too soon to tell
    FLAT = "flat"                   # the reading hardly changes as the soil dries
    UNSTEADY = "unsteady"           # the readings are too far from any line


@dataclass(frozen=True)
class Line:
    kind: Kind
    full: float                     # the reading with the soil full (0 mm)
    slope: float                    # points lost for each mm
    sure: float                     # 0..1: the part of the trust it has
    dried_mm: float                 # the drying behind it, the older for less
    off_mm: float                   # how far the readings are from it, on average (root mean square)
    step_mm: float | None = None    # what one step of the reading is worth

    @property
    def counts(self) -> bool:
        return self.kind in (Kind.FIRST, Kind.SETTLED)


def add(down: Down | None, at: dt.datetime, mm: float, pct: float, step: float | None, soaked: bool = False) -> Down:
    """One more dry hour."""
    if down is None:
        return Down(at, 1, mm, pct, low=mm, high=mm, soaked=soaked, step=step)
    n = down.n + 1
    dx, dy = mm - down.mm, pct - down.pct
    x, y = down.mm + dx / n, down.pct + dy / n
    steps = [s for s in (down.step, step) if s is not None]
    return Down(at, n, x, y, down.mm2 + dx * (mm - x), down.both + dx * (pct - y), down.pct2 + dy * (pct - y),
                min(down.low, mm), max(down.high, mm), down.soaked, min(steps, default=None))


def keep(downs: tuple[Down, ...], down: Down | None, due_mm: float) -> tuple[Down, ...]:
    """The dry-downs kept once `down` has ended."""
    return downs if down is None or down.span < KEPT * due_mm else (*downs, down)[-DOWNS:]


def fit(downs: tuple[Down, ...], due_mm: float) -> Line | None:
    """The line of these dry-downs, the newest last; None: not enough of them yet."""
    downs = tuple(d for d in downs if d.span >= KEPT * due_mm)
    if max((d.span for d in downs), default=0.0) < FIRST * due_mm:
        return None
    weights, newer = [], 0.0
    for d in reversed(downs):
        weights.append(0.5 ** (newer / (HALVES * due_mm)))
        newer += d.span
    rows = list(zip(downs, reversed(weights)))
    hours = sum(w * d.n for d, w in rows)
    slope = -sum(w * d.both for d, w in rows) / sum(w * d.mm2 for d, w in rows)
    levels = [(w * d.n * (1 if d.soaked else PART_FULL), d.pct + slope * d.mm) for d, w in rows]
    full = sum(w * level for w, level in levels) / sum(w for w, _ in levels)
    dried = sum(w * d.span for d, w in rows)
    step = min((d.step for d in downs if d.step is not None), default=None)
    flat, early = slope <= 0 or step is None or step > STEP_MM * slope + 1e-9, dried < SETTLED * due_mm
    if flat or early and slope * max(d.span for d in downs) < FALLEN * step - 1e-9:     # one step may be chance
        kind = Kind.UNCLEAR if early else Kind.FLAT
        return Line(kind, full, max(slope, 0.0), 0.0, dried, math.inf, step / slope if slope > 0 and step else None)
    off = sum(w * (d.pct2 + 2 * slope * d.both + slope ** 2 * d.mm2 + d.n * (d.pct + slope * d.mm - full) ** 2)
              for d, w in rows) / hours
    off_mm = math.sqrt(max(off, 0.0)) / slope
    sure = min(dried / (SETTLED * due_mm), 1.0)
    kind = Kind.UNSTEADY if off_mm > FAR_MM else Kind.SETTLED if sure >= 1.0 else Kind.FIRST
    return Line(kind, full, slope, 0.0 if kind is Kind.UNSTEADY else sure, dried, off_mm, step / slope)

