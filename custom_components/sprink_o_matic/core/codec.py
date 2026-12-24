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

from .messages import Join, Message, Name


def load(tp, value, *, strict: bool = True):
    """Turn JSON-like data into the annotated type, recursively. `strict`
    rejects unknown keys (settings); state written by an older version may
    carry keys that were since dropped, so the store loads with strict=False."""
    if tp is typing.Any or tp is Message:
        return _load_any(value)
    origin = typing.get_origin(tp)
    if dataclasses.is_dataclass(tp):
        hints = typing.get_type_hints(tp)
        names = {f.name for f in dataclasses.fields(tp)}
        unknown = set(value) - names
        if unknown and strict:
            raise ValueError(f"{tp.__name__}: unknown settings {sorted(unknown)}")
        return tp(**{k: load(hints[k], v, strict=strict) for k, v in value.items() if k in names})
    if value is None:
        return None
    if origin in (typing.Union, types.UnionType):
        return load(next(a for a in typing.get_args(tp) if a is not type(None)), value, strict=strict)
    if origin is tuple:
        args = typing.get_args(tp)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(load(args[0], v, strict=strict) for v in value)
        return tuple(load(a, v, strict=strict) for a, v in zip(args, value, strict=True))
    if origin is frozenset:
        (arg,) = typing.get_args(tp)
        return frozenset(load(arg, v, strict=strict) for v in value)
    if origin is dict:
        kt, vt = typing.get_args(tp)
        return {load(kt, k, strict=strict): load(vt, v, strict=strict) for k, v in value.items()}
    if isinstance(tp, type) and issubclass(tp, enum.Enum):
        return tp(value)
    if tp is float:
        return math.inf if value in ("inf", "Infinity") else float(value)
    if tp is dt.datetime:
        return dt.datetime.fromisoformat(value)
    if tp is dt.date:
        return dt.date.fromisoformat(value)
    if tp is dt.time and isinstance(value, str):
        return dt.time.fromisoformat(value)
    return value


def dump(obj):
    """The inverse of `load`: plain JSON data."""
    if isinstance(obj, Message):
        return {"$message": obj.key, "params": {k: dump(v) for k, v in obj.params.items()}}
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


def _load_any(value):
    if isinstance(value, dict) and "$message" in value:
        return Message(value["$message"], {k: _load_any(v) for k, v in value["params"].items()})
    if isinstance(value, dict) and "$join" in value:
        return Join(tuple(_load_any(x) for x in value["$join"]), value["sep"])
    if isinstance(value, dict) and "$name" in value:
        return Name(value["$name"])
    return value
