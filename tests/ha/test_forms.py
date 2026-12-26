"""Settings by forms (F-226, F-222, F-225, D-45): generated from the settings table, checked when saved."""
import datetime as dt
import json
import pathlib

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from pytest_homeassistant.common import MockConfigEntry

from custom_components.sprink_o_matic import config_flow
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import codec
from custom_components.sprink_o_matic.core import fields as F
from custom_components.sprink_o_matic.core.force import Kind, When
from custom_components.sprink_o_matic.core.model import Settings, Site
from custom_components.sprink_o_matic.settings_edit import Draft

from .conftest import ENTITIES
from .harness import World

ROOT = pathlib.Path(__file__).parents[2] / "custom_components" / "sprink_o_matic"
GROUP_STEPS = ("site", "tariff", "budget", "tank", "waits", "window", "probes", "home")


async def _setup(hass: HomeAssistant, options, loads: bool = True) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is loads
    await hass.async_block_till_done()
    return entry


def shown(r) -> dict:
    """The form as shown: each field's suggested value."""
    return {k.schema: k.description["suggested_value"] for k in r["data_schema"].schema
            if k.description and "suggested_value" in k.description}


async def _open(hass, entry, step: str):
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert r["type"] is FlowResultType.MENU and step in r["menu_options"]
    return await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": step})


async def _go(hass, r, data):
    return await hass.config_entries.options.async_configure(r["flow_id"], data)


async def _save(hass, r):
    r = await _go(hass, r, {"next_step_id": "save"})
    await hass.async_block_till_done()
    assert r["type"] is FlowResultType.CREATE_ENTRY
    return r


async def test_the_waits_form_suggests_runs_by_soil(hass: HomeAssistant, options):
    """F-235: the whole table, then with a soil set in the same edit, each zone's row."""
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "waits")
    assert "Clay loam: about 12 min" in r["description_placeholders"]["soil"]
    r = await _open(hass, entry, "site")
    r = await _go(hass, r, {**shown(r), "site_soil": "sand"})        # its site is far from home, as it was: not said
    r = await _go(hass, r, {"next_step_id": "waits"})
    assert "Lawn (sand): about 26 min" in r["description_placeholders"]["soil"]
    assert "Clay" not in r["description_placeholders"]["soil"]
    hass.config.language = "es"                                      # it follows Home Assistant's language
    r = await _open(hass, entry, "waits")
    assert "con difusores que dan unos 38 mm por hora" in r["description_placeholders"]["soil"]


async def test_every_setting_has_a_form_field(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    seen = set()
    for step in GROUP_STEPS:
        r = await _open(hass, entry, step)
        assert r["step_id"] == step
        seen |= {k.schema for k in r["data_schema"].schema}
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"zone": "lawn", "action": "edit"})
    assert r["step_id"] == "zone_settings"
    seen |= {k.schema for k in r["data_schema"].schema}
    assert "key" not in seen                                 # a zone's key isn't edited (its history is under it)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"action": "add"})
    seen |= {k.schema for k in r["data_schema"].schema}
    assert "key" not in seen                                 # F-225: not asked for a new zone either
    assert seen == {f.key for f in F.FIELDS if f.path != "zones.*.key"}


async def test_a_group_form_saves_and_comes_back_to_the_menu(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "waits")
    form = shown(r)
    assert form["waits_gust_kmh"] == 25.0 and form["waits_soak_min"] == 0     # in use: the default, and as set
    r = await _go(hass, r, {**form, "waits_gust_kmh": 30})
    assert r["type"] is FlowResultType.MENU
    await _save(hass, r)
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert entry.options["settings"]["waits"]["gust_kmh"] == 30
    assert entry.runtime_data.settings.waits.gust_kmh == 30
    assert entry.options["entities"] == ENTITIES


async def test_the_absolute_maximum_is_stored_once_with_its_default(hass: HomeAssistant, options):
    """D-58: mandatory; an install without one (new, or updated to it) gets its default stored as a number,
    once: a later change of the zones doesn't recalculate it."""
    del options["settings"]["night"]
    entry = await _setup(hass, options)
    assert entry.options["settings"]["night"] == {"max_l": 6000}
    assert entry.runtime_data.settings.night.max_l == 6000
    zones = [{**z, "dose_max_mm": 20} for z in entry.options["settings"]["zones"]]
    hass.config_entries.async_update_entry(entry, options={**entry.options, "settings": {
        **entry.options["settings"], "zones": zones}})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.config_entries.async_get_entry(entry.entry_id).options["settings"]["night"] == {"max_l": 6000}


async def test_an_emptied_field_goes_back_to_its_default(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "waits")
    form = shown(r)
    del form["waits_soak_min"]
    await _save(hass, await _go(hass, r, form))
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert "soak_min" not in entry.options["settings"]["waits"]
    assert entry.runtime_data.settings.waits.soak_min == 30


@pytest.mark.parametrize(("step", "change", "errors"), [
    ("window", {"window_start_sun": "sunset"}, {"window_start_at": "window_edge"}),     # a time and the sun
    ("tariff", {"tariff_blocks": "15 10\n50 60"}, {"tariff_blocks": "last_block_inf"}),
    ("tariff", {"tariff_blocks": "15 10\n5 60\ninf 70"}, {"tariff_blocks": "bad_rows"}),
    ("budget", {"budget_et0_normal": "1, 2, 3"}, {"budget_et0_normal": "twelve_numbers"}),
])
async def test_a_refused_value_says_why_and_keeps_what_was_typed(hass: HomeAssistant, options, step, change, errors):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, step)
    r = await _go(hass, r, {**shown(r), **change})
    assert r["step_id"] == step and r["errors"] == errors
    assert r["description_placeholders"]["error"]
    key, value = next(iter(change.items()))
    assert shown(r)[key] == value                                  # shown again as typed
    assert hass.config_entries.async_get_entry(entry.entry_id).options == options


async def test_a_zone_form_checks_its_doses(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"zone": "lawn", "action": "edit"})
    r = await _go(hass, r, {**shown(r), "dose_min_mm": 12, "dose_max_mm": 10})
    assert r["step_id"] == "zone_settings" and r["errors"] == {"dose_min_mm": "dose_order"}


async def test_the_site_left_empty_is_home_assistants(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "site")
    assert r["description_placeholders"]["site"] == \
        "Latitude -30 (set here), Longitude -60 (set here), Elevation 10 (set here)"
    r = await _go(hass, r, {})
    await _save(hass, r)
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert "site" not in entry.options["settings"]
    c = hass.config
    assert entry.runtime_data.settings.site == Site(c.latitude, c.longitude, c.elevation)


