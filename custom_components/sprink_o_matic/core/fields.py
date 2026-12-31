"""Every setting as one table (F-226, D-45): the forms, their checks and dotted overrides come from it.

One row per setting in `Settings`: its dotted path (a zone's settings as `zones.*.<name>`), the form
group it is edited in, its type, its range and unit, whether it is required, and whether a zone may
override it (the D-50 rule: about that zone's plants or emitters, yes; about something shared, no).
Defaults are not repeated here: `default()` reads them from the model, so they live in one place.

The form's label and help text are translations of the row's `key` (the path with `.` as `_`, a zone's
by its own name). A help says what the setting does, and what an empty one means where that isn't its
default; that it is required, and its default, are the form's own to show (docs/UX.md, 3).

Pure: Home Assistant's own location comes in as a `Site`, and nothing here reads the clock.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import math
import typing
from dataclasses import dataclass

from . import messages, model
from .messages import Join, Message, Name, figure, render
from .model import Settings, Site

GROUPS = ("site", "tariff", "zones", "budget", "tank", "waits", "window", "probes", "home")


@dataclass(frozen=True)
class Page:
    """A page of the settings in the panel (docs/UX.md, 3). Its line is the message `settings.about.<page>`."""

    manual: str                      # its part of the manual's setup.md
    more: bool = False               # it needs a longer text too, closed at its end: `settings.more.<page>`


INPUTS = "inputs"                    # the page of the inputs that serve no group in particular
PAGES: dict[str, Page] = {
    "site": Page("site-where-the-garden-is"),
    "tariff": Page("tariff-how-your-water-is-billed"),
    "zones": Page("zones-the-parts-of-the-garden"),
    "budget": Page("budget-the-money-and-the-climate", more=True),
    "tank": Page("tank-the-tank-the-water-comes-from", more=True),
    "waits": Page("waits-when-the-night-waits", more=True),
    "window": Page("window-when-the-night-may-water", more=True),
    "probes": Page("probes-soil-probes"),
    "home": Page("home-the-figures-on-the-panels-home"),
    INPUTS: Page("step-2-inputs", more=True),
}

# kinds: number, integer, boolean, text, key (a zone key), time, months (a set of 1..12),
# monthly (12 numbers), rows (pairs of (upper, value), the last upper may be inf),
# choice (one of `choices`)


@dataclass(frozen=True)
class Field:
    path: str                        # "waits.gust_kmh"; a zone's: "zones.*.kc"
    group: str                       # one of GROUPS
    kind: str
    low: float | None = None         # number/integer: the range, both ends included
    high: float | None = None
    unit: str = ""
    required: bool = False           # no default: must be given (site: Home Assistant's location instead)
    nullable: bool = False           # empty is a value of its own (None), not the default
    zone_override: bool = False      # D-50: a zone may override it; its zone row is made from this one
    above_low: bool = False          # the range's low end is excluded (> low)
    loads_from: float | None = None  # under `low`, what an earlier release's forms took: it is refused, and loads
    choices: tuple[str, ...] = ()
    advanced: bool = False           # the panel shows it only with its Advanced switch on (F-232)

    @property
    def key(self) -> str:
        """The form field's id and translation key: unique across the table."""
        return self.path.split(".")[-1] if self.per_zone else self.path.replace(".", "_")

    @property
    def per_zone(self) -> bool:
        return self.path.startswith("zones.*.")

    @property
    def name(self) -> str:
        return self.path.split(".")[-1]


def _n(path, group, low=None, high=None, unit="", **kw) -> Field:
    return Field(path, group, "number", low, high, unit, **kw)


def _i(path, group, low=None, high=None, unit="", **kw) -> Field:
    return Field(path, group, "integer", low, high, unit, **kw)


# 0.6 L an hour: a single slow dripper (1 L an hour) gives 0.017, so no zone waters with less. A smaller one
# already stored loads and waters, from a drop a minute; Save names it until it is raised.
FLOW_MIN_LPM = 0.01
FLOW_LOADS_LPM = 0.00005

