"""Dataclasses to and from plain JSON data, driven by their type hints.

`load(Type, data)` builds settings from the options and state from the
store; `dump(obj)` is its inverse. One implementation for both, so what is
saved always loads back (a test round-trips the whole state).
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import math
import types
import typing

from .messages import Figure, Join, Message, Name


def load(tp, value, *, strict: bool = True, exact: bool = False):
    """Turn JSON-like data into the annotated type, recursively. `strict`
    rejects unknown keys (settings); state written by an older version may
    carry keys that were since dropped, so the store loads with strict=False.
    `exact` rejects what isn't of the type: an empty value where one is needed, a text for a number, a
    moment without its time zone (core/stored.py)."""
    if exact and not _is(tp, value):
        raise ValueError(f"not a {getattr(tp, '__name__', tp)}")

    def inner(tp, value):
        return load(tp, value, strict=strict, exact=exact)

    if tp is typing.Any or tp is Message:
        got = _load_any(value)
        if exact and not (tp is typing.Any or isinstance(got, Message)):
            raise ValueError("not a sentence")
        return got
    origin = typing.get_origin(tp)
    if dataclasses.is_dataclass(tp):
        hints = typing.get_type_hints(tp)
        names = {f.name for f in dataclasses.fields(tp)}
        unknown = set(value) - names
        if unknown and strict:
            raise ValueError(f"{tp.__name__}: unknown settings {sorted(unknown)}")
        return tp(**{k: inner(hints[k], v) for k, v in value.items() if k in names})
    if value is None:
        return None
    if origin in (typing.Union, types.UnionType):
        return inner(next(a for a in typing.get_args(tp) if a is not type(None)), value)
    if origin is tuple:
        args = typing.get_args(tp)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(inner(args[0], v) for v in value)
        return tuple(inner(a, v) for a, v in zip(args, value, strict=True))
    if origin is frozenset:
        (arg,) = typing.get_args(tp)
        return frozenset(inner(arg, v) for v in value)
    if origin is dict:
        kt, vt = typing.get_args(tp)
        return {inner(kt, k): inner(vt, v) for k, v in value.items()}
    if isinstance(tp, type) and issubclass(tp, enum.Enum):
        return tp(value)
    if tp is float:
        return math.inf if value in ("inf", "Infinity") else float(value)
    if tp is dt.datetime:
        got = dt.datetime.fromisoformat(value)
        if exact and got.tzinfo is None:            # every moment kept has its zone, and is compared with others
            raise ValueError("no time zone")
        return got
    if tp is dt.date:
        return dt.date.fromisoformat(value)
    if tp is dt.time and isinstance(value, str):
        return dt.time.fromisoformat(value)
    return value


def _is(tp, value) -> bool:
    """The JSON kind `tp` is kept as; None only where it may be."""
    origin = typing.get_origin(tp)
    if tp is typing.Any or origin in (typing.Union, types.UnionType):       # `load` goes on to the type inside
        return True
    if tp is Message or dataclasses.is_dataclass(tp) or dict in (tp, origin):
        return isinstance(value, dict)
    if origin in (tuple, frozenset):
        return isinstance(value, list)
    if tp is float:
        return value in ("inf", "Infinity") or isinstance(value, (int, float)) and not isinstance(value, bool)
    if tp is int:                               # a number: 3.0 has always loaded as one
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if tp is bool:
        return isinstance(value, bool)
    return isinstance(value, str)               # a text, a date or an hour, one of a few words


def dump(obj):
    """The inverse of `load`: plain JSON data."""
    if isinstance(obj, Message):
        figures = {k: [v.kind, v.value] for k, v in obj.params.items() if isinstance(v, Figure)}
        return {"$message": obj.key, "params": {k: dump(v) for k, v in obj.params.items()},
                **({"figures": figures} if figures else {})}                # beside: up to 2026.12.9 none is read
    if isinstance(obj, Figure):
        return str(obj)
    if isinstance(obj, Join):
        return {"$join": [dump(x) for x in obj.items], "sep": obj.sep}
    if isinstance(obj, Name):
        return {"$name": obj.path}
    if dataclasses.is_dataclass(obj):
        return {f.name: dump(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, enum.Enum):
        return obj.value
    if isinstance(obj, (dt.datetime, dt.date, dt.time)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {dump(k): dump(v) for k, v in obj.items()}
    if isinstance(obj, (tuple, list, frozenset, set)):
        items = [dump(x) for x in obj]
        return sorted(items) if isinstance(obj, (frozenset, set)) else items
    if isinstance(obj, float) and math.isinf(obj):
        return "inf"
    return obj


def _text(value) -> str:
    if not isinstance(value, str):
        raise ValueError(f"not a text: {value!r}")
    return value


def _load_any(value):
    if isinstance(value, dict) and "$message" in value:
        figures = dict(value.get("figures", {}))
        return Message(_text(value["$message"]), {k: Figure(v, *figures[k]) if k in figures else _load_any(v)
                                           for k, v in value["params"].items()})
    if isinstance(value, dict) and "$join" in value:
        return Join(tuple(_load_any(x) for x in value["$join"]), _text(value["sep"]))
    if isinstance(value, dict) and "$name" in value:
        return Name(_text(value["$name"]))
    return value
