"""A night that doesn't start, or can't go on, is never silent (F-236): the Alert, a repair and the panel say that
watering did not run, and why; once per cause, and one error in the log. A night that starts clears it."""
import dataclasses
import datetime as dt
import logging

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic import panel, runtime
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import codec
from custom_components.sprink_o_matic.core import state as S
from custom_components.sprink_o_matic.core.night import Phase, Stop

from .harness import World, fire
from .test_blocks import _blocks
from .test_forms import _go, _open, _save
from .test_forms import shown as shown_values
from .test_meters import start, with_meters
from .test_panel import _users

AT = dt.datetime(2027, 1, 20, 23, 0)          # installed: the first night is the 21st, from 00:05
NIGHT = "2027-01-21"
STEP = "step of the night failed"
VALVES = ("switch.valve_1", "switch.valve_2")
ALERT = "binary_sensor.sprink_o_matic_alert"


def store(options: dict, path: str, value=None) -> None:
    """`value` in the stored settings, as an earlier release could leave it."""
    *above, name = path.replace("zones.lawn", "zones.0").split(".")
    node = options["settings"]
    for k in above:
        node = node[int(k)] if isinstance(node, list) else node.setdefault(k, {})
    node[name] = value


def repairs(hass: HomeAssistant) -> dict[str, ir.IssueEntry]:
    return {i.translation_key: i for (d, _), i in ir.async_get(hass).issues.items()
            if d == DOMAIN and i.translation_key in ("night_failed", "night_broke", "setup_failed")}


def alert(hass: HomeAssistant) -> str:
    return hass.states.get(ALERT).attributes["text"]


def raised(world: World) -> list[str]:
    return [e["text"] for e in world.events if e["type"] == "alert_on" and e["key"].startswith("alert.night_")]


def errors(caplog, about: str = "night") -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR and about in r.getMessage()]


async def shown(hass: HomeAssistant) -> dict:
    """The panel's view, as its page gets it."""
    admin, _ = await _users(hass)
    assert (await admin.ask(hass, type="sprink_o_matic/subscribe"))["success"]
    return admin.events(admin.id)[-1]


# ---- a stored value --------------------------------------------------------------------------------------------

STORED = [("budget.summer", "required", "budget?show=budget_summer"),
          ("budget.year", "required", "budget?show=budget_year"),
          ("budget.margin", "empty", "budget?show=budget_margin"),
          ("zones.lawn.due_mm", "empty", "zones/lawn?show=due_mm"),
          ("waits.forecast_skip_mm", "empty", "waits?show=waits_forecast_skip_mm")]


@pytest.mark.parametrize("live", [False, True], ids=["dry_run", "live"])
@pytest.mark.parametrize(("path", "why", "page"), STORED, ids=[p for p, *_ in STORED])
async def test_a_stored_value_that_stops_the_night_is_named(hass: HomeAssistant, world: World, options, caplog,
                                                            path, why, page, live):
    store(options, path)
    await world.install(options, at=AT, language="en")
    if live:
        await world.go_live()
    await world.until(dt.time(0, 4))
    assert not repairs(hass) and not raised(world)
    await world.until(dt.time(3, 0))
    issue = repairs(hass)["night_failed"]
    for said in (alert(hass), issue.translation_placeholders["why"]):
        assert f"{path}: {why}" in said, said
    assert NIGHT in alert(hass) and issue.severity is ir.IssueSeverity.ERROR
    assert issue.learn_more_url == f"homeassistant://sprink-o-matic/settings/{page}"
    line, = [w for w in (await shown(hass))["warnings"] if w["key"] == "night_failed"]
    assert f"{path}: {why}" in line["says"] and line["error"] and line["stays"] and line["settings"] == page
    assert len(raised(world)) == 1                                          # once, not once a minute
    assert len(errors(caplog, "night didn't start")) == 1
    assert len([r for r in caplog.records if r.levelno >= logging.ERROR]) <= 6     # it was hundreds
    await world.until(dt.time(3, 0))                                        # nor again the next night
    assert len(raised(world)) == 1 and len(errors(caplog, "night didn't start")) == 1


async def test_typing_the_value_starts_the_night_and_clears_it(hass: HomeAssistant, world: World, options):
    store(options, "budget.summer")
    await world.install(options, at=AT)
    await world.until(dt.time(1, 0))
    assert set(repairs(hass)) == {"night_failed"}
    settings = {**world.entry.options["settings"]}
    settings["budget"] = {**settings["budget"], "summer": 1000}
    hass.config_entries.async_update_entry(world.entry, options={**world.entry.options, "settings": settings})
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    assert set(repairs(hass)) == {"night_failed"} and "budget.summer" in alert(hass)      # kept over a reload
    await world.minutes(3)
    assert not repairs(hass) and alert(hass) == "" and world.rt.state.failed is None
    assert world.rt.state.night.night == dt.date(2027, 1, 21)               # begun late, inside its window


