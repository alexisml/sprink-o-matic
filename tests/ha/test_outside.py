"""Someone else waters during the night, through Home Assistant (F-213). The rules and their whole nights are in
`core/test_outside.py`; here, that a real run reaches them, once, over a reload, and before the night's next step."""
import copy
import dataclasses
import datetime as dt

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.sprink_o_matic.core import force, guard
from custom_components.sprink_o_matic.core import state as S

from .harness import World, fire

AT = dt.datetime(2027, 1, 20, 23, 0)          # installed: the first night is the 21st, from 00:05
LAWN = "switch.valve_1"
VERGE = "switch.valve_2"


@pytest.mark.parametrize(("mode", "states_kept", "known"), [("live", True, 18), ("dry_run", True, 18),
                                                            ("live", False, 10)])
async def test_theirs_comes_off_what_is_owed(hass: HomeAssistant, world: World, options, mode, states_kept, known):
    """The lawn's valve is open from 00:02 to 00:20, and at 00:10 the entry reloads: all 18 minutes count. Or Home
    Assistant restarts: a known limit, only the 10 minutes since then do, as nothing says since when it was open."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    await (world.go_live() if mode == "live" else world.select("select.sprink_o_matic_mode", mode))
    await world.until(dt.time(0, 2))
    world.set(LAWN, "on")
    await world.until(dt.time(0, 10))
    owed = world.rt.state.night.owed_l["lawn"]
    assert world.rt.state.night.reason == "busy"
    await world.restart(states_kept=states_kept)
    await world.until(dt.time(0, 20))
    world.set(LAWN, "off")
    await world.minutes(1)
    theirs = world.rt.state.runs[-1]
    assert theirs.source == "manual" and theirs.minutes == pytest.approx(known, abs=0.1)
    assert world.rt.state.night.outside_l == {"lawn": theirs.litres}
    left = world.rt.state.night.owed_l["lawn"]
    assert world.log.count(f"Lawn: someone else watered about {theirs.litres:.0f} L, which doesn't count towards "
                           f"tonight's limit or the budget; about {left:.0f} L still owed there tonight") == 1
    await world.restart()                                                                 # kept, and not twice
    await world.until(dt.time(7, 30))
    night = world.rt.state.nights[-1]
    assert night.outside_l == {"lawn": theirs.litres} and night.short_l == {}
    assert owed - 75 <= night.delivered_l["lawn"] + theirs.litres <= owed + 1             # under a pass is dropped
    assert "by someone else" in hass.states.get("sensor.sprink_o_matic_last_night").state
    zones = world.attrs("sensor.sprink_o_matic_last_night")["zones"]
    assert zones["lawn"]["outside_l"] == round(theirs.litres)


@pytest.mark.parametrize("whose", ["theirs", "ours"])
async def test_a_step_before_the_booking_knows_of_the_run(hass: HomeAssistant, world: World, options, whose):
    """The valve closes 2 seconds before the minute's step, and is booked 5 after it closed: the night waits for
    theirs, and reads the tank without the water either drew."""
    await world.install(options, at=AT, tank_full=True)
    await world.go_live()
    await world.until(dt.time(0, 4) if whose == "theirs" else dt.time(0, 10))
    if whose == "theirs":
        world.set(LAWN, "on")
        await world.minutes(8)
    else:
        assert world.rt.state.night.watering.zone == "lawn"
    n = len(world.rt.state.runs)
    snaps = []
    read = world.rt._snapshot
    world.rt._snapshot = lambda state, now: snaps.append((read(state, now), state)) or snaps[-1][0]
    world.freezer.tick(dt.timedelta(seconds=28))
    world.set(LAWN, "off")
    await hass.async_block_till_done()
    world.freezer.tick(dt.timedelta(seconds=2))
    world.rt._minute(dt.datetime.now(dt.UTC))
    snap, state = snaps[-1]
    assert len(world.rt.state.runs) == n and snap.unbooked is (whose == "theirs")
    before, _ = S.night_water(state, world.rt.settings, snap.now)
    minutes = 8.5 if whose == "theirs" else 5
    assert before - snap.tank_available_l == pytest.approx(minutes * 25, abs=30)
    if whose == "theirs":
        assert world.rt.state.night.reason == "busy" and world.rt.state.night.watering is None
    world.freezer.tick(dt.timedelta(seconds=6))
    async_fire_time_changed(hass, dt.datetime.now(dt.UTC))
    await hass.async_block_till_done()
    assert len(world.rt.state.runs) == n + 1
    assert not read(world.rt.state, dt.datetime.now(dt.UTC)).unbooked


@pytest.mark.parametrize("mode", ["live", "dry_run"])
async def test_theirs_is_not_in_the_limit_nor_the_money(hass: HomeAssistant, world: World, options, mode):
    """Someone waters the verge, not due, before our first pass: the lawn still gets all of its part, and the sensors
    tell theirs from ours. Kept over a restart."""
    options["settings"] |= {"supply": {"type": "unlimited"}, "night": {"max_l": 2000}}
    await world.install(options, at=AT)
    await (world.go_live() if mode == "live" else world.select("select.sprink_o_matic_mode", mode))
    await world.until(dt.time(0, 2))
    world.set("switch.valve_2", "on")
    await world.until(dt.time(0, 52))
    owed = dict(world.rt.state.night.owed_l)
    world.set("switch.valve_2", "off")
    await world.minutes(1)
    theirs = world.rt.state.runs[-1].litres
    assert world.rt.state.night.owed_l["lawn"] == owed["lawn"]
    month = world.attrs("sensor.sprink_o_matic_month_cost")
    assert float(hass.states.get("sensor.sprink_o_matic_month_cost").state) == 0
    assert (month["irrigation_m3"], month["outside_m3"]) == (0, round(theirs / 1000, 3))
    await world.restart()
    await world.until(dt.time(7, 30))
    ours = sum(z["litres"] for z in world.attrs("sensor.sprink_o_matic_last_night")["zones"].values())
    assert owed["lawn"] - 75 <= world.zone("lawn")["litres"] and ours <= 2000 < ours + theirs
    said = hass.states.get("sensor.sprink_o_matic_last_night").state
    assert f"In all about {ours + theirs:.0f} L: about {ours:.0f} L ours " \
        f"and about {theirs:.0f} L by someone else" in said
    assert world.attrs("sensor.sprink_o_matic_month_cost")["irrigation_m3"] == pytest.approx(
        ours / 1000 if mode == "live" else 0, abs=0.01)


async def test_our_pass_that_another_valve_stops_is_still_ours(hass: HomeAssistant, world: World, options):
    """The night lets go of its pass, and the valve reports closed a minute later: the water is ours all the same,
    and paid."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("close",)})
    await world.until(dt.time(0, 10))
    assert world.rt.state.night.watering.zone == "lawn"
    world.set("switch.valve_2", "on")
    await world.minutes(1)
    assert world.rt.state.night.stopped == "another_valve" and world.rt.state.night.watering is None
    world.set(LAWN, "off")
    world.set("switch.valve_2", "off")
    await world.minutes(2)
    assert sorted((r.zone, r.source) for r in world.rt.state.runs) == [("lawn", "auto"), ("verge", "manual")]
    world.set(LAWN, "on")                                             # the owner's hand, once ours was seen closed
    await world.minutes(2)
    world.set(LAWN, "off")
    await world.minutes(1)
    assert (world.rt.state.runs[-1].zone, world.rt.state.runs[-1].source) == ("lawn", "manual")
    assert world.rt.money().irrigation_m3 == pytest.approx(0.15, abs=0.05)


