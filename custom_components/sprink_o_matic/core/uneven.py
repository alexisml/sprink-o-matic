"""Advice on the zones' split (F-067, D-58, D-62): a zone a short night leaves drier, by weight, than the rest.

A short night shares its water by weighted water-filling (core/allot.py): zones end *level* ÷ *weight* dry, so
dryness left × weight is the same for every zone the level bound. A zone whose product stands out was left
drier than its weight asks: it dropped out (its part under its minimum dose), or its own maximum held it back.

- **Uneven, on one short night:** it dropped out of the split (its part under its minimum dose: the only way a
  higher weight would have given it more), and its dryness left × weight is more than `UNEVEN` (25%) above the
  mean of the other zones' that night. A zone held back by its own maximum, or given its whole dose with
  dryness to spare, isn't: a weight changes nothing there. Full nights don't count; nor does a night with no
  other zone, or no pass.
- **The notice:** a zone uneven on at least `NIGHTS_UNEVEN` (6) of the last `NIGHTS_LOOKED` (10) short nights
  kept gets a suggested weight: the median, over those uneven nights, of that night's weight × its product ÷
  the others' mean, rounded up to 0.5. A night where the others' mean is 0 (all others fully watered) doubles
  that night's weight. It holds while the weight now is under the suggestion: taken, it goes, though the old
  nights are still among the last 10. Writer's defaults (D-62).
- **Always:** a weight the owner chose is judged too (D-62 drops D-58's exception). It never changes a weight
  itself; dismissed, it stays dismissed (core/warn.py).

Pure: it reads the nights kept (their summaries' `parts`)."""
from __future__ import annotations

import math
import statistics

from .messages import figure
from .model import Settings
from .warn import Warn

UNEVEN = 1.25
NIGHTS_LOOKED = 10
NIGHTS_UNEVEN = 6
KIND = "uneven_weight"


def _short(nights) -> list[dict]:
    """The parts of the last NIGHTS_LOOKED short nights that ran a pass."""
    out = [s.limit["parts"] for s in nights if s.limit.get("split") and s.passes and s.limit.get("parts")]
    return out[-NIGHTS_LOOKED:]


def ratios(parts: dict, zone: str) -> float | None:
    """The zone's dryness left × weight against the others' mean on one night: None when it isn't uneven."""
    if zone not in parts or len(parts) < 2 or not parts[zone].get("dropped"):
        return None
    mine = parts[zone]["left_mm"] * parts[zone]["weight"]
    others = [p["left_mm"] * p["weight"] for k, p in parts.items() if k != zone]
    mean = sum(others) / len(others)
    if mine <= 0 or mine <= UNEVEN * mean:
        return None
    return mine / mean if mean > 0 else 2.0


def advice(settings: Settings, nights) -> list[Warn]:
    """A notice for each zone uneven on enough of the last short nights."""
    short = _short(nights)
    out = []
    for z in settings.zones:
        got = [parts[z.key]["weight"] * r for parts in short if (r := ratios(parts, z.key)) is not None]
        if len(got) < NIGHTS_UNEVEN:
            continue
        weight = math.ceil(statistics.median(got) * 2 - 1e-9) / 2   # up: a low weight still gets a step
        if weight <= z.weight:
            continue                                    # the weight now is that high already: taken
        out.append(Warn(KIND, {"zone": z.name, "weight": figure(z.weight, "g"), "suggested": figure(weight, "g"),
                               "nights": figure(len(got)), "of": figure(len(short))}, zone=z.key))
    return out