FIELDS: tuple[Field, ...] = (
    # site (F-222): each empty value is Home Assistant's own
    _n("site.latitude", "site", -90, 90, "°", nullable=True, advanced=True),
    _n("site.longitude", "site", -180, 180, "°", nullable=True, advanced=True),
    _n("site.elevation_m", "site", -500, 9000, "m", nullable=True, advanced=True),
    # what the garden is, for suggestions only (F-235)
    Field("site.soil", "site", "choice", nullable=True, zone_override=True, choices=model.SOILS,
          advanced=True),
    # tariff
    _n("tariff.fixed", "tariff", 0, model.PRICE_MAX, "", required=True),
    Field("tariff.flat", "tariff", "rows", 0, model.VOLUME_MAX, "m³", required=True),
    Field("tariff.blocks", "tariff", "rows", 0, model.VOLUME_MAX, "m³", required=True),
    _n("tariff.whole_block_from", "tariff", 0, model.VOLUME_MAX, "m³", nullable=True, advanced=True),
    # zones: one form per zone
    Field("zones.*.key", "zones", "key", required=True),
    Field("zones.*.name", "zones", "text", required=True),
    _i("zones.*.valve", "zones", 1, 64, required=True),
    _n("zones.*.area_m2", "zones", 0.01, 100_000, "m²", required=True),
    _n("zones.*.kc", "zones", 0.1, 2, advanced=True),
    _n("zones.*.due_mm", "zones", 1, 100, "mm"),
    _n("zones.*.dose_min_mm", "zones", 0.5, 100, "mm"),
    _n("zones.*.dose_max_mm", "zones", 0.5, 100, "mm"),
    _n("zones.*.cap_mm", "zones", 1, 300, "mm", advanced=True),
    _n("zones.*.surplus_mm", "zones", 0, 50, "mm", advanced=True),
    _n("zones.*.estimate_lpm", "zones", FLOW_MIN_LPM, 1000, "L/min", nullable=True, loads_from=FLOW_LOADS_LPM),
    _n("zones.*.wet_mark", "zones", 0, 100, "%", nullable=True, advanced=True),
    _n("zones.*.soaked_pct", "zones", 0, 100, "%", nullable=True, advanced=True),
    _n("zones.*.dry_pct", "zones", 0, 100, "%", nullable=True, advanced=True),
    Field("zones.*.balance_negative_dry", "zones", "boolean", advanced=True),
    _n("zones.*.weight", "zones", 0, 100, above_low=True),
    _n("zones.*.max_night_l", "zones", 0, 10_000_000, "L", nullable=True, above_low=True, advanced=True),
    Field("zones.*.watch_extreme", "zones", "boolean", advanced=True),
    Field("zones.*.sprinkler", "zones", "choice", nullable=True, choices=model.SPRINKLERS, advanced=True),
    # budget, and the 'extreme' it relaxes for
    _n("budget.summer", "budget", 0, model.PRICE_MAX, required=True),
    _n("budget.winter", "budget", 0, model.PRICE_MAX, required=True),
    _n("budget.year", "budget", 0, model.PRICE_MAX, required=True),
    Field("budget.et0_normal", "budget", "monthly", 0, 20, "mm/day", required=True),
    Field("budget.rain_normal", "budget", "monthly", 0, 1000, "mm", nullable=True, advanced=True),
    _n("budget.margin", "budget", 0, 0.9, advanced=True),
    Field("budget.summer_months", "budget", "months", advanced=True),
    _i("budget.reading_day", "budget", 1, 28),
    _n("budget.floor_mm", "budget", 0, 300, "mm", advanced=True),
    _n("budget.expected_house_m3", "budget", 0, 1000, "m³", advanced=True),
    Field("budget.spread", "budget", "choice", choices=("expected", "calendar", "pacing")),
    Field("budget.notify_gone", "budget", "boolean", advanced=True),
    _n("budget.good_pct", "budget", 1, 100, "%", advanced=True),
    Field("notices.weekly_day", "budget", "choice", choices=model.WEEKDAYS),
    Field("notices.weekly_at", "budget", "time"),
    Field("notices.summary", "budget", "choice", choices=model.SUMMARIES),
    # the watering night's limits (F-200, F-203, D-58): about the money and the pump, so general only (D-50)
    # mandatory (D-58): empty only until its default is stored once, at setup or on update (runtime)
    _n("night.max_l", "budget", 0, 10_000_000, "L", nullable=True, above_low=True),
    _n("night.catch_up_factor", "budget", 1, 3, advanced=True),
    _n("night.catch_up_max_min", "budget", 0, 600, "min", advanced=True),
    _n("night.join_pct", "budget", 1, 100, "%", advanced=True),
    _n("extreme.mm", "budget", 0, 300, "mm", advanced=True),
    _i("extreme.days_in", "budget", 1, 60, "d", advanced=True),
    _i("extreme.days_out", "budget", 1, 60, "d", advanced=True),
    # the water supply (F-227): unlimited by default; a tank and its count, and where the supply's meter stands
    Field("supply.type", "tank", "choice", choices=("unlimited", "tank")),
    # required with a tank (the model refuses a tank without it), unused without one
    _n("tank.capacity_l", "tank", 0, 1_000_000, "L", nullable=True, above_low=True),
    _n("tank.reserve_l", "tank", 0, 1_000_000, "L"),
    Field("tank.house_on_tank", "tank", "boolean"),
    _n("tank.house_lph", "tank", 0, 1000, "L/h", advanced=True),
    _n("tank.refill_lpm", "tank", 0, 1000, "L/min", advanced=True),
    _i("tank.refill_min_minutes", "tank", 1, 120, "min", advanced=True),
    _n("tank.pump_max_lpm", "tank", 1, 1000, "L/min", advanced=True),
    _n("tank.float_band_l", "tank", 0, 1_000_000, "L", nullable=True, advanced=True),
    _n("tank.fill_lpm", "tank", 0, 1000, "L/min", nullable=True, above_low=True),
    Field("supply_meter", "tank", "choice", nullable=True, choices=("mains", "pump")),
    _n("meter_factor", "tank", 1.1, 3, advanced=True),
    # waits
    _n("waits.wind_mean_kmh", "waits", 0, 200, "km/h", zone_override=True),
    _n("waits.gust_kmh", "waits", 0, 200, "km/h", zone_override=True),
    _i("waits.rest_nights", "waits", 0, 14, "nights", zone_override=True),
    _n("waits.pause_hold_min", "waits", 0, 240, "min", advanced=True),
    _n("waits.forecast_skip_mm", "waits", 0, 100, "mm"),
    _i("waits.forecast_max_holds", "waits", 0, 10, advanced=True),
    _n("waits.rain_min_mmh", "waits", 0, 50, "mm/h", advanced=True),
    _n("waits.run_min", "waits", 0, 60, "min", advanced=True),
    _n("waits.soak_min", "waits", 0, 120, "min"),
    _n("waits.soak_factor", "waits", 0, 10, advanced=True),
    _n("waits.block_max_min", "waits", 1, model.BLOCK_MAX_MOST_MIN, "min", nullable=True),
    _n("waits.zone_gap_s", "waits", 0, model.ZONE_GAP_MOST_S, "s", advanced=True),
    # window (F-220): each edge a clock time or a sun event, an offset, and a clock limit
    Field("window.start.at", "window", "time", nullable=True),
    Field("window.start.sun", "window", "choice", nullable=True, choices=model.SUN_EVENTS),
    _n("window.start.offset_min", "window", -model.EDGE_OFFSET_MOST_MIN, model.EDGE_OFFSET_MOST_MIN, "min"),
    Field("window.start.earliest", "window", "time", nullable=True, advanced=True),
    Field("window.end.at", "window", "time", nullable=True),
    Field("window.end.sun", "window", "choice", nullable=True, choices=model.SUN_EVENTS),
    _n("window.end.offset_min", "window", -model.EDGE_OFFSET_MOST_MIN, model.EDGE_OFFSET_MOST_MIN, "min"),
    Field("window.end.latest", "window", "time", nullable=True, advanced=True),
    # soil probes (F-221, D-41): one trust; a zone may override it (D-50)
    _n("probes.trust", "probes", 0, 100, "%", zone_override=True),
    # the figures at the top of the panel's Home (D-73), and how it writes money (D-90)
    *(Field(f"home.card_{i}", "home", "choice", nullable=i > 2, choices=model.CARDS) for i in range(1, 5)),
    _i("home.decimals", "home", 0, 3, nullable=True),
)

