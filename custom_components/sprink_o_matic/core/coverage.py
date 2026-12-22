"""The settings' coverage check (F-227, D-61): can the window, and the tank, deliver what the zones need on an
average day of the hottest month? Asked when the supply or the window is saved; a warning, never a refusal.
The nightly warning about real nights is F-228's (row 13), not this.

- **The hottest month:** the month with the highest normal ET0 (`budget.et0_normal`); its night is the 15th.
- **The need:** each zone's crop factor x that month's normal ET0 x its area, in litres: the figure the
  planner already uses for "the month's normal ET x kc" (no rain counted: an average dry day).
- **The window:** the zones run one after another, each at its flow, in blocks of `waits.block_max_min`
  minutes; between two blocks comes the pause, max(`soak_min`, `soak_factor` x the block), none after the
  last; the last pass ends the margin before the window does. The window's share of the time that takes.
- **The tank:** what it holds above its reserve at the window's start, full, plus its fixed fill rate over the
  window, less the house's draw over it. Without a fixed rate (a sensor counts it) the rate isn't known here,
  so the tank isn't checked.
- A zone without a flow estimate (a meter's flow is learned, not set) is left out and named.

Pure: the window's minutes come in from the caller (Home Assistant's sun)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import math
from dataclasses import dataclass

from .model import Settings
from .night import WINDOW_MARGIN_MIN
from .warn import COVERAGE, Dismissed, Warn

HOT_DAY = 15                   # the hottest month's night checked: its 15th
BACK_PCT = 10                  # a dismissed warning comes back this many points under its figure (D-62)


def whole(pct: float) -> int:
    """A coverage figure as shown, and as the rule of `follow` takes it: rounded down to a whole percent, so 99.6
    is 99%, still short, and what is shown always matches what the rule does (D-62)."""
    return math.floor(pct + 1e-9)


@dataclass(frozen=True)
class Coverage:
    month: int                          # the hottest month, 1..12
    need_l: float                       # the zones checked, one average day of it
    window_pct: float                   # the window, % of the time watering the need takes (soaks too)
    tank_pct: float | None              # what the tank can give, % of the need; None: not checked
    left_out: tuple[str, ...] = ()      # zones without a flow estimate (by name)

    @property
    def pct(self) -> int:
        """The lower of the two, as shown (`whole`)."""
        return whole(min(self.window_pct, self.tank_pct if self.tank_pct is not None else self.window_pct))

    @property
    def causes(self) -> tuple[str, ...]:
        """What keeps full coverage out of reach: "window" (too short), "tank" (fills too slowly)."""
        return tuple(c for c, p in (("window", self.window_pct), ("tank", self.tank_pct))
                     if p is not None and whole(p) < 100)


def hottest_month(settings: Settings) -> int:
    normal = settings.budget.et0_normal
    return normal.index(max(normal)) + 1


def hot_night(settings: Settings, today: dt.date) -> dt.date:
    """The next 15th of the hottest month, from `today`."""
    month = hottest_month(settings)
    night = dt.date(today.year, month, HOT_DAY)
    return night if night >= today else dt.date(today.year + 1, month, HOT_DAY)


def check(settings: Settings, window_min: float) -> Coverage | None:
    """The coverage of an average day of the hottest month with a window of `window_min` minutes; None when no
    zone has a flow estimate (nothing to check)."""
    month = hottest_month(settings)
    et0 = settings.budget.et0_normal[month - 1]
    flowed = [z for z in settings.zones if z.estimate_lpm and z.estimate_lpm > 0 and z.area_m2 > 0]
    if not flowed:
        return None
    need = {z.key: z.kc * et0 * z.area_m2 for z in flowed}
    need_l = sum(need.values())
    minutes = sum(need[z.key] / z.estimate_lpm for z in flowed)
    w = settings.waits
    block = w.block_max_min
    pause = max(w.soak_min, w.soak_factor * block)
    blocks = math.ceil(minutes / block - 1e-9) if block > 0 else 1
    takes = minutes + max(blocks - 1, 0) * pause + WINDOW_MARGIN_MIN
    window_pct = 100.0 * min(window_min / takes, 1.0) if minutes > 0 else 100.0
    tank_pct = None
    t = settings.tank
    if settings.has_tank and t.fill_lpm and need_l > 0:
        hours = window_min / 60
        house = t.house_lph * hours if t.house_on_tank else 0.0
        start = t.capacity_l - (t.reserve_l if t.house_on_tank else 0.0)
        tank_pct = 100.0 * max(start + t.fill_lpm * window_min - house, 0.0) / need_l
    left_out = tuple(z.name or z.key for z in settings.zones if z not in flowed)
    return Coverage(month, need_l, window_pct, tank_pct, left_out)


def follow(c: Coverage | None, d: Dismissed | None) -> Dismissed | None:
    """The coverage warning's entry in the dismissed list after a check that found `c` (D-62); None: off the
    list. It remembers the coverage it was dismissed at (its first check: `pct` None until then), and a rise
    doesn't move that. At 100% it goes: a later shortfall is a new warning. `BACK_PCT` points or more under
    the remembered figure it goes too, so the warning is back. Coverage that can't be told changes nothing."""
    if c is None or d is None:
        return d
    if not c.causes:
        return None
    if d.pct is None:
        return dataclasses.replace(d, pct=c.pct)
    return None if c.pct <= whole(d.pct) - BACK_PCT else d


def warn(c: Coverage) -> Warn:
    """The repair, and the panel's line (D-62)."""
    return Warn(COVERAGE, {"need_l": f"{c.need_l:.0f}", "window_pct": f"{whole(min(c.window_pct, 100))}%",
                           "tank_pct": "—" if c.tank_pct is None else f"{whole(c.tank_pct)}%"})


def say(c: Coverage) -> str:
    """The warning, in English (the forms' messages are), naming the cause."""
    month = dt.date(2000, c.month, 1).strftime("%B")
    parts = []
    if "window" in c.causes:
        parts.append(f"the window is too short: it is {whole(c.window_pct)}% of the time that takes")
    if "tank" in c.causes:
        parts.append(f"the tank fills too slowly: it can give {whole(c.tank_pct)}% of it")
    text = (f"On an average day of the hottest month ({month}), the zones need {c.need_l:.0f} L; "
            + " and ".join(parts) + ".")
    if c.left_out:
        text += f" Left out, with no flow estimate: {', '.join(c.left_out)}."
    return text
