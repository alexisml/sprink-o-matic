"""Something stored that can't be used (D-93): it is named in a repair and on the panel, with what to do; what doesn't
rest on it goes on, and nothing is watered on it."""
import copy
import datetime as dt

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir

from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import stored

from .harness import World
from .test_e2e_live import AT, NIGHT_OVER, running
from .test_e2e_live_gate import asked
from .test_panel import _users, _view

MODE = "select.sprink_o_matic_mode"
EMPTY = [("budget", "summer"), ("zones", 0, "area_m2"), ("waits", "gust_kmh"), ("tank", "reserve_l"),
         ("tariff", "blocks"), ("window", "start")]


def repair(hass: HomeAssistant, kind: str) -> dict[str, str] | None:
    got = [i for (d, k), i in ir.async_get(hass).issues.items() if d == DOMAIN and k.endswith(f"_{kind}")]
    return got[0].translation_placeholders if got else None


async def store_with(hass: HomeAssistant, world: World, change) -> None:
    """The stored options changed from outside, as a file edited by hand or a damaged backup would, and read again."""
    options = copy.deepcopy(dict(world.entry.options))
    change(options)
    hass.config_entries.async_update_entry(world.entry, options=options)
    await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()


def emptied(*path):
    def change(options):
        node = options["settings"]
        for name in path[:-1]:
            node = node.setdefault(name, {}) if isinstance(node, dict) else node[name]
        node[path[-1]] = None
    return change


@pytest.mark.parametrize("path", EMPTY, ids=lambda p: ".".join(map(str, p)))
async def test_an_empty_setting_is_named_and_nothing_waters_until_it_is_set(hass: HomeAssistant, world: World,
                                                                            options, path):
    await world.install(options, at=AT, whole=True)
    await world.go_live()
    good = copy.deepcopy(dict(world.entry.options))
    before = world.rt.settings
    await store_with(hass, world, emptied(*path))
    assert world.entry.state is ConfigEntryState.LOADED and world.rt.settings == before       # the last that worked
    said = repair(hass, "settings_held")
    assert path[-1] in said["why"] and world.rt.state.mode == "off"
    alert = world.attrs("binary_sensor.sprink_o_matic_alert")["text"]
    assert alert.startswith("Nothing is watered") and path[-1] in alert
    admin = (await _users(hass))[0]
    shown = await _view(hass, admin)
    assert [w["key"] for w in shown["warnings"]][:1] == ["settings_held"]
    with pytest.raises(ServiceValidationError, match="can only be Off"):
        await world.select(MODE, "live")
    hours = world.rt.state.last_hour
    await world.until(NIGHT_OVER)
    assert asked(world) == [] and world.rt.state.last_hour > hours                            # the balance goes on
    hass.config_entries.async_update_entry(world.entry, options=good)
    await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    assert repair(hass, "settings_held") is None and world.rt.state.mode == "live"            # it comes back by itself
    await world.until(dt.time(3, 0))
    assert ("Open", "lawn") in asked(world)


async def mended(hass: HomeAssistant, world: World, good: dict) -> None:
    hass.config_entries.async_update_entry(world.entry, options=good)
    await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()


async def test_off_chosen_meanwhile_stays_off(hass: HomeAssistant, world: World, options):
    """By the panel's button: the mode shows Off already, so a list has nothing to choose."""
    await world.install(options, at=AT)
    await world.go_live()
    good = copy.deepcopy(dict(world.entry.options))
    await store_with(hass, world, emptied("budget", "summer"))
    admin, user = await _users(hass)
    warning = (await _view(hass, admin))["warnings"][0]
    assert warning["says"].endswith("then the mode you had comes back by itself.")
    call = warning["act"]["call"]
    assert call["data"] == {"entity_id": MODE, "option": "off"}
    await hass.services.async_call(call["domain"], call["service"], call["data"], blocking=True)
    assert world.rt.state.held is None and repair(hass, "settings_held") is None
    assert "budget.summer" in repair(hass, "settings_held_off")["why"]
    assert world.attrs("binary_sensor.sprink_o_matic_alert")["text"].endswith("The mode stays Off.")
    warning = (await _view(hass, admin))["warnings"][0]
    assert (await _view(hass, user))["warnings"][0]["act"] is None
    assert warning["key"] == "settings_held_off" and warning["act"] is None and warning["settings"] == "budget"
    with pytest.raises(ServiceValidationError, match="can only be Off"):
        await world.select(MODE, "dry_run")
    await mended(hass, world, good)
    assert world.rt.state.mode == "off" and repair(hass, "settings_held_off") is None
    await world.until(NIGHT_OVER)
    assert asked(world) == []


async def test_live_stays_off_while_a_part_of_the_state_is_lost_too(hass: HomeAssistant, world: World, options,
                                                                  hass_storage):
    """One fault, then another: putting the settings right doesn't water on a tank taken for full."""
    await world.install(options, at=AT)
    await world.go_live()
    good = copy.deepcopy(dict(world.entry.options))
    await store_with(hass, world, emptied("budget", "summer"))
    await state_with(hass, world, hass_storage, lambda d: d | {"tank": None})
    await mended(hass, world, good)
    assert world.rt.state.mode == "off" and repair(hass, "state_lost")
    await world.until(NIGHT_OVER)
    assert asked(world) == []


