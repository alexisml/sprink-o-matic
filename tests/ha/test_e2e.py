"""End to end: whole nights and runs of nights through the integration in Home Assistant's test
instance, in a made-up world (tests/ha/harness.py). Each test changes only what it is about."""
import datetime as dt

from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic.core import night as night_mod

from .harness import World

NIGHT_OVER = dt.time(7, 30)
AT = dt.datetime(2027, 1, 20, 23, 0)          # installed: the first night is the 21st


def last_night(world: World) -> dict:
    return world.attrs("sensor.sprink_o_matic_last_night")


async def test_three_nights_in_a_row(hass: HomeAssistant, world: World, options):
    """A dry spell, in Dry run: every night waters both zones. A dry run books on paper only, so neither
    the dryness nor 'watered last night' is ever credited: the planner sees the same dry zones each night."""
    await world.install(options, at=AT)
    seen = []
    for _ in range(3):
        await world.until(NIGHT_OVER)
        a = last_night(world)
        seen.append((a["night"], a["zones"]["lawn"]["why"], a["zones"]["verge"]["why"], a["stopped"]))
    assert seen == [(f"2027-01-{d}", "water", "water", None) for d in (21, 22, 23)]
    runs = world.rt.state.runs
    assert runs and all(r.source == "dry_run" for r in runs)
    assert {r.when.date() for r in runs} == {dt.date(2027, 1, d) for d in (21, 22, 23)}
    assert float(hass.states.get("sensor.sprink_o_matic_zone_water_lawn").state) == 0
    assert world.calls and set(world.calls) == {("weather", "get_forecasts")}       # nothing else, ever
    assert [n.night for n in world.rt.state.nights] == [dt.date(2027, 1, d) for d in (21, 22, 23)]


async def test_wind_holds_the_night_until_it_drops(hass: HomeAssistant, world: World, options):
    """Windy until 01:00: the night waits for wind from its start, then waters once the 10-minute mean
    and the gust are under their limits."""
    await world.install(options, at=AT)
    windy = lambda t: t.hour == 0 and t.day == 21                                   # noqa: E731
    world.sensors["sensor.wind"] = lambda t: 30.0 if windy(t) else 2.0
    world.sensors["sensor.gust"] = lambda t: 45.0 if windy(t) else 4.0
    reasons = []
    await world.until(dt.time(1, 0), each=lambda: reasons.append(world.rt.state.night.reason))
    assert reasons[-50:] == ["wind"] * 50 and not world.rt.state.night.passes
    await world.until(NIGHT_OVER)
    a = last_night(world)
    first = dt.datetime.fromisoformat(a["zones"]["lawn"]["start"])
    assert dt.time(1, 0) < first.time() < dt.time(1, 15)                            # the mean takes a while
    assert a["waits_min"]["wind"] >= 55 and a["zones"]["lawn"]["passes"] > 0
    assert any(s["check"] == "wind" for s in a["trace"]["run"])


async def test_a_wet_afternoon_means_no_watering(hass: HomeAssistant, world: World, options):
    """30 mm the afternoon before: the balance credits it, and neither zone is due."""
    wet = lambda h: 10.0 if h.astimezone(world.tz).date() == dt.date(2027, 1, 20) \
        and 14 <= h.astimezone(world.tz).hour < 17 else 0.0                           # noqa: E731
    world.hourly["sensor.rain_today"] = wet
    await world.install(options, at=AT)
    assert float(hass.states.get("sensor.sprink_o_matic_zone_deficit_lawn").state) < 9
    await world.until(NIGHT_OVER)
    a = last_night(world)
    assert {a["zones"][z]["why"] for z in ("lawn", "verge")} <= {"not_due", "no_deficit"}
    assert a["zones"]["lawn"]["passes"] == 0 and not world.rt.state.runs


async def test_rain_in_the_forecast_holds_the_night(hass: HomeAssistant, world: World, options):
    world.forecast_mm = 2.0                                                         # 96 mm in the next 48 h
    await world.install(options, at=AT)
    await world.until(NIGHT_OVER)
    a = last_night(world)
    assert a["zones"]["lawn"]["why"] == a["zones"]["verge"]["why"] == "rain_forecast"
    assert world.asked and not world.rt.state.runs


async def test_a_spent_budget_waters_nothing(hass: HomeAssistant, world: World, options):
    options["settings"]["budget"] |= {"summer": 1, "winter": 1, "year": 1}
    await world.install(options, at=AT)
    await world.until(NIGHT_OVER)
    a = last_night(world)
    assert a["zones"]["lawn"]["why"] == a["zones"]["verge"]["why"] == "no_budget"
    assert world.rt.state.night.phase is night_mod.Phase.DONE and not world.rt.state.runs


async def test_a_gap_in_the_station_history_shows_as_an_alert(hass: HomeAssistant, world: World, options):
    """The last 12 hours of the station's history are missing: the balance fills them from the normal,
    and says so."""
    end = AT.replace(tzinfo=world.tz)
    for e in ("sensor.t", "sensor.rh", "sensor.wind", "sensor.solar"):
        world.hourly[e] = (lambda v: lambda h: None if h >= end - dt.timedelta(hours=12) else v)(world.hourly[e])
    await world.install(options, at=AT)
    assert len(world.rt.state.filled_hours) >= 12
    assert hass.states.get("binary_sensor.sprink_o_matic_alert").state == "on"


async def test_a_fault_mid_pass_books_the_pass_as_end_tonight_does(hass: HomeAssistant, world: World, options):
    """Dry run: the valve reported stuck while a pass runs stops the night, and the pass so far is booked
    and shown, as 'End tonight' would book it."""
    await world.install(options, at=AT)
    await world.until(dt.time(0, 9))
    assert world.rt.state.night.watering
    world.set("binary_sensor.stuck", "on")
    await world.minutes(1)
    assert world.rt.state.night.stopped == "valve_stuck"
    runs = [r for r in world.rt.state.runs if r.source == "dry_run"]
    assert len(runs) == 1 and runs[0].minutes > 0
    assert last_night(world)["zones"]["lawn"]["passes"] == 1
