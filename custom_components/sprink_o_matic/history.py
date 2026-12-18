"""The recorder's hourly statistics for the station inputs: the one read the runtime and the simulator share.

`values` reads; `hour_rows` (from the core) lays them out an hour a row."""
from __future__ import annotations

import datetime as dt

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant

from .core import hourly, input_table
from .core.hourly import Values, hour_rows

__all__ = ["Values", "hour_rows", "values"]


async def values(hass: HomeAssistant, entities: dict, first: dt.datetime, last: dt.datetime) -> Values:
    """Each station input's hourly statistic from `first` to `last` (inclusive), in the core's units: one
    recorder call per set of units asked for. Inputs not set, or with no statistic, are left out."""
    specs = [s for s in input_table.GLOBAL if entities.get(s.key) and s.statistic]
    groups: dict[str, list] = {}
    for spec in specs:
        groups.setdefault(repr(sorted((spec.units or {}).items())), []).append(spec)
    raw: dict[str, list[tuple[float, float | None]]] = {}
    end = last + dt.timedelta(hours=1)
    for group in groups.values():
        ids = {entities[s.key] for s in group}
        got = await get_instance(hass).async_add_executor_job(
            statistics_during_period, hass, first, end, ids, "hour", group[0].units, {s.statistic for s in group})
        for spec in group:
            raw[spec.key] = [(r["start"], r.get(spec.statistic)) for r in got.get(entities[spec.key], [])]
    unit_of = {key: (st.attributes.get("unit_of_measurement") if (st := hass.states.get(entities[key])) else None)
               for key in raw}
    return hourly.values(raw, unit_of)
