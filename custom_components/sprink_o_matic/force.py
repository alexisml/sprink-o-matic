"""Force irrigate's actions (F-233, D-56): `sprink_o_matic.force`, `sprink_o_matic.force_figures`
(what that press would water and cost; it presses nothing) and `sprink_o_matic.cancel_force`. Who may press the
four buttons may call them: not a read-only user, who may still ask for the figures (actions.py). The rules
are the core's (core/force.py); the press itself is the runtime's."""
from __future__ import annotations

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse

from . import actions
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

    def asked(call: ServiceCall) -> tuple:
        kind = force_mod.Kind.FULL if call.data["full"] else force_mod.Kind.FORCE
        return kind, force_mod.When(call.data["when"]), call.data.get("amount_mm")

    async def force(call: ServiceCall) -> None:
        await entry_for(hass, call.data["config_entry_id"]).runtime_data.async_force(*asked(call))

    async def figures(call: ServiceCall) -> ServiceResponse:
        return await entry_for(hass, call.data["config_entry_id"]).runtime_data.async_force_figures(*asked(call))

    async def cancel(call: ServiceCall) -> None:
        await entry_for(hass, call.data["config_entry_id"]).runtime_data.async_cancel_force()

    press = vol.Schema({                                # one schema: the figures take what the press takes
        vol.Required("config_entry_id"): cv.string,
        vol.Required("when"): vol.In([w.value for w in force_mod.When]),
        vol.Optional("full", default=False): cv.boolean,
        vol.Optional("amount_mm"): vol.All(vol.Coerce(float), vol.Range(
            min=0, max=force_mod.AMOUNT_MAX_MM, min_included=False)),
    })
    actions.async_register(hass, "force", force, press)
    actions.async_register(hass, "force_figures", figures, press, only_reads=True)
    actions.async_register(hass, "cancel_force", cancel, vol.Schema({vol.Required("config_entry_id"): cv.string}))
