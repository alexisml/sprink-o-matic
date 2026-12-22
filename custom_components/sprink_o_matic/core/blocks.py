"""Blocks of continuous watering (F-204, D-32, D-43). A block is watering by whichever zones, one after
another with a short gap between them, up to the block maximum in watering minutes (the gaps don't count);
the long wait (the soak, the tank, the pause rules) comes only after a block. Blocks are filled to the
maximum (full-first). The night's zones are laid end to end in one order (Q-52): a zone's minutes stay
together, and it may carry over into the next block.

The night and the planner both size runs here, so the plan and the night agree to the minute."""
from __future__ import annotations

import math
from dataclasses import dataclass

from .model import shortest_pass

DAY_MIN = 24 * 60           # no night is longer


@dataclass(frozen=True)
class Run:
    zone: str
    minutes: int
    litres: float


def order(dryness: dict[str, float | None]) -> tuple[str, ...]:
    """The night's zone order (Q-52, as proposed): the highest weighted remaining dryness (weight x dryness,
    given so) first, so a night cut short ends closer to the levels. Ties, and a dryness that isn't known,
    keep the order given (the settings' order)."""
    keys = list(dryness)
    return tuple(sorted(keys, key=lambda k: (-(dryness[k] or 0.0), keys.index(k))))


def run_minutes(litres: float, lpm: float, room_min: float) -> int:
    """Whole minutes for `litres` at `lpm`, at most `room_min` and a day."""
    return math.floor(min(litres / lpm, room_min, DAY_MIN) + 1e-9)


def lay(owed: list[tuple[str, float, float]], block_max: float, run_min: float, *, used: float = 0.0,
        done: tuple[str, ...] = ()) -> tuple[tuple[Run, ...], ...]:
    """The runs, block by block, for `owed`: (zone, litres, L/min) in the night's order.

    - A run is whole minutes, at most what is left of the block.
    - A zone runs at most once in a block (Q-61).
    - A run shorter than the shortest run isn't started: the block ends and the zone opens the next (Q-62).
    - What is left of a zone under one shortest run, in whole minutes, is dropped, as the night drops it.
    - A zone without a flow is left out.

    With a block under way (`used` minutes, `done` zones), the first block returned is the rest of it, and
    may be empty. Ends whatever it is given: every run takes at least a minute, and a day's are the most laid."""
    shortest = shortest_pass(run_min)
    left = [[z, litres, lpm] for z, litres, lpm in owed if lpm > 0]
    going = used > 0 or bool(done)
    blocks: list[tuple[Run, ...]] = []
    block: list[Run] = []
    in_block, minutes, room = set(done), used, DAY_MIN

    def close() -> None:
        nonlocal block, in_block, minutes, going
        if block or going:
            blocks.append(tuple(block))
        block, in_block, minutes, going = [], set(), 0.0, False

    while True:
        left = [x for x in left if run_minutes(x[1], x[2], math.inf) >= shortest]   # by whole minutes, as the night
        if not left or room < shortest:
            break
        zone, litres, lpm = left[0]
        n = run_minutes(litres, lpm, min(block_max - minutes, room))
        if zone in in_block or n < shortest:
            if not block and not going:              # a fresh block can't hold even one run: drop it
                left.pop(0)
                continue
            close()
            continue
        block.append(Run(zone, n, n * lpm))
        in_block.add(zone)
        minutes += n
        room -= n
        left[0][1] = litres - n * lpm
        if block_max - minutes < shortest:
            close()
    if block or going:
        close()
    return tuple(blocks)