async def test_a_night_that_cant_go_on_is_told_ended_and_the_next_one_tried(hass: HomeAssistant, world: World,
                                                                            options, caplog):
    """An empty wind limit lets the night begin and stops its every step: it stood under way for good."""
    store(options, "waits.gust_kmh")
    await world.install(options, at=AT, language="en")
    await world.until(dt.time(3, 0))
    issue = repairs(hass)["night_broke"]
    assert "waits.gust_kmh: empty" in alert(hass) and "waits.gust_kmh: empty" in issue.translation_placeholders["why"]
    assert issue.learn_more_url.endswith("/settings/waits?show=waits_gust_kmh")
    await world.until(dt.time(12, 0))
    assert world.rt.state.night.phase is Phase.DONE and set(repairs(hass)) == {"night_broke"}
    await world.until(dt.time(3, 0))
    assert world.rt.state.night.night == dt.date(2027, 1, 22)
    assert set(repairs(hass)) == {"night_broke"} and len(raised(world)) == 1
    assert len(errors(caplog, STEP)) == 1


async def test_a_reminder_that_fails_doesnt_stop_the_night(hass: HomeAssistant, world: World, options, caplog):
    """An empty `notices.weekly_at` stopped the whole minute, and with it every night."""
    store(options, "notices.weekly_at")
    await world.install(options, at=AT)
    await world.until(dt.time(3, 0))
    assert world.rt.state.night.night == dt.date(2027, 1, 21) and world.rt.state.night.passes
    assert not repairs(hass) and len(errors(caplog, "weekly reminder")) == 1


# ---- any other error -------------------------------------------------------------------------------------------

def breaks(monkeypatch, name: str, err: type[Exception] = RuntimeError, on=S):
    """`name` raises until the returned list is emptied."""
    left, was = [True], getattr(on, name)

    def broken(*a, **kw):
        if left:
            raise err("an edge case nobody saw")
        return was(*a, **kw)
    monkeypatch.setattr(on, name, broken)
    return left


@pytest.mark.parametrize("live", [False, True], ids=["dry_run", "live"])
async def test_any_error_at_the_start_is_told_and_the_night_starts_once_it_is_over(
        hass: HomeAssistant, world: World, options, caplog, monkeypatch, live):
    await world.install(options, at=AT, language="en")
    if live:
        await world.go_live()
    left = breaks(monkeypatch, "begin_night")
    await world.until(dt.time(0, 30))
    assert "Home Assistant's log" in alert(hass) and "edge case" not in alert(hass)      # no text of an exception
    issue = repairs(hass)["night_failed"]
    assert "edge case" not in str(issue.translation_placeholders) and issue.learn_more_url is None
    assert len(raised(world)) == 1 and len(errors(caplog, "night didn't start")) == 1
    left.clear()
    await world.minutes(2)
    assert not repairs(hass) and alert(hass) == "" and world.rt.state.night.night == dt.date(2027, 1, 21)


async def test_live_sends_one_safety_message_for_a_cause(hass: HomeAssistant, world: World, options, monkeypatch):
    options["entities"]["notify"] = {"action": "notify.phone"}
    sent = []
    hass.services.async_register("notify", "phone", lambda call: sent.append(call.data["message"]))
    await world.install(options, at=AT, language="en")
    await world.go_live()
    sent.clear()
    breaks(monkeypatch, "begin_night")
    await world.until(dt.time(3, 0))
    await world.until(dt.time(3, 0))
    assert len([m for m in sent if "Watering" in m]) == 1, sent


async def test_a_new_cause_is_told_again(hass: HomeAssistant, world: World, options, monkeypatch, caplog):
    await world.install(options, at=AT)
    left = breaks(monkeypatch, "begin_night")
    await world.until(dt.time(12, 0))
    left.clear()
    breaks(monkeypatch, "begin_night", ValueError)
    await world.until(dt.time(3, 0))
    assert len(raised(world)) == 2 and len(errors(caplog, "night didn't start")) == 2


async def test_a_night_due_that_cant_be_worked_out_is_told(hass: HomeAssistant, world: World, options, monkeypatch,
                                                          caplog):
    await world.install(options, at=AT)
    await world.until(dt.time(0, 4))                                         # the timer at the window's start is set
    breaks(monkeypatch, "night_due")
    await world.minutes(3)
    assert set(repairs(hass)) == {"night_failed"} and not errors(caplog, "Error doing job")


async def test_an_error_by_day_is_logged_and_no_night_is_blamed(hass: HomeAssistant, world: World, options,
                                                                monkeypatch, caplog):
    await world.install(options, at=dt.datetime(2027, 1, 20, 14, 0))
    breaks(monkeypatch, "tank_minute")
    await world.minutes(30)
    assert not repairs(hass) and alert(hass) == "" and len(errors(caplog, "minute")) == 1
    await world.until(dt.time(0, 30))
    assert set(repairs(hass)) == {"night_failed"}                           # tonight is