@pytest.mark.parametrize("between", ["nothing", "reload", "restart"])
async def test_a_valve_that_reports_open_long_after_we_asked_is_still_ours(hass: HomeAssistant, world: World, options,
                                                                          between):
    """The night gave the pass up after 2 minutes, and the guard's hold ended with the pass's own time. A report 25
    minutes late is our open all the same: paid, said in the logbook, and not switched off (D-53). The next time the
    valve is turned on it is someone else's."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    world.late["lawn"] = dt.timedelta(minutes=25)
    await world.go_live({"lawn": ("close",)})
    await world.until(dt.time(0, 25))
    assert world.rt.state.night.stopped == "valve_did_not_open" and world.rt.state.ours == {}
    assert LAWN in world.rt.state.late
    if between != "nothing":
        await world.restart(states_kept=between == "reload")
    closes = [d for d in world.driven if d[0] == "Close"]
    await world.until(dt.time(0, 34))
    assert hass.states.get(LAWN).state == "on"
    assert sum("reported on" in x and x.startswith("Lawn") for x in world.log) == 1
    if between != "nothing":
        await world.restart()
    world.set(LAWN, "off")
    await world.minutes(2)
    run = world.rt.state.runs[-1]
    assert (run.zone, run.source) == ("lawn", "auto") and [d for d in world.driven if d[0] == "Close"] == closes
    assert world.rt.money().irrigation_m3 == pytest.approx(run.litres / 1000) and run.litres > 0
    assert world.rt.money().outside_m3 == 0 and world.rt.state.late == {}
    world.set(LAWN, "on")
    await world.minutes(3)
    world.set(LAWN, "off")
    await world.minutes(1)
    assert world.rt.state.runs[-1].source == "manual"


async def test_an_open_that_never_came_is_forgotten(hass: HomeAssistant, world: World, options):
    """Past the controller's run limit (15 min here) and a margin, the valve turning on is someone's hand."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("open",)})
    await world.until(dt.time(0, 34))
    assert LAWN in world.rt.state.late
    await world.minutes(4)
    assert world.rt.state.late == {}
    world.set(LAWN, "on")
    await world.minutes(3)
    world.set(LAWN, "off")
    await world.minutes(1)
    assert world.rt.state.runs[-1].source == "manual"


