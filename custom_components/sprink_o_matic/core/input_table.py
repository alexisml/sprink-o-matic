"""Every input Sprink-O-Matic reads, as one table (F-223, F-224).

For each input: the entity domains it accepts, whether it is required, how
it is read (an hourly statistic from the recorder, the current state, or
both), how old its current state may be before it counts as unavailable,
and the id of its fallback when it is not set or can't be read. The form's
required marks, the hourly statistics and the age checks all come from
here; the help texts (translations) are keyed by the same input keys.

Age limits (D-42, Q-44) apply to the current state only, measured from its
last report. Hourly figures have none: a missing hour in the statistics is
already a gap.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Input:
    key: str
    domains: tuple[str, ...]
    required: bool = False
    multiple: bool = False
    max_age_min: float | None = None     # past this since its last report: unavailable
    statistic: str | None = None         # "mean" or "change": read hourly from the recorder
    units: dict[str, str] | None = None  # unit conversion for the statistic
    fallback: str = ""                   # what happens without it (optional inputs only)


SWITCHES = ("light", "switch", "binary_sensor", "input_boolean")

GLOBAL: tuple[Input, ...] = (
    Input("temperature", ("sensor",), required=True, statistic="mean", units={"temperature": "°C"}),
    Input("humidity", ("sensor",), required=True, statistic="mean"),
    Input("wind", ("sensor",), required=True, max_age_min=15, statistic="mean", units={"speed": "km/h"}),
    Input("gust", ("sensor",), required=True, max_age_min=15),
    Input("solar", ("sensor",), required=True, statistic="mean"),
    Input("pressure", ("sensor",), statistic="mean", units={"pressure": "kPa"}, fallback="from_elevation"),
    Input("rain_daily", ("sensor",), statistic="change", units={"distance": "mm"}, fallback="rain_gap"),
    # its age limit is for the night's 'raining now' check (D-35, roadmap step 3)
    Input("rain_rate", ("sensor",), max_age_min=15, statistic="mean", units={"speed": "mm/h"},
          fallback="rain_gap"),
    Input("raining", ("binary_sensor",), max_age_min=60, fallback="no_rain_wait"),
    Input("forecast", ("weather",), fallback="no_forecast"),
    Input("device_online", ("binary_sensor",), max_age_min=15, fallback="counts_online"),
    Input("valve_stuck", ("binary_sensor",), max_age_min=15, fallback="counts_not_stuck"),
    Input("daily_cap", ("binary_sensor",), multiple=True, max_age_min=15, fallback="counts_not_reached"),
    Input("device_limit", ("number",), fallback="night_waits"),
    Input("pause_while_on", SWITCHES, multiple=True, fallback="counts_off"),
    Input("wait_while_on", SWITCHES, multiple=True, fallback="counts_off"),
)

ZONE: tuple[Input, ...] = (
    Input("valve", ("switch",), required=True),
    Input("last_run_minutes", ("sensor",), fallback="own_count"),
    Input("soil", ("sensor",), max_age_min=180, fallback="soil_check_passes"),
)

_BY_KEY = {False: {i.key: i for i in GLOBAL}, True: {i.key: i for i in ZONE}}


def spec(key: str, zone: bool = False) -> Input:
    """The input `key`, among the zone inputs when `zone`; KeyError if there is none."""
    return _BY_KEY[zone][key]
