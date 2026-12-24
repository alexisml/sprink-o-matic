"""End to end: whole nights and runs of nights through the integration in Home Assistant's test
instance, in a made-up world (tests/ha/harness.py). Each test changes only what it is about."""
import datetime as dt

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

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


async def test_wind_and_gust_at_their_limits_water(hass: HomeAssistant, world: World, options):
    """D-14: the wind and the gust exactly at their limits all night: no wait for wind."""
    await world.install(options, at=AT)
    waits = world.rt.settings.waits
    world.sensors |= {"sensor.wind": waits.wind_mean_kmh, "sensor.gust": waits.gust_kmh}
    await world.until(NIGHT_OVER)
    a = last_night(world)
    assert "wind" not in a["waits_min"] and a["zones"]["lawn"]["passes"] > 0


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


async def test_a_zones_own_wind_limits_hold_only_that_zone(hass: HomeAssistant, world: World, options):
    """F-035, D-50: 9 km/h all night, under the general limit and over the lawn's own: the verge waters and
    the lawn is left short, in the night and in its trace."""
    options["settings"]["zones"][0]["wind_mean_kmh"] = 6
    await world.install(options, at=AT)
    world.sensors["sensor.wind"] = 9.0
    await world.until(NIGHT_OVER)
    a = last_night(world)
    assert a["zones"]["lawn"]["passes"] == 0 and a["zones"]["verge"]["passes"] > 0
    assert a["stopped"] and any(s["check"] == "wind" and "verge goes first" in s["says"] for s in a["trace"]["run"])


async def test_rest_nights_general_and_per_zone(hass: HomeAssistant, world: World, options):
    """F-005 (D-37, D-44): both zones watered two nights before; two rest nights in general, the lawn's
    own 0. Tonight the verge still rests, the lawn waters."""
    import dataclasses

    from custom_components.sprink_o_matic.core.planner import ZoneMemory
    options["settings"]["waits"]["rest_nights"] = 2
    options["settings"]["zones"][0]["rest_nights"] = 0
    await world.install(options, at=AT)
    two_ago = dt.date(2027, 1, 19)
    world.rt.state = dataclasses.replace(world.rt.state, memory={
        z: ZoneMemory(last_watered=two_ago) for z in ("lawn", "verge")})
    await world.until(NIGHT_OVER)
    zones = last_night(world)["zones"]
    assert (zones["lawn"]["why"], zones["verge"]["why"]) == ("water", "resting")


async def test_the_rain_flag_without_measured_rain_is_ignored(hass: HomeAssistant, world: World, options):
    """F-036 (D-35): the flag on all night while the gauge stays at 0 (the spray): the night waters,
    and the trace says the flag was ignored. With a rate that can be read and is over the minimum, it waits."""
    options["entities"] |= {"raining": "binary_sensor.raining", "rain_rate": "sensor.rain_rate"}
    await world.install(options, at=AT)
    hass.states.async_set("binary_sensor.raining", "on")
    for rate in ("0", "0", "0"):
        hass.states.async_set("sensor.rain_rate", rate, {"unit_of_measurement": "mm/h"})
    await world.until(NIGHT_OVER, each=lambda: hass.states.async_set(
        "sensor.rain_rate", "0", {"unit_of_measurement": "mm/h"}, force_update=True))
    a = last_night(world)
    assert a["zones"]["lawn"]["why"] == "water" and not a["stopped"]
    assert "rain" not in world.rt.state.nights[-1].waits_min
    assert any(s.check == "rain" and "ignored" in s.text for s in world.rt.state.night.trace.run)


async def test_the_rain_flag_with_rain_measured_waits(hass: HomeAssistant, world: World, options):
    options["entities"] |= {"raining": "binary_sensor.raining", "rain_rate": "sensor.rain_rate"}
    await world.install(options, at=AT)
    hass.states.async_set("binary_sensor.raining", "on")
    await world.until(dt.time(1, 0), each=lambda: hass.states.async_set(
        "sensor.rain_rate", "0.02", {"unit_of_measurement": "in/h"}, force_update=True))   # 0.5 mm/h
    assert world.rt.state.night.reason == "rain"


async def test_light_rain_from_before_the_window_holds_the_night_from_its_start(hass: HomeAssistant, world: World,
                                                                              options):
    """D-35 review: the daily total is read all day, so at the window's start the last hour is known. Rain
    at 0.4 mm/h (twice the minimum) since 23:00 with the flag on: no pass at all, waits from the start."""
    options["entities"] |= {"raining": "binary_sensor.raining"}
    start = dt.datetime.combine(AT.date(), dt.time(23, 0), world.tz)
    world.sensors["sensor.rain_today"] = lambda t: round(max((t - start).total_seconds(), 0) / 3600 * 0.4, 3)
    await world.install(options, at=AT)
    hass.states.async_set("binary_sensor.raining", "on")
    await world.until(dt.time(1, 30), each=lambda: hass.states.async_set("binary_sensor.raining", "on"))
    n = world.rt.state.night
    assert n.reason == "rain" and not n.passes
    says = [s.text for s in n.trace.run if s.check == "rain"]
    assert not any("no rain gauge" in t or "not known yet" in t or "ignored" in t for t in says), says