async def test_our_pass_stays_ours_when_the_valves_are_swapped_in_the_settings(hass: HomeAssistant, world: World,
                                                                              options):
    """The zones trade valves during our pass: the run is booked where the settings now say that valve waters, and it
    is still ours."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("close",), "verge": ("close",)})
    await world.until(dt.time(0, 10))
    assert world.rt.state.night.watering.zone == "lawn"
    changed = copy.deepcopy(dict(world.entry.options))
    zones = changed["entities"]["zones"]
    zones["lawn"]["valve"], zones["verge"]["valve"] = zones["verge"]["valve"], zones["lawn"]["valve"]
    hass.config_entries.async_update_entry(world.entry, options=changed)
    await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    await world.minutes(1)
    world.set(LAWN, "off")
    await world.minutes(1)
    assert [(r.zone, r.source) for r in world.rt.state.runs] == [("verge", "auto")]


async def test_a_pass_closed_by_hand_in_its_first_minute_leaves_nothing_of_ours(hass: HomeAssistant, world: World,
                                                                               options):
    """The valve reported on and off before the night's next look: once it has stayed closed, the next hand on it is
    theirs, and is left alone."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    await world.go_live()
    while hass.states.get(LAWN).state != "on":
        await world.minutes(1)
    world.set(LAWN, "off")
    world._timers.clear()
    await world.minutes(3)
    assert world.rt.state.ours == {}
    closes = len(world.driven)
    await world.water(LAWN, 4)
    await world.minutes(1)
    assert world.rt.state.late == {} and len(world.driven) == closes
    assert (world.rt.state.runs[-1].source, round(world.rt.state.runs[-1].minutes)) == ("manual", 4)


async def test_a_late_run_of_ours_counts_in_the_night_under_way(hass: HomeAssistant, world: World, options):
    """A forced night is asked for while the late valve runs: it waits, then gives the zone only the rest."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    world.late["lawn"] = dt.timedelta(minutes=25)
    await world.go_live({"lawn": ("close",)})
    await world.until(dt.time(0, 32))
    assert hass.states.get(LAWN).state == "on"
    await world.rt.async_force(force.Kind.FULL, force.When.NOW)
    await world.minutes(2)
    owed = world.rt.state.night.owed_l["lawn"]
    assert world.rt.state.night.reason == "busy"
    world.set(LAWN, "off")
    await world.minutes(1)
    run, night = world.rt.state.runs[-1], world.rt.state.night
    assert run.source == "auto" and night.delivered_l == {"lawn": pytest.approx(run.litres)}
    assert night.owed_l["lawn"] == pytest.approx(owed - run.litres) and night.outside_l == {}


@pytest.mark.parametrize(("limit", "minutes"), [("60", 60), ("1000", 120), ("unavailable", 15)])
async def test_how_long_an_open_stays_outstanding(hass: HomeAssistant, world: World, options, limit, minutes):
    """The controller's limit, no more than a block may last; without one, our own block maximum."""
    options["settings"]["waits"] = options["settings"].get("waits", {}) | {"block_max_min": 15}
    await world.install(options, at=AT, limit=limit)
    await world.go_live({"lawn": ("open",)})
    await world.until(dt.time(0, 6))
    ours = world.rt.state.ours["lawn"]
    assert ours.late_until - ours.opened == dt.timedelta(minutes=minutes) + guard.LATE_MARGIN