async def test_a_second_start_while_held_still_has_the_last_that_worked(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.go_live()
    before = world.rt.settings
    await store_with(hass, world, emptied("budget", "summer"))
    await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    assert world.entry.state is ConfigEntryState.LOADED and world.rt.settings == before
    assert world.rt.state.held == "live"


async def test_an_input_of_another_shape_is_named_too(hass: HomeAssistant, world: World, options):
    await world.install(options)
    await store_with(hass, world, lambda o: o["entities"].update(gust=5))
    assert "entities.gust" in repair(hass, "settings_held")["why"] and world.rt.state.mode == "off"


async def test_a_pass_under_way_is_closed(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    await store_with(hass, world, emptied("budget", "summer"))
    await world.minutes(1)
    assert asked(world) == [("Open", "lawn"), ("Close", "lawn")]
    assert hass.states.get("switch.valve_1").state == "off"


async def test_what_is_only_shown_holds_nothing(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.go_live()
    await store_with(hass, world, emptied("home", "card_1"))
    assert "home.card_1" in repair(hass, "settings_passed")["why"] and repair(hass, "settings_held") is None
    assert world.rt.state.mode == "live"
    assert hass.states.get("binary_sensor.sprink_o_matic_alert").state == "off"
    await world.until(NIGHT_OVER)
    assert ("Open", "lawn") in asked(world)


async def test_with_none_that_worked_the_setup_still_stops_by_name(hass: HomeAssistant, world: World, options,
                                                                  hass_storage):
    await world.install(options)
    del hass_storage[f"{DOMAIN}.{world.entry.entry_id}"]["data"]["options"]
    await hass.config_entries.async_unload(world.entry.entry_id)
    hass_storage[f"{DOMAIN}.{world.entry.entry_id}"]["data"].pop("options", None)
    options = copy.deepcopy(dict(world.entry.options))
    emptied("budget", "summer")(options)
    hass.config_entries.async_update_entry(world.entry, options=options)
    assert not await hass.config_entries.async_setup(world.entry.entry_id)
    assert "budget.summer" in repair(hass, "setup_failed")["why"]


async def test_ones_kept_that_no_longer_work_are_not_gone_on_with(hass: HomeAssistant, world: World, options,
                                                                  hass_storage):
    """By a newer release's rules, or damaged like the rest."""
    await world.install(options)
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    bad = copy.deepcopy(dict(world.entry.options))
    emptied("budget", "summer")(bad)
    hass_storage[f"{DOMAIN}.{world.entry.entry_id}"]["data"]["options"] = bad
    hass.config_entries.async_update_entry(world.entry, options=bad)
    assert not await hass.config_entries.async_setup(world.entry.entry_id)
    assert "budget.summer" in repair(hass, "setup_failed")["why"]


async def test_nothing_is_written_over_what_is_stored(hass: HomeAssistant, world: World, options):
    """Not even by an update still waiting for the controller's limit: it would take the settings that can't be used."""
    await world.install(options)
    hass.config_entries.async_update_entry(world.entry, minor_version=1)
    await store_with(hass, world, emptied("budget", "summer"))
    stored_now = copy.deepcopy(dict(world.entry.options))
    await world.minutes(20)
    assert dict(world.entry.options) == stored_now and world.entry.minor_version == 1
    assert world.rt.settings.budget.summer is not None


# ---- the state ---------------------------------------------------------------------------------------------

async def state_with(hass: HomeAssistant, world: World, hass_storage, change) -> None:
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    kept = hass_storage[f"{DOMAIN}.{world.entry.entry_id}"]
    kept["data"] = change(copy.deepcopy(kept["data"]))
    assert await hass.config_entries.async_setup(world.entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize(("name", "part"), [("deficits", "how dry each zone is"), ("tank", "the tank's level"),
                                           ("runs", "the water and the money used"), ("mode", "the mode"),
                                           ("last_hour", "how dry each zone is"),
                                           ("night", "the last nights"), ("paused", "the pauses, the skips")])
async def test_a_part_of_the_state_that_is_empty_is_named_and_the_mode_is_off(hass: HomeAssistant, world: World,
                                                                              options, hass_storage, name, part):
    await world.install(options, at=AT)
    await world.go_live()
    await state_with(hass, world, hass_storage, lambda d: d | {name: None})
    assert repair(hass, "state_lost")["parts"].startswith(part) and world.rt.state.mode == "off"
    assert part in world.attrs("binary_sensor.sprink_o_matic_alert")["text"]
    await hass.config_entries.async_reload(world.entry.entry_id)                              # nor does it go by itself
    await hass.async_block_till_done()
    assert repair(hass, "state_lost")
    await world.until(NIGHT_OVER)
    assert asked(world) == []
    await world.select(MODE, "live")                                                          # seen: it waters again
    assert repair(hass, "state_lost") is None
    await world.until(NIGHT_OVER)
    assert ("Open", "lawn") in asked(world)


async def test_a_part_that_no_watering_rests_on_is_told_and_dismissed(hass: HomeAssistant, world: World, options,
                                                                    hass_storage):
    await world.install(options, at=AT)
    await world.go_live()
    await state_with(hass, world, hass_storage, lambda d: d | {"recap": 5})
    assert world.rt.state.mode == "live"
    assert repair(hass, "state_restarted")["parts"] == "the notices and the dismissed warnings"
    assert world.rt.dismiss("state_restarted")
    assert repair(hass, "state_restarted") is None and not world.rt.state.dismissed


async def test_a_store_of_something_else_starts_over(hass: HomeAssistant, world: World, options, hass_storage):
    await world.install(options, at=AT)
    await world.go_live()
    await state_with(hass, world, hass_storage, lambda _: ["nothing"])
    assert repair(hass, "state_lost")["parts"] == "everything" and world.rt.state.mode == "off"
    assert world.rt.state.lost == (stored.ALL,) and len(world.rt.state.deficits) == 2