async def test_the_flag_on_and_the_total_flat_never_waits(hass: HomeAssistant, world: World, options):
    """The flag on all evening and night, the daily total flat: no 15-minute wait at the window's start."""
    options["entities"] |= {"raining": "binary_sensor.raining"}
    world.sensors["sensor.rain_today"] = 0.0
    await world.install(options, at=AT)
    hass.states.async_set("binary_sensor.raining", "on")
    await world.until(NIGHT_OVER)
    assert "rain" not in world.rt.state.nights[-1].waits_min


async def test_the_samples_survive_a_reload(hass: HomeAssistant, world: World, options):
    """A settings save (a reload) keeps the last hour of the daily total: no blind 15 minutes after it."""
    options["entities"] |= {"raining": "binary_sensor.raining"}
    world.sensors["sensor.rain_today"] = 0.0
    await world.install(options, at=AT)
    await world.until(dt.time(0, 20))
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    assert world.rt.inputs.snapshot(dt_util.now(world.tz), (0.0, False)).rain_rise is not None
    # (a restart of Home Assistant starts blind: hass.data is new; the 15-minute rule then applies)


async def test_a_daily_total_that_stops_reporting_isnt_read_as_no_rain(hass: HomeAssistant, world: World, options):
    """The gauge freezes (stops reporting) while the flag is on: after its age limit the rain measured is
    not known, so the flag counts alone and the night waits; the trace says so."""
    options["entities"] |= {"raining": "binary_sensor.raining"}
    world.sensors["sensor.rain_today"] = 0.0
    await world.install(options, at=AT)
    await world.until(dt.time(0, 30))
    del world.sensors["sensor.rain_today"]                                # frozen from here
    hass.states.async_set("binary_sensor.raining", "on")
    await world.minutes(20)
    n = world.rt.state.night
    assert n.reason == "rain" or n.watering is not None                   # a running pass isn't cut
    await world.until(dt.time(1, 30))
    n = world.rt.state.night
    assert n.reason == "rain"
    says = [s.text for s in n.trace.run if s.check == "rain"]
    assert any("hasn't reported for" in t for t in says), says
    assert world.rt.inputs.snapshot(dt_util.now(world.tz), (0.0, False)).rain_total_silent_min >= 15


def _waters_after(night, at: dt.datetime) -> list:
    return [p for p in night.passes if p.start >= at]


async def test_rain_from_the_windows_start_stops_the_passes_as_soon_as_it_can_be_measured(
        hass: HomeAssistant, world: World, options):
    """Review of e572f08: 0.4 mm/h from 00:00, the flag on. A gauge that reads to 0.01 mm shows the
    minimum's 0.2 mm/h over 15 minutes from about 00:08: no pass starts from 00:09 on."""
    options["entities"] |= {"raining": "binary_sensor.raining"}
    start = dt.datetime.combine(AT.date() + dt.timedelta(days=1), dt.time(0, 0), world.tz)
    world.sensors["sensor.rain_today"] = lambda t: round(max((t - start).total_seconds(), 0) / 3600 * 0.4, 2)
    await world.install(options, at=AT)
    hass.states.async_set("binary_sensor.raining", "on")
    await world.until(dt.time(1, 30), each=lambda: hass.states.async_set("binary_sensor.raining", "on"))
    n = world.rt.state.night
    assert n.reason == "rain"
    assert not _waters_after(n, start + dt.timedelta(minutes=9)), n.passes


async def test_a_tipping_bucket_stops_the_passes_from_its_first_tip(hass: HomeAssistant, world: World, options):
    """A 0.2 mm bucket at 0.4 mm/h tips first at 00:30: nothing can be measured before (the manual says
    so). From the tip the night waits, through the quiet minutes between tips."""
    options["entities"] |= {"raining": "binary_sensor.raining"}
    start = dt.datetime.combine(AT.date() + dt.timedelta(days=1), dt.time(0, 0), world.tz)
    world.sensors["sensor.rain_today"] = lambda t: 0.2 * int(max((t - start).total_seconds(), 0) // 1800)
    await world.install(options, at=AT)
    hass.states.async_set("binary_sensor.raining", "on")
    await world.until(dt.time(2, 30), each=lambda: hass.states.async_set("binary_sensor.raining", "on"))
    n = world.rt.state.night
    assert n.reason == "rain"
    assert not _waters_after(n, start + dt.timedelta(minutes=31)), n.passes


async def test_a_total_near_the_minimum_doesnt_flip_the_night_every_few_minutes(hass: HomeAssistant, world: World,
                                                                               options):
    """A total reported every 16 minutes at 0.21 mm/h: once measured, the wait holds a quarter of an hour,
    so the rain wait starts once and doesn't flicker."""
    options["entities"] |= {"raining": "binary_sensor.raining"}
    start = dt.datetime.combine(AT.date(), dt.time(22, 0), world.tz)
    world.sensors["sensor.rain_today"] = lambda t: round(
        int(max((t - start).total_seconds(), 0) // 960) * 960 / 3600 * 0.21, 2)
    await world.install(options, at=AT)
    hass.states.async_set("binary_sensor.raining", "on")
    reasons: list[str] = []

    def each() -> None:
        hass.states.async_set("binary_sensor.raining", "on")
        if world.rt.state.night:
            reasons.append(world.rt.state.night.reason)

    await world.until(dt.time(3, 0), each=each)
    flips = sum(a != b and "rain" in (a, b) for a, b in zip(reasons, reasons[1:]))
    assert flips <= 2, flips
