"""The probe trust (F-221, D-41), as a number: shown only when a zone has soil probes."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE

from .entity import SprinkEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    if rt.probes.zones:
        async_add_entities([ProbeTrust(rt, entry.entry_id, "probe_trust")])


class ProbeTrust(SprinkEntity, NumberEntity):
    """`probes.trust`: changing it is the same as changing it in Configure (Soil probes)."""

    platform_domain = "number"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 5
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    @property
    def native_value(self) -> float:
        return self.runtime.settings.probes.trust

    async def async_set_native_value(self, value: float) -> None:
        await self.runtime.async_set_probe_trust(value)
