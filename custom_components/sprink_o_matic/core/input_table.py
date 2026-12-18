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

import enum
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
    Input("pressure", ("sensor",), statistic="mean", units={"pressure": "kPa"}, fallback="from_elevation"),
    Input("rain_daily", ("sensor",), statistic="change", units={"distance": "mm"}, fallback="rain_gap"),
    # its age limit is for the night's 'raining now' check (D-35, roadmap step 3)
    Input("rain_rate", ("sensor",), max_age_min=15, statistic="mean", units={"speed": "mm/h"},
          fallback="rain_gap"),
    Input("raining", ("binary_sensor",), Kind.STATE, fallback="no_rain_wait"),
    Input("forecast", ("weather",), Kind.STATE, fallback="no_forecast"),
    Input("device_online", ("binary_sensor",), Kind.STATE, fallback="counts_online"),
    Input("valve_stuck", ("binary_sensor",), Kind.STATE, fallback="counts_not_stuck"),
    Input("daily_cap", ("binary_sensor",), Kind.STATE, multiple=True, fallback="counts_not_reached"),
    Input("device_limit", ("number",), Kind.STATE, fallback="information_only"),
    Input("pause_while_on", SWITCHES, Kind.STATE, multiple=True, fallback="counts_off"),
    Input("wait_while_on", SWITCHES, Kind.STATE, multiple=True, fallback="counts_off"),
)

ZONE: tuple[Input, ...] = (
    Input("valve", ("switch",), Kind.STATE, required=True),
    Input("last_run_minutes", ("sensor",), fallback="own_count"),
    Input("soil", ("sensor",), max_age_min=180, fallback="soil_check_passes"),
)

_BY_KEY = {False: {i.key: i for i in GLOBAL}, True: {i.key: i for i in ZONE}}


def spec(key: str, zone: bool = False) -> Input:
    """The input `key`, among the zone inputs when `zone`; KeyError if there is none."""
    return _BY_KEY[zone][key]
