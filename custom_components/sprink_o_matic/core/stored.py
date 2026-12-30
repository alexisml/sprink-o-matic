"""The state as it is kept between restarts, so that an older release reads it too.

Going back to an older release is a promise (docs/manual/install.md), and one reads a stop's reason as the key of a
sentence of its own: one it has no sentence for costs it the whole page. So a stop added since is kept as the nearest
that every release knows, with its own name beside it, which an older one passes over."""
from __future__ import annotations

from . import codec
from .night import Stop
from .state import State

NEAREST = {Stop.FORCE_GAVE_UP.value: Stop.WINDOW_CLOSED.value}      # new in the release after 2026.12.8
OWN = "stopped_as"


def _nights(data: dict) -> list[dict]:
    return [n for n in (data.get("night"), *data.get("nights", ())) if n]


def dump(state: State) -> dict:
    data = codec.dump(state)
    for n in _nights(data):
        if (stop := n["stopped"]) in NEAREST:
            n |= {"stopped": NEAREST[stop], OWN: stop}
    return data


def load(data: dict) -> State:
    """`data` isn't changed: Home Assistant's store may hold it still."""
    def own(n: dict | None) -> dict | None:
        return n | {"stopped": n[OWN]} if n and OWN in n else n
    return codec.load(State, data | {"night": own(data.get("night", {})),
                                     "nights": [own(n) for n in data.get("nights", ())]}, strict=False)
