"""The window's start and the new day on days the clock jumps (core/clock.py), through Home Assistant."""
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_component import async_update_entity
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic.core import force
from custom_components.sprink_o_matic.core.model import Settings
from custom_components.sprink_o_matic.inputs import Inputs

from .harness import World, on_the_loop

SANTIAGO = "America/Santiago"       # 2026-09-06: 00:00 -> 01:00; 2026-04-04: 24:00 -> 23:00


async def _santiago(hass: HomeAssistant, freezer) -> World:
    await hass.config.async_set_time_zone(SANTIAGO)
    return World(hass, freezer)                         # the world's clock in Santiago


async def test_a_window_start_the_clock_skips_moves_forward_by_the_change(hass, options, freezer, monkeypatch):
    """00:05 doesn't exist on 6 September 2026 in Santiago: the window opens at 01:05, not before, and
    the new day (00:00:10) comes once, at 01:00:10."""
    world = await _santiago(hass, freezer)
    with patch("custom_components.sprink_o_matic.history.statistics_during_period", side_effect=world.statistics):
        await world.install(options, at=dt.datetime(2026, 9, 5, 23, 0))
        new_days = on_the_loop(monkeypatch, "new_day")
        await world.minutes(64)                             # 23:00 (-04) + 64 min = 01:04 (-03)
        assert world.rt.state.night.night is None
        await world.minutes(2)
    assert world.rt.state.night.night == dt.date(2026, 9, 6)
    assert [args[2] for args in new_days] == [dt.date(2026, 9, 6)]


async def test_a_window_start_in_the_repeated_hour_begins_the_night_once(hass, options, freezer, monkeypatch):
    """23:30 comes twice on 4 April 2026 in Santiago: the night begins once."""
    options["settings"]["window"] = {"start": "23:30:00", "latest_end": "07:00:00"}
    world = await _santiago(hass, freezer)
    with patch("custom_components.sprink_o_matic.history.statistics_during_period", side_effect=world.statistics):
        await world.install(options, at=dt.datetime(2026, 4, 4, 23, 0))
        begun = on_the_loop(monkeypatch, "begin_night")
        await world.minutes(125)                            # past both 23:30s
    assert [args[2] for args in begun] == [dt.date(2026, 4, 4)]


async def test_a_window_start_in_the_repeated_hour_waters_once(hass, options, freezer, monkeypatch):
    """02:30 comes twice on 25 October 2026 in Berlin, inside a window that waters: the window start is
    scheduled once (clock.next_at), so the night begins once and what is owed is watered once. This tests
    the scheduling; the night's own guard against a second start is tested in the core."""
    options["settings"]["window"] = {"start": "02:30:00", "latest_end": "07:00:00"}
    options["settings"]["supply"] = {"type": "unlimited"}                    # no run cut by the tank
    await hass.config.async_set_time_zone("Europe/Berlin")
    world = World(hass, freezer)
    with patch("custom_components.sprink_o_matic.history.statistics_during_period", side_effect=world.statistics):
        await world.install(options, at=dt.datetime(2026, 10, 25, 1, 0))
        begun = on_the_loop(monkeypatch, "begin_night")
        await world.minutes(6 * 60)                         # 01:00 CEST to 06:00 CET, past both 02:30s
    assert [args[2] for args in begun] == [dt.date(2026, 10, 25)]
    n = world.rt.state.night
    assert n.night == dt.date(2026, 10, 25) and n.verdicts["lawn"] == "water"
    assert n.owed_l.get("lawn", 0) == 0 and n.delivered_l["lawn"] == 3000   # its dose once: 10 mm on 300 m²
    assert sum(p.litres for p in n.passes if p.zone == "lawn") == 3000


@pytest.mark.parametrize(("day", "start"), [(dt.date(2026, 10, 25), "02:50:00"), (dt.date(2027, 3, 28), "01:50:00")],
                         ids=["back", "forward"])
async def test_a_pass_open_as_the_clocks_change_runs_its_own_minutes(hass, options, freezer, day, start):
    """Berlin's clocks change ten minutes into a pass, on a controller whose own limit is far off: the valve is open
    for the pass's minutes, not for an hour more (back) nor for less (forward)."""
    options["settings"]["window"] = {"start": start, "latest_end": "07:00:00"}
    options["settings"]["supply"] = {"type": "unlimited"}
    await hass.config.async_set_time_zone("Europe/Berlin")
    world = World(hass, freezer)
    changes: list[tuple[str, dt.datetime]] = []

    def look() -> None:
        valve = hass.states.get("switch.valve_1")
        if valve.state != (changes[-1][0] if changes else "off"):
            changes.append((valve.state, valve.last_changed))
    with patch("custom_components.sprink_o_matic.history.statistics_during_period", side_effect=world.statistics):
        await world.install(options, at=dt.datetime.combine(day, dt.time(1, 0)), limit="120")
        await world.go_live()
        planned = world.rt.state.plan.summary.passes
        await world.minutes(200, each=look)
    (on, opened), (off, closed), *_ = changes
    assert (on, off, closed - opened) == ("on", "off", dt.timedelta(minutes=14))
    assert world.rt.state.runs[0].minutes == 14
    assert world.rt.state.runs[0].when.astimezone(dt.UTC) == opened
    first, second = (p.start.astimezone(dt.UTC) for p in planned[:2])                    # and so the plan had it
    assert dt.timedelta(minutes=14) <= second - first <= dt.timedelta(minutes=15)
    shown = [f"{p.start:%H:%M}" for p in planned]                                       # and by the clocks of the night
    assert shown == [f"{p.start.astimezone(world.tz):%H:%M}" for p in planned]


