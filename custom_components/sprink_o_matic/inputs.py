"""What is read from Home Assistant for the night: each minute's snapshot and
the forecast. Reads only; its one service call is weather.get_forecasts
(a source rule checks).
"""
from __future__ import annotations

import collections
import datetime as dt
import math
from typing import Any

from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant

from .core import night as night_mod
from .core import state as S
from .core import tank as tank_mod
from .core.model import Settings

WIND_MEAN_MIN = 10            # the wind wait looks at a 10-minute mean
OFFLINE_AFTER_MIN = 5         # the controller counts as offline after this long


class Inputs:
    def __init__(self, hass: HomeAssistant, settings: Settings, entities: dict[str, Any]) -> None:
        self.hass, self.settings, self.entities = hass, settings, entities
        self._wind: collections.deque[tuple[dt.datetime, float]] = collections.deque()
        self._offline_since: dt.datetime | None = None

    # ---- single values ----------------------------------------------------------------------

    def number(self, entity_id: str | None) -> float | None:
        if not entity_id or (st := self.hass.states.get(entity_id)) is None:
            return None
        try:
            v = float(st.state)
        except ValueError:
            return None
        return v if math.isfinite(v) else None

    def on(self, entity_id: str | None) -> bool | None:
        st = self.hass.states.get(entity_id) if entity_id else None
        return None if st is None or st.state in ("unknown", "unavailable") else st.state == STATE_ON

    def any_on(self, key: str) -> bool:
        return any(self.on(e) for e in self.entities.get(key) or ())

    def zone(self, zone: str, key: str) -> str | None:
        return self.entities.get("zones", {}).get(zone, {}).get(key)

    # ---- the minute ---------------------------------------------------------------------------

    def snapshot(self, now: dt.datetime, t: tank_mod.Tank) -> night_mod.Snapshot:
        """What the night looks at this minute; `t` is the tank tonight draws from."""
        e, ts = self.entities, self.settings.tank
        return night_mod.Snapshot(
            now=now, tank_available_l=tank_mod.available_l(t, now, ts), tank_filling=t.filling,
            limit_min=self.number(e.get("device_limit")),
            open_valves=frozenset(z.valve for z in self.settings.zones if self.on(self.zone(z.key, "valve"))),
            wind_mean_kmh=self._wind_mean(now), gust_kmh=self.number(e.get("gust")),
            raining=self.on(e.get("raining")), pause_on=self.any_on("pause_while_on"),
            hold_on=self.any_on("wait_while_on"), device_ok=self._device_ok(now),
            valve_stuck=bool(self.on(e.get("valve_stuck"))), daily_cap=self.any_on("daily_cap"))

    def _wind_mean(self, now: dt.datetime) -> float | None:
        if (v := self.number(self.entities.get("wind"))) is not None:
            self._wind.append((now, v))
        while self._wind and now - self._wind[0][0] >= dt.timedelta(minutes=WIND_MEAN_MIN):
            self._wind.popleft()
        return sum(v for _, v in self._wind) / len(self._wind) if self._wind else None

    def _device_ok(self, now: dt.datetime) -> bool:
        if self.on(self.entities.get("device_online")) is not False:
            self._offline_since = None
            return True
        self._offline_since = self._offline_since or now
        return now - self._offline_since < dt.timedelta(minutes=OFFLINE_AFTER_MIN)

    # ---- the forecast -------------------------------------------------------------------------

    async def rain_ahead(self, start: dt.datetime) -> float | None:
        """Probability-weighted forecast rain for the next 48 h; None if there is none."""
        entity = self.entities.get("forecast")
        if not entity:
            return None
        try:
            got = await self.hass.services.async_call("weather", "get_forecasts", {"type": "hourly"},
                                                      target={"entity_id": entity}, blocking=True,
                                                      return_response=True)
        except Exception:                                    # noqa: BLE001 - no forecast is a known case
            return None
        rows = [(dt.datetime.fromisoformat(f["datetime"]), f.get("precipitation"), f.get("precipitation_probability"))
                for f in got.get(entity, {}).get("forecast", [])]
        return S.rain_ahead(rows, start)
