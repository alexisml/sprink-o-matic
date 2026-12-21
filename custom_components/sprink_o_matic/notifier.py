"""The only code that may send a notification, to the notify action chosen in the options (with its optional
data); nothing set: nothing is sent.

- **The built-in plain-text safety message (D-51, D-52):** closed unless the mode is Live and this build
  offers Live; Off and Dry run send nothing.
- **The weekly reminder of the warnings not dismissed (D-62):** in any mode but Off (writer's default), with
  a link to the panel.

Everything else the integration says goes out as events on the bus (const.EVENT), for automations and the
blueprint."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import NoURLAvailableError, get_url

from . import const
from .actuator import is_open
from .core.messages import Message
from .core.model import Mode

if TYPE_CHECKING:
    from .runtime import Runtime

_LOGGER = logging.getLogger(__name__)


def target(entities: dict) -> tuple[str, str, dict] | None:
    """The notify action set in the options, as (domain, service, data), or None."""
    conf = entities.get("notify") or {}
    action = conf.get("action") or ""
    if "." not in action:
        return None
    domain, service = action.split(".", 1)
    return domain, service, dict(conf.get("data") or {})


async def async_send(rt: Runtime, message: Message, live: bool = False) -> bool:
    """Send one message; False when the gate is closed, nothing is set, or the call failed. `live`: decided
    while in Live (the runtime's announce), so a night cut by leaving Live still says so (C-81)."""
    if not ((live and Mode.LIVE in const.AVAILABLE_MODES) or is_open(rt)):
        _LOGGER.debug("not sent in mode %s: %s", rt.state.mode, message)
        return False
    if (to := target(rt.entities)) is None:
        return False
    domain, service, data = to
    try:
        await rt.hass.services.async_call(domain, service, {**data, "message": rt.text(message)}, blocking=True)
    except (HomeAssistantError, vol.Invalid) as err:
        _LOGGER.warning("the safety message to %s.%s failed: %s", domain, service, err)
        return False
    return True


async def async_remind(rt: Runtime, count: int) -> bool:
    """The weekly reminder (D-62): `count` warnings not dismissed, and the panel's link (Home Assistant's
    external URL when it has one, else the panel's path). Not in Off."""
    if rt.state.mode is Mode.OFF or (to := target(rt.entities)) is None:
        return False
    try:
        base = get_url(rt.hass, prefer_external=True)
    except NoURLAvailableError:
        base = ""
    domain, service, data = to
    text = rt.text(Message("notify.weekly", {"count": count, "url": f"{base}/{const.PANEL_URL}"}))
    try:
        await rt.hass.services.async_call(domain, service, {**data, "message": text}, blocking=True)
    except (HomeAssistantError, vol.Invalid) as err:
        _LOGGER.warning("the weekly reminder to %s.%s failed: %s", domain, service, err)
        return False
    return True
