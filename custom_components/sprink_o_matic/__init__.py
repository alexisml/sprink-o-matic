"""Sprink-O-Matic: night irrigation inside a money budget.

It keeps the balance, books every valve run, reckons the tank and the money,
and plans each night. Only actuator.py may open a valve, and only in Live;
only notifier.py may send: the safety message in Live, the weekly reminder
in any mode but Off.

Home Assistant is imported only inside the entry points, so `core/` and its
tests work without Home Assistant installed.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ["select", "switch", "button", "sensor", "binary_sensor"]

try:                                     # set up from the UI only; the core's tests run without Home Assistant
    from homeassistant.helpers import config_validation as _cv

    from .const import DOMAIN as _DOMAIN

    CONFIG_SCHEMA = _cv.config_entry_only_config_schema(_DOMAIN)
except ImportError:
    pass


async def async_setup(hass: HomeAssistant, _config: dict) -> bool:
    """The simulator's and force irrigate's actions and websocket commands, there even before (or without) a
    loaded entry."""
    from . import force, simulate

    await simulate.async_setup(hass)
    await force.async_setup(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers import issue_registry as ir
    from homeassistant.loader import async_get_integration

    from . import simulate
    from .const import DOMAIN
    from .runtime import Runtime

    entities = er.async_get(hass)
    if old := entities.async_get_entity_id("number", DOMAIN, f"{entry.entry_id}_probe_trust"):
        entities.async_remove(old)                 # up to 2026.12.4; the trust is set in the settings (D-69)
    await simulate.async_load(hass, entry.entry_id)
    integration = await async_get_integration(hass, DOMAIN)
    from . import panel

    runtime = None
    try:
        runtime = Runtime(hass, entry.entry_id, dict(entry.options), version=str(integration.version))
        await runtime.async_start()
        entry.runtime_data = runtime
        await panel.async_register(hass, str(integration.version))
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)     # last: a retry can't load it twice
    except BaseException as err:             # the entry isn't loaded, so nothing would ever stop its runtime
        panel.async_unregister(hass)
        if runtime is not None:
            await runtime.async_stop()
        if isinstance(err, Exception):
            await _setup_failed(hass, entry, err)
        raise
    ir.async_delete_issue(hass, DOMAIN, f"{entry.entry_id}_setup_failed")
    return True


async def _setup_failed(hass: HomeAssistant, entry: ConfigEntry, err: Exception) -> None:
    """A stored setting nothing can use stops the setup (F-236): a repair, and Home Assistant's own line on the
    integration, say which. An error traced to none of them is told as it is."""
    from homeassistant.exceptions import ConfigEntryError
    from homeassistant.helpers import issue_registry as ir
    from homeassistant.util import dt as dt_util

    from . import words
    from .const import DOMAIN
    from .core import failed, fields, messages, model, state
    from .settings_edit import home_site

    now, stored = dt_util.now(), entry.options.get("settings") or {}

    def load(data: dict) -> model.Settings:
        return model.Settings.from_dict(fields.resolve(data, home_site(hass)))

    def run(data: dict) -> None:                           # what a setup works out with the settings
        s = load(data)
        fresh = state.new_day(state.new(s, now, fill_sensor=False), s, now.date())
        state.hours(fresh, s, [state.Hour(now)], now.tzinfo)
    problems = fields.check(stored)
    if not (named := failed.at_fault(stored, problems, run, err)):
        try:
            load(stored)
            return
        except Exception:                                  # noqa: BLE001 - they can't even be loaded: theirs, all
            if not (named := problems):
                return
    _LOGGER.error("the setup failed, and stored settings can't be used", exc_info=err)
    says = {"why": messages.render(fields.refusal(named), await words.async_messages(hass, hass.config.language))}
    ir.async_create_issue(hass, DOMAIN, f"{entry.entry_id}_setup_failed", is_fixable=False,
                          severity=ir.IssueSeverity.ERROR, translation_key="setup_failed",
                          translation_placeholders=says)
    raise ConfigEntryError(translation_domain=DOMAIN, translation_key="setup_failed",
                           translation_placeholders=says) from err


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    from . import simulate

    simulate.simulations(hass).stop(entry.entry_id)        # a running simulation ends at its next day
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        if entry.disabled_by is not None:                  # a reload keeps the page (panel.async_register)
            from . import panel

            panel.async_unregister(hass)
        rt = entry.runtime_data
        await rt.async_stop()
        if entry.disabled_by is not None and not hass.is_stopping and rt.state.ours:    # disabled (L2)
            from . import actuator

            await actuator.async_close_ours(hass, rt.entities, rt.state.ours)
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """A removed installation's last simulation goes with it, and a valve it opened and hadn't seen closed
    is switched off (L2), from the state it saved when it unloaded."""
    from homeassistant.helpers.storage import Store

    from . import actuator, panel, simulate
    from .const import DOMAIN
    from .runtime import STORE_VERSION

    panel.async_unregister(hass)
    await simulate.async_remove(hass, entry.entry_id)
    from homeassistant.helpers import issue_registry as ir
    for d, issue_id in list(ir.async_get(hass).issues):     # any of its repairs left behind
        if d == DOMAIN and issue_id.startswith(f"{entry.entry_id}_"):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
    saved = await Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_load() or {}
    if ours := saved.get("ours"):
        await actuator.async_close_ours(hass, entry.options.get("entities", {}), ours)