async def test_off_has_nothing_to_tell(hass: HomeAssistant, world: World, options, monkeypatch, caplog):
    await world.install(options, at=AT, mode="off")
    breaks(monkeypatch, "begin_night")
    await world.until(dt.time(3, 0))
    assert not repairs(hass) and alert(hass) == "" and len(errors(caplog, "night didn't start")) == 1
    await world.select("select.sprink_o_matic_mode", "dry_run")
    assert not repairs(hass) and alert(hass) == ""                          # nor later: no night of Dry run failed


async def test_a_night_in_off_takes_no_step_and_clears_nothing(hass: HomeAssistant, world: World, options, monkeypatch):
    await world.install(options, at=AT)
    left = breaks(monkeypatch, "begin_night")
    await world.until(dt.time(12, 0))
    await world.select("select.sprink_o_matic_mode", "off")
    left.clear()
    await world.until(dt.time(12, 0))
    await world.select("select.sprink_o_matic_mode", "dry_run")
    assert set(repairs(hass)) == {"night_failed"}
    await world.until(dt.time(0, 10))
    assert not repairs(hass) and alert(hass) == ""


async def test_the_repair_stands_though_the_other_warnings_fail(hass: HomeAssistant, world: World, options,
                                                                monkeypatch, caplog):
    await world.install(options, at=AT)
    breaks(monkeypatch, "begin_night")
    breaks(monkeypatch, "warnings", on=runtime.limit)
    await world.until(dt.time(3, 0))
    assert set(repairs(hass)) == {"night_failed"} and len(errors(caplog, "the warnings failed")) == 1


async def test_turned_off_it_is_silent(hass: HomeAssistant, world: World, options, monkeypatch):
    await world.install(options, at=AT)
    breaks(monkeypatch, "begin_night")
    await world.until(dt.time(0, 30))
    await world.select("select.sprink_o_matic_mode", "off")
    assert not repairs(hass) and alert(hass) == ""


# ---- Live, with water running ------------------------------------------------------------------------------------

async def watering(world: World, options, minutes: int = 2) -> None:
    """Live, `minutes` into the first pass."""
    await world.install(options, at=AT, language="en")
    await world.go_live()
    await world.until(dt.time(0, 5))
    while world.rt.state.night.watering is None:
        await world.minutes(1)
    await world.minutes(minutes)
    assert is_open(world)


def is_open(world: World) -> list[str]:
    return [v for v in VALVES if world.hass.states.get(v).state == "on"]


def given(world: World) -> float:
    return sum(p.litres for p in world.rt.state.night.passes)


def booked(world: World) -> float:
    return sum(r.litres for r in world.rt.state.runs)


async def test_the_second_step_in_a_row_that_fails_closes_the_valve_and_ends_the_night(
        hass: HomeAssistant, world: World, options, monkeypatch, caplog):
    """The wind, the tank and the pass's end go unwatched for one minute at most. That minute the valve stays open: it
    is ours still, its water is counted, and the controller's timer runs."""
    await watering(world, options)
    breaks(monkeypatch, "step", on=runtime.night_mod)
    await world.minutes(1)
    assert is_open(world) and not repairs(hass) and world.rt.state.night.stopped is None
    assert world.rt.state.ours and len(errors(caplog, STEP)) == 1
    await world.minutes(1)
    assert not is_open(world)
    assert world.rt.state.night.stopped == Stop.FAILED and set(repairs(hass)) == {"night_broke"}
    await world.minutes(2)
    assert not world.rt.state.ours and len(raised(world)) == len(errors(caplog, STEP)) == 1
    assert booked(world) == pytest.approx(given(world), rel=0.35) and booked(world) > 0


@pytest.mark.parametrize(("name", "on"), [("step", runtime.night_mod), ("tank_minute", S), ("apply_night", S),
                                          ("flows", runtime.water)])
async def test_one_step_that_fails_with_water_running_loses_nothing(hass: HomeAssistant, world: World, options,
                                                                    monkeypatch, name, on):
    await watering(world, options)
    left = breaks(monkeypatch, name, on=on)
    await world.minutes(1)
    left.clear()
    assert is_open(world)
    await world.until(dt.time(12, 0))
    n = world.rt.state.night
    assert n.stopped is None and len(n.passes) > 4 and not repairs(hass) and not raised(world)
    assert booked(world) == pytest.approx(given(world), rel=0.05)


# ---- the watch on our valves, and the meters: no water without them ------------------------------------------------

WATCH = [("step", runtime.guard_mod), ("read_all", runtime.meter_mod)]


