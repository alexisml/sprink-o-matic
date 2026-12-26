"""Every kind of wrong thing at every place of the stored settings, made from the settings table itself (F-226).

A row added to the table is damaged here too, with nothing to write. A `Damage` says where it is and what was put there;
the tests say what must hold (`core/test_damage.py`, `ha/test_damage.py`)."""
from __future__ import annotations

import copy
import functools
import math
import random
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from sprink_o_matic.core import fields as F
from sprink_o_matic.core import input_table

from tests.conftest import GENERIC

# As Home Assistant's store can give them back; what JSON has no word for (NaN, infinity) as its text too.
WRONG: dict[str, Any] = {
    "null": None, "empty": "", "spaces": "  ", "a word": "lots", "a number": 5, "below zero": -5, "a fraction": 2.5,
    "yes": True, "an empty list": [], "a list": [1], "a list of lists": [[1]], "a list of nothing": [None],
    "a list of mappings": [{}], "an empty mapping": {}, "a mapping": {"a": 1},
    "zones inside": {"zones": [{"key": "a"}]}, "infinity": math.inf, "infinity's text": "inf",
    "no number": math.nan, "no number's text": "nan",
    "past every number": 1e308, "a time that is none": "25:99"}
# Every size of number, so that none falls between a little out of a range and past them all.
SIZES = [0, 5e-324, 1e-300, *(sign * 10.0 ** n for n in (3, 4, 6, 8, 10, 12, 15) for sign in (1, -1))]
GONE = object()                      # taken out
PLACES = {"nested": lambda name, good: {name: good}, "in a list": lambda name, good: [good],
          "as text": lambda name, good: str(good), "one of its items": lambda name, good: next(iter(good), None)
          if isinstance(good, (list, dict)) else GONE, "missing": lambda name, good: GONE}


@dataclass(frozen=True)
class Damage:
    said: str                        # what was done, for a test's message
    at: tuple                        # the keys and the places in lists that lead to it
    of: dict                         # the entry's options without it
    value: Any                       # what is put there

    @functools.cached_property
    def options(self) -> dict:
        """The entry's options with it."""
        return put(self.of, self.at, self.value) if self.at else self.of


def whole(options: dict | None = None) -> dict:
    """The example's options with a value at every row, so that each can be damaged and each must stay."""
    out = copy.deepcopy(options or {"settings": GENERIC, "entities": {}})
    for f in F.FIELDS:
        for z in out["settings"]["zones"] if f.per_zone else [None]:
            if (value := _good(f)) is not None and F.get(out["settings"], f.path, z and z["key"]) is None:
                assert F.apply(out["settings"], f, value, z and z["key"]) is None, f.path
    del out["settings"]["window"]["start"]["sun"], out["settings"]["window"]["end"]["at"]      # an edge has one of them
    assert F.check(out["settings"]) == [], F.check(out["settings"])
    return out


def _good(f: F.Field):
    """A value the row takes: its default, or one in its range."""
    if (value := F.default(f)) is not None:
        return value
    tuned = {"zones.*.soaked_pct": 40, "zones.*.dry_pct": 20, "tariff.whole_block_from": 50, "tank.capacity_l": 5000,
             "night.max_l": 9000, "site.latitude": -30, "site.longitude": -60, "waits.block_max_min": 20}
    if f.path in tuned:
        return tuned[f.path]
    return {"choice": f.choices[0] if f.choices else None, "time": "05:00", "monthly": [50] * 12}.get(
        f.kind, None if f.low is None else round(f.low + (f.high - f.low) / 10, 0 if f.kind == "integer" else 1))


def places(options: dict) -> list[tuple]:
    """Every place a setting is looked for in: the whole, each section, each edge, each zone and each row."""
    out: dict[tuple, None] = {("settings",): None}
    for f in F.FIELDS:
        parts = f.path.split(".")
        for i in range(len(options["settings"]["zones"])) if f.per_zone else [None]:
            real = ["settings", *(i if p == "*" else p for p in parts)]
            out |= {tuple(real[:n]): None for n in range(2, len(real) + 1)}
    return list(out)


def input_places(options: dict) -> list[tuple]:
    """The same of the inputs, from their own table."""
    zone = next(iter(options["entities"]["zones"]))
    return [("entities",), *(("entities", i.key) for i in input_table.GLOBAL), ("entities", "notify"),
            ("entities", "notify", "action"), ("entities", "notify", "data"),
            ("entities", "zones"), ("entities", "zones", zone),
            *(("entities", "zones", zone, i.key) for i in input_table.ZONE), ("zones_numbered",)]


