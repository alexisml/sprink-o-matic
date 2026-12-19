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
    """Home Assistant is down for 10 minutes across a pass's end: the night picks up from its stored state,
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


async def test_only_an_administrator_selects_live_and_dry_run_reaches_no_valve(
        hass: HomeAssistant, world: World, options, hass_admin_user):
    """D-47: a user who isn't an administrator can't change the mode; the install stays in Dry run, and a
    whole dry-run night calls nothing but the forecast. An administrator can select Live."""
    from homeassistant.core import Context
    await world.install(options, at=AT)
    user = await hass.auth.async_create_user("Household", group_ids=["system-users"])     # not an administrator
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("select", "select_option", {
            "entity_id": "select.sprink_o_matic_mode", "option": "live"}, blocking=True,
            context=Context(user_id=user.id))
    assert hass.states.get("select.sprink_o_matic_mode").state == "dry_run"
    world.calls.clear()
    await world.until(OVER)
    assert world.rt.state.nights[-1].passes
    assert set(world.calls) == {("weather", "get_forecasts")}
    await hass.services.async_call("select", "select_option", {
        "entity_id": "select.sprink_o_matic_mode", "option": "live"}, blocking=True,
        context=Context(user_id=hass_admin_user.id))
    assert hass.states.get("select.sprink_o_matic_mode").state == "live"


async def test_a_pass_running_when_a_fault_stops_the_night_is_booked(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.until(dt.time(0, 10))                               # 5 minutes into the first pass
    assert world.rt.state.night.watering
    world.set("binary_sensor.stuck", "on")
    await world.minutes(1)
    last = world.rt.state.nights[-1]
    assert last.stopped == "valve_stuck" and len(last.passes) == len(world.rt.state.runs) == 1
