"""Sprink-O-Matic: night irrigation inside a money budget.

It keeps the balance, books every valve run, reckons the tank and the money,
and plans each night. Modes Off and Dry run open nothing and send nothing;
only actuator.py may move a valve and only notifier.py may send, and this
build keeps both shut.

Home Assistant is imported only inside the entry points, so `core/` and its
tests work without Home Assistant installed.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

PLATFORMS = ["select", "switch", "button", "sensor", "binary_sensor"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    from homeassistant.loader import async_get_integration

    from .const import DOMAIN
    from .runtime import Runtime

    integration = await async_get_integration(hass, DOMAIN)
    runtime = Runtime(hass, entry.entry_id, dict(entry.options), version=str(integration.version))
    await runtime.async_start()
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    from . import panel

    await panel.async_register(hass, str(integration.version))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        from . import panel

        panel.async_unregister(hass)
        await entry.runtime_data.async_stop()
    return ok