async def test_a_site_far_from_home_is_said_once_then_kept(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "site")
    form = shown(r)
    assert form == {"site_latitude": -30.0, "site_longitude": -60.0, "site_elevation_m": 10, "site_soil": "none"}
    r = await _go(hass, r, form)                                   # untouched: already stored, not said again
    assert r["type"] is FlowResultType.MENU
    r = await _go(hass, r, {"next_step_id": "site"})
    form = {**form, "site_latitude": -30.5}
    r = await _go(hass, r, form)
    assert r["errors"] == {"base": "site_far"} and " km from " in r["description_placeholders"]["error"]
    r = await _go(hass, r, form)                                   # sent again: kept
    assert r["type"] is FlowResultType.MENU
    await _save(hass, r)


async def test_zones_are_added_moved_and_removed(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"action": "add"})
    r = await _go(hass, r, {"name": "lawn ", "valve": 3, "area_m2": 50, "estimate_lpm": 20})
    assert r["errors"] == {"name": "duplicate_name"}                  # names tell zones apart (F-225)
    r = await _go(hass, r, {"name": "Back", "valve": 3, "area_m2": 50, "estimate_lpm": 20})
    assert r["step_id"] == "zone" and r["description_placeholders"] == {"zone": "Back"}
    r = await _go(hass, r, {"valve": "switch.valve_3"})
    assert r["type"] is FlowResultType.MENU
    r = await _go(hass, r, {"next_step_id": "zones"})
    r = await _go(hass, r, {"zone": "zone_1", "action": "up"})               # numbered, shown by name
    r = await _go(hass, r, {"next_step_id": "zones"})
    r = await _go(hass, r, {"zone": "verge", "action": "remove"})
    await _save(hass, r)
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert [z["key"] for z in entry.options["settings"]["zones"]] == ["lawn", "zone_1"]
    assert set(entry.options["entities"]["zones"]) == {"lawn", "zone_1"}
    assert [z.key for z in entry.runtime_data.settings.zones] == ["lawn", "zone_1"]
    assert entry.options["zones_numbered"] == 1
    assert hass.states.get("switch.sprink_o_matic_zone_paused_back") is not None   # the id from the name


async def test_the_last_zone_cant_be_removed(hass: HomeAssistant, options):
    options["settings"]["zones"] = options["settings"]["zones"][:1]
    del options["entities"]["zones"]["verge"]
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"zone": "lawn", "action": "remove"})
    assert r["errors"] == {"zone": "no_zones"}


async def test_a_cleared_optional_input_is_removed(hass: HomeAssistant, options):
    """F-225: the inputs are suggested, not defaults, so clearing one removes it."""
    options["entities"]["raining"] = "binary_sensor.raining"
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "inputs")
    assert shown(r)["raining"] == "binary_sensor.raining"
    flat = {k: v for k, v in options["entities"].items() if k not in ("zones", "raining")}
    r = await _go(hass, r, flat)
    assert r["type"] is FlowResultType.MENU
    await _save(hass, r)
    assert "raining" not in hass.config_entries.async_get_entry(entry.entry_id).options["entities"]


async def test_a_new_entry_by_forms(hass: HomeAssistant, options):
    s = options["settings"]
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.MENU and r["menu_options"] == ["forms", "settings"]
    flow = r["flow_id"]

    async def go(data):
        return await hass.config_entries.flow.async_configure(flow, data)

    r = await go({"next_step_id": "forms"})
    assert r["step_id"] == "site" and shown(r) == {"site_soil": "none"}
    r = await go({})                                               # Home Assistant's location
    assert r["step_id"] == "tariff"
    r = await go({"tariff_fixed": 100, "tariff_flat": "5 50\n10 100", "tariff_blocks": "15 10\n50 60"})
    assert r["errors"] == {"tariff_blocks": "last_block_inf"}
    r = await go({"tariff_fixed": 100, "tariff_flat": "", "tariff_blocks": "15 10\ninf 60"})
    assert r["step_id"] == "budget"
    r = await go({"budget_summer": 3000, "budget_winter": 1500, "budget_year": 15000,
                  "budget_et0_normal": ", ".join(map(str, s["budget"]["et0_normal"]))})
    assert r["step_id"] == "tank"
    r = await go({"tank_capacity_l": 2000})
    for step in ("waits", "window"):
        assert r["step_id"] == step
        r = await go({})                                           # all defaults
    assert r["step_id"] == "zone_settings"
    r = await go({"name": "Lawn", "valve": 1, "area_m2": 300, "estimate_lpm": 25})
    assert r["step_id"] == "zone"
    r = await go(ENTITIES["zones"]["lawn"])
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "more_zones"
    r = await go({"next_step_id": "inputs"})
    r = await go({k: v for k, v in ENTITIES.items() if k != "zones"})
    await hass.async_block_till_done()
    assert r["type"] is FlowResultType.CREATE_ENTRY
    stored = r["options"]["settings"]
    assert "site" not in stored and stored["tariff"]["flat"] == [] and stored["zones"][0]["key"] == "zone_1"
    rt = hass.config_entries.async_get_entry(r["result"].entry_id).runtime_data
    assert rt.settings.site.latitude == hass.config.latitude and rt.settings.waits.gust_kmh == 25



async def _by_forms(hass: HomeAssistant, options, tank: dict, inputs: dict | None = None, estimate: float | None = 25):
    """A new entry by forms, with the tank form as given; the inputs step's answer comes back if refused."""
    s = options["settings"]
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    flow = r["flow_id"]

    async def go(data):
        return await hass.config_entries.flow.async_configure(flow, data)

    await go({"next_step_id": "forms"})
    await go({})
    await go({"tariff_fixed": 100, "tariff_flat": "", "tariff_blocks": "15 10\ninf 60"})
    r = await go({"budget_summer": 3000, "budget_winter": 1500, "budget_year": 15000,
                  "budget_et0_normal": ", ".join(map(str, s["budget"]["et0_normal"]))})
    assert r["step_id"] == "tank"
    r = await go(tank)
    assert r["step_id"] == "waits", r.get("errors")
    await go({})
    await go({})
    await go({"name": "Lawn", "valve": 1, "area_m2": 300} | ({"estimate_lpm": estimate} if estimate else {}))
    if not estimate:                                               # its own meter: refused at once
        r = await go(ENTITIES["zones"]["lawn"] | {"meter_total": "sensor.total"})
        assert r["step_id"] == "zone" and r["errors"] == {"base": "meter_needs_an_estimate"}
    await go(ENTITIES["zones"]["lawn"])
    await go({"next_step_id": "inputs"})
    r = await go({k: v for k, v in ENTITIES.items() if k != "zones"} | (inputs or {}))
    await hass.async_block_till_done()
    return r, go


