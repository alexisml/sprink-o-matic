import copy
import datetime as dt
import json
import pathlib
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sprink_o_matic.const import DEFAULTS_FILE, DOMAIN

from .conftest import ENTITIES
from .harness import fire

EXPECTED_IDS = {
    "select.sprink_o_matic_mode", "select.sprink_o_matic_budget_care",
    "switch.sprink_o_matic_zone_paused_lawn", "switch.sprink_o_matic_zone_paused_verge",
    "switch.sprink_o_matic_zone_skip_tonight_lawn", "switch.sprink_o_matic_zone_skip_tonight_verge",
    "button.sprink_o_matic_cut", "button.sprink_o_matic_tank_full",
    "sensor.sprink_o_matic_phase", "sensor.sprink_o_matic_summary",
    "sensor.sprink_o_matic_zone_deficit_lawn", "sensor.sprink_o_matic_zone_deficit_verge",
    "sensor.sprink_o_matic_month_cost", "sensor.sprink_o_matic_year_cost", "sensor.sprink_o_matic_budget_left",
    "sensor.sprink_o_matic_zone_water_lawn", "sensor.sprink_o_matic_zone_water_verge",
    "sensor.sprink_o_matic_tank", "sensor.sprink_o_matic_last_night", "sensor.sprink_o_matic_simulation",
    "sensor.sprink_o_matic_window_start", "sensor.sprink_o_matic_window_end",
    "binary_sensor.sprink_o_matic_alert", "binary_sensor.sprink_o_matic_yolo",
    "sensor.sprink_o_matic_extra_cost", "sensor.sprink_o_matic_budget_coverage",
    "sensor.sprink_o_matic_budget_full", "sensor.sprink_o_matic_budget_good",
    *(f"{d}.sprink_o_matic_{k}" for d in ("button", "sensor")
      for k in ("force_now", "force_tonight", "force_full_now", "force_full_tonight")),
}


async def _setup(hass: HomeAssistant, options) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_a_defaults_files_zone_without_a_key_is_numbered(hass: HomeAssistant, options):
    """F-225: the defaults file's keys are kept; a zone without one gets the next number."""
    path = pathlib.Path(hass.config.path(DEFAULTS_FILE))
    path.parent.mkdir(parents=True, exist_ok=True)
    settings = copy.deepcopy(options["settings"])
    del settings["zones"][1]["key"]
    path.write_text(json.dumps({"settings": settings, "entities": options["entities"]}))
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "settings"})  # YAML
    shown = next(iter(r["data_schema"].schema)).default()
    assert [z["key"] for z in shown["zones"]] == ["lawn", "zone_1"]


async def test_config_flow_prefills_from_the_defaults_file(hass: HomeAssistant, options, tmp_path):
    path = pathlib.Path(hass.config.path(DEFAULTS_FILE))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"_about": "x", **options}))
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "settings"})  # YAML
    assert r["step_id"] == "settings"
    schema_default = next(iter(r["data_schema"].schema)).default()
    assert schema_default == options["settings"]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": {"site": {}}})
    assert r["errors"] == {"settings": "invalid_settings"}
    zero = copy.deepcopy(options["settings"])
    zero["zones"][0]["estimate_lpm"] = 0                 # loads (an old install may have it), but the form refuses
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": zero})
    assert r["errors"] == {"settings": "invalid_settings"}
    assert "estimate_lpm: at least 0.01 L/min" in r["description_placeholders"]["error"]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": options["settings"]})
    assert r["step_id"] == "inputs"
    flat = {k: v for k, v in ENTITIES.items() if k != "zones"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], flat)
    assert r["step_id"] == "zone" and r["description_placeholders"] == {"zone": "Lawn"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], ENTITIES["zones"]["lawn"])
    assert r["description_placeholders"] == {"zone": "Verge"}
    with patch("custom_components.sprink_o_matic.async_setup_entry", return_value=True), \
            patch("custom_components.sprink_o_matic.async_unload_entry", return_value=True):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], ENTITIES["zones"]["verge"])
        await hass.config_entries.async_unload(r["result"].entry_id)
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["options"] == {"settings": options["settings"], "entities": ENTITIES}
    assert r["result"].minor_version == 2                  # a new install needs no update step


