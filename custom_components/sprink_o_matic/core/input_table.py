"""Every input Sprink-O-Matic reads, as one table (F-223, F-224).

For each input: the entity domains it accepts, whether it is required, how
it is read (an hourly statistic from the recorder, the current state, or
both), how old its current state may be before it counts as unavailable,
and the id of its fallback when it is not set or can't be read. The form's
required marks, the hourly statistics and the age checks all come from
here; the help texts (translations) are keyed by the same input keys.

Age limits (D-42, Q-44) apply to measurements only: a sensor that reports
every few minutes and has gone quiet has stopped. A state (on/off, a
setting) reports only when it changes, so its silence means "unchanged"
and it has no age limit. Hourly figures have none either: a missing hour in
the statistics is already a gap. The `fallback` ids document what each
optional input falls back to; the behaviour itself lives in the night and
the readers.
"""
from __future__ import annotations

import datetime as dt
import enum
import math
from dataclasses import dataclass


class Kind(enum.StrEnum):
    MEASUREMENT = "measurement"     # a value reported periodically: may have an age limit
    STATE = "state"                 # on/off or a setting, reported on change: never stale


@dataclass(frozen=True)
class Input:
    key: str
    domains: tuple[str, ...]
    kind: Kind = Kind.MEASUREMENT
    required: bool = False
    multiple: bool = False
    max_age_min: float | None = None     # past this since its last report: unavailable
    statistic: str | None = None         # "mean" or "change": read hourly from the recorder
    units: dict[str, str] | None = None  # unit conversion for the statistic
    fallback: str = ""                   # what happens without it (optional inputs only)
    live: str | None = None              # its current state is converted as this kind (core/units.py)
    page: str = "inputs"                 # the panel's page (F-232): the settings group it serves; a zone's: the zone's
    advanced: bool = False               # shown there only with the Advanced switch on

    def __post_init__(self):
        if self.kind is Kind.STATE and self.max_age_min is not None:
            raise ValueError(f"{self.key}: a state reports only on change, so it can't have an age limit")


SWITCHES = ("light", "switch", "binary_sensor", "input_boolean")

GLOBAL: tuple[Input, ...] = (
    Input("temperature", ("sensor",), required=True, statistic="mean", units={"temperature": "°C"}),
    Input("humidity", ("sensor",), required=True, statistic="mean"),
    Input("wind", ("sensor",), required=True, max_age_min=15, statistic="mean", units={"speed": "km/h"},
          live="speed"),
    Input("gust", ("sensor",), required=True, max_age_min=15, live="speed"),
    Input("solar", ("sensor",), required=True, statistic="mean", live="irradiance"),   # the recorder can't convert it
    Input("pressure", ("sensor",), statistic="mean", units={"pressure": "kPa"}, fallback="from_elevation",
          advanced=True),
    # their age limits are for the night's 'raining now' check (D-35): the daily total's rise checks the
    # 'raining' flag when no rate; frozen, its rise is unknown rather than 'no rain'
    Input("rain_daily", ("sensor",), max_age_min=15, statistic="change", units={"distance": "mm"},
          fallback="rain_gap", live="distance"),
    Input("rain_rate", ("sensor",), max_age_min=15, statistic="mean", units={"speed": "mm/h"},
          fallback="rain_gap", live="rate"),
    Input("raining", ("binary_sensor",), Kind.STATE, fallback="no_rain_wait"),
    Input("forecast", ("weather",), Kind.STATE, fallback="no_forecast"),
    # the evaporation ahead for budget.spread = expected (F-200, D-58): a sensor giving the coming day's ET0
    Input("et0_forecast", ("sensor",), Kind.STATE, fallback="hargreaves_or_normals", page="budget", advanced=True),
    Input("device_online", ("binary_sensor",), Kind.STATE, fallback="counts_online"),
    Input("valve_stuck", ("binary_sensor",), Kind.STATE, fallback="counts_not_stuck", advanced=True),
    Input("daily_cap", ("binary_sensor",), Kind.STATE, multiple=True, fallback="counts_not_reached", advanced=True),
    Input("device_limit", ("number",), Kind.STATE, fallback="information_only", advanced=True),
    # the tank's count (F-227, Q-55): only with a tank. The level in litres or in % of the tank's size; the
    # fill flow in L/min. Silent for 6 hours, the flow counts; with none, the count holds until it failed (F-071)
    Input("tank_level", ("sensor",), max_age_min=360, fallback="tank_calculated", live="volume", page="tank"),
    Input("tank_fill", ("sensor",), max_age_min=360, fallback="tank_fixed_rate", live="flow", page="tank"),
    # the supply's water meter (F-214): a running total, a flow, or both. No age limit: a meter with no water
    # through it may say nothing for days; one that doesn't move while a zone runs is found by the run
    Input("supply_total", ("sensor",), fallback="house_and_zones_estimated", live="volume", page="tank"),
    Input("supply_flow", ("sensor",), fallback="house_and_zones_estimated", live="flow", page="tank"),
    Input("pause_while_on", SWITCHES, Kind.STATE, multiple=True, fallback="counts_off", page="waits", advanced=True),
    Input("wait_while_on", SWITCHES, Kind.STATE, multiple=True, fallback="counts_off", page="waits", advanced=True),
)

