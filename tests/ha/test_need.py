"""Budget versus need (F-228) in Home Assistant: when it runs, off the event loop; the three sensors, the
statement, and the nightly warning. The figures themselves are core/test_need.py's."""
import asyncio
import dataclasses
import datetime as dt
import threading
import time
import types

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.sprink_o_matic import runtime
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import need, night
from custom_components.sprink_o_matic.core.coverage import Coverage
from custom_components.sprink_o_matic.core.model import Care, Mode
from custom_components.sprink_o_matic.diagnostics import async_get_config_entry_diagnostics

from .harness import World

pytestmark = pytest.mark.need
LATE = dt.datetime(2027, 1, 27, 23, 0)           # the month's last days: short replays
COVERAGE, FULL, GOOD = (f"sensor.sprink_o_matic_budget_{k}" for k in ("coverage", "full", "good"))


@pytest.fixture
def runs(monkeypatch):
    """Each time it was worked out: (local time, thread)."""
    out, real = [], need.work_out

    def spy(ask, *asked):
        out.append((ask.now, threading.current_thread()))
        return real(ask, *asked)
    monkeypatch.setattr(need, "work_out", spy)
    return out


async def test_coverage_runs_after_a_night_a_change_and_at_midday_off_the_event_loop(
        hass: HomeAssistant, world: World, options, runs):
    await world.install(options, at=LATE, mode="off")
    assert runs == [] and hass.states.get(COVERAGE).state == "unknown"        # not in the start's way
    await world.minutes(3)
    assert [f"{t:%H:%M}" for t, _ in runs] == ["23:02"]                       # a settings change reloads: the same
    world.rt.set(mode=Mode.OFF)                                               # as it was: nothing to work out
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(runs) == 1
    world.rt.set(mode=Mode.DRY_RUN)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(runs) == 2 and runs.pop()
    await world.until(dt.time(12, 1))
    times = [f"{t:%H:%M}" for t, _ in runs]
    assert len(times) == 3 and "00:05" < times[1] < "07:00" and times[2] == "12:00"
    world.rt.set(care=Care.YOLO)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(runs) == 4
    for mode, on_paper in ((Mode.LIVE, False), (Mode.DRY_RUN, True)):
        world.rt.set(mode=mode)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert world.rt.need.on_paper is on_paper and (world.rt.state.dry_from is not None) is on_paper
    assert len(runs) == 6
    assert all(t is not threading.main_thread() for _, t in runs)


async def test_a_tank_left_out_of_the_month_shows_on_the_sensor(hass: HomeAssistant, world: World, options):
    options["settings"]["tank"] |= {"fill_lpm": None}
    options["entities"]["tank_level"] = "sensor.tank_level"
    world.sensors["sensor.tank_level"] = 2000
    await world.install(options, at=LATE)
    await world.minutes(3)
    a = world.attrs(COVERAGE)
    assert a["tank_left_out"] is True and "The tank isn't counted here" in a["hint"]


async def test_the_sensors_and_the_statement_say_the_same_and_a_shortfall_raises_no_alert(
        hass: HomeAssistant, world: World, options):
    options["settings"]["budget"] |= {"summer": 40}
    await world.install(options, at=LATE)
    await world.minutes(3)
    n = world.rt.need
    a = world.attrs(COVERAGE)
    assert hass.states.get(COVERAGE).state == str(n.projected.pct) and n.projected.pct < 100
    assert a["month_projected"] == need.rows(n.projected) and a["month_so_far"]["need_l"] >= 0
    assert a["normal_year"]["upper_bound"] is True and a["since"] == "2027-01-27" and a["limited_by"][0] == "budget"
    assert a["tank_left_out"] is n.tank_left_out is False
    full, good = world.attrs(FULL), world.attrs(GOOD)
    assert float(hass.states.get(FULL).state) == full["summer"] > good["summer"] > full["budget_summer"] == 40
    assert good["good_pct"] == 80
    said = world.attrs("sensor.sprink_o_matic_summary")["need"]
    assert said.startswith(f"By design, this month's budget covers about {n.projected.pct}% ")
    summary = world.attrs("sensor.sprink_o_matic_summary")
    assert summary["need_limit"] == "budget" and summary["need_hint"] == a["hint"]
    assert a["hint"].startswith("What cuts it most is this month's budget, $ 40: your setting")
    assert hass.states.get("binary_sensor.sprink_o_matic_alert").state == "off"
    assert not [e for e in world.events if e["type"].startswith("alert")]
    diagnostics = await async_get_config_entry_diagnostics(hass, world.entry)
    assert [d["day"] for d in diagnostics["need"]["days"]] == [f"2027-01-{d}" for d in range(27, 32)]