@pytest.mark.parametrize(("name", "on"), WATCH, ids=["watch", "meters"])
async def test_no_water_runs_while_it_cant_be_watched_or_counted(hass: HomeAssistant, world: World, options,
                                                                 monkeypatch, name, on):
    await world.install(options, at=AT, language="en")
    await world.go_live()
    await world.until(dt.time(0, 3))
    breaks(monkeypatch, name, on=on)
    for _ in range(4):
        await world.until(dt.time(12, 0))
        # the watch has nothing to look at, so nothing to fail on, until a valve is ours: that one closes at once
        opens = [d for d in world.driven if d[0] == "Open"]
        assert len(opens) <= (name == "step") and not is_open(world) and booked(world) < 1
        assert repairs(hass) and "Home Assistant's log" in alert(hass)
    assert len(raised(world)) == 1                                           # though it broke, and then none started


@pytest.mark.parametrize(("name", "on"), WATCH, ids=["watch", "meters"])
async def test_the_watch_or_the_meters_failing_once_close_the_valve_and_the_night_goes_on(
        hass: HomeAssistant, world: World, options, monkeypatch, name, on):
    await watering(world, options)
    left = breaks(monkeypatch, name, on=on)
    await world.minutes(1)
    assert not is_open(world) and world.rt.state.night.stopped is None and not repairs(hass)
    left.clear()
    await world.until(dt.time(12, 0))
    n = world.rt.state.night
    assert n.stopped is None and len(n.passes) > 4 and not n.ended_early and not repairs(hass)
    assert booked(world) == pytest.approx(given(world), rel=0.05)            # what ran is in the books


@pytest.mark.parametrize(("name", "on"), WATCH, ids=["watch", "meters"])
async def test_the_watch_or_the_meters_failing_for_good_end_the_night_with_its_water_booked(
        hass: HomeAssistant, world: World, options, monkeypatch, name, on):
    await watering(world, options, 5)
    breaks(monkeypatch, name, on=on)
    await world.minutes(1)
    assert not is_open(world)
    await world.minutes(3)
    assert world.rt.state.night.stopped == Stop.FAILED and set(repairs(hass)) == {"night_broke"}
    assert booked(world) == pytest.approx(given(world), rel=0.35) and booked(world) > 0
    if name == "step":                                                       # its report comes back: closed again,
        world.set("switch.valve_1", "on")                                    # as nothing has let go of it
        await hass.async_block_till_done()
        assert not is_open(world)


async def test_no_zone_opens_as_a_gap_ends_without_them(hass: HomeAssistant, world: World, options, monkeypatch):
    await watering(world, options)
    while world.rt.state.night.gap_until is None:
        await world.minutes(1)
    if world.rt._gap_unsub:
        world.rt._gap_unsub()
    n = len(world.driven)
    breaks(monkeypatch, "read_all", on=runtime.meter_mod)
    world.freezer.move_to(world.rt.state.night.gap_until + dt.timedelta(seconds=1))
    world.rt._gap_end(dt_util.utcnow())
    await hass.async_block_till_done()
    assert "Open" not in [d[0] for d in world.driven[n:]] and not is_open(world)


@pytest.mark.parametrize("when", ["opening", "booking"])
async def test_a_run_whose_meter_couldnt_be_read_is_booked_by_its_minutes(hass: HomeAssistant, world: World, options,
                                                                          monkeypatch, caplog, when):
    w = await start(world, with_meters(options, meter_total="sensor.lawn_total"))
    await world.minutes(2)
    if when == "opening":
        left = breaks(monkeypatch, "read_all", on=runtime.meter_mod)
        world.set(VALVES[0], "on")
        left.clear()
        await world.minutes(10)
        world.set(VALVES[0], "off")
    else:
        world.set(VALVES[0], "on")
        await world.minutes(10)
        world.set(VALVES[0], "off")
        breaks(monkeypatch, "read_all", on=runtime.meter_mod)
    await world.minutes(1)
    assert len(errors(caplog, "their meters failed")) == 1
    r = world.rt.state.runs[-1]
    assert w.lpm[VALVES[0]] == 30 and r.metered_l is None and r.litres == pytest.approx(250, rel=0.1)    # at 25


