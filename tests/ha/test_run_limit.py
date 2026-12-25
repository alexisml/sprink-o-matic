"""D-42 and Q-95: an install made before the run maximum gets it once, from
the controller's limit less a minute; afterwards the limit only warns."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.sprink_o_matic.const import DOMAIN

from .conftest import ENTITIES
from .harness import fire


async def _setup(hass, options, minor_version=1):
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options,
                            version=1, minor_version=minor_version)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _block_max(entry):
    return entry.options["settings"]["waits"].get("block_max_min"), entry.runtime_data.settings.waits.block_max_min


@pytest.fixture
def earlier(options):
    """Options as an earlier version stored them: no run maximum, a controller limit entity."""
    options["settings"]["waits"].pop("block_max_min")
    options["entities"]["device_limit"] = "number.limit"
    return options


async def test_an_updated_install_takes_the_controllers_limit_less_a_minute(hass: HomeAssistant, earlier):
    hass.states.async_set("number.limit", "20")
    entry = await _setup(hass, earlier)
    assert _block_max(entry) == (19, 19) and entry.minor_version == 2


async def test_it_waits_for_a_controller_that_reports_after_start_up(hass: HomeAssistant, earlier, freezer):
    entry = await _setup(hass, earlier)                       # the controller's entities aren't there yet
    assert entry.minor_version == 1 and _block_max(entry) == (None, 15)
    freezer.tick(dt.timedelta(minutes=3))
    hass.states.async_set("number.limit", "20")
    await hass.async_block_till_done()
    assert _block_max(entry) == (19, 19) and entry.minor_version == 2


async def test_a_controller_that_never_reports_leaves_the_default(hass: HomeAssistant, earlier, freezer):
    entry = await _setup(hass, earlier)
    hass.states.async_set("number.limit", "unavailable")
    freezer.tick(dt.timedelta(minutes=16))
    await fire(hass)
    assert _block_max(entry) == (15, 15) and entry.minor_version == 2


async def test_without_a_controller_limit_it_takes_the_default(hass: HomeAssistant, earlier):
    del earlier["entities"]["device_limit"]
    entry = await _setup(hass, earlier)
    assert _block_max(entry) == (15, 15) and entry.minor_version == 2


async def test_a_value_already_set_is_kept(hass: HomeAssistant, options):
    options["entities"]["device_limit"] = "number.limit"
    hass.states.async_set("number.limit", "40")
    entry = await _setup(hass, options)
    assert _block_max(entry) == (14, 14) and entry.minor_version == 2


async def test_a_current_entry_is_left_alone(hass: HomeAssistant, earlier):
    hass.states.async_set("number.limit", "20")
    entry = await _setup(hass, earlier, minor_version=2)
    assert _block_max(entry) == (None, 15) and entry.minor_version == 2


@pytest.mark.parametrize(("limit", "warns"), [("13", True), ("14", True), ("15", False), (None, False)])
async def test_a_controller_limit_that_cuts_our_passes_warns(hass: HomeAssistant, options, limit, warns):
    """With a 14-minute maximum, a controller that stops a run at 14 minutes or less cuts passes short;
    15 leaves the minute's margin each run had until now."""
    if limit:
        options["entities"]["device_limit"] = "number.limit"
        hass.states.async_set("number.limit", limit)
    entry = await _setup(hass, options, minor_version=2)
    rt = entry.runtime_data
    rt.state = dataclasses.replace(rt.state, rain_gaps=(), filled_hours=())      # no other alert first
    alert = rt.alert()
    assert (alert is not None and "the longest pass without a rest" in alert) is warns


async def _settle_later(hass, freezer, state="20"):
    freezer.tick(dt.timedelta(minutes=3))
    hass.states.async_set("number.limit", state)
    await hass.async_block_till_done()


async def test_a_limit_of_0_at_boot_is_not_taken(hass: HomeAssistant, earlier, freezer):
    """A controller's number can read 0 before the device reports: wait for a real value."""
    hass.states.async_set("number.limit", "0")
    entry = await _setup(hass, earlier)
    assert entry.minor_version == 1 and _block_max(entry) == (None, 15)     # a night meanwhile: the default
    await _settle_later(hass, freezer)
    assert _block_max(entry) == (19, 19) and entry.minor_version == 2


async def test_a_limit_that_stays_0_leaves_the_default(hass: HomeAssistant, earlier, freezer):
    hass.states.async_set("number.limit", "0")
    entry = await _setup(hass, earlier)
    freezer.tick(dt.timedelta(minutes=16))
    await fire(hass)
    assert _block_max(entry) == (15, 15) and entry.minor_version == 2


async def test_an_install_with_a_long_shortest_run_loads_and_updates(hass: HomeAssistant, earlier):
    earlier["settings"]["waits"]["run_min"] = 20
    del earlier["entities"]["device_limit"]
    entry = await _setup(hass, earlier)
    assert _block_max(entry) == (20, 20) and entry.minor_version == 2


async def test_no_alert_while_it_waits(hass: HomeAssistant, earlier):
    hass.states.async_set("number.limit", "0")
    entry = await _setup(hass, earlier)
    rt = entry.runtime_data
    rt.state = dataclasses.replace(rt.state, rain_gaps=(), filled_hours=())
    assert rt.alert() is None


