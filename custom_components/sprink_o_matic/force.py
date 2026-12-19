"""Force irrigate's actions (F-233, D-56): `sprink_o_matic.force` and `sprink_o_matic.cancel_force`, for every
user (no administrator check), as the four buttons are. The rules are the core's (core/force.py); the press
itself is the runtime's."""
from __future__ import annotations

from homeassistant.core import HomeAssistant, ServiceCall

from .const import DOMAIN
from .core import force as force_mod

DATA = f"{DOMAIN}_force_setup"


async def async_setup(hass: HomeAssistant) -> None:
    """Once, at the first entry."""
    if hass.data.get(DATA):
        return
    hass.data[DATA] = True
    import voluptuous as vol
    from homeassistant.helpers import config_validation as cv

    from .simulate import entry_for

    async def force(call: ServiceCall) -> None:
        rt = entry_for(hass, call.data["config_entry_id"]).runtime_data
        kind = force_mod.Kind.FULL if call.data["full"] else force_mod.Kind.FORCE
        await rt.async_force(kind, force_mod.When(call.data["when"]), call.data.get("amount_mm"))

    async def cancel(call: ServiceCall) -> None:
        await entry_for(hass, call.data["config_entry_id"]).runtime_data.async_cancel_force()

    hass.services.async_register(DOMAIN, "force", force, vol.Schema({
        vol.Required("config_entry_id"): cv.string,
        vol.Required("when"): vol.In([w.value for w in force_mod.When]),
        vol.Optional("full", default=False): cv.boolean,
        vol.Optional("amount_mm"): vol.All(vol.Coerce(float), vol.Range(min=0, min_included=False)),
    }))
    hass.services.async_register(DOMAIN, "cancel_force", cancel,
                                 vol.Schema({vol.Required("config_entry_id"): cv.string}))