@pytest.mark.parametrize("disobeys", [False, True], ids=["obeys", "ignores_the_first_close"])
@pytest.mark.parametrize("lasts", [70, None], ids=["70_seconds", "for_good"])
@pytest.mark.parametrize("on_a_step", [False, True], ids=["between_two_steps", "on_a_step"])
async def test_a_pass_that_is_over_closes_though_the_step_that_closes_it_fails(
        hass: HomeAssistant, world: World, options, monkeypatch, on_a_step, lasts, disobeys):
    """A valve with no timer of its own is closed by us at the pass's end: by the minute's step, or, for a pass that a
    zone gap opened, by a timer between two of them. It doesn't wait for the next try."""
    await world.install(_blocks(options, zone_gap_s=75), at=AT, language="en")
    hass.states.async_set("number.limit", "30")
    await world.go_live()
    await world.until(dt.time(0, 4))

    async def to(when: dt.datetime) -> None:
        while dt_util.now(world.tz) < when:
            world.freezer.tick(min(dt.timedelta(seconds=5), when - dt_util.now(world.tz)))
            if dt_util.now(world.tz).second < 5:
                world.report()
            await fire(hass)
    while (w := world.rt.state.night.watering) is None or (w.ends.second == 30) is not on_a_step:
        await to(dt_util.now(world.tz) + dt.timedelta(seconds=5))
        assert dt_util.now(world.tz).hour < 8, "no such pass"
    await to(w.ends - dt.timedelta(seconds=1))
    assert is_open(world)
    left = breaks(monkeypatch, "_tend", on=runtime.night_mod)
    world.disobeys = {w.zone: ("close",)} if disobeys else {}
    await to(w.ends + dt.timedelta(seconds=1))
    world.disobeys = {}
    if disobeys:                                                             # asked again as any close is
        await to(w.ends + runtime.guard_mod.CLOSE_RETRY + dt.timedelta(seconds=1))
    assert not is_open(world)
    if lasts:
        await to(w.ends + dt.timedelta(seconds=lasts))
        left.clear()
    await world.until(dt.time(12, 0))
    n = world.rt.state.night
    assert booked(world) == pytest.approx(given(world), rel=0.05)
    if lasts and not on_a_step:                                              # one minute's step failed: as without it
        assert n.stopped == Stop.WINDOW_CLOSED and not raised(world) and not n.ended_early and len(n.passes) == 10
    else:                                                                    # two in a row
        assert n.stopped == Stop.FAILED and len(raised(world)) == 1


async def test_two_steps_that_fail_apart_end_nothing(hass: HomeAssistant, world: World, options, monkeypatch):
    await watering(world, options)
    for _ in range(3):
        left = breaks(monkeypatch, "step", on=runtime.night_mod)
        await world.minutes(1)
        left.clear()
        await world.minutes(1)
    assert world.rt.state.night.stopped is None and not repairs(hass)


async def test_a_mode_change_closes_the_valve_though_telling_it_fails(hass: HomeAssistant, world: World, options,
                                                                      monkeypatch):
    await watering(world, options)
    left = breaks(monkeypatch, "_announce", on=runtime.Runtime)
    with pytest.raises(RuntimeError):
        world.rt.set(mode=runtime.Mode.DRY_RUN)
    left.clear()
    await hass.async_block_till_done()
    assert not is_open(world)


async def test_a_close_doesnt_wait_for_what_comes_before_it(hass: HomeAssistant, world: World, options, monkeypatch):
    """The guard's own words fail: the valve is switched off all the same, at once."""
    await watering(world, options)
    await world.select("select.sprink_o_matic_mode", "dry_run")
    assert not is_open(world)
    left = breaks(monkeypatch, "_announce", on=runtime.Runtime)
    world.freezer.tick(dt.timedelta(seconds=10))
    world.set("switch.valve_1", "on")
    await hass.async_block_till_done()
    assert not is_open(world)
    left.clear()


async def test_a_valve_that_answers_within_the_call_leaves_one_timer(hass: HomeAssistant, world: World, options,
                                                                      monkeypatch):
    """A retry's timer closes the valve, whose report comes back into the watch before the call ends: what it found is
    kept first, so no second timer is left behind and the valve is let go of in time."""
    alive, real = set(), runtime.async_track_point_in_time

    def track(hass, action, when):
        if action != world.rt._guard_due:
            return real(hass, action, when)
        me = object()

        @callback
        def fires(now):
            alive.discard(me)
            action(now)
        stop = real(hass, fires, when)
        alive.add(me)
        return lambda: (alive.discard(me), stop())
    await watering(world, options)
    monkeypatch.setattr(runtime, "async_track_point_in_time", track)
    world.disobeys = {"lawn": ("close",), "verge": ("close",)}
    await world.select("select.sprink_o_matic_mode", "dry_run")
    while not alive:                                                         # the retry's, once the watch asked
        world.freezer.tick(dt.timedelta(seconds=1))
        await fire(hass)
    assert is_open(world)
    world.disobeys = {}
    peak = 0
    while is_open(world):
        world.freezer.tick(dt.timedelta(seconds=1))
        await fire(hass)
        peak = max(peak, len(alive))
    assert peak == 1 and all(o.off_since for o in world.rt.state.ours.values())
    world.freezer.tick(runtime.guard_mod.CLOSED_FOR)
    await fire(hass)
    assert not world.rt.state.ours


async def test_the_valve_closes_though_the_alert_keeps_failing(hass: HomeAssistant, world: World, options,
                                                               monkeypatch):
    await watering(world, options)
    left = [breaks(monkeypatch, "alert_message", on=runtime.Runtime), breaks(monkeypatch, "step", on=runtime.night_mod)]
    for _ in range(2):
        world.rt._minute(dt_util.utcnow())
    await hass.async_block_till_done()
    assert not is_open(world)
    for x in left:
        x.clear()


