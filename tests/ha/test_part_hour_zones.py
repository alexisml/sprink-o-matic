"""Where the clocks are a half or a quarter of an hour off UTC's, the recorder's hours don't begin with the local ones:
what reads them, in the balance, a soil probe's past, budget versus need and the simulator."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic import simulate
from custom_components.sprink_o_matic.core import sim_report

from .harness import START, World
from .test_probes import DEFICIT, STORM, untyped, updated

ZONES = ["Asia/Kolkata", "Asia/Kathmandu", "Australia/Adelaide", "America/St_Johns"]
H = dt.timedelta(hours=1)
pytestmark = pytest.mark.parametrize("zone", ZONES)


@pytest.fixture
async def there(hass: HomeAssistant, world: World, zone) -> World:
    await hass.config.async_set_time_zone(zone)
    world.tz = dt_util.get_time_zone(zone)
    return world


def whole(world: World) -> bool:
    """Every hour of the last day was read, and the balance stands at the recorder's last."""
    st = world.rt.state
    return st.rain_known and not (st.filled_hours or st.rain_gaps or st.gaps) and st.last_hour.timestamp() % 3600 == 0


async def test_the_station_s_hours_are_read(there: World, options, zone):
    there.hourly["sensor.rain_today"] = lambda h: 4.0 if START.replace(tzinfo=there.tz) - 5 * H < h <= \
        START.replace(tzinfo=there.tz) - 4 * H else 0.0
    await there.install(options)
    assert whole(there) and sum(mm for _, mm in there.rt.state.rain_days) == 4.0
    last = there.rt.state.last_hour
    await there.minutes(150)
    assert whole(there) and there.rt.state.last_hour == last + 2 * H


async def test_a_balance_left_between_two_hours_is_put_on_them(there: World, options, zone):
    """As every release up to 2026.12.11 left it there: by the month's normal and with the rain unknown."""
    await there.install(options)
    st = there.rt.state
    first = dt_util.utcnow().replace(minute=30) - 3 * H
    off = tuple(first - i * H for i in range(24))
    there.rt.update(dataclasses.replace(st, last_hour=off[0], filled_hours=off, rain_gaps=off,
                                        gaps=tuple((t, "rain") for t in off)))
    assert not there.rt.state.rain_known
    await there.restart()
    there.freezer.tick(24 * H)
    there.report()
    await there.rt.async_hourly()
    assert whole(there)


async def test_a_probe_is_calibrated_from_its_past(there: World, options, zone):
    untyped(there, options)
    await there.install(options)
    await updated(there)
    shown = there.attrs(DEFICIT)["probes"][0]
    assert shown["status"] == "used" and there.attrs(DEFICIT)["trust_used"] == 80
    assert there.rt.state.probe_watch["lawn"].wet_at - STORM.replace(tzinfo=there.tz) <= 2 * H


@pytest.mark.need
async def test_the_month_so_far_lacks_no_hour(there: World, options, zone):
    await there.install(options)
    await there.minutes(26 * 60)
    await there.rt.async_refresh_need()
    assert (there.rt.need.problem, there.rt.need.missing_hours) == (None, 0)


async def test_the_simulator_reads_every_hour(hass: HomeAssistant, there: World, options, zone):
    await there.install(options)
    req = sim_report.Request(start=START.date() - dt.timedelta(days=3), days=2)
    inputs, _ = await simulate._inputs(hass, there.entry.options["entities"], req, there.tz)
    assert all(h.t_c is not None and h.rain_mm == 0 for h in inputs.hours)