async def test_a_defaults_files_zone_without_a_name_is_shown_by_its_key(hass: HomeAssistant, options, monkeypatch):
    zone = {k: v for k, v in options["settings"]["zones"][0].items() if k != "name"}

    async def defaults(_hass):
        return {"settings": {**options["settings"], "zones": [zone]}}
    monkeypatch.setattr(config_flow, "async_read_defaults", defaults)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "forms"})
    while r["step_id"] != "zone":
        r = await hass.config_entries.flow.async_configure(r["flow_id"], shown(r))
        assert not r["errors"]
    assert r["description_placeholders"] == {"zone": "lawn"}


async def test_a_new_entry_defaults_to_unlimited(hass: HomeAssistant, options):
    """F-227 (Q-54): the tank form left empty is an unlimited supply: no tank count, no Tank sensor or button."""
    r, _ = await _by_forms(hass, options, {})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert "supply" not in r["options"]["settings"] and "tank" not in r["options"]["settings"]
    assert not hass.config_entries.async_get_entry(r["result"].entry_id).runtime_data.settings.has_tank
    assert hass.states.get("sensor.sprink_o_matic_tank") is None
    assert hass.states.get("button.sprink_o_matic_tank_full") is None


async def test_a_supply_meter_with_a_tank_needs_its_place(hass: HomeAssistant, options):
    """F-214: before the tank or after its pump: refused at the inputs, and at Save, until said. Its flow before
    the tank counts the tank by itself. Without a tank it needs no place."""
    tank = {"supply_type": "tank", "tank_capacity_l": 2000}
    r, go = await _by_forms(hass, options, tank | {"tank_fill_lpm": 40}, {"supply_total": "sensor.total"})
    assert r["step_id"] == "inputs" and r["errors"] == {"base": "meter_needs_a_place"}
    hass.config_entries.flow.async_abort(r["flow_id"])
    r, _ = await _by_forms(hass, options, tank | {"supply_meter": "mains"}, {"supply_flow": "sensor.flow"})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r.get("errors")
    entry = hass.config_entries.async_get_entry(r["result"].entry_id)
    r = await _open(hass, entry, "tank")
    r = await _go(hass, r, {k: v for k, v in shown(r).items() if k != "supply_meter"} | {"tank_fill_lpm": 40})
    r = await _go(hass, r, {"next_step_id": "save"})
    assert r["step_id"] == "save" and "Where the supply meter is: With a tank" in r["description_placeholders"]["error"]
    hass.config_entries.options.async_abort(r["flow_id"])
    await hass.config_entries.async_remove(entry.entry_id)
    r, _ = await _by_forms(hass, options, {}, {"supply_total": "sensor.total", "supply_flow": "sensor.flow"})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r.get("errors")
    assert r["options"]["entities"]["supply_total"] == "sensor.total"


async def test_a_metered_zone_needs_its_estimate(hass: HomeAssistant, options):
    """F-214, the owner's: refused where the inputs are picked, and at Save when the estimate is taken out later;
    without a meter it stays optional, as in every release."""
    for inputs in ({"supply_total": "sensor.total"}, {"supply_flow": "sensor.flow"}):
        r, _ = await _by_forms(hass, options, {}, inputs, estimate=None)
        assert r["step_id"] == "inputs" and r["errors"] == {"base": "meter_needs_an_estimate"}
        hass.config_entries.flow.async_abort(r["flow_id"])
    r, _ = await _by_forms(hass, options, {}, {}, estimate=None)
    assert r["type"] is FlowResultType.CREATE_ENTRY, r.get("errors")
    entry = hass.config_entries.async_get_entry(r["result"].entry_id)
    r = await _open(hass, entry, "inputs")
    r = await _go(hass, r, shown(r) | {"supply_total": "sensor.total"})
    assert r["errors"] == {"base": "meter_needs_an_estimate"}
    hass.config_entries.options.async_abort(r["flow_id"])
    await hass.config_entries.async_remove(entry.entry_id)
    r, _ = await _by_forms(hass, options, {}, {"supply_total": "sensor.total"})
    entry = hass.config_entries.async_get_entry(r["result"].entry_id)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"zone": "zone_1", "action": "edit"})
    r = await _go(hass, r, {k: v for k, v in shown(r).items() if k != "estimate_lpm"})
    r = await _go(hass, r, shown(r))                                     # its inputs
    r = await _go(hass, r, {"next_step_id": "save"})
    assert r["step_id"] == "save" and "Lawn: Estimated flow: A zone with a water meter" in \
        r["description_placeholders"]["error"]


async def test_a_tank_needs_a_level_a_flow_or_a_rate(hass: HomeAssistant, options):
    """F-227: a tank without its size is refused at its form; one with no way to be counted, at the inputs (where
    both are known), and at Save. A level sensor, a fill flow sensor or a fixed rate each will do."""
    s = options["settings"]
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    tariff = {"tariff_fixed": 100, "tariff_flat": "", "tariff_blocks": "15 10\ninf 60"}
    for data in ({"next_step_id": "forms"}, {}, tariff,
                 {"budget_summer": 3000, "budget_winter": 1500, "budget_year": 15000,
                  "budget_et0_normal": ", ".join(map(str, s["budget"]["et0_normal"]))}):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], data)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"supply_type": "tank"})
    assert r["step_id"] == "tank" and r["errors"] == {"tank_capacity_l": "required"}     # no size
    hass.config_entries.flow.async_abort(r["flow_id"])
    r, go = await _by_forms(hass, options, {"supply_type": "tank", "tank_capacity_l": 2000})
    assert r["step_id"] == "inputs" and r["errors"] == {"base": "tank_needs_a_count"}
    r = await go({k: v for k, v in ENTITIES.items() if k != "zones"} | {"tank_level": "sensor.tank_level"})
    await hass.async_block_till_done()
    assert r["type"] is FlowResultType.CREATE_ENTRY and r["options"]["settings"]["supply"] == {"type": "tank"}
    for given in ({"tank_fill": "sensor.tank_fill"}, {}):
        await hass.config_entries.async_remove(r["result"].entry_id)        # one entry at a time
        tank = {"supply_type": "tank", "tank_capacity_l": 2000} | ({} if given else {"tank_fill_lpm": 40})
        r, _ = await _by_forms(hass, options, tank, given)
        assert r["type"] is FlowResultType.CREATE_ENTRY, r.get("errors")
    entry = hass.config_entries.async_get_entry(r["result"].entry_id)       # counted by its fixed rate
    r = await _open(hass, entry, "tank")
    r = await _go(hass, r, {k: v for k, v in shown(r).items() if k != "tank_fill_lpm"})      # emptied
    r = await _go(hass, r, {"next_step_id": "save"})
    assert r["step_id"] == "save" and "A tank needs a level sensor" in r["description_placeholders"]["error"]


