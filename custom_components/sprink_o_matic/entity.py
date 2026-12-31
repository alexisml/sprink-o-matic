"""What every Sprink-O-Matic entity shares: one device, translated names,
English entity ids (const.EXPLICIT_ENTITY_IDS) and updates on the runtime's signal."""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.util import slugify

from .const import DOMAIN, EXPLICIT_ENTITY_IDS, NAME
from .runtime import Runtime


def forget_removed_zones(hass: HomeAssistant, entry_id: str, runtime: Runtime) -> None:
    """The entities of a zone no longer in the settings go from the registry (D-92): Home Assistant keeps them there,
    "no longer provided", until someone deletes each by hand. Once every platform has added its own."""
    registry, zones = er.async_get(hass), {z.key for z in runtime.settings.zones}
    for e in er.async_entries_for_config_entry(registry, entry_id):
        if any(e.unique_id.startswith(x) and e.unique_id.removeprefix(x) not in zones for x in runtime.zoned):
            registry.async_remove(e.entity_id)


class SprinkEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    platform_domain: str = ""

    def __init__(self, runtime: Runtime, entry_id: str, key: str, zone: str | None = None) -> None:
        self.runtime = runtime
        self.zone = zone
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_{key}" + (f"_{zone}" if zone else "")
        if zone:
            runtime.zoned.add(self._attr_unique_id.removesuffix(zone))
            self._attr_translation_placeholders = {"zone": runtime.settings.zone(zone).name}
        if EXPLICIT_ENTITY_IDS:                  # a zone's part from its name (F-225: the key is a number)
            part = (slugify(runtime.settings.zone(zone).name) or zone) if zone else ""
            self.entity_id = f"{self.platform_domain}.{DOMAIN}_{key}" + (f"_{part}" if part else "")
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)}, name=NAME,
                                            entry_type=DeviceEntryType.SERVICE, sw_version=runtime.version)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, self.runtime.signal, self.async_write_ha_state))
