"""F-050 (D-42): what says the controller can't be reached. Only inputs that are
set count: an unset one keeps its fallback (fine). A set one that is off
(online), or can't be read (any of them), makes the night wait."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import tank as tank_mod
from custom_components.sprink_o_matic.core.model import Settings
from custom_components.sprink_o_matic.inputs import Inputs

from .conftest import ENTITIES

CONTROLLER = {"device_online": "binary_sensor.online", "valve_stuck": "binary_sensor.stuck",
              "daily_cap": ["binary_sensor.cap_1", "binary_sensor.cap_2"]}


def _down(hass, options, entities, **states):
    for e, v in ({"switch__valve_1": "off", "switch__valve_2": "off"} | states).items():   # the zone valves
        hass.states.async_set(e.replace("__", "."), v)
    inputs = Inputs(hass, Settings.from_dict(options["settings"]), {**ENTITIES, **entities})
    return inputs.snapshot(dt.datetime.now(dt.UTC), tank_mod.Tank(estimate_l=1000.0)).controller_down


async def test_nothing_set_is_reachable(hass: HomeAssistant, options):
    assert _down(hass, options, {}) == ()


async def test_all_fine_is_reachable(hass: HomeAssistant, options):
    assert _down(hass, options, CONTROLLER, binary_sensor__online="on", binary_sensor__stuck="off",
                 binary_sensor__cap_1="off", binary_sensor__cap_2="off") == ()


@pytest.mark.parametrize(("states", "down"), [
    (dict(binary_sensor__online="off"), ("device_online",)),
    (dict(binary_sensor__online="unavailable"), ("device_online",)),
    (dict(binary_sensor__online="unknown"), ("device_online",)),
    (dict(binary_sensor__stuck="unavailable"), ("valve_stuck",)),
    (dict(binary_sensor__cap_2="unavailable"), ("daily_cap",)),
    (dict(switch__valve_1="on"), ()),
    (dict(switch__valve_2="unavailable"), ("valve.verge",)),                  # a valve can't be read (F-224)
    (dict(binary_sensor__online="unavailable", binary_sensor__stuck="unavailable",
          binary_sensor__cap_1="unavailable"), ("device_online", "valve_stuck", "daily_cap")),
])
async def test_what_counts_as_unreachable(hass: HomeAssistant, options, states, down):
    fine = dict(binary_sensor__online="on", binary_sensor__stuck="off", binary_sensor__cap_1="off",
                binary_sensor__cap_2="off")
    assert _down(hass, options, CONTROLLER, **(fine | states)) == down


async def test_a_set_entity_that_does_not_exist_is_unreachable(hass: HomeAssistant, options):
    """Not there at all, as at boot before the controller's integration loads."""
    assert _down(hass, options, {"device_online": "binary_sensor.gone"}) == ("device_online",)


async def test_a_fault_on_is_a_fault_not_an_outage(hass: HomeAssistant, options):
    for e in ("binary_sensor.online",):
        hass.states.async_set(e, "on")
    hass.states.async_set("binary_sensor.stuck", "on")
    inputs = Inputs(hass, Settings.from_dict(options["settings"]), {**ENTITIES, **CONTROLLER})
    snap = inputs.snapshot(dt.datetime.now(dt.UTC), tank_mod.Tank(estimate_l=1000.0))
    assert snap.valve_stuck and "valve_stuck" not in snap.controller_down


@pytest.mark.parametrize(("stopped", "alerts"), [("device_unreachable", True), ("valve_stuck", True),
                                                 ("daily_cap", True), ("window_closed", False), (None, False)])
async def test_a_night_stopped_by_the_controller_raises_the_alert(hass: HomeAssistant, options, stopped, alerts):
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options, minor_version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data
    night = dataclasses.replace(rt.state.night, night=dt.date(2026, 12, 17), stopped=stopped)
    rt.state = dataclasses.replace(rt.state, night=night, rain_gaps=(), filled_hours=())
    alert = rt.alert()
    assert (alert is not None and "stopped" in alert) is alerts
