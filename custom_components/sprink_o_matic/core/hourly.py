"""The station's hourly rows, from the recorder's hourly statistics.

One builder for the runtime and the simulator, so the two can't drift. The recorder read itself is in the
Home Assistant layer (`history.values`); here the values are converted and laid out an hour a row."""
from __future__ import annotations

import datetime as dt
from typing import Callable

from . import clock, input_table, rain, units
from .state import Hour

Values = dict[str, dict[float, float]]          # input key -> {hour start timestamp: value}


def values(raw: dict[str, list[tuple[float, float | None]]], unit_of: dict[str, str | None]) -> Values:
    """The recorder's (hour start timestamp, value) pairs per input, in the core's units. The recorder
    converts every unit it knows (the input table's `units`); irradiance it can't, so it is converted
    here from the entity's unit. A value that can't be had (None, or a unit unknown) is left out."""
    live = {spec.key: spec.live for spec in input_table.GLOBAL}
    out: Values = {}
    for key, pairs in raw.items():
        kind = live.get(key)
        out[key] = {ts: x for ts, value in pairs if value is not None
                    and (x := units.convert(kind, value, unit_of.get(key)) if kind == "irradiance" else value)
                    is not None}
    return out


def hour_rows(v: Values, first: dt.datetime, last: dt.datetime, *, source: rain.Source | None,
              forecast_mm: Callable[[dt.datetime], float | None] | None) -> list[Hour]:
    """One row per hour from that of `first` to `last` (inclusive), the recorder's hours (`clock.hour`); missing values
    are None. The rain by its source (`rain.source`): a gauge's hour (`rain.gauge_hour`), the forecast's record for
    that hour (`forecast_mm`; None: none kept, unknown), or with no source unknown."""
    rows, h = [], clock.hour(first)
    while h <= last:
        ts = h.timestamp()

        def get(key: str, ts: float = ts) -> float | None:
            return v.get(key, {}).get(ts)

        if source is rain.Source.GAUGE:
            mm = rain.gauge_hour(get("rain_daily"), get("rain_rate"))
        elif source is rain.Source.FORECAST and forecast_mm is not None:
            mm = forecast_mm(h)
        else:
            mm = None
        rows.append(Hour(h, t_c=get("temperature"), rh_pct=get("humidity"), wind_kmh=get("wind"),
                         solar_wm2=get("solar"), p_kpa=get("pressure"), rain_mm=mm))
        h += dt.timedelta(hours=1)
    return rows
