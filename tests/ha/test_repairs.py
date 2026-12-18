"""F-224 (Q-45): repair issues name an input whose entity is gone or keeps no statistics."""
import datetime as dt

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.sprink_o_matic.const import DOMAIN

from .harness import HOURLY, World


def raised(hass: HomeAssistant) -> set[tuple[str, str]]:
    return {(i.translation_key, i.translation_placeholders["entity"])
            for (domain, _), i in ir.async_get(hass).issues.items() if domain == DOMAIN}


def with_statistics(world: World) -> None:
    for e in HOURLY:
        st = world.hass.states.get(e)
        world.hass.states.async_set(e, st.state, {"state_class": "measurement"})


async def test_a_missing_entity_and_a_sensor_without_statistics_raise_repairs(hass, world: World, options):
    options["entities"]["zones"]["lawn"]["soil"] = "sensor.gone"
    await world.install(options)
    issues = raised(hass)
    assert ("missing_entity", "sensor.gone") in issues
    assert ("no_statistics", "sensor.solar") in issues            # the made-up station has no state classes


async def test_a_fixed_input_clears_its_repair_at_the_next_hour(hass, world: World, options):
    await world.install(options)
    assert ("no_statistics", "sensor.solar") in raised(hass)
    assert ("missing_entity", "weather.home") in raised(hass)      # the made-up world has no weather entity
    world.report = lambda: with_statistics(world)                  # the station now reports with a state class
    with_statistics(world)
    world.set("weather.home", "sunny")
    world.set("sensor.last_run_1", "0")
    await world.until(dt.time(0, 13))
    assert raised(hass) == set()


async def test_unloading_removes_the_repairs(hass, world: World, options):
    await world.install(options)
    assert raised(hass)
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    assert raised(hass) == set()


async def test_at_boot_the_check_waits_for_home_assistant_to_start(hass, world: World, options):
    """Other integrations' entities may not exist yet while Home Assistant starts: no repair until it has."""
    hass.set_state(CoreState.not_running)
    options["entities"]["zones"]["lawn"]["soil"] = "sensor.gone"
    await world.install(options)
    assert raised(hass) == set()
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert ("missing_entity", "sensor.gone") in raised(hass)


async def test_unloading_before_the_start_drops_the_wait(hass, world: World, options):
    hass.set_state(CoreState.not_running)
    await world.install(options)
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert raised(hass) == set()


async def test_a_weather_entity_without_an_hourly_forecast_raises_a_repair(hass, world: World, options):
    await world.install(options)
    hass.states.async_set("weather.home", "sunny", {"supported_features": 1})
    world.rt.check_repairs()
    assert ("no_hourly_forecast", "weather.home") in raised(hass)


async def test_a_disabled_entity_raises_its_own_repair(hass, world: World, options):
    from homeassistant.helpers import entity_registry as er
    await world.install(options)
    with_statistics(world)
    reg = er.async_get(hass)
    entry = reg.async_get_or_create("sensor", "station", "humid", suggested_object_id="humid_off",
                                    disabled_by=er.RegistryEntryDisabler.USER)
    world.rt.entities["humidity"] = entry.entity_id
    world.rt.check_repairs()
    assert ("disabled_entity", entry.entity_id) in raised(hass)
    assert ("no_statistics", entry.entity_id) not in raised(hass)


async def test_repairs_are_checked_again_a_few_minutes_after_start(hass, world: World, options):
    """An entity whose integration loads after Home Assistant has started isn't missing for an hour."""
    hass.set_state(CoreState.not_running)
    options["entities"]["humidity"] = "sensor.late"
    await world.install(options)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert ("missing_entity", "sensor.late") in raised(hass)
    hass.states.async_set("sensor.late", "50", {"state_class": "measurement"})
    await world.minutes(6)
    assert ("missing_entity", "sensor.late") not in raised(hass)
