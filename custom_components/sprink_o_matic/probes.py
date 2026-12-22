"""Soil probes as Home Assistant reports them (F-221): the core's readings.

Each probe's readings are kept as they arrive, an hour of them (kept across a reload, not a restart: after
a restart the current state stands for the hour). A low battery is read from a battery binary sensor on the
probe's own device, when its integration has one: nothing to set. The unit says what kind of probe it is: a
soil moisture (%) or another integration's water balance (mm, cm or in; Q-37). The rules are the core's
(core/dryness.py).
"""
from __future__ import annotations

import collections
import datetime as dt
import math
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .core import dryness, units

SAMPLES = "sprink_o_matic_probe_samples"
HOUR = dt.timedelta(hours=1)
BALANCE_UNITS = ("mm", "cm", "in")


def is_rain(attributes: dict) -> bool:
    """A rain total, by its attributes: in mm like a water balance, but read as dryness it waters wet soil."""
    return attributes.get("device_class") == "precipitation" or attributes.get("state_class") == "total_increasing"


def kind(attributes: dict) -> dryness.Kind | None:
    """A soil moisture probe reports a percentage, or is a moisture sensor (P2); a water balance, a depth of
    water that is no rain total. None: neither, never read."""
    unit = attributes.get("unit_of_measurement")
    if unit == "%" or attributes.get("device_class") == "moisture":
        return dryness.Kind.MOISTURE
    return dryness.Kind.BALANCE if unit in BALANCE_UNITS and not is_rain(attributes) else None


def measured(st: State) -> float | None:
    """The state's number, a water balance's in mm; None when it is no number or no probe's unit."""
    try:
        v = float(st.state)
    except ValueError:
        return None
    if not math.isfinite(v) or (of := kind(st.attributes)) is None:
        return None
    return v if of is dryness.Kind.MOISTURE else units.convert("distance", v, st.attributes["unit_of_measurement"])


def entities_of(entities: dict[str, Any]) -> dict[str, list[str]]:
    """Each zone's probes, as set in its inputs."""
    return {z: list(e.get("probes") or ()) for z, e in entities.get("zones", {}).items() if e.get("probes")}


class ProbeReader:
    def __init__(self, hass: HomeAssistant, entities: dict[str, Any]) -> None:
        self.hass = hass
        self.zones = entities_of(entities)
        self._samples: dict[tuple[str, dryness.Kind], collections.deque] = hass.data.setdefault(SAMPLES, {})

    @property
    def all(self) -> list[str]:
        return [e for ids in self.zones.values() for e in ids]

    def sample(self, st: State, when: dt.datetime) -> None:
        """A probe reported: keep its value (a number; anything else is no reading)."""
        if (v := measured(st)) is not None:
            q = self._samples.setdefault((st.entity_id, kind(st.attributes)), collections.deque())
            q.append((when, v))
            while q and q[0][0] < when - HOUR:
                q.popleft()

    def readings(self, now: dt.datetime) -> dict[str, list[dryness.Reading]]:
        return {z: [self._reading(e, now) for e in ids] for z, ids in self.zones.items()}

    def _reading(self, entity_id: str, now: dt.datetime) -> dryness.Reading:
        st = self.hass.states.get(entity_id)
        of = kind(st.attributes) if st is not None else None
        if st is None or of is None or st.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):   # no reading now, whatever
            return dryness.Reading(entity_id, (), None, kind=of or dryness.Kind.MOISTURE)     # the hour held
        rows = tuple((t, v) for t, v in self._samples.get((entity_id, of), ()) if t >= now - HOUR)
        if not rows and (v := measured(st)) is not None:        # nothing in the hour: the current state stands
            rows = ((st.last_reported, v),)
        return dryness.Reading(entity_id, rows, st.last_reported if rows else None, self._battery_low(entity_id), of)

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