# ---- when it goes --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("quiet", ["paused", "rain"])
async def test_nights_with_nothing_to_do_dont_clear_it(hass: HomeAssistant, world: World, options, quiet):
    """A night with nothing due takes no step, and one that only waits never reaches the limit that is empty."""
    store(options, "waits.gust_kmh")
    options["entities"]["notify"] = {"action": "notify.phone"}
    sent = []
    hass.services.async_register("notify", "phone", lambda call: sent.append(call.data["message"]))
    await world.install(options, at=AT, language="en")
    await world.go_live()
    sent.clear()
    if quiet == "rain":
        world.forecast_mm = lambda t: 0.6 if t.astimezone(world.tz).day % 2 == 0 else 0.0
    for day in range(7):
        if quiet == "paused":
            world.rt.set(paused=frozenset({"lawn", "verge"}) if day % 2 else frozenset())
        await world.until(dt.time(12, 0))
        assert set(repairs(hass)) == ({"night_broke"} if raised(world) else set()), day
    assert len(raised(world)) == 1 and len([m for m in sent if "couldn't go on" in m]) == 1, sent


async def test_a_night_it_came_back_in_doesnt_clear_it(hass: HomeAssistant, world: World, options, monkeypatch):
    """The first night breaks for good, the second for a while, and then waters to its end."""
    await world.install(options, at=AT)
    left = breaks(monkeypatch, "step", on=runtime.night_mod)
    await world.until(dt.time(12, 0))
    await world.until(dt.time(0, 10))
    assert world.rt.state.night.night == dt.date(2027, 1, 22)
    left.clear()
    await world.until(dt.time(12, 0))
    n = world.rt.state.night
    assert n.night == dt.date(2027, 1, 22) and n.passes and n.stopped is None
    assert set(repairs(hass)) == {"night_broke"} and len(raised(world)) == 1


async def test_the_last_step_of_a_window_is_told_at_once(hass: HomeAssistant, world: World, options, monkeypatch):
    """No other comes, so one is enough: the night ends unfinished."""
    await world.install(options, at=AT)
    await world.until(dt.time(0, 10))
    st = world.rt.state
    world.rt.update(dataclasses.replace(st, night=dataclasses.replace(st.night, window_end=dt_util.now(world.tz))))
    breaks(monkeypatch, "step", on=runtime.night_mod)
    await world.minutes(1)
    assert world.rt.state.night.stopped == Stop.FAILED and set(repairs(hass)) == {"night_broke"}


async def test_the_last_try_to_start_is_told_at_once(hass: HomeAssistant, world: World, options, monkeypatch):
    await world.install(options, at=AT)
    breaks(monkeypatch, "begin_night")
    now = dt_util.now(world.tz)
    due = dataclasses.replace(world.rt.window(dt.date(2027, 1, 21)), end=now + dt.timedelta(seconds=50))
    await world.rt._begin(due, now)
    assert set(repairs(hass)) == {"night_failed"}


async def test_one_failed_try_to_start_is_only_logged(hass: HomeAssistant, world: World, options, monkeypatch,
                                                      caplog):
    await world.install(options, at=AT)
    await world.until(dt.time(0, 4))
    left = breaks(monkeypatch, "begin_night")
    while not errors(caplog, "night didn't start"):
        world.freezer.tick(dt.timedelta(seconds=5))
        await fire(hass)
    left.clear()
    await world.until(dt.time(3, 0))
    assert world.rt.state.night.passes and not raised(world)