async def test_entities_land_off_with_english_ids(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    ids = {e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert ids == EXPECTED_IDS
    mode = hass.states.get("select.sprink_o_matic_mode")
    assert mode.state == "off" and mode.attributes["options"] == ["off", "dry_run", "live"]
    assert hass.states.get("sensor.sprink_o_matic_phase").state == "idle"
    assert hass.states.get("binary_sensor.sprink_o_matic_alert").state == "on"   # no station data yet


async def test_unlimited_creates_no_tank_entities(hass: HomeAssistant, options):
    """F-227: an unlimited supply (the default) has no Tank sensor or Tank full button, and no tank on the panel."""
    del options["settings"]["supply"]
    entry = await _setup(hass, options)
    ids = {e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert ids == EXPECTED_IDS - {"sensor.sprink_o_matic_tank", "button.sprink_o_matic_tank_full"}
    assert not entry.runtime_data.settings.has_tank


async def test_a_tank_level_in_percent_sets_the_count_and_says_so(hass: HomeAssistant, options, freezer):
    """F-227: a level sensor in % of the tank's size sets the count each minute; gone, the count holds there, marked
    calculated, and after a quarter of an hour the fill rate carries on, with no float band too (F-071)."""
    hass.states.async_set("sensor.tank_level", "85", {"unit_of_measurement": "%"})
    options["entities"]["tank_level"] = "sensor.tank_level"
    await _setup(hass, options)
    freezer.tick(dt.timedelta(minutes=1))
    await fire(hass)
    tank = hass.states.get("sensor.sprink_o_matic_tank")
    assert float(tank.state) == 1700 and tank.attributes["source"] == "level" and not tank.attributes["calculated"]
    hass.states.async_set("sensor.tank_level", "unavailable")
    for source in ["none"] * 15 + ["rate"]:
        freezer.tick(dt.timedelta(minutes=1))
        await fire(hass)
        tank = hass.states.get("sensor.sprink_o_matic_tank")
        assert tank.attributes["source"] == source and tank.attributes["calculated"]
        assert tank.attributes["assumed_refill"] is (source == "rate")
    rate = options["settings"]["tank"]["fill_lpm"]
    assert tank.attributes["fill_lpm"] == rate and tank.attributes["assumed_refill"]
    house = options["settings"]["tank"]["house_lph"] / 4                   # a quarter of an hour's, while it held
    assert float(tank.state) == pytest.approx(1700 - house + rate, abs=1)  # the last reading, and a minute of refill


async def test_a_valve_run_is_booked_estimated(hass: HomeAssistant, options, freezer):
    await _setup(hass, options)
    hass.states.async_set("switch.valve_1", "on")
    freezer.tick(dt.timedelta(minutes=10))
    hass.states.async_set("sensor.last_run_1", "10")
    hass.states.async_set("switch.valve_1", "off")
    await hass.async_block_till_done()
    freezer.tick(dt.timedelta(seconds=6))
    await fire(hass)
    water = hass.states.get("sensor.sprink_o_matic_zone_water_lawn")
    assert float(water.state) == 250 and water.attributes["estimated"] is True


async def test_station_hours_move_the_deficit(hass: HomeAssistant, options):
    def stats(hass_, start, end, ids, period, units, types):
        values = {"sensor.t": 30.0, "sensor.rh": 40.0, "sensor.wind": 10.0, "sensor.solar": 900.0,
                  "sensor.rain_today": 0.0}
        out = {}
        for entity in ids:
            rows, h = [], start
            while h < end:
                rows.append({"start": h.timestamp()} | dict.fromkeys(types, values[entity]))
                h += dt.timedelta(hours=1)
            out[entity] = rows
        return out

    with patch("custom_components.sprink_o_matic.history.statistics_during_period", side_effect=stats):
        await _setup(hass, options)
    assert float(hass.states.get("sensor.sprink_o_matic_zone_deficit_lawn").state) == 25     # dry for 30 days: cap
    assert hass.states.get("binary_sensor.sprink_o_matic_alert").state == "off"


async def test_state_survives_a_reload(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.sprink_o_matic_zone_paused_verge"},
                                   blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": "select.sprink_o_matic_budget_care",
                                                               "option": "strict"}, blocking=True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("switch.sprink_o_matic_zone_paused_verge").state == "on"
    assert hass.states.get("select.sprink_o_matic_budget_care").state == "strict"


async def test_it_calls_no_service_of_its_own(hass: HomeAssistant, options, freezer):
    calls = []
    hass.bus.async_listen("call_service", callback(lambda e: calls.append(e.data)))
    with patch("custom_components.sprink_o_matic.history.statistics_during_period", return_value={}):
        entry = await _setup(hass, options)
        for _ in range(3):
            freezer.tick(dt.timedelta(hours=1))
            await fire(hass)
    await hass.services.async_call("button", "press", {"entity_id": "button.sprink_o_matic_cut"}, blocking=True)
    assert [c for c in calls if c["domain"] not in ("button",)] == []
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_an_entry_from_before_the_soak_gets_it_and_can_set_it(hass: HomeAssistant, options):
    old = {**options, "settings": {**options["settings"], "waits": {}}}           # saved before soak_min existed
    entry = await _setup(hass, old)
    assert entry.runtime_data.settings.waits.soak_min == 30
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "settings"})  # YAML
    shown = next(iter(r["data_schema"].schema)).default()
    assert shown["waits"]["soak_min"] == 30.0 and shown["zones"][0]["key"] == "lawn"   # every setting, shown
    shown["waits"]["soak_min"] = 45
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"settings": shown})
    inputs = {k: v for k, v in ENTITIES.items() if k != "zones"}
    r = await hass.config_entries.options.async_configure(r["flow_id"], inputs)
    r = await hass.config_entries.options.async_configure(r["flow_id"], ENTITIES["zones"]["lawn"])
    r = await hass.config_entries.options.async_configure(r["flow_id"], ENTITIES["zones"]["verge"])
    await hass.async_block_till_done()
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert hass.config_entries.async_get_entry(entry.entry_id).runtime_data.settings.waits.soak_min == 45
    await hass.config_entries.async_unload(entry.entry_id)