# A window edge is whole (F-220): one given in the settings replaces the default edge, and what it leaves out
# is empty. A form saves the edge it shows whole; a single dotted change starts from the edge in use.
EDGES = ("window.start", "window.end")


def edge_of(path: str) -> str | None:
    return next((e for e in EDGES if path.startswith(e + ".")), None)



def _with_overrides(rows: tuple[Field, ...]) -> tuple[Field, ...]:
    """Each row a zone may override (D-50) gets a zone row of the same name, kind and range, empty by
    default (empty: the general value), placed after the zone's own settings."""
    derived = [Field(f"zones.*.{f.name}", "zones", f.kind, f.low, f.high, f.unit, nullable=True,
                     above_low=f.above_low, choices=f.choices, advanced=True) for f in rows if f.zone_override]
    last = max(i for i, f in enumerate(rows) if f.per_zone)
    return (*rows[:last + 1], *derived, *rows[last + 1:])


FIELDS = _with_overrides(FIELDS)
_BY_PATH = {f.path: f for f in FIELDS}


def field(path: str) -> Field:
    """The row of a dotted path; a zone's as `zones.<key>.<name>` or `zones.*.<name>`."""
    parts = path.split(".")
    if len(parts) == 3 and parts[0] == "zones":
        path = f"zones.*.{parts[2]}"
    try:
        return _BY_PATH[path]
    except KeyError:
        raise ValueError(f"{path}: no such setting") from None


def in_group(group: str) -> tuple[Field, ...]:
    return tuple(f for f in FIELDS if f.group == group)


def model_paths() -> set[str]:
    """Every leaf setting of `Settings`, zones as `zones.*.<name>`: the table must have each."""
    out: set[str] = set()

    def walk(cls, prefix: str) -> None:
        hints = typing.get_type_hints(cls)
        for f in dataclasses.fields(cls):
            tp = hints[f.name]
            if typing.get_origin(tp) is tuple and dataclasses.is_dataclass(typing.get_args(tp)[0]):
                walk(typing.get_args(tp)[0], f"{prefix}{f.name}.*.")
            elif dataclasses.is_dataclass(tp):
                walk(tp, f"{prefix}{f.name}.")
            else:
                out.add(prefix + f.name)

    walk(Settings, "")
    return out


def default(f: Field):
    """The model's default, as plain data; None for a required setting or one that is None by default.
    Inside a part whose default is a value (a window edge), the field's value in that default."""
    cls: type = Settings
    instance = None
    for part in f.path.split(".")[:-1]:
        if part == "*":
            continue
        if instance is not None:
            instance = getattr(instance, part)
            cls = type(instance)
            continue
        spec = next(x for x in dataclasses.fields(cls) if x.name == part)
        hint = typing.get_type_hints(cls)[part]
        cls = typing.get_args(hint)[0] if part == "zones" else hint
        if spec.default is not dataclasses.MISSING and dataclasses.is_dataclass(spec.default):
            instance = spec.default
        elif spec.default_factory is not dataclasses.MISSING and part != "zones":
            instance = spec.default_factory()
    spec = next(x for x in dataclasses.fields(cls) if x.name == f.name)
    if instance is not None:
        value = getattr(instance, f.name)
    elif spec.default is not dataclasses.MISSING:
        value = spec.default
    elif spec.default_factory is not dataclasses.MISSING:
        value = spec.default_factory()
    else:
        return None
    if isinstance(value, frozenset):
        return sorted(value)
    if isinstance(value, dt.time):
        return value.isoformat()
    return _as_typed(value)


# --- one value -------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Problem:
    """Why a value is refused: `code` is the form's error key, `why` the reason when it says more than the code's
    own (`reason`). The path is where it is written, to be read: a zone by its key, or by its place when it has none.
    What becomes of one that is stored already is told here too, once: whether the settings load with it (`loads`), and
    whether a field can show it, to be put right there (`shown`)."""

    path: str
    code: str
    why: Message | None = None
    # where it is, to be found: the names, as stored, and a zone's place in the list. A path can't tell: two zones may
    # have one key, and a name written by hand may have a dot. Empty: as the path says
    at: tuple = dataclasses.field(default=(), compare=False, repr=False)
    stored: typing.Any = dataclasses.field(default=None, compare=False, repr=False)
    loads: bool = dataclasses.field(default=False, compare=False)
    shown: bool = dataclasses.field(default=True, compare=False)

    @property
    def place(self) -> tuple:
        return self.at or tuple(self.path.split("."))


class Unread(ValueError):
    """A value that can't be read as its kind, with why (messages `problem.<key>`)."""

    def __init__(self, key: str):
        self.why = Message(f"problem.{key}")
        super().__init__(render(self.why))


def reason(p: Problem) -> Message | Name:
    """Why it is refused, in any language: its own `why`, else its code's (messages `problem.<code>`); a reason only
    the forms give is their own translation."""
    if p.why is not None:
        return p.why
    key = f"problem.{p.code}"
    return Message(key) if key in messages.EN else Name(f"options.error.{p.code}")


def refusal(problems: list[Problem]) -> Join:
    """Refused settings in words, in any language, for whoever writes them as text: each path with its reason."""
    return Join(tuple(Message("problem", {"path": p.path or "settings", "reason": reason(p)}) for p in problems))


def _outside(low: float | None, high: float | None, unit: str | None, above_low: bool = False) -> Message:
    return Message("problem.out_of_range_above" if above_low else "problem.out_of_range", {
        "low": "−∞" if low is None else figure(low, "g"), "high": "∞" if high is None else figure(high, "g"),
        "unit": f" {unit}" if unit else ""})