async def flicker(hass: HomeAssistant, world: World, valve: str, off_s: int = 2) -> None:
    """The valve reads off for a moment and on again, while it waters on."""
    for state, wait in (("off", off_s), ("on", 0)):
        world.set(valve, state)
        await hass.async_block_till_done()
        world.freezer.tick(dt.timedelta(seconds=wait))


async def in_our_first_pass(hass: HomeAssistant, world: World, options) -> None:
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    await world.go_live()
    while hass.states.get(LAWN).state != "on":
        await world.minutes(1)


@pytest.mark.parametrize("after_s", [1, 20, 58, 150])
async def test_a_pass_whose_valve_reads_off_for_a_moment_is_all_ours(hass: HomeAssistant, world: World, options,
                                                                     after_s):
    """At any moment of the pass, the night's own look at the valve (every minute) included."""
    await in_our_first_pass(hass, world, options)
    pass_ = world.rt.state.night.watering
    if after_s == 58:                                         # off while the night looks
        world.set(LAWN, "off")
        await world.minutes(1)
        world.set(LAWN, "on")
    else:
        await world.minutes(after_s // 60)
        world.freezer.tick(dt.timedelta(seconds=after_s % 60))
        await flicker(hass, world, LAWN)
    await world.until(dt.time(4, 0))
    runs, night = world.rt.state.runs, world.rt.state.nights[-1]
    assert {r.source for r in runs} == {"auto"} and world.rt.money().outside_m3 == 0
    assert night.stopped is None and night.outside_l == {} and night.short_l == {}
    first = [r for r in runs if r.zone == "lawn" and r.when < pass_.ends]
    assert sum(r.minutes for r in first) >= pass_.minutes - 1.1
    assert world.rt.state.ours == {}


@pytest.mark.parametrize("how", ["disabled", "mode_off", "removed"])
async def test_a_valve_that_flickered_is_never_left_open(hass: HomeAssistant, world: World, options, how):
    """Without the controller's own limit to help, and one Close refused."""
    await in_our_first_pass(hass, world, options)
    world._timers.clear()
    await flicker(hass, world, LAWN)
    if how == "mode_off":
        world.refuse = 1
        await world.select("select.sprink_o_matic_mode", "off")
    elif how == "disabled":
        await hass.config_entries.async_set_disabled_by(world.entry.entry_id, ConfigEntryDisabler.USER)
    else:
        await hass.config_entries.async_remove(world.entry.entry_id)
    await hass.async_block_till_done()
    await world.minutes(2)
    assert hass.states.get(LAWN).state == "off"


async def test_a_flicker_as_our_close_goes_out_leaves_no_valve_open(hass: HomeAssistant, world: World, options):
    """The mode goes Off, the valve reads off for a moment and on again: closed again, and all of it ours."""
    await in_our_first_pass(hass, world, options)
    await world.select("select.sprink_o_matic_mode", "off")
    world._timers.clear()
    await flicker(hass, world, LAWN, off_s=30)
    await world.minutes(1)
    assert hass.states.get(LAWN).state == "off"
    assert {r.source for r in world.rt.state.runs} == {"auto"}


async def test_a_late_valve_that_flickers_is_ours_to_its_end(hass: HomeAssistant, world: World, options):
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    world.late["lawn"] = dt.timedelta(minutes=25)
    await world.go_live({"lawn": ("close",)})
    await world.until(dt.time(0, 33))
    assert hass.states.get(LAWN).state == "on"
    await flicker(hass, world, LAWN)
    await world.minutes(5)
    world.set(LAWN, "off")
    await world.minutes(2)
    assert {r.source for r in world.rt.state.runs} == {"auto"} and world.rt.state.late == {}


@pytest.mark.parametrize("outstanding", [False, True])
async def test_a_valve_renamed_while_ours_stays_ours(hass: HomeAssistant, world: World, options, outstanding):
    registry = er.async_get(hass)
    registry.async_get_or_create("switch", "test", "v1", suggested_object_id="valve_1")
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    if outstanding:
        world.late["lawn"] = dt.timedelta(minutes=60)               # never, as far as this test goes
    await world.go_live()
    await world.until(dt.time(0, 25) if outstanding else dt.time(0, 8))
    held = world.rt.state.late if outstanding else {o.entity: o for o in world.rt.state.ours.values()}
    assert list(held) == [LAWN]
    registry.async_update_entity(LAWN, new_entity_id="switch.renamed")
    await hass.async_block_till_done()
    held = world.rt.state.late if outstanding else {o.entity: o for o in world.rt.state.ours.values()}
    assert list(held) == ["switch.renamed"]


async def test_two_opens_outstanding_at_once_are_both_ours(hass: HomeAssistant, world: World, options):
    """A night given up on one valve, a forced one on the other; then both valves turn on."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT, limit="120")
    await world.go_live({"lawn": ("open",), "verge": ("open",)})
    await world.until(dt.time(0, 28))
    assert set(world.rt.state.late) == {LAWN}
    world.rt.update(dataclasses.replace(world.rt.state, deficits={"lawn": 0.0, "verge": 12.0}))
    await world.rt.async_force(force.Kind.FULL, force.When.NOW)
    await world.until(dt.time(0, 58))
    assert set(world.rt.state.late) == {LAWN, VERGE} and world.rt.state.ours == {}
    world.set(LAWN, "on")
    await world.minutes(2)
    world.set(VERGE, "on")
    await world.minutes(3)
    world.set(LAWN, "off")
    await world.minutes(2)
    assert set(world.rt.state.late) == {VERGE}
    world.set(VERGE, "off")
    await world.minutes(2)
    assert [(r.zone, r.source, round(r.minutes)) for r in world.rt.state.runs] == [
        ("lawn", "auto", 5), ("verge", "auto", 5)]
    assert world.rt.state.late == {}


async def test_an_outstanding_open_of_a_removed_entity_is_forgotten_at_its_bound(hass: HomeAssistant, world: World,
                                                                               options):
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    world.late["lawn"] = dt.timedelta(minutes=25)
    await world.go_live({"lawn": ("close",)})
    await world.until(dt.time(0, 33))
    assert world.rt.state.late[LAWN].seen_on
    hass.states.async_remove(LAWN)
    await world.minutes(1)
    assert LAWN in world.rt.state.late
    await world.minutes(4)
    assert world.rt.state.late == {}


async def test_the_guard_does_not_wake_for_a_valve_the_night_tends(hass: HomeAssistant, world: World, options,
                                                                    monkeypatch):
    """Off for over a minute, before the night's second look: a timer due then would fire again without a pause."""
    await in_our_first_pass(hass, world, options)
    world._timers.clear()
    world.freezer.tick(dt.timedelta(seconds=35))                       # the night looks at :30
    await fire(hass)
    world.set(LAWN, "off")
    await hass.async_block_till_done()
    for s in (55, 10):
        world.freezer.tick(dt.timedelta(seconds=s))
        await fire(hass)
    assert world.rt.state.night.watering.off_since is not None
    calls, step = [], guard.step
    monkeypatch.setattr(guard, "step", lambda *a, **kw: calls.append(1) or step(*a, **kw))
    for _ in range(3):
        await fire(hass)
    assert calls == []


async def test_a_hand_within_a_minute_of_our_run_is_switched_off_and_told_why_once(hass: HomeAssistant, world: World,
                                                                                  options):
    await in_our_first_pass(hass, world, options)
    await world.select("select.sprink_o_matic_mode", "off")             # our run ends
    for _ in range(3):
        world.freezer.tick(dt.timedelta(seconds=20))
        world.set(LAWN, "on")
        await hass.async_block_till_done()
        assert hass.states.get(LAWN).state == "off"
    told = "Lawn: its valve turned on again within a minute of our run's end"
    assert sum(told in x for x in world.log) == 1
    assert [e["why"] for e in world.events if e["type"] == "valve_switched_off"] == ["left_on"]
    await world.minutes(2)                                               # a full minute off: theirs
    world.set(LAWN, "on")
    await world.minutes(3)
    assert hass.states.get(LAWN).state == "on"


async def test_a_stuck_valve_that_flickers_is_told_once_and_closed_each_time(hass: HomeAssistant, world: World,
                                                                               options):
    await in_our_first_pass(hass, world, options)
    world.disobeys = {"lawn": ("close",)}
    world._timers.clear()
    await world.select("select.sprink_o_matic_mode", "off")
    await world.minutes(4)
    for _ in range(4):
        closes = len(world.driven)
        await flicker(hass, world, LAWN)
        await world.minutes(4)
        assert len(world.driven) - closes == 5
    told = [e["text"] for e in world.events if e["type"] == "valve_switched_off"]
    assert len(told) == 2 and "no watering of ours" in told[0] and "within a minute" in told[1]
    assert all(world.log.count(x) == 1 for x in told)