async def test_what_someone_else_waters_lowers_the_need_and_is_not_covered(
        hass: HomeAssistant, world: World, options):
    """D-66: the lawn's valve opened by hand before the night, in a month with no money. For hours: so dry a zone
    would still need whole doses after less."""
    options["settings"]["budget"] |= {"summer": 0, "winter": 0}
    await world.install(options, at=LATE - dt.timedelta(hours=4))
    await world.go_live()
    await world.minutes(3)
    before = world.rt.need.projected
    world.set("switch.valve_1", "on")
    await world.minutes(200)
    world.set("switch.valve_1", "off")
    await world.minutes(1)
    theirs, = world.rt.state.runs
    assert theirs.source == "manual" and theirs.litres > 4000
    await world.rt.async_refresh_need()
    after, a = world.rt.need.projected, world.attrs(COVERAGE)["month_projected"]
    assert after.need_l["lawn"] < before.need_l["lawn"] - 0.5 * theirs.litres
    assert a["covered_l"] == 0 and a["shortfall_l"] == a["need_l"] < round(before.need)


async def test_with_a_lost_price_coverage_is_known_and_the_budgets_are_not(
        hass: HomeAssistant, world: World, options, caplog):
    """F-061: stored as null, the tariff's first price. The figures that need it are unknown; nothing fails."""
    options["settings"]["tariff"]["blocks"][0][1] = None
    await world.install(options, at=LATE)
    await world.minutes(3)
    assert "budget versus need failed" not in caplog.text
    assert hass.states.get(COVERAGE).state == str(world.rt.need.projected.pct)
    assert [hass.states.get(k).state for k in (FULL, GOOD)] == ["unknown"] * 2
    a = world.attrs(COVERAGE)
    assert a["month_projected"]["shortfall_cost"] is None and a["limited_by"][0] == "lost_price"
    assert world.attrs(FULL)["year"] is None and world.attrs(FULL)["budget_year"] is not None
    summary = world.attrs("sensor.sprink_o_matic_summary")
    assert summary["need_limit"] == "lost_price" and "lost price" in summary["need_hint"]


async def test_the_statement_goes_to_the_logbook_once_a_month(hass: HomeAssistant, world: World, options):
    options["settings"]["budget"] |= {"summer": 40}
    await world.install(options, at=LATE)
    said = lambda: [x for x in world.log if x.startswith("By design")]      # noqa: E731
    await world.minutes(3)
    assert len(said()) == 1 and "What cuts it most is this month's budget" in said()[0]
    await world.rt.async_refresh_need()
    await hass.config_entries.async_reload(world.entry.entry_id)
    await world.minutes(3)
    assert len(said()) == 1                                                 # over a restart too
    world.rt.state = dataclasses.replace(world.rt.state, need_said=dt.date(2026, 12, 1))
    await world.rt.async_refresh_need()
    assert len(said()) == 2


async def test_in_off_the_statement_stays_out_of_the_logbook(hass: HomeAssistant, world: World, options):
    options["settings"]["budget"] |= {"summer": 40}
    await world.install(options, at=LATE, mode="off")
    await world.minutes(3)
    assert world.rt.need.projected.pct < 100
    assert not [x for x in world.log if x.startswith("By design")] and world.rt.state.need_said is None


async def test_it_waits_for_a_night_under_way_and_runs_once_more_for_all_asked_meanwhile(
        hass: HomeAssistant, world: World, options, runs):
    await world.install(options, at=LATE, mode="off")
    idle = world.rt.state
    world.rt.state = dataclasses.replace(idle, night=dataclasses.replace(idle.night, phase=night.Phase.WATERING))
    await world.rt.async_refresh_need()
    assert runs == [] and world.rt.need is None
    world.rt.state = idle
    await asyncio.gather(*(world.rt.async_refresh_need() for _ in range(3)))
    assert len(runs) == 2