async def _save_options(hass, entry, change=None):
    """The Configure form, as shown, with `change` applied to its settings, saved."""
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "settings"})  # YAML
    shown = next(iter(r["data_schema"].schema)).default()
    (change or (lambda s: None))(shown)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"settings": shown})
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {k: v for k, v in entry.options["entities"].items() if k != "zones"})
    for zone in ("lawn", "verge"):
        r = await hass.config_entries.options.async_configure(r["flow_id"], ENTITIES["zones"][zone])
    await hass.async_block_till_done()
    assert r["type"] is FlowResultType.CREATE_ENTRY
    return shown


async def test_a_save_during_the_wait_does_not_end_it(hass: HomeAssistant, earlier, freezer):
    entry = await _setup(hass, earlier)
    shown = await _save_options(hass, entry)
    assert "block_max_min" not in shown["waits"]                 # the form doesn't write the default
    assert entry.minor_version == 1
    await _settle_later(hass, freezer)
    assert entry.options["settings"]["waits"]["block_max_min"] == 19 and entry.minor_version == 2


async def test_a_value_typed_during_the_wait_is_the_owners(hass: HomeAssistant, earlier):
    entry = await _setup(hass, earlier)
    await _save_options(hass, entry, lambda s: s["waits"].update(block_max_min=10))
    assert _block_max(entry) == (10, 10) and entry.minor_version == 2


async def test_a_form_opened_before_it_settles_keeps_the_settled_value(hass: HomeAssistant, earlier, freezer):
    entry = await _setup(hass, earlier)
    r = await hass.config_entries.options.async_init(entry.entry_id)          # opened during the wait
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "settings"})  # YAML
    shown = next(iter(r["data_schema"].schema)).default()
    await _settle_later(hass, freezer)                                       # settles while it is open
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"settings": shown})
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {k: v for k, v in entry.options["entities"].items() if k != "zones"})
    for zone in ("lawn", "verge"):
        r = await hass.config_entries.options.async_configure(r["flow_id"], ENTITIES["zones"][zone])
    await hass.async_block_till_done()
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert _block_max(entry) == (19, 19) and entry.minor_version == 2


async def test_an_emptied_field_on_a_settled_entry_means_the_default(hass: HomeAssistant, earlier):
    hass.states.async_set("number.limit", "20")
    entry = await _setup(hass, earlier)
    assert _block_max(entry) == (19, 19)
    shown = await _save_options(hass, entry, lambda s: s["waits"].pop("block_max_min"))
    assert shown["waits"] == {k: v for k, v in shown["waits"].items() if k != "block_max_min"}
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert _block_max(entry) == (None, 15) and entry.minor_version == 2


async def test_the_waits_form_during_the_wait_leaves_the_run_maximum_to_the_update(hass: HomeAssistant, earlier,
                                                                                    freezer):
    """F-226: the waits form hides it while the update step waits, as the YAML step does."""
    entry = await _setup(hass, earlier)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "waits"})
    form = {k.schema: k.description["suggested_value"] for k in r["data_schema"].schema if k.description}
    assert "waits_block_max_min" not in form
    r = await hass.config_entries.options.async_configure(r["flow_id"], form)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "save"})
    await hass.async_block_till_done()
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert "block_max_min" not in entry.options["settings"]["waits"] and entry.minor_version == 1
    await _settle_later(hass, freezer)
    assert entry.options["settings"]["waits"]["block_max_min"] == 19


async def test_the_update_settled_while_configure_is_open_is_no_change_made_elsewhere(hass: HomeAssistant, earlier,
                                                                                         freezer):
    """D-68: its own one-time write refuses nothing at Save, and is kept."""
    entry = await _setup(hass, earlier)
    flow = hass.config_entries.options
    r = await flow.async_init(entry.entry_id)
    r = await flow.async_configure(r["flow_id"], {"next_step_id": "budget"})
    form = {k.schema: k.description["suggested_value"] for k in r["data_schema"].schema if k.description}
    r = await flow.async_configure(r["flow_id"], form | {"night_max_l": 4321})
    await _settle_later(hass, freezer)
    assert entry.options["settings"]["waits"]["block_max_min"] == 19
    r = await flow.async_configure(r["flow_id"], {"next_step_id": "save"})
    await hass.async_block_till_done()
    assert r["type"] == "create_entry", r
    assert entry.options["settings"]["waits"]["block_max_min"] == 19
    assert "4321" in str(entry.options["settings"])


async def test_the_alert_from_a_limit_read_late_is_shown_by_the_next_minute(hass: HomeAssistant, world, options):
    """The limit comes after our set-up and changes nothing in the saved state; the Alert sensor follows."""
    await world.install(options)
    world.rt.state = dataclasses.replace(world.rt.state, rain_gaps=(), filled_hours=())      # no other alert first
    await world.restart(late={"number.limit": "unavailable"})
    await world.minutes(2)
    assert hass.states.get("binary_sensor.sprink_o_matic_alert").state == "off"
    hass.states.async_set("number.limit", "10")
    await world.minutes(1)
    assert "the longest pass without a rest" in hass.states.get("binary_sensor.sprink_o_matic_alert").attributes["text"]
    assert [e["key"] for e in world.events if e["type"] == "alert_on"] == ["alert.controller_limit"]
