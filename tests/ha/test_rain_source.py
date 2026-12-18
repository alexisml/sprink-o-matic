"""F-223 (D-42): rain from a gauge, or from the weather entity's forecast, through Home Assistant."""
import datetime as dt

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sprink_o_matic.const import DOMAIN

from .conftest import ENTITIES
from .harness import World

DEFICIT = "sensor.sprink_o_matic_zone_deficit_lawn"
MORNING = dt.datetime(2026, 12, 16, 10, 12)      # local: hours of record before the next night


def _forecast_only(options) -> dict:
    del options["entities"]["rain_daily"]
    return options


async def test_the_inputs_step_refuses_no_rain_source(hass: HomeAssistant, options):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "settings"})  # YAML
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": options["settings"]})
    flat = {k: v for k, v in ENTITIES.items() if k not in ("zones", "rain_daily")}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], flat)
    assert r["step_id"] == "inputs" and r["errors"] == {"base": "no_rain_source"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], flat | {"forecast": "weather.home"})
    assert r["step_id"] == "zone"


async def test_an_install_without_a_rain_source_still_loads(hass: HomeAssistant, world: World, options):
    """Made before the rule: it loads, and rain stays unknown as before (a repair comes with 1e)."""
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=_forecast_only(options))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    attrs = dict(hass.states.get(DEFICIT).attributes)
    assert attrs["rain_known"] is False and attrs["rain_source"] is None


async def test_a_gauge_is_preferred_to_the_forecast(world: World, options):
    world.hourly["sensor.rain_today"] = 5.0                     # 5 mm every hour at the gauge
    await world.install(options)                                # the forecast is set too, and dry
    assert world.attrs(DEFICIT)["rain_source"] == "gauge"
    assert float(world.hass.states.get(DEFICIT).state) <= 0


async def test_rain_from_the_forecast_is_kept_hour_by_hour(world: World, options):
    """No gauge: each hour's forecast figure, as given, is that hour's rain once it is over. The hours
    before the record began aren't counted, so the first night isn't held."""
    world.forecast_mm = 2.0
    await world.install(_forecast_only(options), at=MORNING)
    assert world.attrs(DEFICIT)["rain_source"] == "forecast"
    assert world.attrs(DEFICIT)["rain_known"] is True             # the 30 days before: not counted, not gaps
    dry = float(world.hass.states.get(DEFICIT).state)
    assert dry == 25                                              # hot and no counted rain: the cap
    await world.minutes(3 * 60)
    assert float(world.hass.states.get(DEFICIT).state) < dry - 4  # 2 mm an hour of forecast rain counted
    assert world.asked
    state = world.rt.state
    began = world.rt.state.forecast_since
    assert began == dt_util.as_utc(dt.datetime(2026, 12, 16, 10, 0, tzinfo=world.tz))
    assert all(t > state.last_hour for t, _ in state.forecast_rain)


async def test_a_forecast_that_cant_be_read_leaves_rain_gaps(world: World, options):
    await world.install(_forecast_only(options), at=MORNING)
    world.hass.services.async_remove("weather", "get_forecasts")
    await world.minutes(5 * 60)
    assert world.attrs(DEFICIT)["rain_known"] is False             # 3 or more hours unknown in 24
    assert world.hass.states.get("binary_sensor.sprink_o_matic_alert").state == "on"


async def test_a_forecast_row_without_a_usable_time_is_left_out(world: World, options):
    async def forecast(call):
        start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        good = [{"datetime": (start + dt.timedelta(hours=i)).isoformat(), "precipitation": 1.0} for i in range(48)]
        return {"weather.home": {"forecast": [{"precipitation": 9.0}, {"datetime": "soon"}, *good]}}

    world._forecast = forecast                                    # this world's service answers so
    await world.install(_forecast_only(options))
    first = dt_util.as_utc(dt.datetime(2026, 12, 16, 23, 0, tzinfo=world.tz))
    assert dict(world.rt.state.forecast_rain) == {first: 1.0, first + dt.timedelta(hours=1): 1.0}


async def test_a_forecast_never_read_leaves_rain_gaps_from_the_first_hour(world: World, options):
    """A weather entity with no hourly forecast: the call fails from the start. The record still begins
    at the first attempt, so the hours after it are rain gaps, not 0 mm."""
    async def fails(call):
        raise ValueError("hourly forecast not supported")

    world._forecast = fails
    await world.install(_forecast_only(options), at=MORNING)
    await world.minutes(5 * 60)
    assert world.attrs(DEFICIT)["rain_known"] is False
    assert world.hass.states.get("binary_sensor.sprink_o_matic_alert").state == "on"


async def test_the_inputs_step_refuses_a_weather_entity_without_an_hourly_forecast(hass: HomeAssistant, options):
    """Its forecast can never be read (F-223, F-224); one that hasn't loaded yet is let through."""
    hass.states.async_set("weather.daily_only", "sunny", {"supported_features": 1})     # daily only
    hass.states.async_set("weather.hourly", "sunny", {"supported_features": 3})         # daily and hourly
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "settings"})  # YAML
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": options["settings"]})
    flat = {k: v for k, v in ENTITIES.items() if k not in ("zones", "rain_daily")}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], flat | {"forecast": "weather.daily_only"})
    assert r["step_id"] == "inputs" and r["errors"] == {"forecast": "no_hourly_forecast"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], flat | {"forecast": "weather.hourly"})
    assert r["step_id"] == "zone"



async def test_forecast_rain_in_inches_is_converted(world: World, options):
    """The forecast comes in the weather entity's unit (inches on an imperial install)."""
    world.hass.states.async_set("weather.home", "sunny", {"supported_features": 3, "precipitation_unit": "in"})
    world.forecast_mm = 0.1
    await world.install(_forecast_only(options), at=MORNING)
    first = dt_util.as_utc(dt.datetime(2026, 12, 16, 10, 0, tzinfo=world.tz))
    assert dict(world.rt.state.forecast_rain)[first] == pytest.approx(2.54)


async def test_live_wind_and_gust_in_mph_are_converted(world: World, options):
    await world.install(options)
    world.hass.states.async_set("sensor.gust", "10", {"unit_of_measurement": "mph"})
    world.hass.states.async_set("sensor.wind", "10", {"unit_of_measurement": "m/s"})
    assert world.rt.inputs.number("gust") == pytest.approx(16.09344)
    assert world.rt.inputs.number("wind") == pytest.approx(36.0)
    world.hass.states.async_set("sensor.gust", "3", {"unit_of_measurement": "Beaufort"})
    assert world.rt.inputs.number("gust") is None                  # can't be converted: unknown (windy)


async def test_solar_statistics_in_btu_are_converted(world: World, options):
    """The recorder converts every hourly statistic but irradiance."""
    world.hourly["sensor.solar"] = 100.0
    await world.install(options)
    world.hass.states.async_set("sensor.solar", "100", {"unit_of_measurement": "BTU/(h⋅ft²)"})
    h = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=2)
    (row,) = await world.rt._hours(h, h)
    assert row.solar_wm2 == pytest.approx(315.459)