def parse(f: Field, raw):
    """A value as typed or stored, to its plain stored form; ValueError with the reason when it can't be.
    None (empty) is returned as None: what empty means is `apply`'s business."""
    if f.kind == "rows" and raw in ("", []):
        return []                                     # no rows is a value (no flat steps)
    if raw is None or raw == "" or raw == []:
        return None
    if f.kind == "number":
        return _number(raw)
    if f.kind == "integer":
        return _whole(raw)
    if f.kind == "boolean":
        if isinstance(raw, bool):
            return raw
        raise Unread("on_or_off")
    if f.kind in ("text", "key", "choice"):
        if not isinstance(raw, str):
            raise Unread("text")
        return raw.strip() or None
    if f.kind == "time":
        return _time(raw).isoformat()
    if f.kind == "months":
        return sorted({_whole(m) for m in (raw if isinstance(raw, (list, tuple, set, frozenset))
                                                  else str(raw).replace(",", " ").split())})
    if f.kind == "monthly":
        items = raw if isinstance(raw, (list, tuple)) else str(raw).replace(",", " ").split()
        return [_number(x) for x in items if x not in (None, "")] or None   # one left out: "12 numbers", not a bad one
    if f.kind == "rows":
        return _rows(raw)
    raise AssertionError(f.kind)


def _time(raw) -> dt.time:
    """H:MM or H:MM:SS (seconds dropped to whole)."""
    if isinstance(raw, dt.time):
        return raw.replace(microsecond=0)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        raise Unread("time_in_quotes")      # YAML reads 21:30 unquoted as a number
    parts = str(raw).strip().split(":")
    try:
        if not 2 <= len(parts) <= 3:
            raise ValueError
        return dt.time(*(int(float(x)) for x in parts))
    except (ValueError, OverflowError):
        raise Unread("time") from None


NEXT_TO_ZERO = 1e-9


def _as_typed(value):
    """Plain data with each whole number whole, as it was typed: 8, not the 8.0 that Home Assistant's forms send. One
    too long for a page to be sent stays as it is."""
    if isinstance(value, dict):
        return {k: _as_typed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_as_typed(v) for v in value]
    return int(value) if isinstance(value, float) and value.is_integer() and abs(value) <= model.PRICE_MAX else value


def _number(raw, *, endless: bool = False) -> int | float:
    """A finite number: infinity means something only in the price steps, whose last has no end (`endless`). One nearer
    zero than any figure here is 0: what is divided by it would have no end."""
    try:
        if isinstance(raw, bool) or not (math.isfinite(v := float(raw)) or endless and v == math.inf):
            raise Unread("number")
    except (TypeError, ValueError, OverflowError):
        raise Unread("number") from None
    return _as_typed(v) if abs(v) >= NEXT_TO_ZERO else 0


def _whole(raw) -> int | float:
    v = _number(raw)
    if not float(v).is_integer():
        raise Unread("whole_number")
    return v


def _rows(raw) -> list[list]:
    """Rows as stored ([[upper, value], ...]) or typed, one per line: `upper value` (upper may be inf)."""
    if isinstance(raw, str):
        lines = [ln.replace(",", " ").replace(":", " ").split() for ln in raw.splitlines() if ln.strip()]
    elif isinstance(raw, (list, tuple)) and all(isinstance(r, (list, tuple)) for r in raw):
        lines = raw
    else:
        raise Unread("two_numbers")
    out = []
    for r in lines:
        if len(r) != 2:
            raise Unread("two_numbers")
        upper, value = (_number(x, endless=True) for x in r)              # a price is `check_value`'s to refuse
        out.append(["inf" if math.isinf(upper) else upper, value])
    return out


def format_value(f: Field, value) -> str | None:
    """A stored value as the form's text field shows it (rows and monthly numbers)."""
    if value is None:
        return None
    if f.kind == "rows":
        return "\n".join(f"{_g(u)} {_g(v)}" for u, v in value)
    if f.kind == "monthly":
        return ", ".join(_g(v) for v in value)
    return value


def _g(v) -> str:
    """Exact: what is shown parses back to the same float (repr is the shortest that does)."""
    if v is None:                                # a lost price (model.Tariff): to be typed again
        return "?"
    if v in ("inf", "Infinity") or (isinstance(v, float) and math.isinf(v)):
        return "inf"
    s = repr(float(v))
    return s[:-2] if s.endswith(".0") else s


def check_value(f: Field, value, path: str | None = None) -> Problem | None:
    """A parsed, non-empty value against its row: range, the twelve months, rows going up."""
    path = path or f.path
    if f.kind in ("number", "integer"):
        return _range(f, value, path)
    if f.kind == "key" and not (value.replace("_", "").isalnum() and value.isascii() and value == value.lower()):
        return Problem(path, "bad_key")
    if f.kind == "choice" and value not in f.choices:
        return Problem(path, "bad_value", Message("problem.bad_choice", {"choices": ", ".join(f.choices)}),
                       shown=False)
    if f.kind == "months" and (not value or not all(1 <= m <= 12 for m in value)):
        return Problem(path, "bad_value", Message("problem.months"), shown=False)
    if f.kind == "monthly":
        if len(value) != 12:
            return Problem(path, "twelve_numbers")
        return next((p for v in value if (p := _range(f, v, path))), None)
    if f.kind == "rows":
        uppers = [math.inf if u == "inf" else u for u, _ in value]
        if any(b <= a for a, b in zip(uppers, uppers[1:])):
            return Problem(path, "bad_rows", Message("problem.rows_rising"))
        if any(v < 0 for _, v in value) or any(u < 0 for u in uppers):
            return Problem(path, "bad_rows", Message("problem.rows_negative"))
        if any(v > model.PRICE_MAX for _, v in value):
            return Problem(path, "bad_rows", Message("problem.rows_price", {"max": figure(model.PRICE_MAX, "g")}))
        if any(u > f.high for u in uppers if u != math.inf):
            return Problem(path, "bad_rows", _outside(f.low, f.high, f.unit))
    return None


def _range(f: Field, v: float, path: str) -> Problem | None:
    if f.low is not None and (v <= f.low if f.above_low else v < f.low) or f.high is not None and v > f.high:
        return Problem(path, "out_of_range", _outside(f.low, f.high, f.unit, f.above_low),
                       loads=f.loads_from is not None and f.loads_from <= v < f.low)
    return None


