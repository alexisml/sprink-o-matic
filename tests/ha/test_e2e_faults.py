"""End to end: what goes wrong during a night, through the integration in Home Assistant's test instance."""
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.sprink_o_matic.core import night as night_mod

from .harness import World

AT = dt.datetime(2027, 3, 1, 23, 0)
NIGHT = dt.date(2027, 3, 2)
OVER = dt.time(7, 30)


async def test_a_restart_in_the_middle_of_a_pass_carries_on(hass: HomeAssistant, world: World, options):
    """Home Assistant is down for 3 minutes across a pass's end: the night picks up from its stored state,
    the pass is booked once, and the night delivers what it owed."""
    await world.install(options, at=AT)
    await world.until(dt.time(0, 12))                              # the first pass (00:05, 14 min) is running
    w = world.rt.state.night.watering
    assert w and w.zone == "lawn"
    await world.restart(down_min=10)                                # back at 00:22, past the pass's end
    assert world.rt.state.night.phase is not night_mod.Phase.DONE
    await world.until(OVER)
    last = world.rt.state.nights[-1]
    assert last.night == NIGHT and last.stopped is None and not last.short_l
    assert last.passes[0].start == w.start and last.passes[0].minutes == w.minutes      # booked once, in full
    assert len(world.rt.state.runs) == len(last.passes)
    assert last.passes[1].start >= dt.datetime.combine(NIGHT, dt.time(0, 22), world.tz)  # nothing while down
    assert set(world.calls) <= {("weather", "get_forecasts")}


async def test_a_valve_stuck_mid_night_stops_it(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.until(dt.time(1, 0))
    world.set("binary_sensor.stuck", "on")
    await world.minutes(1)
    n = world.rt.state.night
    assert n.phase is night_mod.Phase.DONE and n.stopped == "valve_stuck"
    last = world.rt.state.nights[-1]
    assert last.stopped == "valve_stuck" and last.short_l
    assert any("a valve didn't close" in m for m in world.log)
    assert set(world.calls) <= {("weather", "get_forecasts")}       # a dry run asks no valve to close


async def test_the_controllers_daily_cap_stops_the_night_at_its_start(hass: HomeAssistant, world: World, options):
    world_cap = "binary_sensor.cap"
    await world.install(options, at=AT)
    world.set(world_cap, "on")
    await world.until(dt.time(0, 7))
    last = world.rt.state.nights[-1]
    assert last.night == NIGHT and last.stopped == "daily_cap" and not last.passes


async def test_live_is_not_offered_and_nothing_reaches_a_valve(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    with pytest.raises(ServiceValidationError):
        await world.select("select.sprink_o_matic_mode", "live")
    assert hass.states.get("select.sprink_o_matic_mode").state == "dry_run"
    world.calls.clear()
    await world.until(OVER)
    assert world.rt.state.nights[-1].passes
    assert set(world.calls) == {("weather", "get_forecasts")}


@pytest.mark.xfail(strict=True, reason="a dry-run pass running at a fault stop is dropped, not booked; "
                   "'End tonight' books it (night.cut). Reported, not fixed here.")
async def test_a_pass_running_when_a_fault_stops_the_night_is_booked(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.until(dt.time(0, 10))                               # 5 minutes into the first pass
    assert world.rt.state.night.watering
    world.set("binary_sensor.stuck", "on")
    await world.minutes(1)
    last = world.rt.state.nights[-1]
    assert last.stopped == "valve_stuck" and len(last.passes) == len(world.rt.state.runs) == 1
