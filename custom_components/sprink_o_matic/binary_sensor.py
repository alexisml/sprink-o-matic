from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .core.model import Care
from .entity import SprinkEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities([AlertSensor(rt, entry.entry_id, "alert"), YoloSensor(rt, entry.entry_id, "yolo")])


class AlertSensor(SprinkEntity, BinarySensorEntity):
    """One alert at a time, by priority; the text is an attribute."""

    platform_domain = "binary_sensor"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self) -> bool:
        return self.runtime.alert() is not None

    @property
    def extra_state_attributes(self) -> dict:
        return {"text": self.runtime.alert() or ""}


class YoloSensor(SprinkEntity, BinarySensorEntity):
    platform_domain = "binary_sensor"

    @property
    def is_on(self) -> bool:
        return self.runtime.state.care is Care.YOLO