async def test_a_tank_or_window_short_of_the_hottest_day_is_warned_once(hass: HomeAssistant, options):
    """F-227 (D-61): saving the tank or the window checks an average day of the hottest month; short, the form
    names the cause once, and keeps the settings when sent again."""
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "tank")
    slow = {**shown(r), "tank_fill_lpm": 0.1}
    r = await _go(hass, r, slow)
    assert r["step_id"] == "tank" and r["errors"] == {"base": "coverage_short"}
    assert "The tank fills too slowly" in r["description_placeholders"]["error"]
    r = await _go(hass, r, slow)                                          # sent again: kept
    assert r["type"] is FlowResultType.MENU
    r = await _go(hass, r, {"next_step_id": "window"})
    short = {**shown(r), "window_end_sun": "none", "window_end_offset_min": 0, "window_end_latest": None,
             "window_end_at": "00:20"}
    short = {k: v for k, v in short.items() if v is not None}
    r = await _go(hass, r, short)
    assert r["errors"] == {"base": "coverage_short"}, r.get("errors")
    assert "The window is too short" in r["description_placeholders"]["error"]
    await _save(hass, await _go(hass, r, short))
    assert hass.config_entries.async_get_entry(entry.entry_id).options["settings"]["tank"]["fill_lpm"] == 0.1
    await hass.async_block_till_done()
    rt = hass.config_entries.async_get_entry(entry.entry_id).runtime_data
    rt.check_repairs()                          # saved past the warning: accepted, so dismissed already (D-62)
    assert "coverage_short" in rt.state.dismissed
    assert "coverage_short" not in [w.kind for w in rt.active_warnings()]

def _strings(path):
    return json.loads((ROOT / path).read_text())


@pytest.mark.parametrize("path", ["strings.json", "translations/en.json", "translations/es.json",
                                  "translations/es-419.json"])
def test_every_field_has_a_label_and_a_short_help(path):
    """docs/UX.md, 3: what it does, in a sentence or two. What the form shows itself isn't said again."""
    d = _strings(path)
    for section in ("config", "options"):
        steps = d[section]["step"]
        for f in (f for f in F.FIELDS if f.path != "zones.*.key"):             # a key: never shown (F-225)
            step = steps["zone_settings" if f.group == "zones" else f.group]
            assert step["data"][f.key], (section, f.key)
        assert set(steps["zone_settings"]["data"]) == {f.key for f in F.FIELDS if f.per_zone and f.name != "key"}
        for name, step in steps.items():
            for key, help_ in step.get("data_description", {}).items():
                assert 0 < len(help_) <= 200, (name, key, len(help_))
                assert not help_.startswith(("Optional", "Required", "Opcional", "Obligatori")), (name, key)
                assert "the default" not in help_ and "por defecto" not in help_, (name, key)


def test_strings_and_english_agree():
    assert _strings("strings.json") == _strings("translations/en.json")


# ---- review fixes ----

async def _save_untouched_everywhere(hass, entry):
    r = await hass.config_entries.options.async_init(entry.entry_id)
    for step in GROUP_STEPS:
        r = await _go(hass, r, {"next_step_id": step})
        r = await _go(hass, r, shown(r))
        assert r["type"] is FlowResultType.MENU, (step, r.get("errors"))
    for z in entry.options["settings"]["zones"]:
        r = await _go(hass, r, {"next_step_id": "zones"})
        r = await _go(hass, r, {"zone": z["key"], "action": "edit"})
        r = await _go(hass, r, shown(r))
        r = await _go(hass, r, shown(r))                                 # its inputs
        assert r["type"] is FlowResultType.MENU
    await _save(hass, r)


@pytest.mark.parametrize("seed", range(5))
async def test_an_untouched_save_keeps_every_number_exactly(hass: HomeAssistant, options, seed, freezer):
    """Arbitrary valid floats everywhere: opening and saving every form untouched stores the same settings
    (only what differs from the defaults, nothing rounded). The clock stands still: with the real one a night of
    these settings could begin meanwhile (test_free_water runs such nights)."""
    import random

    from tests.core.test_fields import _random_settings
    options["settings"] = _random_settings(random.Random(seed))
    entry = await _setup(hass, options)
    await _save_untouched_everywhere(hass, entry)
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert entry.options["settings"] == F.minimal(options["settings"])


