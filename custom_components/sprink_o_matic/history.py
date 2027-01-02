"""The recorder's hourly statistics for the station inputs: the one read the runtime and the simulator share.

`values` reads; `hour_rows` (from the core) lays them out an hour a row. `extremes` reads the gust
entity's hourly maximum (C-4) and the wind's hourly range, which only the simulator uses. Nothing here
can move a valve or send a message."""
from __future__ import annotations

import datetime as dt

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant

from .core import hourly, input_table, rain
from .core.hourly import Values, hour_rows

__all__ = ["Values", "caught_up", "extremes", "hour_rows", "probes", "rain_since", "values"]

SPEED_UNITS = {"speed": "km/h"}


async def caught_up(hass: HomeAssistant) -> None:
    """Once the recorder has the hours up to now. It compiles those that Home Assistant was off for, and the one it
    stopped in, only after Home Assistant has started: until then they read as if the station had said nothing."""
    recorder = get_instance(hass)
    await recorder.async_recorder_ready.wait()
    await recorder.async_block_till_done()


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


async def rain_since(hass: HomeAssistant, entities: dict, first: dt.datetime, last: dt.datetime) -> dt.datetime | None:
    """The first hour from `first` to `last` that the gauge has; None: none."""
    got = await values(hass, {k: entities.get(k) for k in rain.GAUGES}, first, last)
    return min((dt.datetime.fromtimestamp(min(v), dt.UTC) for v in got.values() if v), default=None)


async def probes(hass: HomeAssistant, ids: set[str], first: dt.datetime, last: dt.datetime
                 ) -> dict[str, dict[dt.datetime, tuple[float, float, float]]]:
    """Each soil probe's hourly (mean, lowest, highest) reading from `first` to `last` (inclusive), by the hour's start,
    as its sensor gives it. Only what the recorder keeps: nothing for a probe without a state class."""
    got = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, first, last + dt.timedelta(hours=1), ids, "hour", None, {"mean", "min", "max"})
    return {e: {dt.datetime.fromtimestamp(r["start"], dt.UTC): (r["mean"], r["min"], r["max"]) for r in rows
                if None not in (r.get("mean"), r.get("min"), r.get("max"))} for e, rows in got.items()}


async def extremes(hass: HomeAssistant, entities: dict, first: dt.datetime, last: dt.datetime
                   ) -> tuple[dict[dt.datetime, float], dict[dt.datetime, tuple[float, float]]]:
    """In one recorder call, from `first` to `last` (inclusive) by the hour's start, in km/h: the gust
    entity's hourly maximum, and the wind entity's hourly lowest and highest reading. Empty without the
    input or with none kept."""
    ids = {e for k in ("gust", "wind") if (e := entities.get(k))}
    if not ids:
        return {}, {}
    got = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, first, last + dt.timedelta(hours=1), ids, "hour", SPEED_UNITS, {"min", "max"})

    def rows(key: str):
        return [(dt.datetime.fromtimestamp(r["start"], dt.UTC), r) for r in got.get(entities.get(key), [])]

    gusts = {t: r["max"] for t, r in rows("gust") if r.get("max") is not None}
    winds = {t: (r["min"], r["max"]) for t, r in rows("wind") if None not in (r.get("min"), r.get("max"))}
    return gusts, winds
