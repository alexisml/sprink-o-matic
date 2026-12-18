"""D-42 and Q-95: an install made before the run maximum gets it once, from
the controller's limit less a minute; afterwards the limit only warns."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.sprink_o_matic.const import DOMAIN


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
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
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
    assert (alert is not None and "block_max_min" in alert) is warns
