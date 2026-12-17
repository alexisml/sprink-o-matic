from __future__ import annotations

from homeassistant.components.switch import SwitchEntity

from .entity import SprinkEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities([ZoneSwitch(rt, entry.entry_id, key, z.key)
                        for key in ("zone_paused", "zone_skip_tonight") for z in rt.settings.zones])


class ZoneSwitch(SprinkEntity, SwitchEntity):
    """'Paused' holds a zone until turned off; 'skip tonight' is spent at the window's start."""

    platform_domain = "switch"

    @property
    def _field(self) -> str:
        return "paused" if self.translation_key == "zone_paused" else "skip"

    @property
    def is_on(self) -> bool:
        return self.zone in getattr(self.runtime.state, self._field)

    async def async_turn_on(self, **kwargs) -> None:
        self.runtime.set(**{self._field: getattr(self.runtime.state, self._field) | {self.zone}})

    async def async_turn_off(self, **kwargs) -> None:
        self.runtime.set(**{self._field: getattr(self.runtime.state, self._field) - {self.zone}})
