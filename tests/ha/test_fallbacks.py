"""F-224 through Home Assistant: which input fell back, in the trace and the alert."""
import datetime as dt

from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic.core import night as night_mod

from .harness import World


async def test_a_failed_forecast_call_is_named_in_the_trace(hass: HomeAssistant, world: World, options):
    await world.install(options)
    world.hass.services.async_remove("weather", "get_forecasts")
    await world.until(dt.time(0, 6))
    trace = world.rt.state.night.trace
    (fallback,) = [s for s in trace.inputs if s.check == "fallback"]
    assert fallback.inputs["forecast"] == "unavailable: no rain hold"
    (lawn,) = [s for s in trace.zones["lawn"] if s.check == "rain_forecast"]
    assert "forecast unavailable" in lawn.text


async def test_station_gaps_name_the_sensor(hass: HomeAssistant, world: World, options):
    world.hourly["sensor.solar"] = None                       # no statistics for it at all
    await world.install(options)
    hass.states.async_set("sensor.solar", "850", {"friendly_name": "Station solar"})
    assert world.rt.alert().endswith("(missing: Station solar).")
    await world.until(dt.time(0, 6))
    (fallback,) = [s for s in world.rt.state.night.trace.inputs if s.check == "fallback"]
    hours, rest = fallback.inputs["solar"].split(" ", 1)
    assert rest == "h of the last 24 from the month's normal" and 6 < int(hours) < 24   # daylight hours only


async def test_a_valve_that_cant_be_read_waits_then_stops_naming_it(hass: HomeAssistant, world: World, options):
    """When the controller drops, its valves go unavailable with it: a valve that can't be read waits as for
    a controller that can't be reached (D-42), then the alert names it."""
    await world.install(options)
    world.set("switch.valve_2", "unavailable")
    await world.until(dt.time(0, 10))
    n = world.rt.state.night
    assert n.phase is night_mod.Phase.WAITING and n.reason == "unreachable" and n.down == ("valve.verge",)
    await world.until(dt.time(0, 21))
    assert world.rt.state.night.stopped == "device_unreachable"
    assert world.rt.alert().startswith("Tonight's watering stopped: valve 2 couldn't be read")