async def test_a_save_stores_only_what_differs_from_the_defaults(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    await _save_untouched_everywhere(hass, entry)
    stored = hass.config_entries.async_get_entry(entry.entry_id).options["settings"]
    assert stored == F.minimal(options["settings"]) and "window" not in stored and "extreme" not in stored
    assert "kc" not in stored["zones"][0]


async def test_saving_an_older_version_s_options_keeps_every_setting_in_use(hass: HomeAssistant, options):
    """Options as 2026.12.0 stored them: every default written out, the window in its old keys. A save drops
    the values equal to their defaults and the two old window keys; the settings in use stay the same."""
    full = codec.dump(Settings.from_dict(options["settings"]))
    full["window"] = {"start": "00:05:00", "latest_end": "07:00:00", "before_sunrise_min": 15}
    options["settings"] = full
    entry = await _setup(hass, options)
    before = entry.runtime_data.settings
    await _save_untouched_everywhere(hass, entry)
    stored = entry.options["settings"]
    assert "window" not in stored and "extreme" not in stored and "kc" not in stored["zones"][0]
    assert entry.runtime_data.settings == before == Settings.from_dict(stored)

    full["window"] |= {"latest_end": "06:30:00"}                     # a window of the owner's own is kept
    hass.config_entries.async_update_entry(entry, options={**entry.options, "settings": full})
    assert await hass.config_entries.async_reload(entry.entry_id)
    before = entry.runtime_data.settings
    await _save_untouched_everywhere(hass, entry)
    assert entry.options["settings"]["window"]["latest_end"] == "06:30:00"
    assert entry.runtime_data.settings == before


async def test_an_unknown_stored_setting_stays_until_save_takes_it_out(hass: HomeAssistant, options):
    """One a newer release stored, or a typo: the entry doesn't load, Configure names it, and what is stored stays as
    it was until the person saves."""
    options["settings"]["waits"]["from_the_future"] = 3
    kept = F.copy(options["settings"])
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is config_entries.ConfigEntryState.SETUP_ERROR
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert "waits.from_the_future: no such setting (stored: 3)" in r["description_placeholders"]["left_out"]
    assert entry.options["settings"] == kept
    await _save(hass, r)
    assert "from_the_future" not in entry.options["settings"].get("waits", {})
    assert entry.state is config_entries.ConfigEntryState.LOADED


async def test_a_zone_tonight_still_owes_cant_be_removed(hass: HomeAssistant, world, options):
    """Its pass may be running; the night needs it until it ends (the YAML route refuses it too)."""
    await world.install(options)
    await world.until(dt.time(0, 8))
    assert world.rt.state.night.watering and world.rt.state.night.watering.zone == "lawn"
    r = await _open(hass, world.entry, "zones")
    r = await _go(hass, r, {"zone": "lawn", "action": "remove"})
    assert r["errors"] == {"zone": "zone_in_tonight"}
    r = await _go(hass, r, {"zone": "verge", "action": "edit"})      # another zone is fine
    assert r["step_id"] == "zone_settings"
    r = await _open(hass, world.entry, "settings")
    yaml = F.copy(world.entry.options["settings"])
    yaml["zones"] = yaml["zones"][1:]
    r = await _go(hass, r, {"settings": yaml})
    assert r["errors"] == {"settings": "invalid_settings"} and "zones.lawn: Tonight" in \
        r["description_placeholders"]["error"]


async def test_a_zone_gone_from_the_settings_mid_pass_doesnt_stop_the_night(hass: HomeAssistant, world, options):
    """Settings changed behind the form's back (or a key renamed): the night drops the zone and goes on."""
    await world.install(options)
    await world.until(dt.time(0, 8))
    assert world.rt.state.night.watering.zone == "lawn"
    settings = F.copy(world.entry.options["settings"])
    settings["zones"] = settings["zones"][1:]
    entities = F.copy(world.entry.options["entities"])
    del entities["zones"]["lawn"]
    hass.config_entries.async_update_entry(world.entry, options={"settings": settings, "entities": entities})
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    await world.until(dt.time(7, 30))
    rt = world.entry.runtime_data
    assert rt.state.night.phase.value == "done" and rt.state.nights[-1].night.isoformat() == "2026-12-17"
    assert set(rt.state.deficits) == {"verge"} and rt.state.nights[-1].verdicts.keys() == {"verge"}
    # the pass under way when the zone went isn't booked (nothing to book it to); in Live the controller's
    # own timed run closes its valve


async def test_a_stored_price_without_end_is_asked_for_again(hass: HomeAssistant, options):
    """The store writes an infinite price as null. The form shows it lost, never as a price nobody typed, and
    Save asks for it."""
    options["settings"]["tariff"] |= {"flat": [[5, None], [10, 100]], "blocks": [[15, 10], ["inf", None]]}
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "tariff")
    form = shown(r)
    assert form["tariff_flat"] == "5 ?\n10 100" and form["tariff_blocks"] == "15 10\ninf ?"
    r = await _go(hass, r, form)
    assert set(r["errors"]) == {"tariff_flat", "tariff_blocks"}
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await _go(hass, r, {"next_step_id": "save"})
    assert r["errors"] == {"base": "invalid_settings"} and all(
        k in r["description_placeholders"]["error"] for k in (
            "Fixed charge by use: a number", "Price blocks: a number"))
    r = await _go(hass, r, {})
    r = await _go(hass, r, {"next_step_id": "tariff"})
    await _save(hass, await _go(hass, r, form | {"tariff_flat": "5 50\n10 100",
                                                         "tariff_blocks": "15 10\ninf 40"}))
    assert entry.options["settings"]["tariff"]["blocks"] == [[15, 10], ["inf", 40]]
    assert entry.options["settings"]["tariff"]["flat"] == [[5, 50], [10, 100]]


async def test_a_stored_flow_under_the_minimum_is_named_at_save(hass: HomeAssistant, options):
    """It loads and waters; the other forms open and go on, and Save names it until it is raised."""
    options["settings"]["zones"][1]["estimate_lpm"] = 0.005
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "budget")
    r = await _go(hass, r, shown(r))
    assert r["type"] is FlowResultType.MENU
    r = await _go(hass, r, {"next_step_id": "save"})
    assert "Verge: Estimated flow: out of range (from 0.01 to" in r["description_placeholders"]["error"]


@pytest.mark.parametrize("stored", [{"at": "22:00:00"}, {"sun": "dusk"}], ids=str)
async def test_a_window_is_set_to_start_at_sunset_with_its_time_emptied(hass: HomeAssistant, options, stored):
    options["settings"]["window"] = {"start": stored}
    entry = await _setup(hass, options, loads="at" in stored)
    r = await _open(hass, entry, "window")
    typed = {k: v for k, v in shown(r).items() if k != "window_start_at"} | {"window_start_sun": "sunset"}
    await _save(hass, await _go(hass, r, typed))
    assert entry.state.name == "LOADED" and entry.options["settings"]["window"]["start"] == {"sun": "sunset"}


async def test_a_stored_refused_value_doesnt_lock_the_other_forms(hass: HomeAssistant, options):
    """Two contradictions stored, in two groups, stop the setup: each can be fixed on its own; Save names what is
    still to fix."""
    options["settings"]["window"] = {"start": {"at": "22:00:00", "sun": "sunset"}}
    options["settings"]["zones"][0] |= {"dose_min_mm": 12, "dose_max_mm": 10}
    entry = await _setup(hass, options, loads=False)
    assert "window.start.at: " in entry.reason and "zones.lawn.dose_min_mm: " in entry.reason
    r = await _open(hass, entry, "tariff")
    r = await _go(hass, r, shown(r))
    assert r["type"] is FlowResultType.MENU                              # adds nothing: saved
    r = await _go(hass, r, {"next_step_id": "window"})
    r = await _go(hass, r, {k: v for k, v in shown(r).items() if k != "window_start_sun"})
    assert r["type"] is FlowResultType.MENU
    r = await _go(hass, r, {"next_step_id": "save"})
    assert r["step_id"] == "save" and r["errors"] == {"base": "invalid_settings"}
    assert "Lawn: Smallest dose: the smallest dose is above" in r["description_placeholders"]["error"]
    r = await _go(hass, r, {})                                           # back to the menu
    r = await _go(hass, r, {"next_step_id": "zones"})
    r = await _go(hass, r, {"zone": "lawn", "action": "edit"})
    r = await _go(hass, r, {**shown(r), "dose_min_mm": 5})
    r = await _go(hass, r, shown(r))
    await _save(hass, r)



async def test_the_settings_step_refuses_no_area_and_no_zones(hass: HomeAssistant, options):
    """Ported from the clock branch's test of the one-object settings step: the YAML route now."""
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "settings"})
    flat = F.copy(options["settings"])
    flat["zones"][0]["area_m2"] = 0
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": flat})
    assert r["errors"] == {"settings": "invalid_settings"} and "zones.lawn.area_m2: out of range (from 0.01" in \
        r["description_placeholders"]["error"]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": options["settings"] | {"zones": []}})
    assert r["errors"] == {"settings": "invalid_settings"} and "at least one zone" in \
        r["description_placeholders"]["error"]


