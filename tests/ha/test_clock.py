"""The window's start and the new day on days the clock jumps (core/clock.py), through Home Assistant."""
import copy
import datetime as dt
from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import state as S

from .harness import World

SANTIAGO = "America/Santiago"       # 2026-09-06: 00:00 -> 01:00; 2026-04-04: 24:00 -> 23:00


async def _santiago(hass: HomeAssistant, freezer) -> World:
    await hass.config.async_set_time_zone(SANTIAGO)
    return World(hass, freezer)                         # the world's clock in Santiago


async def test_a_window_start_the_clock_skips_moves_forward_by_the_change(hass, options, freezer):
    """00:05 doesn't exist on 6 September 2026 in Santiago: the window opens at 01:05, not before, and
    the new day (00:00:10) comes once, at 01:00:10."""
    world = await _santiago(hass, freezer)
    with patch("custom_components.sprink_o_matic.runtime.statistics_during_period", side_effect=world.statistics):
        await world.install(options, at=dt.datetime(2026, 9, 5, 23, 0))
        with patch.object(S, "new_day", wraps=S.new_day) as new_day:
            await world.minutes(64)                         # 23:00 (-04) + 64 min = 01:04 (-03)
            assert world.rt.state.night.night is None
            await world.minutes(2)
    assert world.rt.state.night.night == dt.date(2026, 9, 6)
    assert [c.args[2] for c in new_day.call_args_list] == [dt.date(2026, 9, 6)]


async def test_a_window_start_in_the_repeated_hour_begins_the_night_once(hass, options, freezer):
    """23:30 comes twice on 4 April 2026 in Santiago: the night begins once."""
    options["settings"]["window"] = {"start": "23:30:00", "latest_end": "07:00:00"}
    world = await _santiago(hass, freezer)
    with patch("custom_components.sprink_o_matic.runtime.statistics_during_period", side_effect=world.statistics):
        await world.install(options, at=dt.datetime(2026, 4, 4, 23, 0))
        with patch.object(S, "begin_night", wraps=S.begin_night) as begin:
            await world.minutes(125)                        # past both 23:30s
    assert [c.args[2] for c in begin.call_args_list] == [dt.date(2026, 4, 4)]


async def test_the_settings_step_refuses_no_area_and_no_zones(hass: HomeAssistant, options):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    flat = copy.deepcopy(options["settings"])
    flat["zones"][0]["area_m2"] = 0
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": flat})
    assert r["errors"] == {"settings": "invalid_settings"} and "area_m2: must be above 0" in \
        r["description_placeholders"]["error"]
    none = copy.deepcopy(options["settings"]) | {"zones": []}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": none})
    assert r["errors"] == {"settings": "invalid_settings"} and "at least one zone" in \
        r["description_placeholders"]["error"]


async def test_an_install_with_no_area_still_loads(world: World, options):
    options["settings"]["zones"][0]["area_m2"] = 0
    await world.install(options)
    await world.until(dt.time(0, 15))
    assert world.rt.state.night.night == dt.date(2026, 12, 17)


async def test_a_window_start_in_the_repeated_hour_waters_once(hass, options, freezer):
    """02:30 comes twice on 25 October 2026 in Berlin, inside a window that waters: the window start is
    scheduled once (clock.next_at), so the night begins once and what is owed is watered once. This tests
    the scheduling; the night's own guard against a second start is tested in the core."""
    options["settings"]["window"] = {"start": "02:30:00", "latest_end": "07:00:00"}
    await hass.config.async_set_time_zone("Europe/Berlin")
    world = World(hass, freezer)
    with patch("custom_components.sprink_o_matic.runtime.statistics_during_period", side_effect=world.statistics):
        await world.install(options, at=dt.datetime(2026, 10, 25, 1, 0))
        with patch.object(S, "begin_night", wraps=S.begin_night) as begin:
            await world.minutes(6 * 60)                     # 01:00 CEST to 06:00 CET, past both 02:30s
    assert [c.args[2] for c in begin.call_args_list] == [dt.date(2026, 10, 25)]
    n = world.rt.state.night
    assert n.night == dt.date(2026, 10, 25) and n.verdicts["lawn"] == "water"
    assert n.owed_l.get("lawn", 0) == 0 and n.delivered_l["lawn"] == 3000   # its dose once: 10 mm on 300 m²
    assert sum(p.litres for p in n.passes if p.zone == "lawn") == 3000