# --- settings as plain data ----------------------------------------------------------------------

def get(data: dict, path: str, zone: str | None = None):
    """A stored value; a zone's by its key."""
    node = _node(data, path, zone, create=False)
    return None if node is None else node.get(path.split(".")[-1])


def _node(data: dict, path: str, zone: str | None, create: bool):
    parts = path.split(".")
    if parts[0] == "zones":
        return next((z for z in data.get("zones") or [] if z.get("key") == zone), None)
    node = data
    for i, p in enumerate(parts[:-1]):
        if p not in node:
            if not create:
                return None
            here = ".".join(parts[:i + 1])
            node[p] = _default_edge(here) if here in EDGES else {}    # a dotted change starts from the default
        if isinstance(node[p], (str, dt.time)):                          # "HH:MM": short for {at: "HH:MM"}
            if not create:
                return {"at": node[p]}
            node[p] = {"at": node[p]}
        node = node[p]
    return node


def _default_edge(path: str) -> dict:
    """The default edge as stored data: its values that aren't empty."""
    out = {}
    for f in FIELDS:
        if edge_of(f.path) == path and (v := default(f)) not in (None, 0, 0.0):
            out[f.name] = v
    return out


def _old_shape(data: dict) -> None:
    """Write the window as 2026.12.0 stores it wherever that shape holds it, so going back to that release
    keeps loading (F-220): a clock start with no offset or limit as "HH:MM:SS"; a sunrise end with a
    latest and an offset of 0 or less as `latest_end` and `before_sunrise_min` (each left out at its
    default; 2026.12.0 ends at the earlier of the two). A start set by the sun, an offset or a limit, or
    another end, stays in today's shape, which 2026.12.0 can't load (docs/manual/install.md)."""
    window = data.get("window")
    if not isinstance(window, dict):
        return
    start = window.get("start")
    if isinstance(start, dict) and set(start) == {"at"}:
        window["start"] = start["at"]
    end = window.get("end")
    if isinstance(end, dict) and end.get("sun") == "sunrise" and end.get("latest") is not None \
            and set(end) <= {"sun", "offset_min", "latest"} and float(end.get("offset_min", 0)) <= 0:
        del window["end"]
        latest = parse(field("window.end.latest"), end["latest"])
        before = -float(end.get("offset_min", 0)) + 0.0          # + 0.0: no -0.0
        if latest != default(field("window.end.latest")):
            window["latest_end"] = latest
        if before != -model.Window().end.offset_min:
            window["before_sunrise_min"] = before


def _prune(data: dict, path: str) -> None:
    """Drop the empty dicts along `path` (an emptied edge or group: its defaults)."""
    parts = path.split(".")[:-1]
    for i in range(len(parts), 0, -1):
        parent = _node(data, ".".join(parts[:i - 1] + ["x"]), None, create=False) if i > 1 else data
        if parent is None or parts[i - 1] not in parent or parent[parts[i - 1]] != {}:
            return
        del parent[parts[i - 1]]


def shown(data: dict, f: Field, zone: str | None = None):
    """What a form shows for a setting: the stored value, else its default. Inside a window edge that is
    stored (whole), what it leaves out is empty, not the default edge's value."""
    value = get(data, f.path, zone)
    if value is not None:
        return value
    if (edge := edge_of(f.path)) and _node(data, f.path, None, create=False) is not None \
            and get_edge(data, edge) is not None:
        return None
    return default(f)


def get_edge(data: dict, edge: str):
    window = data.get("window") or {}
    return window.get(edge.split(".")[1])


def replace_edge(data: dict, edge: str) -> None:
    """A form saves an edge whole: it starts empty, and the form's values fill it."""
    data.setdefault("window", {})
    if not isinstance(data["window"], dict):
        data["window"] = {}
    data["window"][edge.split(".")[1]] = {}


def apply(data: dict, f: Field, raw, zone: str | None = None) -> Problem | None:
    """Set one setting in `data` (changed in place) from what was typed or given. Empty removes it, so the
    default applies (or None, or Home Assistant's location for the site); a required one can't be empty.
    Returns why it is refused, and leaves `data` as it was then."""
    path = f.path.replace("*", zone) if zone else f.path
    try:
        value = parse(f, raw)
    except Unread as err:
        return Problem(path, "bad_value", err.why)
    if value is None:
        if f.required:
            return Problem(path, "required")
        node = _node(data, f.path, zone, create=False)
        if node is not None:
            node.pop(f.name, None)
            if not node and zone is None and "." in f.path:          # an emptied group or edge: its defaults
                _prune(data, f.path)
        return None
    if problem := check_value(f, value, path):
        return problem
    node = _node(data, f.path, zone, create=True)
    if node is None:
        return Problem(path, "unknown_zone")
    node[f.name] = value
    return None


def emptied_last[K](values: typing.Mapping[K, typing.Any]) -> list[tuple[K, typing.Any]]:
    """Several settings in the order to `apply` them. A window edge emptied on the way to its new value would be the
    default one, whose clock time then stands beside the sun event given."""
    return sorted(values.items(), key=lambda item: item[1] in (None, "", []))


def fill_edge(data: dict, edge: str) -> None:
    """A window edge whose clock time and sun event were both emptied starts from the default one's again: they are one
    choice, and an emptied field goes back to its default. The offset and the limit stay as they were sent."""
    stored = get_edge(data, edge)
    if isinstance(stored, dict) and stored.get("at") is None and stored.get("sun") is None:
        stored |= {k: v for k, v in _default_edge(edge).items() if k in ("at", "sun")}


class Refused(ValueError):
    """Settings refused, with each problem (`problems`); its text names every refused path in English."""

    def __init__(self, problems: list[Problem]):
        super().__init__(render(refusal(problems)))
        self.problems = problems