async def test_the_safety_message_is_set_checked_and_cleared_in_the_inputs_step(hass: HomeAssistant, options):
    """D-51: an optional notify action and its data, on the inputs step. An action Home Assistant doesn't
    have, or data that isn't a mapping, is refused; cleared, it is removed."""
    hass.services.async_register("notify", "sprinklers_test", lambda call: None)
    entry = await _setup(hass, options)
    flat = {k: v for k, v in options["entities"].items() if k != "zones"}
    r = await _open(hass, entry, "inputs")
    r = await _go(hass, r, flat | {"notify_action": "notify.nobody"})
    assert r["errors"] == {"notify_action": "unknown_action"}
    r = await _go(hass, r, flat | {"notify_action": "notify.sprinklers_test", "notify_data": ["a", "list"]})
    assert r["errors"] == {"notify_data": "notify_data"}
    r = await _go(hass, r, flat | {"notify_action": "notify.sprinklers_test", "notify_data": {"title": "Sprinklers"}})
    assert r["type"] is FlowResultType.MENU
    await _save(hass, r)
    stored = hass.config_entries.async_get_entry(entry.entry_id).options["entities"]
    assert stored["notify"] == {"action": "notify.sprinklers_test", "data": {"title": "Sprinklers"}}
    r = await _open(hass, entry, "inputs")
    assert shown(r)["notify_action"] == "notify.sprinklers_test"
    r = await _go(hass, r, flat)
    await _save(hass, r)
    assert "notify" not in hass.config_entries.async_get_entry(entry.entry_id).options["entities"]


# ---- F-225: zone keys by number ----

async def _yaml(hass, entry):
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await _go(hass, r, {"next_step_id": "settings"})
    return r, next(iter(r["data_schema"].schema)).default()


async def test_the_yaml_step_refuses_a_changed_key_and_numbers_a_new_zone(hass: HomeAssistant, options):
    """D-60 "B": a key isn't changed in the YAML either; to rename, remove the zone and add it again. A zone
    pasted without a key gets the next number."""
    entry = await _setup(hass, options)
    r, shown_ = await _yaml(hass, entry)
    renamed = F.copy(shown_)
    renamed["zones"][1]["key"] = "front"
    r = await _go(hass, r, {"settings": renamed})
    assert r["errors"] == {"settings": "invalid_settings"}
    assert "zones.front.key: a zone's key is given by number" in r["description_placeholders"]["error"]
    added = F.copy(shown_)
    added["zones"].append({"name": "Back", "valve": 3, "area_m2": 50, "estimate_lpm": 20})
    r = await _go(hass, r, {"settings": added})
    r = await _go(hass, r, {k: v for k, v in ENTITIES.items() if k != "zones"})
    for z in ("lawn", "verge"):
        r = await _go(hass, r, ENTITIES["zones"][z])
    r = await _go(hass, r, {"valve": "switch.valve_3"})
    await hass.async_block_till_done()
    assert r["type"] is FlowResultType.CREATE_ENTRY
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert [z["key"] for z in entry.options["settings"]["zones"]] == ["lawn", "verge", "zone_1"]
    assert entry.options["zones_numbered"] == 1


@pytest.mark.parametrize(("change", "says"), [
    (lambda d: d["waits"].update(run_min=""), "waits.run_min: vacío"),
    (lambda d: d["waits"].update(block_max_min=[]), "waits.block_max_min: vacío"),
    (lambda d: d["waits"].update(zone_gap_s=None), "waits.zone_gap_s: vacío"),
    (lambda d: d["zones"][0].pop("area_m2"), "zones.lawn.area_m2: obligatorio"),
    (lambda d: d["budget"].update(summer=None), "budget.summer: obligatorio"),
    (lambda d: d.pop("budget"), "budget.winter: obligatorio"),
    (lambda d: d["zones"][1].update(share=2), "zones.verge.share: no existe ese ajuste"),
])
@pytest.mark.parametrize("new", [True, False])
async def test_the_yaml_step_stays_open_and_says_where_it_is_wrong(hass: HomeAssistant, options, change, says, new):
    hass.config.language = "es"
    if new:
        flow, data = hass.config_entries.flow, options["settings"]
        r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        r = await flow.async_configure(r["flow_id"], {"next_step_id": "settings"})
    else:
        flow = hass.config_entries.options
        r, data = await _yaml(hass, await _setup(hass, options))
    data = F.copy(data)
    change(data)
    r = await flow.async_configure(r["flow_id"], {"settings": data})
    assert r["step_id"] == "settings" and r["errors"] == {"settings": "invalid_settings"}
    assert says in r["description_placeholders"]["error"]


async def test_a_required_value_stored_as_null_is_named_and_set_from_its_form(hass: HomeAssistant, options):
    """The YAML step took one until now: that install says what is missing, Configure's Save names it, and typing it
    is enough."""
    options["settings"]["budget"]["summer"] = None
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id) and "budget.summer: required" in entry.reason
    r = await _open(hass, entry, "save")
    assert "Most for a summer month: required" in r["description_placeholders"]["error"]
    r = await _open(hass, entry, "budget")
    r = await _go(hass, r, shown(r) | {"budget_summer": 3000})
    await _save(hass, r)
    assert hass.config_entries.async_get_entry(entry.entry_id).options["settings"]["budget"]["summer"] == 3000


async def test_a_zone_key_no_form_gives_is_told_and_its_zone_gets_another(hass: HomeAssistant, options):
    """Its inputs were under the old one, so they are asked for again."""
    options["settings"]["zones"][0]["key"] = "Lawn"
    entry = await _setup(hass, options, loads=False)
    assert "zones.Lawn.key: " in entry.reason
    assert [z["key"] for z in Draft.of(hass, entry).zones] == ["zone_1", "verge"]
    r = await _open(hass, entry, "save")
    assert "Valve: required" in r["description_placeholders"]["error"]


async def test_an_empty_value_stored_is_named_and_cleared_by_its_form(hass: HomeAssistant, options):
    """Also taken by the YAML step until now. The setup says it, and never takes the default without a word; its form
    shows the default, and sending it is enough."""
    stored = options["settings"]
    stored["budget"] |= {"notify_gone": None, "rain_normal": []}
    stored["tank"]["house_on_tank"] = None
    stored["zones"][0]["watch_extreme"] = None
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id) and entry.reason.count("empty: give a value") == 4
    r = await _open(hass, entry, "save")
    assert r["description_placeholders"]["error"].count("empty: give a value") == 3
    for part in ("budget", "tank"):
        r = await _open(hass, entry, part) if part == "budget" else await _go(hass, r, {"next_step_id": part})
        r = await _go(hass, r, shown(r))
    r = await _go(hass, r, {"next_step_id": "zones"})
    r = await _go(hass, r, {"zone": "lawn", "action": "edit"})
    r = await _go(hass, r, shown(r))
    r = await _go(hass, r, ENTITIES["zones"]["lawn"])
    await _save(hass, r)
    now = hass.config_entries.async_get_entry(entry.entry_id).options["settings"]
    assert not {"notify_gone", "rain_normal"} & set(now["budget"]) and "house_on_tank" not in now["tank"]


