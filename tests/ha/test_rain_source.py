"""F-223 (D-42): rain from a gauge, or from the weather entity's forecast, through Home Assistant."""
import datetime as dt

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry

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


# ---- the last rain on the panel's Home (D-95) ----

async def _last_rain(hass: HomeAssistant, world: World) -> tuple[str, str]:
    from tests.conftest import plain

    from .test_panel import _users, _view
    if not hasattr(world, "page"):
        _, world.page = await _users(hass)
        await _view(hass, world.page)
    got = plain(world.page.events(world.page.id)[-1]["last"]["last_rain"])          # what the open page was sent last
    return got["value"], got["under"]


async def test_home_follows_a_rain_as_it_falls_and_says_when_it_ended(hass: HomeAssistant, world: World, options):
    """From 10:20 to 10:50 the gauge goes up 0.2 mm every 3 minutes; the balance has that hour at 11:12."""
    def total(now):
        since = (now - now.replace(hour=10, minute=20, second=0)).total_seconds() / 60
        return round(0.2 * min(max(since, 0) // 3, 10), 1)
    world.sensors["sensor.rain_today"] = total
    hour = dt.datetime(2026, 12, 16, 10, tzinfo=world.tz)
    world.hourly["sensor.rain_today"] = lambda h: 2.0 if h == hour else 0.0
    await world.install(options, at=MORNING)
    assert await _last_rain(hass, world) == ("—", "none of 1 mm or more recorded")
    await world.until(dt.time(10, 43))
    assert await _last_rain(hass, world) == ("1.4 mm", "raining now, so far")
    await world.until(dt.time(11, 5))
    assert await _last_rain(hass, world) == ("2 mm", "raining now, so far")
    await world.until(dt.time(11, 25))
    assert await _last_rain(hass, world) == ("2 mm", "ended 2026-12-16 10:50")
    await world.restart()
    del world.page
    assert await _last_rain(hass, world) == ("2 mm", "ended 2026-12-16 10:50")


async def test_the_last_rain_never_goes_back_as_its_hours_are_counted(hass: HomeAssistant, world: World, options):
    """0.1 mm a minute from 10:20 to 13:10. Each hour is counted at :12, and nothing of it is told twice."""
    begins = dt.datetime(2026, 12, 16, 10, 20, tzinfo=world.tz)

    def total(at):
        return round(0.1 * min(max((at - begins) // dt.timedelta(minutes=1), 0), 170), 1)
    world.sensors["sensor.rain_today"] = total
    world.hourly["sensor.rain_today"] = lambda h: round(total(h + dt.timedelta(hours=1)) - total(h), 1)
    await world.install(options, at=MORNING)
    await _last_rain(hass, world)
    seen = []
    while dt_util.now(world.tz).time() < dt.time(14, 30):
        await world.minutes(1)
        now = dt_util.now(world.tz)
        if total(now) >= 1:
            value, under = await _last_rain(hass, world)
            seen.append((now.time(), float(value.split()[0]), under, total(now)))
    assert [x for x in seen if abs(x[1] - x[3]) > 0.11] == []     # a page is a minute behind
    assert [b for a, b in zip(seen, seen[1:], strict=False) if b[1] < a[1]] == []
    ended = [x[2] for x in seen if x[2].startswith("ended")]
    assert set(ended) == {"ended 2026-12-16 13:10"} and len(ended) > 40 and seen[-1][1] == 17.0


async def test_a_rain_by_the_forecast_says_so(hass: HomeAssistant, world: World, options):
    by_hour = {10: 0.1, 11: 3.0, 12: 3.0}                                                 # at 10, under rain_min_mmh
    world.forecast_mm = lambda h: by_hour.get(h.astimezone(world.tz).hour, 0.0)
    await world.install(_forecast_only(options), at=MORNING)
    await world.until(dt.time(10, 20))
    assert await _last_rain(hass, world) == ("—", "none of 1 mm or more recorded")
    await world.until(dt.time(11, 20))
    assert await _last_rain(hass, world) == ("0.1 mm", "raining now, so far · by the forecast")
    await world.until(dt.time(12, 20))
    assert await _last_rain(hass, world) == ("3.1 mm", "raining now, so far · by the forecast")
    await world.until(dt.time(13, 20))
    assert await _last_rain(hass, world) == ("6.1 mm", "ended 2026-12-16 13:00 · by the forecast")