ZONE: tuple[Input, ...] = (
    Input("valve", ("switch",), Kind.STATE, required=True),
    Input("last_run_minutes", ("sensor",), fallback="own_count", advanced=True),
    # the zone's own water meter (F-214), as the supply's
    Input("meter_total", ("sensor",), fallback="supply_meter_or_estimate", live="volume", advanced=True),
    Input("meter_flow", ("sensor",), fallback="supply_meter_or_estimate", live="flow", advanced=True),
    # Live: the controller's run time for this zone; set to each pass's minutes before it opens (F-210)
    Input("run_time", ("number",), Kind.STATE, fallback="closed_at_the_end", advanced=True),
    Input("soil", ("sensor",), max_age_min=180, fallback="soil_check_passes", advanced=True),
    # soil probes (F-221): their age, and every other check, are the core's (core/dryness.py)
    Input("probes", ("sensor",), multiple=True, fallback="balance_alone"),
)

_BY_KEY = {False: {i.key: i for i in GLOBAL}, True: {i.key: i for i in ZONE}}


def fresh(spec_: Input, reported_at: dt.datetime, now: dt.datetime) -> bool:
    """Within the input's age limit: reported at most `max_age_min` ago (none: always fresh)."""
    return spec_.max_age_min is None or now - reported_at <= dt.timedelta(minutes=spec_.max_age_min)


def spec(key: str, zone: bool = False) -> Input:
    """The input `key`, among the zone inputs when `zone`; KeyError if there is none."""
    return _BY_KEY[zone][key]


# ---- repairs (F-224, Q-45) -----------------------------------------------------------------

@dataclass(frozen=True)
class Issue:
    kind: str           # "missing_entity" or "no_statistics"
    key: str            # the input; "<zone>.<input>" for a zone input
    entity: str


# what only a night's decision reads, at its start (how dry a zone is, what the weather will do): one of these changed
# during a night counts from the next
DECIDING = frozenset({"temperature", "humidity", "wind", "solar", "pressure", "rain_daily", "rain_rate", "forecast",
                      "et0_forecast", "soil", "probes"})
# ... and what a plan reads besides: one just changed has said nothing yet
PLANNED = DECIDING | {"tank_level", "tank_fill", "supply_total", "supply_flow", "meter_total", "meter_flow"}

# ... and what a night waits for after a start (D-91): the wind and the rain now too. The controller has its own wait
AWAITED = PLANNED | {"gust", "raining"}


def changed(before: dict, after: dict) -> set[str]:
    """The inputs, by key, whose entities differ between two entity maps."""
    def rows(entities: dict) -> set[tuple[str, str, str]]:
        return {(key, spec.key, e) for key, spec, e in chosen(entities)}
    return {key for _, key, _ in rows(before) ^ rows(after)}


def chosen(entities: dict) -> list[tuple[str, Input, str]]:
    """Every entity chosen for an input of the table, in table order: (the input, "<zone>.<input>" for a
    zone input; its row; the entity). An input that takes several gives one row each."""
    groups = [("", GLOBAL, entities)] + [(f"{z}.", ZONE, e) for z, e in entities.get("zones", {}).items()]
    out = []
    for prefix, specs, given in groups:
        for spec in specs:
            v = given.get(spec.key)
            out += [(prefix + spec.key, spec, e) for e in ([v] if isinstance(v, str) else v or ())]
    return out


