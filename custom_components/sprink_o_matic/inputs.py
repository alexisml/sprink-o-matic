"""What is read from Home Assistant for the night: each minute's snapshot and
the forecast. Reads only; its one service call is weather.get_forecasts
(a source rule checks). Inputs are read by their key in the input table, so
a measurement silent past its age limit reads as unknown, like an unavailable one.
"""
from __future__ import annotations

import collections
import datetime as dt
import math
from collections.abc import Iterable
from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .core import input_table, limit, meter, rain, units
from .core import night as night_mod
from .core import state as S
from .core.model import Settings

RAIN_SAMPLES = "sprink_o_matic_rain_samples"     # hass.data: the daily totals read, per entity


def named(hass: HomeAssistant, ids: Iterable[str]) -> dict[str, str]:
    """What Home Assistant calls each of these entities; one with no state has the registry's name, or else none."""
    reg = er.async_get(hass)

    def name(e: str) -> str | None:
        if (st := hass.states.get(e)) is not None:
            return st.name
        return None if (known := reg.async_get(e)) is None else known.name or known.original_name
    return {e: said for e in ids if (said := name(e))}


class Inputs:
    def __init__(self, hass: HomeAssistant, settings: Settings, entities: dict[str, Any]) -> None:
        self.hass, self.settings, self.entities = hass, settings, entities
        self._wind: collections.deque[tuple[dt.datetime, float]] = collections.deque()
        # the daily total's last readings (D-35, `rain.KEPT_MIN`), per entity; kept across a reload, not a restart
        self._rain_total: dict[str, list] = hass.data.setdefault(RAIN_SAMPLES, {})
        self.started_at = dt_util.now()          # the night's start-up grace counts from here
        self.forecast_failed = False             # the last forecast call failed (F-224)

    # ---- single values ----------------------------------------------------------------------

    def number(self, key: str, zone: str | None = None, now: dt.datetime | None = None,
               aged_as: str | None = None) -> float | None:
        """Input `key` (of `zone`, for a zone input) as a number; None if unset, unknown or stale at `now`
        (`aged_as`: by that input's age limit)."""
        if (st := self._fresh(key, zone, now, aged_as)) is None:
            return None
        try:
            v = float(st.state)
        except ValueError:
            return None
        if math.isfinite(v) and (kind := input_table.spec(key, zone is not None).live):
            return units.convert(kind, v, st.attributes.get("unit_of_measurement"))
        return v if math.isfinite(v) else None

    def on(self, key: str, zone: str | None = None) -> bool | None:
        """Input `key` (of `zone`, for a zone input) as on/off; None if unset or unknown."""
        st = self._fresh(key, zone)
        return None if st is None else st.state == STATE_ON

    def any_on(self, key: str) -> bool:
        """Any of the entities of a multiple input is on (unknown ones count as off)."""
        return any((st := self._state(e)) is not None and st.state == STATE_ON for e in self.entities.get(key) or ())

    def _fresh(self, key: str, zone: str | None = None, now: dt.datetime | None = None,
               aged_as: str | None = None) -> State | None:
        """The input's state, or None if unset, unknown, or a measurement past its age limit at `now`."""
        entity_id = (self.entities.get("zones", {}).get(zone, {}) if zone else self.entities).get(key)
        st = self._state(entity_id)
        limit_of = input_table.spec(aged_as) if aged_as else input_table.spec(key, zone is not None)
        if st is None or input_table.fresh(limit_of, st.last_reported, now or dt_util.utcnow()):
            return st
        return None

    def tank(self, now: dt.datetime) -> dict:
        """The tank's sensors for `S.tank_minute` (F-227): the level as (litres, when reported), in litres or in
        % of the tank's size, and the fill flow in L/min (its own sensor's, else that of a supply meter before the
        tank, F-073) and when it was reported; each None when not set, stale, unavailable or in a
        unit that can't be read; whether each is set; and `down`: every one set is unavailable or can't be read,
        not merely with nothing new to report (`fill_down`: every fill flow sensor)."""
        def litres(st: State | None) -> float | None:
            try:
                v = float(st.state) if st is not None else math.nan
            except ValueError:
                v = math.nan
            if not math.isfinite(v):
                return None
            unit = st.attributes.get("unit_of_measurement")
            return v / 100 * (self.settings.tank.capacity_l or 0.0) if unit == "%" else units.convert("volume", v, unit)

        def reads(key: str) -> bool:                    # whatever its age
            st = self._state(self.entities.get(key))
            return st is not None and self.number(key, now=st.last_reported, aged_as="tank_fill") is not None

        st = self._fresh("tank_level", now=now)
        level = None if (v := litres(st)) is None else (v, st.last_reported)
        level_set = bool(self.entities.get("tank_level"))
        fills = meter.fill_inputs(self.settings, self.entities)
        by, fill = next(((k, v) for k in fills if (v := self.number(k, now=now, aged_as="tank_fill")) is not None),
                        (None, None))
        fill_at = by and self._state(self.entities.get(by)).last_reported
        return {"level": level, "fill": fill, "fill_at": fill_at,
                "fill_shared": (by or next(iter(fills), None)) == "supply_flow",
                "level_set": level_set, "fill_set": bool(fills),
                "down": (level_set or bool(fills)) and litres(self._state(self.entities.get("tank_level"))) is None
                and not any(map(reads, fills)), "fill_down": not any(map(reads, fills))}

    def meters(self) -> dict[str, tuple[meter.Reading | None, meter.Reading | None]]:
        """Each water meter set (F-214), as `meter.read_all` takes them: its total in L and its flow in L/min."""
        def reading(entity: str | None, key: str, zone: str | None) -> meter.Reading | None:
            return (entity, self.number(key, zone)) if entity else None
        out = {}
        for k, (total, flow) in meter.entities_of(self.entities).items():
            kind, zone = ("supply", None) if k == meter.SUPPLY else ("meter", k)
            out[k] = (reading(total, f"{kind}_total", zone), reading(flow, f"{kind}_flow", zone))
        return out

    def read_all(self, now: dt.datetime) -> dict[str, list[dict]]:
        """Every set input as read now, for the panel's debug view: each entity's state, unit, minutes since
        its last report, and whether it is within its age limit. Zone inputs as '<zone>.<input>'."""
        out: dict[str, list[dict]] = {}
        sets = [(s, None, self.entities.get(s.key)) for s in input_table.GLOBAL]
        sets += [(s, z, zone.get(s.key)) for z, zone in self.entities.get("zones", {}).items()
                 for s in input_table.ZONE]
        for spec, zone, ids in sets:
            if not ids:
                continue
            rows = []
            for e in [ids] if isinstance(ids, str) else ids:
                st = self.hass.states.get(e)
                age = None if st is None else round((now - st.last_reported).total_seconds() / 60, 1)
                rows.append({"entity": e, "state": None if st is None else st.state,
                             "unit": None if st is None else st.attributes.get("unit_of_measurement"),
                             "age_min": age, "max_age_min": spec.max_age_min,
                             "fresh": st is not None and input_table.fresh(spec, st.last_reported, now)})
            out[f"{zone}.{spec.key}" if zone else spec.key] = rows
        return out

    def lacks(self, now: dt.datetime, issues: tuple[input_table.Issue, ...],
              ignored: frozenset[str]) -> tuple[input_table.Lack, ...]:
        """The inputs that can't be read now and the repairs about one, for the panel (`input_table.lacks`)."""
        ids = {e for _, _, e in input_table.chosen(self.entities)}
        known = {e: st for e in ids if (st := self.hass.states.get(e)) is not None}
        seen = {e: (st.state, st.last_reported) for e, st in known.items() if st.state != STATE_UNAVAILABLE}
        return input_table.lacks(
            self.entities, seen, named(self.hass, ids), now, down=self.controller_down(),
            issues=issues, ignored=ignored)

    def silent(self) -> tuple[str, ...]:
        """The entities a night reads (`input_table.AWAITED`) that have no value, by name: not loaded yet, or gone."""
        ids = [e for _, spec, e in input_table.chosen(self.entities)
               if spec.key in input_table.AWAITED and self._state(e) is None]
        names = named(self.hass, ids)
        return tuple(names.get(e, e) for e in dict.fromkeys(ids))

    def starting(self, now: dt.datetime) -> bool:
        """Home Assistant has just started: its entities may still be unknown, as the night allows for too."""
        return now - self.started_at < dt.timedelta(minutes=night_mod.START_GRACE_MIN)

    def _state(self, entity_id: str | None) -> State | None:
        st = self.hass.states.get(entity_id) if entity_id else None
        return None if st is None or st.state in (STATE_UNKNOWN, STATE_UNAVAILABLE) else st

    # ---- the minute ---------------------------------------------------------------------------

    def snapshot(self, now: dt.datetime, water: tuple[float, bool]) -> night_mod.Snapshot:
        """What the night looks at this minute; `water` is what it reads of its tank (`S.night_water`)."""
        available, filling = water
        return night_mod.Snapshot(
            now=now, tank_available_l=available, tank_filling=filling,
            controller_limit_min=self.number("device_limit"),
            open_valves=frozenset(z.valve for z in self.settings.zones if self.on("valve", z.key)),
            timed_valves=frozenset(z.valve for z in self.settings.zones
                                   if self.entities.get("zones", {}).get(z.key, {}).get("run_time")),
            wind_mean_kmh=self._wind_mean(now), gust_kmh=self.number("gust", now=now),
            raining=self.on("raining"), raining_set=bool(self.entities.get("raining")),
            rain_rate_mmh=self.number("rain_rate", now=now), rain_rise=self._rain_rise(now),
            rain_total_silent_min=self._rain_silent(now),
            rain_gauge_set=bool(self.entities.get("rain_daily") or self.entities.get("rain_rate")),
            pause_on=self.any_on("pause_while_on"),
            hold_on=self.any_on("wait_while_on"), controller_down=self.controller_down(),
            started_at=self.started_at,
            valve_stuck=night_mod.fault(self.on("valve_stuck")), daily_cap=self.any_on("daily_cap"))

    def sample_rain(self, now: dt.datetime) -> None:
        """Read the daily total, every minute whether or not a night runs (the rules are the core's)."""
        if entity := self.entities.get("rain_daily"):
            self._rain_total[entity] = rain.sample(self._rain_total.get(entity, []), now.astimezone(dt.UTC),
                                                   self.number("rain_daily", now=now))

    def sample_hour(self, now: dt.datetime) -> None:
        """The reading on the hour: what falls after it is the next hour's, as in the recorder's hours."""
        self.sample_rain(now.replace(second=0, microsecond=0))

    def rained(self, hour: dt.datetime) -> tuple[dt.datetime, dt.datetime] | None:
        """When in the hour the gauge first and last rose, as read; None when it didn't, or wasn't read then."""
        return rain.span(self._rain_samples(), hour, hour + dt.timedelta(hours=1))

    def _rain_rise(self, now: dt.datetime) -> tuple[float, float] | None:
        """The daily total's rise over the last hour (mm, minutes covered); None when it can't be told."""
        return rain.rise(self._rain_samples(), now, input_table.spec("rain_daily").max_age_min)

    def _rain_samples(self) -> list[tuple[dt.datetime, float]]:
        entity = self.entities.get("rain_daily")
        return self._rain_total.get(entity, []) if entity else []

    def rain_now(self, state: S.State, now: dt.datetime) -> rain.Now:
        """The rain the balance hasn't counted yet, from where it takes it (D-95): the gauge as it reads now, or the
        forecast's figure for this hour."""
        least = self.settings.waits.rain_min_mmh
        if rain.source(self.entities) is rain.Source.FORECAST:
            this_hour = now.astimezone(dt.UTC).replace(minute=0, second=0, microsecond=0)
            fell = S.forecast_rain(state, this_hour) or 0.0
            return rain.Now(raining=fell > 0 and bool(rain.measured(least, fell, None)), forecast=True)
        since = state.last_hour + dt.timedelta(hours=1) if state.last_hour else now
        return rain.now(self._rain_samples(), since, now,
                        min_mmh=least, rate_mmh=self.number("rain_rate", now=now),
                        rose=self._rain_rise(now))

    def _rain_silent(self, now: dt.datetime) -> float | None:
        """Minutes since the daily total last reported, when past its age limit; None otherwise."""
        st = self._state(self.entities.get("rain_daily"))
        limit = input_table.spec("rain_daily").max_age_min
        if st is None or limit is None:
            return None
        silent = (now - st.last_reported).total_seconds() / 60
        return silent if silent > limit else None

    def _wind_mean(self, now: dt.datetime) -> float | None:
        if (v := self.number("wind", now=now)) is not None:
            self._wind.append((now.astimezone(dt.UTC), v))
        self._wind = collections.deque(night_mod.wind_window(self._wind, now))
        return night_mod.wind_mean(self._wind)

    def controller_down(self) -> tuple[str, ...]:
        """What each set controller input reads (None: can't be read); the rule is the core's."""
        read = {}
        for key in ("device_online", "valve_stuck", "daily_cap"):
            if ids := self.entities.get(key):
                read[key] = tuple(None if (st := self._state(e)) is None else st.state == STATE_ON
                                  for e in ([ids] if isinstance(ids, str) else ids))
        for z in self.settings.zones:                          # a valve that can't be read (F-224)
            if valve := self.entities.get("zones", {}).get(z.key, {}).get("valve"):
                read[f"valve.{z.key}"] = (None if (st := self._state(valve)) is None else st.state == STATE_ON,)
        return night_mod.controller_down(read)

    # ---- the forecast -------------------------------------------------------------------------

    async def rain_ahead(self, start: dt.datetime) -> float | None:
        """Probability-weighted forecast rain for the next 48 h; None if there is none."""
        rows = await self.forecast_rows()
        return None if rows is None else S.rain_ahead(rows, start)

    async def daily_forecast(self) -> list[limit.Day]:
        """The weather entity's daily forecast (F-200, D-58): each day's highs, lows and rain. Empty when
        there is no forecast set, it has no daily forecast, or the call fails (the normals stand in)."""
        entity = self.entities.get("forecast")
        if not entity:
            return []
        try:
            got = await self._forecasts(entity, "daily")
        except Exception:                                    # noqa: BLE001 - no daily forecast: the normals
            return []
        st = self.hass.states.get(entity)
        attrs = st.attributes if st else {}
        return limit.parse_daily(got.get(entity, {}).get("forecast", []), attrs.get("temperature_unit"),
                                 attrs.get("precipitation_unit"), dt_util.get_default_time_zone())

    async def _forecasts(self, entity: str, kind: str) -> dict:
        """The one service call: the weather entity's forecast of `kind` (hourly or daily)."""
        return await self.hass.services.async_call("weather", "get_forecasts", {"type": kind},
                                                   target={"entity_id": entity}, blocking=True, return_response=True)

    def et0_days(self) -> list[float]:
        """The ET0 forecast entity's days (limit.et0_entity_days); empty when none is set or it reads nothing."""
        st = self._state(self.entities.get("et0_forecast"))
        return limit.et0_entity_days(st.state, dict(st.attributes)) if st else []

    async def forecast_rows(self) -> list[tuple[dt.datetime, float | None, float | None]] | None:
        """The weather entity's hourly forecast as (time, mm, probability %) rows; None if there is none."""
        entity = self.entities.get("forecast")
        self.forecast_failed = False
        if not entity:
            return None
        try:
            got = await self._forecasts(entity, "hourly")
        except Exception:                                    # noqa: BLE001 - a failed call is a known case
            self.forecast_failed = True
            return None
        st = self.hass.states.get(entity)
        unit = st.attributes.get("precipitation_unit") if st else None              # the entity's (F-223)
        return rain.parse_forecast(got.get(entity, {}).get("forecast", []), unit)
