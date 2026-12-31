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
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.exceptions import ConfigEntryError

    from .core.fields import Problem

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ["select", "switch", "button", "sensor", "binary_sensor"]
GONE = (("number", "probe_trust"),       # up to 2026.12.4; the trust is set in the settings (D-69)
        ("sensor", "simulation"))        # up to 2026.12.8; a run's report goes only to who asked (D-78)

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

    from .const import DOMAIN
    from .entity import forget_removed_zones
    from .runtime import Runtime
    from .settings_edit import unusable

    entities = er.async_get(hass)
    for platform, key in GONE:
        if old := entities.async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}"):
            entities.async_remove(old)
    await _forget_kept_report(hass, entry.entry_id)
    integration = await async_get_integration(hass, DOMAIN)
    from . import panel

    runtime = None
    try:
        options = dict(entry.options)
        if (odd := unusable(options)) and (options := await _last_usable(hass, entry.entry_id)) is None:
            raise await _setup_failed(hass, entry, odd)
        runtime = Runtime(hass, entry.entry_id, options, version=str(integration.version), unusable=odd)
        await runtime.async_start()
        entry.runtime_data = runtime
        await panel.async_register(hass, str(integration.version))
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)     # last: a retry can't load it twice
    except BaseException:                    # the entry isn't loaded, so nothing would ever stop its runtime
        panel.async_unregister(hass)
        if runtime is not None:
            await runtime.async_stop()
        raise
    forget_removed_zones(hass, entry.entry_id, runtime)
    ir.async_delete_issue(hass, DOMAIN, f"{entry.entry_id}_setup_failed")
    return True


async def _forget_kept_report(hass: HomeAssistant, entry_id: str) -> None:
    """Up to 2026.12.8 the last simulation's report was kept in a file of its own (D-78). One that can't be deleted
    does no harm: it is logged, and tried again at the next setup."""
    from homeassistant.helpers.storage import Store

    from .const import DOMAIN

    old = Store(hass, 1, f"{DOMAIN}.{entry_id}.simulation")
    try:
        await old.async_remove()
    except OSError as err:
        _LOGGER.warning("the last report of an older release, %s, can't be deleted: %s", old.key, err)


async def _last_usable(hass: HomeAssistant, entry_id: str) -> dict[str, Any] | None:
    """The settings and inputs that last worked, as the state keeps them (D-93); None when it has none that still do."""
    from homeassistant.helpers.storage import Store

    from .const import DOMAIN
    from .runtime import STORE_VERSION
    from .settings_edit import unusable

    kept = await Store(hass, STORE_VERSION, f"{DOMAIN}.{entry_id}").async_load()
    got = kept.get("options") if isinstance(kept, dict) else None
    return got if isinstance(got, dict) and {"settings", "entities"} <= got.keys() and not unusable(got) else None


async def _setup_failed(hass: HomeAssistant, entry: ConfigEntry, problems: list[Problem]) -> ConfigEntryError:
    """Stored settings or inputs nothing can use stop the setup (F-236) when none that worked are kept (D-93): a
    repair says which, all of them at once, and so does Home Assistant's own line on the integration (the error
    returned)."""
    from homeassistant.exceptions import ConfigEntryError
    from homeassistant.helpers import issue_registry as ir

    from . import words
    from .const import DOMAIN
    from .core import fields, messages

    _LOGGER.error("the setup stopped: these stored settings can't be used: %s", ", ".join(p.path for p in problems))
    says = {"why": messages.render(fields.refusal(problems), await words.async_messages(hass, hass.config.language))}
    ir.async_create_issue(hass, DOMAIN, f"{entry.entry_id}_setup_failed", is_fixable=False,
                          severity=ir.IssueSeverity.ERROR, translation_key="setup_failed",
                          translation_placeholders=says)
    return ConfigEntryError(translation_domain=DOMAIN, translation_key="setup_failed", translation_placeholders=says)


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
    """A valve a removed installation opened and hadn't seen closed is switched off (L2), from the state it saved
    when it unloaded. A report an older version kept goes too, if no setup has removed it since."""
    from homeassistant.helpers.storage import Store

    from . import actuator, panel
    from .const import DOMAIN
    from .runtime import STORE_VERSION

    panel.async_unregister(hass)
    await _forget_kept_report(hass, entry.entry_id)
    from homeassistant.helpers import issue_registry as ir
    for d, issue_id in list(ir.async_get(hass).issues):     # any of its repairs left behind
        if d == DOMAIN and issue_id.startswith(f"{entry.entry_id}_"):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
    saved = await Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_load() or {}
    if ours := saved.get("ours"):
        await actuator.async_close_ours(hass, entry.options.get("entities", {}), ours)