NOT_INPUTS = frozenset({"zones", "notify"})       # the entity map's other parts: the zones, the safety message


def unknown(entities: dict) -> list[str]:
    """The names in the entity map that are no input of the table ("<zone>.<name>" in a zone): a misspelt one,
    or a newer release's. Nothing reads them, so the entity chosen there would be missed without a word."""
    return [k for k in entities if k not in _BY_KEY[False] and k not in NOT_INPUTS] + [
        f"{z}.{k}" for z, given in entities.get("zones", {}).items() for k in given if k not in _BY_KEY[True]]


UNREAD, UNREACHABLE = "unread", "unreachable"


@dataclass(frozen=True)
class Lack:
    """An input that isn't as it should be, for the panel's banner (core/fine.py)."""

    kind: str           # UNREAD: it can't be read; UNREACHABLE: so the controller can't be reached; or an Issue's kind
    key: str            # as an Issue's
    name: str           # its entity's


def lacks(entities: dict, seen: dict[str, tuple[str, dt.datetime]], names: dict[str, str], now: dt.datetime, *,
          down: tuple[str, ...] = (), issues: tuple[Issue, ...] = (), ignored: frozenset[str] = frozenset()
          ) -> tuple[Lack, ...]:
    """Every chosen input that can't be read now, and every repair about one, in table order. `seen`: each entity's
    state and when it reported; none for one that doesn't exist or is unavailable. `down`: what says that the controller
    can't be reached (`night.controller_down`). `ignored`: the entities whose repair the person chose to ignore.
    An input that isn't required has a fallback, and may have nothing to say for long ("unknown", or the same value): it
    counts only once it is gone or unavailable."""
    def reads(spec_: Input, e: str) -> bool:
        if (got := seen.get(e)) is None or not spec_.required:
            return got is not None
        state, reported = got
        return state != "unknown" and fresh(spec_, reported, now) and (
            spec_.kind is Kind.STATE or _number(state))

    out = []
    for key, spec_, e in chosen(entities):
        zone, _, _ = key.rpartition(".")
        if (f"{spec_.key}.{zone}" if zone else key) in down:
            out.append(Lack(UNREACHABLE, key, names.get(e, e)))
        elif not reads(spec_, e) and (spec_.required or e not in ignored):
            out.append(Lack(UNREAD, key, names.get(e, e)))
    unread = {x.name for x in out}
    return (*out, *(Lack(i.kind, i.key, name) for i in issues
                    if i.entity not in ignored and (name := names.get(i.entity, i.entity)) not in unread))


def _number(state: str) -> bool:
    try:
        return math.isfinite(float(state))
    except ValueError:
        return False


def issues(entities: dict, present: set[str], with_statistics: set[str],
           no_hourly: frozenset[str] | set[str] = frozenset(), *,
           stateless: frozenset[str] | set[str] = frozenset(),
           disabled: frozenset[str] | set[str] = frozenset()) -> list[Issue]:
    """What to raise as a Home Assistant repair, in table order: a set entity that doesn't exist
    (`present`: the entity ids Home Assistant knows), and a set hourly input whose sensor keeps no
    statistics (`with_statistics`: those with a state class), so every hour of it would be a gap; and a
    weather entity that offers no hourly forecast (`no_hourly`), though rain and the forecast hold need
    one (F-223). An entity known but without a state (`stateless`) has no statistics to check: a
    `disabled` one is said as such; any other is still loading and raises nothing yet."""
    out = []
    for key, spec, e in chosen(entities):
        if e not in present:
            out.append(Issue("missing_entity", key, e))
        elif e in disabled:
            out.append(Issue("disabled_entity", key, e))
        elif e in stateless:
            continue
        elif spec.statistic and e not in with_statistics:
            out.append(Issue("no_statistics", key, e))
        elif e in no_hourly:
            out.append(Issue("no_hourly_forecast", key, e))
    return out
