"""Registering the integration's actions: the one place, so each has the same check of who calls it.

Home Assistant checks a user's permissions for entity actions (a button's press), not for an integration's own.
So an action here refuses a user who may not control this integration's entities (a read-only user), as Home
Assistant refuses them its buttons. A call with no user (an automation's) is let through, as there. The
simulator's action is for administrators (simulate.py).

The check is Home Assistant's `verify_domain_control`: a user who may control any one entity of this
integration may call these actions. With Home Assistant's own groups that is every user but a read-only one; a
custom permission policy that grants a single entity of ours (a sensor, say) grants the actions too."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers.service import verify_domain_control

from .const import DOMAIN


def async_register(hass: HomeAssistant, name: str, handler: Callable[[ServiceCall], Awaitable[Any]], schema: Any, *,
                   only_reads: bool = False) -> None:
    """`only_reads`: it answers and changes nothing, so every user may call it. Any other is refused to a
    read-only user."""
    hass.services.async_register(
        DOMAIN, name, handler if only_reads else verify_domain_control(DOMAIN)(handler), schema,
        supports_response=SupportsResponse.ONLY if only_reads else SupportsResponse.NONE)
