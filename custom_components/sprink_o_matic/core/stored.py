"""The state as it is kept between restarts, so that an older release reads it too.

Going back to an older release is a promise (docs/manual/install.md), and one reads a stop's reason as the key of a
sentence of its own: one it has no sentence for costs it the whole page. So a stop added since is kept as the nearest
that every release knows, with its own name beside it, which an older one passes over."""
from __future__ import annotations

import dataclasses
import typing
from typing import Any

from . import codec
from .messages import Join, Message
from .model import Mode
from .night import Stop
from .state import State

NEAREST = {Stop.FORCE_GAVE_UP.value: Stop.WINDOW_CLOSED.value}      # new in the release after 2026.12.8
OWN = "stopped_as"

# The state's fields by what they are to a person, who is told what couldn't be read (messages `stored.<part>`)
PARTS = {
    "mode": ("mode", "held"),
    "dryness": ("deficits", "last_hour", "filled_hours", "rain_gaps", "gaps"),
    "watered": ("memory", "extreme"),
    "books": ("installed", "runs", "closed", "month_start", "water_l", "opened", "dry_from"),
    "tank": ("tank", "dry_tank"),
    "night": ("night", "nights", "basis", "plan"),
    "valves": ("ours", "late"),
    "choices": ("paused", "skip", "care", "forced"),
    "flows": ("meters", "learned"),
    "probes": ("probe_memory", "probe_watch", "probe_now", "probe_sure", "probe_rain"),
    "weather": ("forecast_rain", "forecast_since", "station_days", "rain_days", "rains"),
    "notices": ("gone", "dismissed", "weekly_last", "need_said", "failed", "recap", "names", "lost", "options"),
}
ALL = "all"
# What a watering rests on: how much, when and for what money, and what the person has said
WATERING = frozenset({"mode", "dryness", "watered", "books", "tank", "night", "valves", "choices", ALL})
# In every state ever kept, so one without it has lost it
ALWAYS = frozenset({"installed", "mode", "deficits", "last_hour", "tank", "runs", "night"})


def _nights(data: dict) -> list[dict]:
    return [n for n in (data.get("night"), *data.get("nights", ())) if n]


def dump(state: State) -> dict:
    data = codec.dump(state)
    for n in _nights(data):
        if (stop := n["stopped"]) in NEAREST:
            n |= {"stopped": NEAREST[stop], OWN: stop}
    return data


def load(data: Any, fresh: State) -> tuple[State, tuple[str, ...]]:
    """The state kept, and the parts of it (`PARTS`) that couldn't be read: each starts over as `fresh` has it, a new
    installation's, and the rest stays (D-93). An empty value isn't one, where a value is needed. `data` isn't
    changed: Home Assistant's store may hold it still."""
    if not isinstance(data, dict):
        return fresh, (ALL,)
    types, got, lost = typing.get_type_hints(State), {}, set()
    for part, names in PARTS.items():
        for name in names:
            if name not in data or name in ALWAYS and data[name] is None:
                lost |= {part} if name in ALWAYS else set()     # else: added since the release that saved it
                continue
            got[name], whole = _read(types[name], _own(name, data[name]), getattr(fresh, name))
            lost |= set() if whole else {part}
    if "dryness" in lost:                           # a balance and the hour it stands at are one
        got = {k: v for k, v in got.items() if k not in PARTS["dryness"]}
    return dataclasses.replace(fresh, **got), tuple(p for p in PARTS if p in lost)


def holds(lost: tuple[str, ...]) -> bool:
    """Whether watering rests on a part that is lost: nothing is watered until the mode is chosen again."""
    return not WATERING.isdisjoint(lost)


def parts(lost: tuple[str, ...]) -> Join:
    return Join(tuple(Message(f"stored.{part}") for part in lost), "comma")


def after(state: State, lost: tuple[str, ...]) -> State:
    """The state to go on with, `lost` told until the person has seen it. Nothing is watered on a part that watering
    rests on and nobody knows: the mode is Off until it is chosen again, so none comes back by itself (`State.held`)."""
    if not lost:
        return state
    state = dataclasses.replace(state, lost=tuple(dict.fromkeys((*state.lost, *lost))))
    return dataclasses.replace(state, mode=Mode.OFF, held=None) if holds(lost) else state


def held(state: State) -> str:
    """What the warning of the settings that hold the watering is called: `_off` when the mode stays Off afterwards,
    as chosen (or as it was)."""
    return "settings_held" if state.held is not None else "settings_held_off"


def _own(name: str, value: Any) -> Any:
    """A night's stop under its own name."""
    def own(n):
        return n | {"stopped": n[OWN]} if isinstance(n, dict) and OWN in n else n
    if name == "nights" and isinstance(value, list):
        return [own(n) for n in value]
    return own(value) if name == "night" else value


def _read(tp, value: Any, instead: Any) -> tuple[Any, bool]:
    """The value, and whether all of it could be read. Of a list, what can be is kept: a run that can't be read doesn't
    cost the year's."""
    item, *more = typing.get_args(tp) or (None,)
    if typing.get_origin(tp) is tuple and more == [...] and isinstance(value, list):
        read = [_read(item, x, None) for x in value]
        return tuple(x for x, ok in read if ok), all(ok for _, ok in read)
    try:
        return codec.load(tp, value, strict=False, exact=True), True
    except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError):
        return instead, False