def override(data: dict, changes: dict[str, typing.Any], *, new_only: bool = False) -> dict:
    """A copy of the settings with `changes` set by dotted path (`waits.gust_kmh`, `zones.lawn.kc`),
    each checked against its row and the whole against `check` (`new_only`: only the problems the changes
    add, as a form save is checked, `new_problems`): `Refused` naming every refused path.
    A None value removes the setting (its default applies)."""
    out = copy(model.upgrade(data))
    problems = []
    for path, raw in emptied_last(changes):
        try:
            f = field(path)
        except ValueError:
            problems.append(Problem(path, "unknown"))
            continue
        zone = path.split(".")[1] if f.per_zone else None
        if f.kind == "key":
            problems.append(Problem(path, "bad_key"))
        elif zone == "*":
            problems.append(Problem(path, "unknown_zone"))
        elif p := apply(out, f, raw, zone):
            problems.append(p)
        elif raw is None and (edge := edge_of(path)):
            fill_edge(out, edge)
    if not problems:
        problems = new_problems(data, out) if new_only else check(out)
    if problems:
        raise Refused(problems)
    return out


ZONE_DIGITS = 9                      # a longer number in a key was typed by hand, and none follows it


def zone_number(key) -> int:
    """F-225: a zone's key is `zone_<n>`, given in order; 0 for a key of another kind."""
    head, _, n = str(key or "").partition("_")
    return int(n) if head == "zone" and n.isascii() and n.isdigit() and len(n) <= ZONE_DIGITS else 0


def highest_given(stored) -> int:
    """The highest zone number given, as stored; 0 for what is no such number."""
    return stored if type(stored) is int and 0 <= stored < 10 ** ZONE_DIGITS else 0


def highest_zone(zones, used: int) -> int:
    """The highest zone number given: the one stored, or a zone's there (kept from pasted settings)."""
    return max([used, *(zone_number(z.get("key")) for z in zones if isinstance(z, dict))])


def next_zone_key(zones, used: int) -> tuple[str, int]:
    """The next zone's key and the highest number given since: never one given before, so a removed zone's
    history doesn't pass to a new one (writer's default)."""
    n = highest_zone(zones, used) + 1
    return f"zone_{n}", n


def number_zones(data: dict, known: set[str] | None, used: int) -> tuple[dict, int, list[Problem]]:
    """F-225 for settings pasted as YAML: a zone without a key gets the next number; a key not among the zones
    already there (`known`) is refused (a key change: to rename, remove the zone and add it again). With no
    zones there yet (`known` None: a new entry), a pasted key is kept, as from another install (writer's
    default): there is no history to keep apart."""
    if not isinstance(data, dict):
        return data, used, []                                            # refused by check()
    out, problems = copy(data), []
    zones = out.get("zones") if isinstance(out.get("zones"), list) else []
    used = highest_zone(zones, used)
    for i, z in enumerate(zones):
        if not isinstance(z, dict):
            continue
        key = z.get("key")
        if key is None or isinstance(key, str) and not _key(z):
            key, used = next_zone_key(zones, used)
            zones[i] = {"key": key, **{k: v for k, v in z.items() if k != "key"}}
        elif not isinstance(key, str):
            problems.append(Problem(f"zones.{i + 1}.key", "bad_key"))
        elif known is not None and key not in known:
            problems.append(Problem(f"zones.{key}.key", "key_given"))
    return out, used, problems


def copy(x):
    """A deep copy of plain settings data."""
    if isinstance(x, dict):
        return {k: copy(v) for k, v in x.items()}
    if isinstance(x, list):
        return [copy(v) for v in x]
    return x


def check(data: dict) -> list[Problem]:
    """What is refused (`read`)."""
    return read(data)[1]


def read(data) -> tuple[dict, list[Problem]]:
    """The one rule for settings, whoever wrote or stored them: each value against its row (`_judge`), then across
    settings (X-13). Returns them in their plain form, today's shape, without the parts of another shape; and all that
    is refused. The setup, Configure, Save, the panel and a paste each take their part of that (`unusable`, `usable`,
    `new_problems`); what isn't refused loads, and works in every plan and night, so nothing after this checks it
    again."""
    if not isinstance(data, dict):
        return {}, [_no_mapping(("settings",), data)]
    data = copy(data)
    out = _take_misshapen(data)
    gone = [p.place for p in out]
    data = model.upgrade(data)
    for f in FIELDS:
        for node, path, at in _places(data, f):
            if (p := _judge(f, node)) and not (p.code == "required" and any(at[:len(g)] == g for g in gone)):
                out.append(dataclasses.replace(p, path=path, at=at))
    out += _unknown(data)
    return data, out + _across(data, {p.place for p in out if not p.loads})


def _judge(f: Field, node: dict) -> Problem | None:
    """The row's value in the mapping that holds it, or would: put in its plain form, and why it is refused."""
    raw, there = node.get(f.name), f.name in node

    def refused(p: Problem, **how) -> Problem:
        return dataclasses.replace(p, stored=raw, **how)
    if f.kind == "months" and raw == [] or raw is None and (f.nullable or not f.required and not there):
        return None                                                  # no month: the winter budget all year
    priced = _priced(raw) if f.kind == "rows" else raw
    try:
        value = parse(f, priced)
    except Unread as err:
        return refused(Problem(f.path, "bad_value", err.why, shown=False))
    if value is None:
        if there:
            node[f.name] = None
        if not f.required:                                           # as null, some would be a value of its own
            return refused(Problem(f.path, "bad_value", Message("problem.empty"), shown=not f.nullable))
        return refused(Problem(f.path, "missing_name" if f.path == "zones.*.name" else "required"),
                       loads=there and f.path == "tariff.fixed")     # a lost price (model.Tariff)
    if priced is not raw:
        node[f.name] = [[upper, r[1] and price] for (upper, price), r in zip(value, raw, strict=True)]
        return refused(check_value(f, value) or Problem(f.path, "bad_value", Message("problem.number"), loads=True))
    node[f.name] = value
    return (p := check_value(f, value)) and refused(p)


def _priced(rows):
    """Rows that have a lost price (model.Tariff), with a price in its place; any others as they are."""
    if not (isinstance(rows, list) and all(isinstance(r, list) and len(r) == 2 for r in rows)
            and any(r[1] is None for r in rows)):
        return rows
    return [[upper, 0 if price is None else price] for upper, price in rows]


