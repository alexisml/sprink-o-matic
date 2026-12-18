"""F-224 (D-42, Q-44): an input that has not reported within its age limit
counts as unavailable, and its usual fallback applies."""
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic.core.model import Settings
from custom_components.sprink_o_matic.inputs import Inputs

from .conftest import ENTITIES


@pytest.fixture
def inputs(hass: HomeAssistant, options):
    entities = {**ENTITIES, "raining": "binary_sensor.raining", "device_online": "binary_sensor.online",
                "device_limit": "number.limit",
                "zones": {**ENTITIES["zones"], "lawn": {**ENTITIES["zones"]["lawn"], "soil": "sensor.soil"}}}
    return Inputs(hass, Settings.from_dict(options["settings"]), entities)


def _set(hass, **states):
    for e, v in states.items():
        hass.states.async_set(e.replace("__", "."), v)


async def test_wind_silent_past_15_minutes_is_unknown(hass: HomeAssistant, inputs, freezer):
    _set(hass, sensor__wind="5", sensor__gust="9")
    assert inputs.number("gust") == 9
    freezer.tick(dt.timedelta(minutes=14))
    assert inputs.number("gust") == 9
    freezer.tick(dt.timedelta(minutes=2))
    assert inputs.number("gust") is None and inputs.number("wind") is None     # unknown wind = windy
    _set(hass, sensor__gust="9")                                                # the same value, reported again
    assert inputs.number("gust") == 9


async def test_soil_counts_for_three_hours(hass: HomeAssistant, inputs, freezer):
    _set(hass, sensor__soil="31")
    freezer.tick(dt.timedelta(minutes=179))
    assert inputs.number("soil", zone="lawn") == 31
    freezer.tick(dt.timedelta(minutes=2))
    assert inputs.number("soil", zone="lawn") is None


async def test_the_controller_limit_has_no_age(hass: HomeAssistant, inputs, freezer):
    _set(hass, number__limit="15")
    freezer.tick(dt.timedelta(hours=12))
    assert inputs.number("device_limit") == 15


async def test_unavailable_and_unset_are_unknown(hass: HomeAssistant, inputs):
    _set(hass, sensor__gust="unavailable", binary_sensor__online="unknown")
    assert inputs.number("gust") is None and inputs.on("device_online") is None
    assert inputs.number("pressure") is None and inputs.on("valve_stuck") is None


async def test_the_minute_snapshot_reads_through_the_ages(hass: HomeAssistant, inputs, freezer):
    from custom_components.sprink_o_matic.core import tank as tank_mod
    _set(hass, sensor__wind="5", sensor__gust="9", binary_sensor__raining="on")
    t = tank_mod.Tank(estimate_l=1000.0)
    now = dt.datetime.now(dt.UTC)
    snap = inputs.snapshot(now, t)
    assert (snap.wind_mean_kmh, snap.gust_kmh, snap.raining) == (5, 9, True)
    freezer.tick(dt.timedelta(minutes=16))
    snap = inputs.snapshot(now + dt.timedelta(minutes=16), t)
    assert (snap.wind_mean_kmh, snap.gust_kmh) == (None, None)


async def test_a_flag_on_and_quiet_stays_on(hass: HomeAssistant, inputs, freezer):
    """On/off sensors report only when they change: silence means unchanged, not unknown."""
    inputs.entities |= {"valve_stuck": "binary_sensor.stuck", "daily_cap": ["binary_sensor.cap"]}
    _set(hass, binary_sensor__raining="on", binary_sensor__stuck="on", binary_sensor__cap="on",
         binary_sensor__online="off")
    freezer.tick(dt.timedelta(hours=3))
    assert inputs.on("raining") is True and inputs.on("valve_stuck") is True
    assert inputs.any_on("daily_cap") and inputs.on("device_online") is False