def row_at(place: tuple) -> F.Field | None:
    """The row of a place in the settings; None where there is none."""
    path = ".".join("*" if isinstance(k, int) else str(k) for k in place)
    return next((f for f in F.FIELDS if f.path == path), None)


def at(node, address: tuple):
    """What is at a place; `GONE` when there is none."""
    for k in address:
        try:
            node = node[k]
        except (KeyError, IndexError, TypeError):
            return GONE
    return node


def put(options: dict, address: tuple, value) -> dict:
    """A copy with the value there."""
    out = copy.deepcopy(options)
    *above, name = address
    node = out
    for k in above:
        node = node[k] if isinstance(node, list) else node.setdefault(k, {})
    if value is not GONE:
        node[name] = copy.deepcopy(value)
    elif isinstance(node, list) or name in node:
        del node[name]
    return out


def kinds(options: dict, address: tuple) -> Iterator[Damage]:
    """Each wrong thing at one place: a wrong value, the right one put wrongly, a name nobody knows beside it, the right
    one somewhere else; and for a zone's, all of it in a copy of the zone made by hand, which has its key."""
    good, where = at(options, address), ".".join(map(str, address))
    values = WRONG | {said: how(address[-1], good) for said, how in PLACES.items() if good is not GONE}
    values |= numbers(row) if address[0] == "settings" and (row := row_at(address[1:])) else {}
    for said, value in values.items():
        yield Damage(f"{where}: {said}", address, options, value)
    if isinstance(good, dict):
        yield Damage(f"{where}: a name nobody knows", (*address, "later"), options, {"a": 1})
    if len(address) > 2 and isinstance(address[-1], str) and good is not GONE:        # one step too high, and too low
        yield Damage(f"{where}: one part up", (address[0], address[-1]), options, good)
        yield Damage(f"{where}: one part down", (*address[:-1], "deeper"), options, {address[-1]: good})
    if address[:3] == ("settings", "zones", 0) and len(address) > 3:
        two = copy.deepcopy(options)
        two["settings"]["zones"].append(two["settings"]["zones"][0] | {"name": "Copied"})
        there = ("settings", "zones", len(two["settings"]["zones"]) - 1, *address[3:])
        for said, value in values.items():
            yield Damage(f"{where}: {said}, in a copied zone", there, two, value)
            yield Damage(f"{where}: {said}, and a copied zone", address, two, value)


def numbers(f: F.Field) -> dict[str, Any]:
    """The values a row's kind gets beside those every place gets: each size of number, in the shape the row takes, and
    both ends of its range with what is just past them; and too few and too many of them, or out of order."""
    ends = [x for end, past in ((f.low, -1), (f.high, 1)) if end is not None for x in (end, end + past)]
    if f.kind in ("number", "integer"):
        return {f"{v:g}": int(v) if f.kind == "integer" and v == int(v) else v for v in SIZES + ends}
    if f.kind == "monthly":
        return {f"twelve of {v:g}": [v] * 12 for v in SIZES + ends} | {f"{n} months": [5] * n for n in (1, 6, 11, 13)}
    if f.kind == "rows":
        return {f"{v:g} in the {said}": rows for v in SIZES + ends for said, rows in (
            ("steps", [[v, 5], ["inf", 5]]), ("prices", [[5, v], ["inf", v]]))} | {
            "a lost price": [[5, None], ["inf", 5]], "a step twice": [[5, 1], [5, 1], ["inf", 1]],
            "an end twice": [["inf", 1], ["inf", 1]], "no end": [[5, 1]]}
    if f.kind == "months":
        return {"no such month": [13], "a month of 0": [0, 1], "every month": [*range(1, 13)]}
    return {"no such choice": "dusk"} | {c: c for c in f.choices} if f.kind == "choice" else {}


def several(options: dict, seed: int, count: int) -> Iterator[Damage]:
    """From two to six of them at once, anywhere; in the inputs too, where the options have some."""
    rng = random.Random(seed)
    anywhere = places(options) + (input_places(options) if options["entities"] else [])
    for _ in range(count):
        out, said = options, []
        for _ in range(rng.randrange(2, 7)):
            one = rng.choice(list(kinds(out, rng.choice([p for p in anywhere if _reached(out, p)]))))
            out, said = one.options, [*said, one.said]
        yield Damage("; ".join(said), (), out, None)


def _reached(options: dict, address: tuple) -> bool:
    """Whether something can still be put there: what leads to it isn't damaged itself."""
    above = at(options, address[:-1])
    return isinstance(above, dict) if isinstance(address[-1], str) else \
        isinstance(above, list) and address[-1] < len(above)