async def test_the_yaml_step_names_both_problems_of_a_zone_whose_key_has_a_dot(hass: HomeAssistant, options):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "settings"})
    data = F.copy(options["settings"])
    data["zones"][0] |= {"key": "front.lawn", "area_m2": 0}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": data})
    said = r["description_placeholders"]["error"]
    assert "zones.front.lawn.key: " in said and "zones.front.lawn.area_m2: out of range (from 0.01" in said


async def test_the_yaml_step_ends_in_the_check_of_the_whole(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r, shown_ = await _yaml(hass, entry)
    r = await _go(hass, r, {"settings": shown_})
    r = await _go(hass, r, {k: v for k, v in ENTITIES.items() if k != "zones"})
    for z in ("lawn", "verge"):
        r = await _go(hass, r, ENTITIES["zones"]["lawn"])
    assert r["step_id"] == "save" and "Verge: Valve: the same valve as Lawn" in r["description_placeholders"]["error"]
    assert entry.options == options


async def test_a_save_while_it_waters_reaches_that_night(hass: HomeAssistant, world: World, options):
    """D-68, by Configure: the valve in use stays, and the rest of the night takes the new values."""
    entry = await world.install(options)
    await world.go_live()
    await world.until(dt.time(0, 10))
    night = entry.runtime_data.state.night
    hass.states.async_set("switch.valve_9", "off")
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"zone": night.watering.zone, "action": "edit"})
    r = await _go(hass, r, shown(r))
    r = await _go(hass, r, shown(r) | {"valve": "switch.valve_9"})
    assert r["step_id"] == "zone" and r["errors"] == {"valve": "valve_running"}
    r = await _open(hass, entry, "budget")
    r = await _go(hass, r, shown(r) | {"night_max_l": 600})
    assert "It is watering now" in _question(r := await _go(hass, r, {"next_step_id": "save"}))
    r = await _go(hass, r, {"next_step_id": "store"})
    await hass.async_block_till_done()
    assert r["type"] is FlowResultType.CREATE_ENTRY
    after = entry.runtime_data.state.night
    assert after.watering == night.watering and sum(after.owed_l.values()) == pytest.approx(600)


def _question(r) -> str:
    assert r["type"] is FlowResultType.MENU and r["menu_options"] == ["store", "back"], r
    return r["description_placeholders"]["asks"]


async def test_a_force_waiting_is_named_and_cancelled_by_a_save(hass: HomeAssistant, world: World, options):
    """D-68, by Configure as by the panel: named, asked again when it is another, and gone only once saved."""
    entry = await world.install(options)
    await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    await _save(hass, await _go(hass, r := await _open(hass, entry, "waits"), shown(r)))
    assert world.rt.state.forced                                                   # nothing changed: kept, not asked
    r = await _open(hass, entry, "waits")
    r = await _go(hass, r, shown(r) | {"waits_gust_kmh": 30})
    r = await _go(hass, r, {"next_step_id": "save"})
    assert _question(r) == "Force full, 4 mm is set for the night of 2026-12-17. Saving cancels it."
    r = await _go(hass, r, {"next_step_id": "back"})                    # not saved, and nothing typed is lost
    assert "save" in r["menu_options"] and world.rt.state.forced and world.rt.settings.waits.gust_kmh == 25
    r = await _go(hass, r, {"next_step_id": "save"})
    await world.rt.async_force(Kind.FORCE, When.TONIGHT)                           # another, between the two
    r = await _go(hass, r, {"next_step_id": "store"})
    assert _question(r).startswith("Force is set") and world.rt.state.forced
    world.events.clear()
    r = await _go(hass, r, {"next_step_id": "store"})
    await hass.async_block_till_done()
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert world.rt.state.forced is None and world.rt.settings.waits.gust_kmh == 30
    (told,) = [e for e in world.events if e["type"] == "force_cancelled"]
    assert told["reason"] == "settings_changed" and any("the settings changed" in line for line in world.log)


async def test_a_refused_save_keeps_the_force(hass: HomeAssistant, world: World, options):
    options["settings"]["zones"][1]["estimate_lpm"] = 0.005                        # refused since it was stored
    entry = await world.install(options)
    await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    r = await _open(hass, entry, "waits")
    r = await _go(hass, r, shown(r) | {"waits_gust_kmh": 30})
    r = await _go(hass, r, {"next_step_id": "save"})
    assert r["errors"] == {"base": "invalid_settings"} and world.rt.state.forced


@pytest.mark.parametrize("change", [{"entities": {"pause_while_on": ["switch.pump"]}}, {"zones_numbered": 7}])
async def test_configure_open_since_before_new_inputs_or_a_zone_number_is_stale(
        hass: HomeAssistant, options, change):
    """The inputs' own copy; and the highest number given to a zone, or a number would be given twice."""
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "waits")
    r = await _go(hass, r, shown(r) | {"waits_gust_kmh": 30})
    stored = F.copy(dict(entry.options))
    stored |= {k: {**stored[k], **v} if isinstance(v, dict) else v for k, v in change.items()}
    hass.config_entries.async_update_entry(entry, options=stored)
    r = await _go(hass, r, {"next_step_id": "save"})
    assert (r["type"], r["reason"]) == (FlowResultType.ABORT, "stale") and entry.options == stored


@pytest.mark.parametrize("already", [True, False])
async def test_the_yaml_route_says_short_coverage_only_when_it_is_new(hass: HomeAssistant, options, already):
    """F-227 (D-61): the stored settings had the warning, or the pasted ones bring it."""
    if already:
        options["settings"]["tank"]["fill_lpm"] = 0.1
    r, shown_ = await _yaml(hass, await _setup(hass, options))
    shown_["tank"]["fill_lpm"] = 0.1
    r = await _go(hass, r, {"settings": shown_})
    r = await _go(hass, r, {k: v for k, v in ENTITIES.items() if k != "zones"})
    assert (r["errors"], r["step_id"]) == (({}, "zone") if already else ({"base": "coverage_short"}, "inputs"))