def unusable(data) -> list[Problem]:
    """The stored settings that stop the setup, by name: all that `read` refuses but what is known to load (`Problem.
    loads`): a lost price, a flow an earlier release took, one name twice."""
    return [p for p in check(data) if not p.loads]


def bears_on_watering(problems: list[Problem]) -> bool:
    """Whether any of the settings refused is one that a watering rests on (D-93): what is only shown or told isn't."""
    return any(p.place[0] not in ("home", "notices") for p in problems)


def page_of(p: Problem) -> str | None:
    """The page of the settings that has it; None for one no page shows."""
    if p.place[0] == "entities":
        return INPUTS
    return next((f.group for f in FIELDS if all(a in ("*", b) for a, b in zip(f.path.split("."), p.place))),
                None)


def usable(data, used: int) -> tuple[dict, int, list[Problem]]:
    """Stored settings as the forms can show them, whatever is stored (edited by hand, a damaged backup, a newer
    release's): what no field can show is left out, and named with what was stored. A zone whose key can't be used, or
    is an earlier zone's, gets the next number (`used`: the highest given): the forms tell zones by it. What a field
    shows and is refused stays as it is, for Save to name: one out of range, an empty one, a lost price."""
    data = copy(data) if isinstance(data, dict) else data
    zones = data.get("zones") if isinstance(data, dict) else None
    zones = [z for z in zones if isinstance(z, dict)] if isinstance(zones, list) else []
    keys, out = set(), []
    for i, z in enumerate(zones):
        z["key"] = _key(z)
        if not z["key"] or z["key"] in keys or check_value(field("zones.*.key"), z["key"]):
            z["key"], used = next_zone_key(zones, used)
            out.append(Problem(f"zones.{z['key']}.key", "bad_key", Message("problem.new_key"), ("zones", i, "key")))
        keys.add(z["key"])
    data, problems = read(data)
    for p in problems:
        if not p.shown:
            out.append(_left_out(p))
            *above, name = p.place
            node = value_at(data, tuple(above))
            if isinstance(node, dict) and p.place != ("zones",):      # a part of another shape is out already
                node.pop(name, None)
    return data | {"zones": data.get("zones") or []}, used, out


def _left_out(p: Problem) -> Problem:
    """The problem with what was stored, cut short."""
    text = " ".join(str(p.stored).split())
    return dataclasses.replace(p, why=Message("problem.stored", {
        "why": reason(p), "value": text if len(text) <= 40 else f"{text[:39]}…"}))


def value_at(data, place: tuple):
    """What is stored at a place; None where there is none."""
    for k in place:
        try:
            data = data[k]
        except (IndexError, KeyError, TypeError):
            return None
    return data


def _no_mapping(at: tuple, stored) -> Problem:
    return Problem(".".join(at), "bad_value", Message("problem.mapping"), at, stored, shown=False)


def _take_misshapen(data: dict) -> list[Problem]:
    """Take out what isn't in the shape its values are looked for in: nothing inside it can be read. Of a list of
    zones, those that aren't one."""
    out: list[Problem] = []
    zones = data.get("zones")
    odd = [z for z in zones if not isinstance(z, dict)] if isinstance(zones, list) else zones
    if odd is not None and odd != []:
        out.append(Problem("zones", "bad_value", Message("problem.zone_list"), ("zones",), odd, shown=False))
        data["zones"] = [z for z in zones if isinstance(z, dict)] if isinstance(zones, list) else []
    for s in dict.fromkeys(f.path.split(".")[0] for f in FIELDS if "." in f.path and not f.per_zone):
        if s in data and not isinstance(data[s], dict):
            out.append(_no_mapping((s,), data.pop(s)))
    window = data.get("window", {})
    for name, like in zip(model.OLD_WINDOW_KEYS, ("window.end.latest", "window.end.offset_min"), strict=True):
        if name in window:                                              # `upgrade` works with their values
            if p := apply({}, dataclasses.replace(field(like), path=f"window.{name}", required=True), window[name]):
                out.append(dataclasses.replace(p, at=("window", name), stored=window.pop(name), shown=False))
    for name in (e.split(".")[1] for e in EDGES):                       # text: short for its `at`
        if name in window and not isinstance(window[name], (dict, str, dt.time)):
            out.append(_no_mapping(("window", name), window.pop(name)))
    return out


def _key(zone: dict) -> str:
    """A zone's key; empty when it has none to tell it by: none, no text, or only spaces."""
    return key.strip() if isinstance(key := zone.get("key"), str) else ""


def _zone_places(data: dict) -> list[tuple[dict, str, tuple]]:
    """Each zone with its path, by its key, or by its place in the list when it has none; and where it is."""
    return [(z, f"zones.{_key(z) or i + 1}", ("zones", i)) for i, z in enumerate(data.get("zones") or [])]


def _places(data: dict, f: Field) -> list[tuple[dict, str, tuple]]:
    """Where a row's value is, one per zone for a zone's row: the mapping that holds it, or would, its path and its
    place (`Problem`)."""
    if f.per_zone:
        return [(z, f"{path}.{f.name}", (*at, f.name)) for z, path, at in _zone_places(data)]
    return [(_node(data, f.path, None, create=False) or {}, f.path, tuple(f.path.split(".")))]


_ROWS = {tuple(f.path.split(".")) for f in FIELDS}


def _unknown(data: dict) -> list[Problem]:
    """The names no row has, each where it is written."""
    def walk(node: dict, row: tuple, path: str, at: tuple) -> list[Problem]:
        out = []
        for name, value in node.items():
            here = (*row, name)
            if here not in _ROWS and any(r[:len(here)] == here for r in _ROWS):
                out += walk(value, here, f"{path}{name}.", (*at, name))
            elif here not in _ROWS:
                out.append(Problem(f"{path}{name}", "unknown", at=(*at, name), stored=value, shown=False))
        return out
    return walk({k: v for k, v in data.items() if k != "zones"}, (), "", ()) + [
        p for z, path, at in _zone_places(data) for p in walk(z, ("zones", "*"), f"{path}.", at)]


