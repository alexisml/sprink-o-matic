"""The only code that may move a valve. Opening needs the mode to be Live and this build to offer Live; Off
and Dry run never open a valve. Closing a valve we opened (core/guard.py: until it is seen closed) is let
through in every mode: closing is never unsafe (after the gate, L1).

Open: the zone's run-time number, when one is set, gets the pass's minutes rounded up (the controller's own
timer then closes the valve), then the valve's switch is turned on. A run-time number in another unit than
minutes is refused, and the valve isn't opened. Close: the switch is turned off. The night checks the
valve's own report of open and closed (night.py); a call that fails is logged, and the night then sees the
valve not open, or not closed, and acts as it does for any valve that disobeys."""
from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError

from . import const
from .core import night as night_mod
from .core.model import Mode

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .runtime import Runtime

_LOGGER = logging.getLogger(__name__)


def is_open(rt: Runtime) -> bool:
    return rt.state.mode is Mode.LIVE and Mode.LIVE in const.AVAILABLE_MODES


async def async_do(rt: Runtime, action: night_mod.Open | night_mod.Close) -> bool:
    """Carry out an Open or Close; False when refused (nothing is called) or a call failed."""
    if rt.closed:                                       # unloaded: another runtime, or none, has the valves now
        return False
    ours = isinstance(action, night_mod.Close) and action.zone in rt.state.ours
    if not (is_open(rt) or ours):
        _LOGGER.error("valve action refused in mode %s: %s", rt.state.mode, action)
        return False
    zone = rt.entities["zones"].get(action.zone, {})
    if ours and (mine := rt.state.ours[action.zone].entity):
        zone = {**zone, "valve": mine}                  # ours: the valve we opened, even if the zone changed
    if not zone.get("valve"):
        _LOGGER.error("no valve for %s", action)
        return False
    try:
        if isinstance(action, night_mod.Open):
            if run_time := zone.get("run_time"):
                st = rt.hass.states.get(run_time)
                unit = st.attributes.get("unit_of_measurement") if st is not None else None
                if unit not in const.RUN_TIME_UNITS:
                    _LOGGER.warning("%s is in %s, not minutes: %s not opened", run_time, unit, zone["valve"])
                    return False
                await rt.hass.services.async_call("number", "set_value", {
                    "entity_id": run_time, "value": math.ceil(action.minutes)}, blocking=True)
            await rt.hass.services.async_call("switch", "turn_on", {"entity_id": zone["valve"]}, blocking=True)
        else:
            await rt.hass.services.async_call("switch", "turn_off", {"entity_id": zone["valve"]}, blocking=True)
    except (HomeAssistantError, vol.Invalid) as err:
        _LOGGER.warning("%s of %s failed: %s", type(action).__name__, zone["valve"], err)
        return False
    return True


async def async_close_ours(hass: HomeAssistant, entities: dict[str, Any], ours: dict[str, Any]) -> None:
    """The entry is disabled or removed (not a reload, not Home Assistant stopping): each valve we opened and
    haven't seen closed is switched off, once; nothing is left to retry it (L2)."""
    for zone, o in ours.items():
        mine = o.get("entity") if isinstance(o, dict) else o.entity        # the store's, or the runtime's
        if valve := mine or entities.get("zones", {}).get(zone, {}).get("valve"):
            try:
                await hass.services.async_call("switch", "turn_off", {"entity_id": valve}, blocking=True)
            except (HomeAssistantError, vol.Invalid) as err:
                _LOGGER.warning("Close of %s failed: %s", valve, err)