async def test_a_forced_watering_has_its_six_hours_as_the_clocks_change(hass, options, freezer):
    """Pressed an hour and a half before Berlin's clocks go back: it gives up six hours later (D-89), not seven."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    world = World(hass, freezer)
    with patch("custom_components.sprink_o_matic.history.statistics_during_period", side_effect=world.statistics):
        await world.install(options, at=dt.datetime(2026, 10, 25, 1, 30))
        pressed = dt_util.utcnow()
        await world.rt.async_force(force.Kind.FULL, force.When.NOW)
    assert world.rt.state.night.window_end - pressed == dt.timedelta(hours=6)


async def test_the_hours_rain_and_the_mean_wind_are_right_as_the_clocks_change(hass, options, freezer):
    """A steady 6 mm/h by the gauge's daily total and a wind that has just risen, twenty minutes after Berlin's clocks
    changed: the night reads them as on any other day."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    read = {}
    for day in (dt.date(2026, 10, 20), dt.date(2026, 10, 25), dt.date(2027, 3, 28)):
        change = dt.datetime.combine(day, dt.time(1), dt.UTC)
        inputs = Inputs(hass, Settings.from_dict(options["settings"]),
                        {"rain_daily": "sensor.total", "wind": "sensor.wind_now"})
        for m in range(-60, 21):
            now = change + dt.timedelta(minutes=m)
            freezer.move_to(now)
            hass.states.async_set("sensor.total", str(round(1 + (m + 60) * .1, 1)), {"unit_of_measurement": "mm"})
            hass.states.async_set("sensor.wind_now", "10" if m < 10 else "30", {"unit_of_measurement": "km/h"})
            inputs.sample_rain(dt_util.now())
            snap = inputs.snapshot(dt_util.now(), (0.0, False))
        read[day] = (*(round(x, 6) for x in snap.rain_rise), round(snap.wind_mean_kmh, 6))
    assert set(read.values()) == {read[dt.date(2026, 10, 20)]}


@pytest.mark.parametrize("change", [dt.datetime(2026, 10, 25, 1, tzinfo=dt.UTC),
                                    dt.datetime(2027, 3, 28, 1, tzinfo=dt.UTC)], ids=["back", "forward"])
@pytest.mark.parametrize("known", ["pressed", "refilled", "installed"])
async def test_the_tanks_count_takes_the_house_by_real_hours_as_the_clocks_change(
        hass, options, freezer, known, change):
    """The house draws 60 L an hour since the tank was last known full: by Tank full, by the float's assumed refill (its
    100 L are drawn in 100 minutes), or as a new install takes it. Half an hour after Berlin's clocks change, the count
    has the hours that went by, not an hour more or less."""
    options["settings"]["tank"] |= {"capacity_l": 2000, "house_lph": 60, "fill_lpm": 40,
                                    "float_band_l": 100 if known == "refilled" else 900}
    await hass.config.async_set_time_zone("Europe/Berlin")
    world = World(hass, freezer)
    at = change - dt.timedelta(minutes=130)
    with patch("custom_components.sprink_o_matic.history.statistics_during_period", side_effect=world.statistics):
        await world.install(options, at=at.astimezone(world.tz).replace(tzinfo=None), mode="off", tank_full=False)
        await world.minutes(10)
        if known == "pressed":
            await world.press("button.sprink_o_matic_tank_full")
        await world.minutes(150)
        await async_update_entity(hass, "sensor.sprink_o_matic_tank")
    full_at = world.rt.state.tank.full_at
    before = {"pressed": 120, "installed": 130}.get(known)          # minutes before the change; a refill's are its own
    assert full_at == change - dt.timedelta(minutes=before) if before else at < full_at < change
    count = 2000 - (dt_util.utcnow() - full_at.astimezone(dt.UTC)).total_seconds() / 60
    assert float(hass.states.get("sensor.sprink_o_matic_tank").state) == pytest.approx(count, abs=2)
