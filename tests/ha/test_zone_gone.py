"""A zone that is in the settings no more (D-92), removed or given another key: its entities go, what it was given
stays under its name, and nothing that still asks for it fails."""
import datetime as dt

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic.core import fields as F

from .harness import World
from .test_e2e_live import AT, NIGHT_OVER, running
from .test_e2e_live_gate import asked
from .test_panel import _users, _view

VALVE = "switch.valve_1"                 # Lawn's


async def without(hass: HomeAssistant, world: World, zone: str = "lawn", to: str | None = None) -> None:
    """The options changed behind the forms' back, which refuse it while the zone waters. `to`: its new key."""
    settings, entities = F.copy(world.entry.options["settings"]), F.copy(world.entry.options["entities"])
    settings["zones"] = [z | {"key": to} if z["key"] == zone else z for z in settings["zones"]
                         if to or z["key"] != zone]
    inputs = entities["zones"].pop(zone)
    if to:
        entities["zones"][to] = inputs
    hass.config_entries.async_update_entry(world.entry, options={"settings": settings, "entities": entities})
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()


def zones_of(hass: HomeAssistant, world: World) -> set[str]:
    """The zones with an entity in the registry, by the end of its unique id."""
    ids = {e.unique_id for e in er.async_entries_for_config_entry(er.async_get(hass), world.entry.entry_id)}
    return {z for z in ("lawn", "verge", "7") for u in ids if u.endswith(f"_{z}")}


async def test_its_entities_go_from_the_registry_and_no_other(hass: HomeAssistant, world: World, options):
    await world.install(options)
    registry = er.async_get(hass)
    before = {e.unique_id for e in er.async_entries_for_config_entry(registry, world.entry.entry_id)}
    assert zones_of(hass, world) == {"lawn", "verge"}
    await without(hass, world)
    after = {e.unique_id for e in er.async_entries_for_config_entry(registry, world.entry.entry_id)}
    assert zones_of(hass, world) == {"verge"} and after == {u for u in before if not u.endswith("_lawn")}


async def test_a_new_key_leaves_nothing_of_the_old_one(hass: HomeAssistant, world: World, options):
    await world.install(options)
    await without(hass, world, "lawn", to="7")
    assert zones_of(hass, world) == {"7", "verge"}


async def test_another_order_keeps_every_entity(hass: HomeAssistant, world: World, options):
    await world.install(options)
    registry = er.async_get(hass)
    before = {e.unique_id: e.id for e in er.async_entries_for_config_entry(registry, world.entry.entry_id)}
    settings = F.copy(world.entry.options["settings"])
    settings["zones"].reverse()
    hass.config_entries.async_update_entry(world.entry, options={**world.entry.options, "settings": settings})
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    assert before == {e.unique_id: e.id for e in er.async_entries_for_config_entry(registry, world.entry.entry_id)}


async def test_its_water_stays_in_the_books_under_its_name(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    await world.until(NIGHT_OVER)
    admin = (await _users(hass))[0]
    before = (await _view(hass, admin))["last_night"]
    given = {z["key"]: z["says"] for z in before["zones"]}
    await without(hass, world)
    got = await _view(hass, admin)
    last = got["last_night"]
    assert {z["key"]: z["says"] for z in last["zones"]} == given
    assert [z["name"] for z in last["zones"]] == ["Verge", "Lawn (removed)"]
    assert [z["name"] for z in got["water"]["zones"]] == ["Verge", "Lawn (removed)"]
    assert "Lawn (removed)" in hass.states.get("sensor.sprink_o_matic_last_night").state


async def test_its_open_valve_closes_before_another_opens(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    assert asked(world) == [("Open", "lawn")]
    await without(hass, world)
    await world.minutes(1)
    assert asked(world)[:2] == [("Open", "lawn"), ("Close", VALVE)]
    assert hass.states.get(VALVE).state == "off"
    await world.until(NIGHT_OVER)
    assert [k for k, z in asked(world) if z in ("lawn", VALVE)] == ["Open", "Close"] and world.rt.state.ours == {}
    last = world.rt.state.nights[-1]
    assert not last.stopped and last.delivered_l["verge"] > 0


async def test_while_its_valve_does_not_close_nothing_else_opens(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    world.disobeys = {VALVE: ("close",)}
    await without(hass, world)
    await world.minutes(10)
    assert ("Open", "verge") not in asked(world)
    assert world.rt.state.ours["lawn"].left_open
    assert [x for x in world.log if x.startswith("Lawn (removed): its valve")] and not [
        x for x in world.log if x.startswith("lawn:")]
    assert world.attrs("binary_sensor.sprink_o_matic_alert")["text"].startswith("Lawn (removed)")


async def test_what_was_set_for_it_goes_with_it(hass: HomeAssistant, world: World, options):
    await world.install(options)
    world.rt.set(skip=frozenset({"lawn"}), paused=frozenset({"lawn"}))
    assert (world.rt.state.skip, world.rt.state.paused) == ({"lawn"}, {"lawn"})
    await without(hass, world)
    assert not world.rt.state.skip and not world.rt.state.paused
    await world.until(dt.time(8, 0))
    assert world.rt.state.nights[-1].verdicts.keys() == {"verge"}


async def test_a_valve_that_cant_be_read_holds_the_others_only_as_long_as_its_run_could_last(
        hass: HomeAssistant, world: World, options):
    """It was on. But its entity may be gone with the zone: a night that waited for it would never water again."""
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    until = world.rt.state.ours["lawn"].until
    world.disobeys = {VALVE: ("close",)}
    hass.states.async_set(VALVE, "unavailable")
    world._timers.clear()                                           # nor does it say when the controller closes it
    await without(hass, world)
    while dt_util.utcnow() < until - dt.timedelta(minutes=1):
        await world.minutes(1)
        assert ("Open", "verge") not in asked(world)
    await world.minutes(3)
    assert ("Open", "verge") in asked(world)
