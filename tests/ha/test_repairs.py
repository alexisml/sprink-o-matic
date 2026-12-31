"""F-224 (Q-45): repair issues name an input whose entity is gone or keeps no statistics."""
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from custom_components.sprink_o_matic import runtime
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import input_table

from .harness import HOURLY, World


def raised(hass: HomeAssistant) -> set[tuple[str, str]]:
    """Each repair about an entity: its kind and the entity, which its own id ends in."""
    return {(i.translation_key, issue_id.partition(f"_{i.translation_key}_")[2])
            for (domain, issue_id), i in ir.async_get(hass).issues.items() if domain == DOMAIN}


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


async def test_a_repair_says_what_its_entity_is_called(hass, world: World, options):
    """The name shown, or the registry's for one with no state; the id only for one that has no name any more."""
    options["entities"]["zones"]["lawn"]["soil"] = "sensor.gone"
    off = er.async_get(hass).async_get_or_create("sensor", "test", "1", suggested_object_id="off",
                                                 original_name="Soil 2", disabled_by=er.RegistryEntryDisabler.USER)
    options["entities"]["zones"]["verge"]["soil"] = off.entity_id
    await world.install(options)
    hass.states.async_set("sensor.solar", "0", {"friendly_name": "Sunlight"})
    world.rt.check_repairs()
    said = {i.translation_key: i.translation_placeholders["entity"]
            for (_, issue_id), i in ir.async_get(hass).issues.items() if issue_id.endswith((".solar", ".gone", ".off"))}
    assert said == {"no_statistics": "Sunlight", "missing_entity": "sensor.gone", "disabled_entity": "Soil 2"}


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
    """Other integrations' entities may not exist yet while Home Assistant starts, or a few minutes later."""
    hass.set_state(CoreState.not_running)
    options["entities"]["zones"]["lawn"]["soil"] = "sensor.gone"
    await world.install(options)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await world.minutes(4)
    assert raised(hass) == set()                        # it may still be loading (D-91)
    await world.minutes(2)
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


PROBES = ["sensor.probe_a", "sensor.probe_b"]


async def test_probes_added_in_the_form_raise_no_repair(hass, world: World, options):
    """Two probes picked in a zone's inputs, both with a state: the reload after saving finds them."""
    await world.install(options)
    for e in PROBES:
        hass.states.async_set(e, "30", {"unit_of_measurement": "%"})
    flow = hass.config_entries.options
    r = await flow.async_init(world.entry.entry_id)
    r = await flow.async_configure(r["flow_id"], {"next_step_id": "zones"})
    r = await flow.async_configure(r["flow_id"], {"zone": "lawn", "action": "edit"})
    r = await flow.async_configure(r["flow_id"], {k.schema: k.description["suggested_value"] for k in
                                                  r["data_schema"].schema if k.description})
    assert r["step_id"] == "zone"
    r = await flow.async_configure(r["flow_id"], options["entities"]["zones"]["lawn"] | {"probes": PROBES})
    await flow.async_configure(r["flow_id"], {"next_step_id": "save"})
    await hass.async_block_till_done()
    rt = world.entry.runtime_data
    assert rt.entities["zones"]["lawn"]["probes"] == PROBES and set(rt.probes.all) == set(PROBES)
    assert not {e for _, e in raised(hass)} & set(PROBES)


async def test_a_missing_probe_raises_a_repair_that_clears_when_it_appears(hass, world: World, options):
    options["entities"]["zones"]["lawn"]["probes"] = PROBES
    world.sensors[PROBES[0]] = "30"
    await world.install(options)
    assert {i for i in raised(hass) if i[1] in PROBES} == {("missing_entity", PROBES[1])}      # only the one gone
    world.sensors[PROBES[1]] = "30"
    await world.until(dt.time(0, 13))                                                          # the hourly check
    assert not {e for _, e in raised(hass)} & set(PROBES)


@pytest.mark.parametrize(("zone", "spec"), [
    pytest.param(zone, spec, id=f"{'zone' if zone else 'global'}-{spec.key}")
    for zone, specs in ((False, input_table.GLOBAL), (True, input_table.ZONE)) for spec in specs])
async def test_every_input_s_repair_follows_its_entity(hass, world: World, options, zone, spec):
    """Each input of the table, a list one with two entities: missing is raised, there is not."""
    await world.install(options)
    ids = [f"{spec.domains[0]}.late_{n}" for n in range(2 if spec.multiple else 1)]
    at = world.rt.entities["zones"]["lawn"] if zone else world.rt.entities
    at[spec.key] = ids if spec.multiple else ids[0]

    def missing() -> set[str]:
        world.rt.check_repairs()
        return {e for kind, e in raised(hass) if kind == "missing_entity" and e in ids}

    assert missing() == set(ids)
    for n, e in enumerate(ids, 1):
        hass.states.async_set(e, "1")
        assert missing() == set(ids[n:])
    for e in ids:
        hass.states.async_remove(e)
    assert missing() == set(ids)


async def test_an_unknown_input_name_is_warned_about_at_load(hass, world: World, options):
    """Nothing reads it and no repair can name it, so a misspelt optional input would be silent."""
    options["entities"] |= {"rainning": "binary_sensor.rain"}
    options["entities"]["zones"]["lawn"]["probe"] = "sensor.probe_a"
    with patch.object(runtime._LOGGER, "warning") as warned:
        await world.install(options)
    (names,) = [c.args[1] for c in warned.call_args_list if "unknown input names" in c.args[0]]
    assert names == "rainning, lawn.probe"
    entities = options["entities"] | {"zones": {k: {"valve": z["valve"]} for k, z in
                                                options["entities"]["zones"].items()}}
    del entities["rainning"]
    hass.config_entries.async_update_entry(world.entry, options={**world.entry.options, "entities": entities})
    with patch.object(runtime._LOGGER, "warning") as warned:
        assert await hass.config_entries.async_reload(world.entry.entry_id)
    assert not any("unknown input names" in c.args[0] for c in warned.call_args_list)     # all known: nothing said