async def test_two_tries_to_start_inside_a_minute_are_one(hass: HomeAssistant, world: World, options, monkeypatch):
    """The window's timer tries at 00:05:00, the minute's step at 00:05:30: an error of 50 seconds stops nothing."""
    await world.install(options, at=AT)
    await world.until(dt.time(0, 4))
    left, tries = breaks(monkeypatch, "begin_night"), []
    was = S.begin_night
    monkeypatch.setattr(S, "begin_night", lambda *a, **kw: tries.append(dt_util.now(world.tz)) or was(*a, **kw))
    while dt_util.now(world.tz) < dt.datetime(2027, 1, 21, 0, 5, 50, tzinfo=world.tz):
        world.freezer.tick(dt.timedelta(seconds=5))
        await fire(hass)
    assert len({(t.minute, t.second // 30) for t in tries}) == 2 and not raised(world) and not repairs(hass)
    left.clear()
    await world.until(dt.time(3, 0))
    assert world.rt.state.night.passes and not raised(world)


async def test_the_second_step_that_cant_start_the_night_tells_it(hass: HomeAssistant, world: World, options,
                                                                  monkeypatch):
    await world.install(options, at=AT)
    await world.until(dt.time(0, 4))
    breaks(monkeypatch, "begin_night")
    while not raised(world):
        world.freezer.tick(dt.timedelta(seconds=5))
        await fire(hass)
    now = dt_util.now(world.tz)
    assert dt.time(0, 6, 30) <= now.time() < dt.time(0, 6, 40)


# ---- whose fault it is ---------------------------------------------------------------------------------------------

async def test_an_empty_setting_that_isnt_the_cause_isnt_blamed(hass: HomeAssistant, world: World, options,
                                                                monkeypatch):
    store(options, "notices.weekly_at")
    store(options, "waits.gust_kmh")
    await world.install(options, at=AT, language="en")
    breaks(monkeypatch, "begin_night")
    await world.until(dt.time(1, 0))
    assert "Home Assistant's log" in alert(hass) and "weekly_at" not in alert(hass) and "gust" not in alert(hass)
    assert repairs(hass)["night_failed"].learn_more_url is None


async def test_of_two_empty_settings_the_one_at_fault_is_named(hass: HomeAssistant, world: World, options):
    store(options, "notices.weekly_at")
    store(options, "budget.summer")
    await world.install(options, at=AT, language="en")
    await world.until(dt.time(1, 0))
    assert "budget.summer" in alert(hass) and "weekly_at" not in alert(hass)


async def test_settings_that_cant_be_loaded_are_named_whatever_the_error(hass: HomeAssistant, world: World, options):
    """A zone with no key has no place to mend: the settings are at fault all the same."""
    await _no_setup(world, options, lambda s: s["zones"][0].pop("key"))
    assert "zones.1.key: required" in repairs(hass)["setup_failed"].translation_placeholders["why"]


async def _no_setup(world: World, options, change) -> None:
    change(options["settings"])
    with pytest.raises(AssertionError):
        await world.install(options, at=AT, language="en")


async def test_a_setup_that_fails_for_another_reason_blames_no_setting(hass: HomeAssistant, world: World, options,
                                                                       monkeypatch):
    store(options, "notices.weekly_at")
    breaks(monkeypatch, "async_start", OSError, on=runtime.Runtime)
    with pytest.raises(AssertionError):
        await world.install(options, at=AT)
    assert world.entry.state is ConfigEntryState.SETUP_ERROR and not repairs(hass)
    assert "weekly_at" not in str(world.entry.reason)


# ---- what is said meanwhile ----------------------------------------------------------------------------------------

async def test_a_restart_in_live_promises_nothing_while_it_stands(hass: HomeAssistant, world: World, options):
    options["entities"]["notify"] = {"action": "notify.phone"}
    sent = []
    hass.services.async_register("notify", "phone", lambda call: sent.append(call.data["message"]))
    store(options, "budget.summer")
    await world.install(options, at=AT, language="en")
    await world.go_live()
    await world.until(dt.time(3, 0))
    sent.clear()
    await world.restart()
    await world.minutes(2)
    assert not sent and set(repairs(hass)) == {"night_failed"}
    e, = [e for e in world.events if e["type"] == "live_restart"]            # an automation still hears it
    assert e["text"] is None


@pytest.mark.parametrize("reads", ["nan", "inf"])
async def test_an_et0_forecast_that_is_no_number_is_unknown(hass: HomeAssistant, world: World, options, reads):
    options["entities"]["et0_forecast"] = "sensor.et0_forecast"
    world.sensors["sensor.et0_forecast"] = reads
    await world.install(options, at=AT)
    await world.until(dt.time(3, 0))
    assert world.rt.state.night.passes and not repairs(hass)


async def test_the_valve_closes_even_if_the_night_cant_be_ended_properly(hass: HomeAssistant, world: World, options,
                                                                         monkeypatch):
    await world.install(options, at=AT)
    await world.go_live()
    await world.until(dt.time(0, 5))
    while world.rt.state.night.watering is None:
        await world.minutes(1)
    breaks(monkeypatch, "step", on=runtime.night_mod)
    breaks(monkeypatch, "apply_night")
    await world.minutes(1)
    assert is_open(world)                                                    # one is let pass
    await world.minutes(1)
    assert not is_open(world) and world.rt.state.night.phase is Phase.DONE


async def test_an_error_as_a_zone_gap_ends_is_told(hass: HomeAssistant, world: World, options, monkeypatch, caplog):
    await world.install(options, at=AT)
    await world.until(dt.time(0, 10))
    breaks(monkeypatch, "wake", on=runtime.night_mod)
    if world.rt._gap_unsub:                                                  # its timer, which it would have been
        world.rt._gap_unsub()
    world.rt._gap_end(dt_util.utcnow())
    breaks(monkeypatch, "step", on=runtime.night_mod)
    await world.minutes(1)
    assert not repairs(hass)                                                 # the minute's step is its next try
    await world.minutes(1)
    assert set(repairs(hass)) == {"night_broke"} and len(errors(caplog, STEP)) == 1


async def test_a_view_that_fails_with_no_night_failed_stays_an_error(hass: HomeAssistant, world: World, options,
                                                                    monkeypatch, hass_admin_user):
    """The page keeps its last view then: the outline alone would say nothing of what is wrong."""
    await world.install(options, at=AT)
    breaks(monkeypatch, "everyday", on=panel.view)
    with pytest.raises(RuntimeError):
        panel.everyday(hass, world.rt, {}, hass_admin_user)


async def test_a_step_that_fails_once_with_no_water_running_is_tried_again(hass: HomeAssistant, world: World,
                                                                          options, monkeypatch):
    """Failed twice in a row it is told, and the night goes on; it stays told until a night waters with no step
    failed, which one with nothing due doesn't."""
    await world.install(options, at=AT)
    left = breaks(monkeypatch, "step", on=runtime.night_mod)
    await world.until(dt.time(0, 10))
    assert world.rt.state.night.phase not in (Phase.IDLE, Phase.DONE) and world.rt.state.night.watering is None
    left.clear()
    await world.until(dt.time(12, 0))
    n = world.rt.state.night
    assert n.phase is Phase.DONE and n.passes and n.stopped != Stop.FAILED
    assert set(repairs(hass)) == {"night_broke"}
    for _ in range(4):
        await world.until(dt.time(12, 0))
        n = world.rt.state.night
        assert bool(repairs(hass)) is not bool(n.passes), n.night
        if n.passes:
            break
    assert n.passes and alert(hass) == "" and len(raised(world)) == 1


async def test_a_night_that_goes_on_after_two_failed_steps_waters_and_says_so(hass: HomeAssistant, world: World,
                                                                              options, monkeypatch):
    """Two steps in a row fail with no water running, and the next ones work: the valve opens again, and Home says
    that and not that nothing waters. The alert and its repair stay, and the night ends as one that ran."""
    await watering(world, options)
    while world.rt.state.night.watering or world.rt.state.night.phase is not Phase.WAITING:
        await world.minutes(1)
    left = breaks(monkeypatch, "step", on=runtime.night_mod)
    await world.minutes(3)
    said = lambda v: [z["state"]["says"] for z in v["zones"]]                                  # noqa: E731
    assert "Doesn't water: an error" in said(await shown(hass))
    left.clear()
    while not is_open(world):
        await world.minutes(1)
    await world.minutes(1)
    v = await shown(hass)
    assert any(s.startswith("Watering until") for s in said(v)) and "Doesn't water: an error" not in said(v)
    assert v["banner"]["tone"] == "bad" and "night_broke" in repairs(hass) and alert(hass)
    await world.until(dt.time(12, 0))
    assert world.rt.state.night.stopped != Stop.FAILED and world.rt.state.night.phase is Phase.DONE


async def test_a_night_whose_steps_all_fail_ends_with_its_window(hass: HomeAssistant, world: World, options,
                                                                 monkeypatch):
    await world.install(options, at=AT)
    breaks(monkeypatch, "step", on=runtime.night_mod)
    await world.until(dt.time(12, 0))
    n = world.rt.state.night
    assert n.phase is Phase.DONE and n.stopped == Stop.FAILED
    await world.until(dt.time(3, 0))
    assert world.rt.state.night.night == dt.date(2027, 1, 22) and len(raised(world)) == 1


# ---- the state, the setup ------------------------------------------------------------------------------------------

async def test_what_failed_is_kept_in_the_store(hass: HomeAssistant, world: World, options):
    store(options, "budget.summer")
    await world.install(options, at=AT)
    await world.until(dt.time(1, 0))
    st = world.rt.state
    assert codec.load(S.State, codec.dump(st), strict=False).failed == st.failed is not None


SETUP = [("zones.lawn.kc", "empty", "zones/lawn?show=kc"), ("probes.trust", "empty", "probes?show=probes_trust")]


@pytest.mark.parametrize("language", ["en", "es-419"])
@pytest.mark.parametrize(("path", "why", "page"), SETUP, ids=[p for p, *_ in SETUP])
async def test_a_stored_value_that_stops_the_setup_is_named(hass: HomeAssistant, world: World, options, path, why,
                                                            page, language, caplog):
    with pytest.raises(AssertionError):
        store(options, path)
        await world.install(options, at=AT, language=language)
    assert world.entry.state is ConfigEntryState.SETUP_ERROR
    issue = repairs(hass)["setup_failed"]
    assert path in issue.translation_placeholders["why"] and path in world.entry.reason
    assert len(errors(caplog, "the setup failed")) == 1                      # with its details, once
    assert (why in issue.translation_placeholders["why"]) is (language == "en")
    group = page.split("?")[0].split("/")[0]                                 # Configure opens, and its form settles it
    r = await _open(hass, world.entry, group)
    if group == "zones":
        r = await _go(hass, r, {"zone": "lawn", "action": "edit"})
        r = await _go(hass, r, shown_values(r))
    r = await _go(hass, r, shown_values(r))
    await _save(hass, r)
    await hass.async_block_till_done()
    assert world.entry.state is ConfigEntryState.LOADED and not repairs(hass)
