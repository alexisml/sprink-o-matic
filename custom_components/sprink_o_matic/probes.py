"""Soil probes as Home Assistant reports them (F-221): the core's readings.

Each probe's readings are kept as they arrive, an hour of them (kept across a reload, not a restart: after
a restart the current state stands for the hour). A low battery is read from a battery binary sensor on the
probe's own device, when its integration has one: nothing to set. The rules are the core's (core/dryness.py).
"""
from __future__ import annotations

import collections
import datetime as dt
import math
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .core import dryness

SAMPLES = "sprink_o_matic_probe_samples"
HOUR = dt.timedelta(hours=1)


def unit_ok(attributes: dict) -> bool:
    """A soil moisture probe reports a percentage, or is a moisture sensor (P2)."""
    return attributes.get("unit_of_measurement") == "%" or attributes.get("device_class") == "moisture"


def entities_of(entities: dict[str, Any]) -> dict[str, list[str]]:
    """Each zone's probes, as set in its inputs."""
    return {z: list(e.get("probes") or ()) for z, e in entities.get("zones", {}).items() if e.get("probes")}


class ProbeReader:
    def __init__(self, hass: HomeAssistant, entities: dict[str, Any]) -> None:
        self.hass = hass
        self.zones = entities_of(entities)
        self._samples: dict[str, collections.deque] = hass.data.setdefault(SAMPLES, {})

    @property
    def all(self) -> list[str]:
        return [e for ids in self.zones.values() for e in ids]

    def sample(self, entity_id: str, value: Any, when: dt.datetime) -> None:
        """A probe reported: keep its value (a number; anything else is no reading)."""
        try:
            v = float(value)
        except (TypeError, ValueError):
            return
        if math.isfinite(v):
            q = self._samples.setdefault(entity_id, collections.deque())
            q.append((when, v))
            while q and q[0][0] < when - HOUR:
                q.popleft()

    def readings(self, now: dt.datetime) -> dict[str, list[dryness.Reading]]:
        return {z: [self._reading(e, now) for e in ids] for z, ids in self.zones.items()}

    def _reading(self, entity_id: str, now: dt.datetime) -> dryness.Reading:
        st = self.hass.states.get(entity_id)
        if st is None or st.state in (STATE_UNKNOWN, STATE_UNAVAILABLE) or not unit_ok(st.attributes):
            return dryness.Reading(entity_id, (), None, False)      # no reading now, whatever the hour held
        rows = tuple((t, v) for t, v in self._samples.get(entity_id, ()) if t >= now - HOUR)
        if not rows and st is not None:                 # nothing in the hour: the current state stands
            try:
                v = float(st.state)
            except ValueError:
                v = math.nan
            rows = ((st.last_reported, v),) if math.isfinite(v) else ()
        reported = st.last_reported if st is not None and rows else None
        return dryness.Reading(entity_id, rows, reported, self._battery_low(entity_id))

    def _battery_low(self, entity_id: str) -> bool:
        ents = er.async_get(self.hass)
        entry = ents.async_get(entity_id)
        if entry is None or entry.device_id is None or dr.async_get(self.hass).async_get(entry.device_id) is None:
            return False
        for other in er.async_entries_for_device(ents, entry.device_id):
            if other.domain == "binary_sensor" and (other.device_class or other.original_device_class) \
                    == BinarySensorDeviceClass.BATTERY:
                st = self.hass.states.get(other.entity_id)
                if st is not None and st.state == STATE_ON:
                    return True
        return False