@pytest.mark.parametrize("asked", [False, True])
async def test_configure_open_since_before_a_change_elsewhere_doesnt_undo_it(hass: HomeAssistant, world: World,
                                                                             options, asked):
    """D-68: its copy holds the old values of every part. Also when the change comes while its question is open."""
    entry = await world.install(options)
    if asked:
        await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    r = await _open(hass, entry, "waits")
    r = await _go(hass, r, shown(r) | {"waits_gust_kmh": 30})
    if asked:
        _question(r := await _go(hass, r, {"next_step_id": "save"}))
    stored = F.copy(dict(entry.options))
    stored["settings"].setdefault("tank", {})["reserve_l"] = 123                   # as the panel stores it
    hass.config_entries.async_update_entry(entry, options=stored)
    await hass.config_entries.async_reload(entry.entry_id)
    r = await _go(hass, r, {"next_step_id": "store" if asked else "save"})
    await hass.async_block_till_done()
    assert (r["type"], r["reason"]) == (FlowResultType.ABORT, "stale")
    assert world.rt.settings.tank.reserve_l == 123 and world.rt.settings.waits.gust_kmh == 25
    assert bool(world.rt.state.forced) is asked


async def test_the_yaml_route_asks_too(hass: HomeAssistant, world: World, options):
    entry = await world.install(options)
    await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    r, shown_ = await _yaml(hass, entry)
    shown_["waits"]["gust_kmh"] = 30
    r = await _go(hass, r, {"settings": shown_})
    r = await _go(hass, r, {k: v for k, v in ENTITIES.items() if k != "zones"})
    for z in ("lawn", "verge"):
        r = await _go(hass, r, ENTITIES["zones"][z])
    assert "Saving cancels it" in _question(r) and world.rt.state.forced


async def test_what_configure_says_of_the_whole_is_in_home_assistants_language(hass: HomeAssistant, world: World,
                                                                                options):
    hass.config.language = "es"
    entry = await world.install(options)
    await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    r = await _open(hass, entry, "site")
    assert r["description_placeholders"]["site"].startswith("Latitud -30 (definido acá), Longitud -60 (definido acá), ")
    r = await _open(hass, entry, "window")
    assert "noche" in r["description_placeholders"]["window_year"]
    r = await _open(hass, entry, "tank")
    r = await _go(hass, r, slow := {**shown(r), "tank_fill_lpm": 0.1})
    assert "El tanque se llena muy despacio" in r["description_placeholders"]["error"]
    r = await _go(hass, await _go(hass, r, slow), {"next_step_id": "site"})
    r = await _go(hass, r, {"site_latitude": -31.0, "site_longitude": -60.0})
    assert "ubicación de Home Assistant" in r["description_placeholders"]["error"]
    r = await _go(hass, await _go(hass, r, {"site_latitude": -31.0, "site_longitude": -60.0}), {"next_step_id": "save"})
    assert "Al guardar se cancela" in _question(r)


async def test_why_configure_refuses_a_value_is_in_home_assistants_language(hass: HomeAssistant, options):
    """By the names the forms have, a zone by its own; the YAML's by path, as they are written there."""
    hass.config.language = "es"
    options["settings"]["zones"][1]["estimate_lpm"] = 0.005                # refused since it was stored
    entry = await _setup(hass, options)
    said = lambda r: r["description_placeholders"]["error"]                # noqa: E731
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"zone": "lawn", "action": "edit"})
    r = await _go(hass, r, {**shown(r), "weight": 0})
    assert r["errors"] == {"weight": "out_of_range"} and said(r).startswith(
        "Importancia de la zona: fuera de rango (más de 0, hasta ")
    r = await _open(hass, entry, "save")
    assert said(r).startswith("Verge: Caudal estimado: fuera de rango (de 0.01 a ")
    r, yaml = await _yaml(hass, entry)
    r = await _go(hass, r, {"settings": {**yaml, "waits": {"gust_kmh": 999, "run_min": "x"}}})
    assert "waits.gust_kmh: fuera de rango (de 0 a 200 km/h)" in said(r) and "waits.run_min: un número" in said(r)


async def test_a_removed_zones_number_is_not_given_again(hass: HomeAssistant, options):
    """Writer's default: numbers only grow, so a new zone never takes a removed one's stored history."""
    options["settings"]["zones"][1]["key"] = "zone_2"
    options["entities"]["zones"]["zone_2"] = options["entities"]["zones"].pop("verge")
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"zone": "zone_2", "action": "remove"})
    await _save(hass, r)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"action": "add"})
    r = await _go(hass, r, {"name": "Verge", "valve": 2, "area_m2": 200, "estimate_lpm": 25})
    r = await _go(hass, r, {"valve": "switch.valve_2"})
    await _save(hass, r)
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert [z["key"] for z in entry.options["settings"]["zones"]] == ["lawn", "zone_3"]


async def test_a_zone_needs_a_name(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"action": "add"})
    with pytest.raises(InvalidData):                                # required in the form's schema
        await _go(hass, r, {"valve": 3, "area_m2": 50, "estimate_lpm": 20})


async def test_the_zone_list_shows_names_not_keys(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "zones")
    sel = r["data_schema"].schema["zone"].config["options"]
    assert sel == [{"value": "lawn", "label": "Lawn"}, {"value": "verge", "label": "Verge"}]


async def test_the_yaml_step_refuses_a_key_that_isnt_text_and_names_giving_one_id(hass: HomeAssistant, options):
    entry = await _setup(hass, options)
    r, shown_ = await _yaml(hass, entry)
    bad = F.copy(shown_)
    bad["zones"][1]["key"] = ["verge"]
    r = await _go(hass, r, {"settings": bad})
    assert r["errors"] == {"settings": "invalid_settings"} and "zones.2.key" in r["description_placeholders"]["error"]
    alike = F.copy(shown_)
    alike["zones"][1]["name"] = "Lawn!"                                   # the same id part as "Lawn"
    r = await _go(hass, r, {"settings": alike})
    assert "zones.verge.name: another zone's name gives the same entity ids" in \
        r["description_placeholders"]["error"]


async def test_a_zone_is_named_in_its_forms_title_and_a_name_giving_its_ids_twice_refused(hass, options):
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"zone": "verge", "action": "edit"})
    assert r["description_placeholders"]["zone"] == "Verge"
    r = await _go(hass, r, {**shown(r), "name": "Lawn?"})
    assert r["errors"] == {"name": "duplicate_name"}


async def test_names_clashing_before_dont_block_saving_another_zone(hass: HomeAssistant, options):
    """A check added later mustn't break an install: a clash already stored refuses nothing new."""
    options["settings"]["zones"][1]["name"] = "Lawn!"
    entry = await _setup(hass, options)
    r = await _open(hass, entry, "zones")
    r = await _go(hass, r, {"zone": "lawn", "action": "edit"})
    r = await _go(hass, r, shown(r))
    assert r["step_id"] == "zone" and not r.get("errors")