def _shared_keys(data: dict) -> list[Problem]:
    """The keys more than one zone has: they would share one valve, one balance and one history."""
    keys = [_key(z) for z in data.get("zones") or []]
    shared = sorted({k for k in keys if k and keys.count(k) > 1})
    return [Problem("zones", "duplicate_key", Message("problem.duplicate_key", {"keys": ", ".join(shared)}))
            ] if shared else []


def _across(data: dict, refused: set[tuple]) -> list[Problem]:
    """The checks across settings, on plain ones: each where none of the values it compares is refused itself."""
    def fine(*places: tuple) -> bool:
        return refused.isdisjoint(places)
    out, zones = _shared_keys(data), _zone_places(data)
    if not zones and fine(("zones",)):
        out.append(Problem("zones", "no_zones"))
    seen: set[str] = set()
    for z, path, at in zones:                           # F-225: the name is what's shown, so it tells zones apart
        if (name := str(z.get("name") or "").casefold()) in seen:
            out.append(Problem(f"{path}.name", "duplicate_name", at=(*at, "name"), loads=True))
        seen |= {name} - {""}
        dose = [z.get(k, default(field(f"zones.*.{k}"))) for k in ("dose_min_mm", "dose_max_mm")]
        if fine((*at, "dose_min_mm"), (*at, "dose_max_mm")) and dose[0] > dose[1]:
            out.append(Problem(f"{path}.dose_min_mm", "dose_order", at=(*at, "dose_min_mm")))
        soaked, dry = z.get("soaked_pct"), z.get("dry_pct")
        if fine((*at, "soaked_pct"), (*at, "dry_pct")) and None not in (soaked, dry) and soaked <= dry:
            out.append(Problem(f"{path}.soaked_pct", "probe_points_order", at=(*at, "soaked_pct")))   # F-221
    if get(data, "supply.type") == "tank" and get(data, "tank.capacity_l") is None and fine(
            ("tank",), ("tank", "capacity_l")):
        out.append(Problem("tank.capacity_l", "required"))       # F-227
    blocks = get(data, "tariff.blocks")
    if fine(("tariff", "blocks")) and blocks is not None and (not blocks or blocks[-1][0] != "inf"):
        out.append(Problem("tariff.blocks", "last_block_inf"))
    for edge in EDGES:
        given, at = get_edge(data, edge), tuple(edge.split("."))        # None: the default edge
        if given is not None and fine((*at, "at"), (*at, "sun")) and (given.get("at") is None) == (
                given.get("sun") is None):
            out.append(Problem(f"{edge}.at", "window_edge"))
    block_max = get(data, "waits.block_max_min")
    if block_max is not None and fine(("waits", "block_max_min"), ("waits", "run_min")):
        run_min = get(data, "waits.run_min")
        low, high = model.block_max_range(default(field("waits.run_min")) if run_min is None else run_min)
        if not low <= block_max <= high:
            out.append(Problem("waits.block_max_min", "out_of_range", _outside(low, high, "min")))
    return out


def new_problems(before: dict, after: dict) -> list[Problem]:
    """The problems `after` has that `before` didn't: a save is refused only for what it adds, so a
    stored value refused since doesn't lock every other form (each is still named at Save)."""
    old = check(before)
    return [p for p in check(after) if p not in old]


def minimal(data: dict) -> dict:
    """The settings to store: only what differs from its default, so a later default change reaches
    the install. Required settings and the site's values are kept as given."""
    out = copy(model.upgrade(data))
    for edge in EDGES:                       # an edge is kept whole, or dropped when it is the default one
        stored = get_edge(out, edge)
        if isinstance(stored, dict):
            values = {k: v for k, v in stored.items() if v is not None and v != 0}
            fields_ = {f.name: f for f in FIELDS if edge_of(f.path) == edge}
            try:
                same = {k: parse(fields_[k], v) for k, v in values.items()} == \
                    {k: parse(fields_[k], v) for k, v in _default_edge(edge).items()}
            except (KeyError, ValueError):
                same = False
            if same:
                del out["window"][edge.split(".")[1]]
                if not out["window"]:
                    del out["window"]
            else:
                out["window"][edge.split(".")[1]] = values
    _old_shape(out)
    for f in FIELDS:
        if edge_of(f.path):
            continue
        if f.required or f.group == "site" or (d := default(f)) is None and not f.nullable:
            continue
        for zone in ([z.get("key") for z in out.get("zones") or []] if f.per_zone else [None]):
            node = _node(out, f.path, zone, create=False)
            if node is None or f.name not in node:
                continue
            try:
                same = parse(f, node[f.name]) == parse(f, d) if d is not None else node[f.name] is None
            except ValueError:
                continue
            if same:
                del node[f.name]
                if not node and zone is None and "." in f.path:
                    out.pop(f.path.split(".")[0], None)
    return _as_typed(out)


# --- the site (F-222) ------------------------------------------------------------------------------

SITE_WARN_KM = 10.0


def resolve(data: dict, home: Site) -> dict:
    """The settings to load, each value in its plain form: what `read` takes loads, however it is written. Each site
    value left out is Home Assistant's own."""
    data, _ = read(data)
    given = data.get("site") or {}
    site = {**given, **{k: given[k] if given.get(k) is not None else getattr(home, k)
                        for k in ("latitude", "longitude", "elevation_m")}}
    return {**data, "site": site}


def site_source(data: dict) -> dict[str, str]:
    """Where each site value comes from: 'settings' or 'home' (Home Assistant's location)."""
    given = data.get("site") or {}
    return {k: "settings" if given.get(k) is not None else "home" for k in ("latitude", "longitude", "elevation_m")}


def distance_km(a: Site, b: Site) -> float:
    """Great-circle distance (haversine, mean Earth radius)."""
    la1, la2 = math.radians(a.latitude), math.radians(b.latitude)
    dla, dlo = la2 - la1, math.radians(b.longitude - a.longitude)
    h = math.sin(dla / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlo / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def site_far(data: dict, home: Site) -> float | None:
    """The distance when the site in use is more than SITE_WARN_KM from Home Assistant's location
    (sunrise still comes from Home Assistant's), else None."""
    site = resolve(data, home)["site"]
    d = distance_km(Site(site["latitude"], site["longitude"]), home)
    return d if d > SITE_WARN_KM else None