async def test_without_a_gauge_the_month_is_unknown_and_the_budgets_are_not(
        hass: HomeAssistant, world: World, options):
    del options["entities"]["rain_daily"]                                    # rain from the forecast (F-223)
    await world.install(options, at=LATE)
    await world.minutes(3)
    assert hass.states.get(COVERAGE).state == "unknown"
    assert world.attrs(COVERAGE)["problem"] == "no_rain_history"
    assert float(hass.states.get(FULL).state) > 0
    summary = world.attrs("sensor.sprink_o_matic_summary")
    assert summary["need"] is None and summary["need_limit"] == "missing_data" and summary["need_hint"]


async def test_what_keeps_the_need_out_of_reach_is_a_warning_to_dismiss(hass: HomeAssistant, world: World, options):
    await world.install(options, at=LATE)
    await world.minutes(3)
    ours = lambda: {i.translation_key: i.issue_id for (d, _), i in ir.async_get(hass).issues.items()  # noqa: E731
                    if d == DOMAIN and i.translation_key.startswith("need_")}
    assert ours() == {}
    world.rt._need_found(dataclasses.replace(world.rt.need, limits=(
        need.Limit("window", 2.0), need.Limit("tank", 1.0))))
    assert set(ours()) == {"need_window", "need_tank"}
    ir.async_ignore_issue(hass, DOMAIN, ours()["need_tank"], True)
    await hass.async_block_till_done()
    assert set(ours()) == {"need_window"} and "need_tank" in world.rt.state.dismissed
    world.rt.set(mode=Mode.OFF)
    assert ours() == {}                                                      # Off waters nothing


async def test_the_settings_warning_speaks_for_its_cause_dismissed_or_not(
        hass: HomeAssistant, world: World, options, monkeypatch):
    """D-65: the nightly warning for the same cause stays quiet; another cause's shows."""
    tank = {"pct": 60.0}
    monkeypatch.setattr("custom_components.sprink_o_matic.sun.coverage",
                        lambda hass, settings: Coverage(1, 1000.0, 100.0, tank["pct"]))
    await world.install(options, at=LATE)
    await world.minutes(3)
    ours = lambda: {i.translation_key for (d, _), i in ir.async_get(hass).issues.items()  # noqa: E731
                    if d == DOMAIN and i.translation_key.startswith(("need_", "coverage_"))}
    world.rt._need_found(dataclasses.replace(world.rt.need, limits=(need.Limit("window", 2.0),
                                                                    need.Limit("tank", 1.0))))
    assert ours() == {"coverage_short", "need_window"}
    assert world.rt.dismiss("coverage_short")
    assert ours() == {"need_window"}                                         # they know already
    tank["pct"] = 50.0
    world.rt.check_repairs()
    assert ours() == {"coverage_short", "need_window"}                       # back by its own rule
    tank["pct"] = 100.0
    world.rt.check_repairs()
    assert ours() == {"need_window", "need_tank"}


async def test_a_run_stops_with_the_entry_and_a_failed_one_harms_nothing(
        hass: HomeAssistant, world: World, options, monkeypatch, caplog):
    await world.install(options, at=LATE, mode="off")
    monkeypatch.setattr(need, "work_out", lambda *_: 1 / 0)
    await world.rt.async_refresh_need()
    assert "budget versus need failed" in caplog.text and world.rt.need is None
    asked = []

    def stopped(ask, stop, spare):
        world.rt._stopped = True
        asked.append((stop(), spare()))
        raise need.sim.Stopped
    monkeypatch.setattr(need, "work_out", stopped)
    await world.rt.async_refresh_need()
    assert asked == [(True, True)] and world.rt.need is None and "given up" not in caplog.text
    monkeypatch.setattr(runtime, "NEED_LIMITS_S", 0)                         # no time left to rank the limits
    world.rt._stopped = False
    naps = []
    monkeypatch.setattr(runtime, "time", types.SimpleNamespace(sleep=naps.append, monotonic=time.monotonic))
    await world.rt.async_refresh_need()
    assert asked[1:] == [(True, False)] and naps == [runtime.NEED_YIELD_S] and naps[0] > 0
