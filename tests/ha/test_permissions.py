"""Who may act (D-47, D-56): an administrator, an ordinary user and a read-only user, through Home Assistant,
for each of the integration's actions and the entities that do the same."""
import pytest
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser

from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import force as force_mod
from custom_components.sprink_o_matic.core import night as night_mod

from .harness import World

ADMIN, USER, READ_ONLY = "system-admin", "system-users", "system-read-only"
MAY = {                                          # every action of the integration: who may call it
    "force": {ADMIN, USER},
    "cancel_force": {ADMIN, USER},
    "force_figures": {ADMIN, USER, READ_ONLY},   # it only answers
    "simulate": {ADMIN},
}
DATA = {"force": {"when": "tonight", "full": True, "amount_mm": 3}, "force_figures": {"when": "now"},
        "simulate": {"days": 1}, "cancel_force": {}}
ANSWERS = {"force_figures", "simulate"}


async def _as(hass: HomeAssistant, group: str) -> Context:
    if not await hass.auth.async_get_users():              # the first user is the owner, who may do everything
        await hass.auth.async_create_user("Owner", group_ids=[ADMIN])
    return Context(user_id=(await hass.auth.async_create_user("Someone", group_ids=[group])).id)


async def _call(hass: HomeAssistant, world: World, action: str, context: Context, **data):
    return await hass.services.async_call(
        DOMAIN, action, {"config_entry_id": world.entry.entry_id} | (data or DATA[action]), blocking=True,
        context=context, return_response=action in ANSWERS)


async def test_every_action_is_listed_here(hass: HomeAssistant, world: World, options):
    """A new action says who may call it, and is tested for each below."""
    await world.install(options)
    assert set(hass.services.async_services_for_domain(DOMAIN)) == set(MAY) == set(DATA)


@pytest.mark.parametrize("group", [ADMIN, USER, READ_ONLY])
@pytest.mark.parametrize("action", sorted(MAY))
async def test_who_may_call_each_action(hass: HomeAssistant, world: World, options, action, group):
    await world.install(options)
    if action == "cancel_force":                           # something to take back
        await world.rt.async_force(force_mod.Kind.FORCE, force_mod.When.TONIGHT)
    before = world.rt.state
    context = await _as(hass, group)
    if group in MAY[action]:
        answer = await _call(hass, world, action, context)
        assert bool(answer) is (action in ANSWERS)
        assert (world.rt.state.forced != before.forced) is (action in ("force", "cancel_force"))
    else:
        with pytest.raises(Unauthorized):
            await _call(hass, world, action, context)
        assert world.rt.state is before                    # nothing happened


async def test_a_read_only_user_cannot_start_a_watering_now(hass: HomeAssistant, world: World, options):
    await world.install(options)
    context = await _as(hass, READ_ONLY)
    with pytest.raises(Unauthorized):
        await _call(hass, world, "force", context, when="now", full=True)
    await hass.async_block_till_done()
    assert world.rt.state.night.phase in (night_mod.Phase.IDLE, night_mod.Phase.DONE)
    assert not any(domain == "switch" for domain, _ in world.calls)


async def test_a_call_with_no_user_is_let_through_and_one_by_a_deleted_user_is_not(hass: HomeAssistant, world: World,
                                                                                    options):
    """An automation's call has no user."""
    await world.install(options)
    await _call(hass, world, "force", Context())
    assert world.rt.state.forced is not None
    with pytest.raises(UnknownUser):
        await _call(hass, world, "cancel_force", Context(user_id="gone"))
    assert world.rt.state.forced is not None


@pytest.mark.parametrize("group", [ADMIN, USER, READ_ONLY])
async def test_who_may_use_the_entities(hass: HomeAssistant, world: World, options, group):
    """Home Assistant's own check, which the actions follow; the mode is the administrators' (D-47)."""
    await world.install(options)
    context = await _as(hass, group)
    presses = [("button", "press", f"button.sprink_o_matic_{k}", {}) for k in (
        "tank_full", "cut", *(k for *_, k in force_mod.BUTTONS if "tonight" in k))]
    presses.append(("select", "select_option", "select.sprink_o_matic_budget_care", {"option": "yolo"}))
    for domain, service, entity, data in presses:
        call = hass.services.async_call(domain, service, {"entity_id": entity} | data, blocking=True, context=context)
        if group == READ_ONLY:
            with pytest.raises(Unauthorized):
                await call
        else:
            await call
    mode = hass.services.async_call("select", "select_option", {
        "entity_id": "select.sprink_o_matic_mode", "option": "off"}, blocking=True, context=context)
    if group == ADMIN:
        await mode
    else:
        with pytest.raises(Unauthorized if group == READ_ONLY else ServiceValidationError):
            await mode
