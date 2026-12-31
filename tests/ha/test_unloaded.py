"""An unloaded runtime does nothing more: no valve, no booking, nothing written over the state the next one reads.
What was under way when the entry unloads (a run about to be booked, a call to a valve, a night being begun, an
hour being read) ends before it is gone, or is dropped."""
import asyncio
import dataclasses
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntries, ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic import actuator, panel, runtime
from custom_components.sprink_o_matic.core import codec, warn
from custom_components.sprink_o_matic.core import night as night_mod
from custom_components.sprink_o_matic.core.messages import Message

from .harness import World, fire

AT = dt.datetime(2027, 1, 20, 23, 0)          # installed: the first night is the 21st, from 00:05
LAWN, VERGE = "switch.valve_1", "switch.valve_2"


async def seconds(world: World, n: int) -> None:
    world.freezer.tick(dt.timedelta(seconds=n))
    await fire(world.hass)


async def disable(world: World) -> None:
    await world.hass.config_entries.async_set_disabled_by(world.entry.entry_id, ConfigEntryDisabler.USER)
    await world.hass.async_block_till_done()


async def reload(world: World) -> None:
    assert await world.hass.config_entries.async_reload(world.entry.entry_id)
    await world.hass.async_block_till_done()


async def off(world: World) -> None:
    await world.select("select.sprink_o_matic_mode", "off")


async def two_short_passes(world: World, options: dict) -> None:
    """Live, the lawn's 4-minute pass just open; the verge's 4 minutes follow in the same block."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    await world.go_live()
    await world.until(dt.time(0, 5))
    rt = world.rt
    rt.state = dataclasses.replace(rt.state, night=dataclasses.replace(
        rt.state.night, order=("lawn", "verge"), owed_l={"lawn": 100.0, "verge": 100.0}))
    await world.minutes(1)
    assert rt.state.night.watering.zone == "lawn" and world.hass.states.get(LAWN).state == "on"


# ---- a run closed in the last 5 seconds ------------------------------------------------------------------------

@pytest.mark.parametrize("then", [reload, disable, off])
@pytest.mark.parametrize("when", ["pass", "gap"])
async def test_a_run_still_to_be_booked_starts_nothing(hass: HomeAssistant, world: World, options, then, when):
    """Someone waters the verge for some seconds, too short for F-211 to see, and within 5 s of its closing the
    entry is reloaded or disabled, or the mode goes Off. The run is booked once, and the runtime that is gone opens
    nothing."""
    await two_short_passes(world, options)
    if when == "gap":
        while not world.rt.state.night.gap_until:
            await seconds(world, 5)
    else:
        await seconds(world, 60 - dt_util.utcnow().second + runtime.clock.MINUTE_AT_SECOND + 2)
    world.set(VERGE, "on")
    await seconds(world, 8)
    world.set(VERGE, "off")
    await seconds(world, 1)
    old, n = world.rt, len(world.driven)
    assert not old.state.night.stopped and old._unbooked
    with patch.object(runtime.S, "book_outside", wraps=runtime.S.book_outside) as booked:
        await then(world)
        left = old.state
        await world.minutes(15)
    assert booked.call_count == 1
    opened = [z for k, z, _ in world.driven[n:] if k == "Open"]
    assert opened == (["verge"] if then is reload else [])
    assert hass.states.get(LAWN).state == hass.states.get(VERGE).state == "off"
    if then is not off:
        assert old.state is left                                        # nothing written by the one that is gone
    if then is disable:
        await hass.config_entries.async_set_disabled_by(world.entry.entry_id, None)
        await hass.async_block_till_done()
    theirs = [r for r in world.rt.state.runs if r.source == "manual"]
    assert [(r.zone, round(r.minutes * 60)) for r in theirs] == [("verge", 8)]


@pytest.mark.parametrize("waits_for", ["a Close", "an hour"])
async def test_runs_that_end_while_the_unload_waits_are_booked(hass: HomeAssistant, world: World, options, waits_for):
    """The reload waits for a slow call to a valve, or for the hourly balance; meanwhile our pass and someone else's
    run end. The next runtime isn't up yet, so the old one books both."""
    await two_short_passes(world, options)
    old, answer = world.rt, asyncio.Event()

    async def turn_off(_call) -> None:
        await answer.wait()

    if waits_for == "a Close":
        world.disobeys = {"lawn": ("close",)}                   # it reports closed below, not at once
        hass.services.async_register("switch", "turn_off", turn_off)
        old._drive(night_mod.Close("lawn", 1))
    else:
        await old._lock.acquire()
    world.set(VERGE, "on")
    world.freezer.tick(dt.timedelta(seconds=12))
    going = hass.async_create_task(hass.config_entries.async_reload(world.entry.entry_id))
    for _ in range(20):
        await asyncio.sleep(0)
    assert old._stopped and not old.closed
    world.set(VERGE, "off")
    world.set(LAWN, "off")
    if waits_for == "a Close":
        answer.set()
    else:
        old._lock.release()
    assert await asyncio.wait_for(going, 5)
    state = world.rt.state
    assert world.rt is not old and state.night.outside_l == {"verge": pytest.approx(5)}
    assert [(r.zone, r.source, round(r.minutes * 60)) for r in state.runs] == [
        ("verge", "manual", 12), ("lawn", "auto", 42)]                       # open 30 s before
    await world.minutes(1)
    assert len(world.rt.state.runs) == 2


# ---- a call to a valve under way ---------------------------------------------------------------------------------

@pytest.mark.parametrize("answers", [True, False])
async def test_an_open_under_way_never_ends_with_the_valve_on(hass: HomeAssistant, world: World, options, answers):
    """The run-time number answers late, and the entry is disabled meanwhile: the open is waited for and the valve
    then closed, or, when the number never answers, the valve isn't opened."""
    options["settings"]["supply"] = {"type": "unlimited"}
    options["entities"]["zones"]["lawn"]["run_time"] = "number.run_time_1"
    await world.install(options, at=AT)
    world.set("number.run_time_1", "15")
    await world.go_live()
    asked, answer = asyncio.Event(), asyncio.Event()

    async def set_value(_call) -> None:
        asked.set()
        await answer.wait()

    hass.services.async_register("number", "set_value", set_value)
    await world.until(dt.time(0, 5))
    world.freezer.tick(dt.timedelta(minutes=1))
    world.report()
    world.rt._minute(dt_util.utcnow())
    await asyncio.wait_for(asked.wait(), 5)
    going = hass.async_create_task(hass.config_entries.async_set_disabled_by(
        world.entry.entry_id, ConfigEntryDisabler.USER))
    for _ in range(5):
        await asyncio.sleep(0)
    if answers:
        answer.set()
    else:
        world.freezer.tick(dt.timedelta(seconds=runtime.STOP_WAIT_S + 1))
    await asyncio.wait_for(going, 5)
    answer.set()
    await hass.async_block_till_done()
    assert [k for k, _, _ in world.driven] == (["Open", "Close"] if answers else ["Close"])
    assert hass.states.get(LAWN).state == "off"


# ---- a night being begun, an hour being read, a warning ------------------------------------------------------------

async def test_a_night_being_begun_is_dropped(hass: HomeAssistant, world: World, options):
    """The forecast answers after the unload: no night on the old state, nothing said; the next runtime begins it."""
    hass.states.async_set("weather.home", "sunny")        # nothing a night reads is missing: it begins at once (D-91)
    await world.install(options, at=AT)
    await world.until(dt.time(0, 4))
    old, outlook = world.rt, asyncio.Event()
    real = old.async_outlook

    async def late(*a):
        await outlook.wait()
        return await real(*a)

    old.async_outlook = late
    world.freezer.tick(dt.timedelta(minutes=1))
    old._window_opens(dt_util.utcnow())
    for _ in range(5):
        await asyncio.sleep(0)
    assert old._beginning
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    left, said = old.state, len(world.log)
    outlook.set()
    await hass.async_block_till_done()
    assert old.state is left and len(world.log) == said and old._beginning is None
    assert await hass.config_entries.async_setup(world.entry.entry_id)
    await world.minutes(2)
    assert world.rt.state.night.night == dt.date(2027, 1, 21)


async def test_a_press_waiting_for_its_forecast_is_refused(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    old, outlook = world.rt, asyncio.Event()

    async def late(*_a):
        await outlook.wait()

    old.async_outlook = late
    press = hass.async_create_task(old.async_force(runtime.force_mod.Kind.FORCE, runtime.force_mod.When.NOW))
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    left = old.state
    outlook.set()
    with pytest.raises(ServiceValidationError, match="No loaded|not loaded|loaded"):
        await press
    assert old.state is left


async def test_an_hour_being_read_ends_before_the_state_is_saved(hass: HomeAssistant, world: World, options,
                                                                 hass_storage):
    await world.install(options, at=AT)
    old, rows = world.rt, asyncio.Event()
    real = old._hours

    async def late(*a):
        await rows.wait()
        return await real(*a)

    old._hours = late
    before = old.state.last_hour
    world.freezer.tick(dt.timedelta(hours=1))
    hour = hass.async_create_task(old.async_hourly())
    going = hass.async_create_task(hass.config_entries.async_unload(world.entry.entry_id))
    for _ in range(20):
        await asyncio.sleep(0)
    rows.set()
    await asyncio.gather(hour, going)
    assert old.state.last_hour > before
    assert hass_storage[old.store.key]["data"] == codec.dump(old.state)


async def test_nothing_is_changed_or_driven_after_the_unload(hass: HomeAssistant, world: World, options):
    """Every way in, called as a late callback would, a minute before the next window: the lawn's valve is still on
    and its night is over, so a live runtime would close it, say so, raise its repairs and set its timers."""
    await two_short_passes(world, options)
    old = world.rt
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    await hass.async_block_till_done()
    night = old.state.night
    old.state = left = dataclasses.replace(old.state, night=dataclasses.replace(
        night, phase=night_mod.Phase.DONE, watering=None))
    old._active = {"x": warn.Warn("budget_gone", {})}
    n, said, saves, read = len(world.driven), len(world.log), [], []
    old.store.async_save = lambda data: saves.append(data) or asyncio.sleep(0)
    old.store.async_delay_save = lambda *a: saves.append(a)
    old._apply_hours = lambda: read.append(1) or asyncio.sleep(0)
    old._guard_due(dt_util.utcnow())
    world.freezer.move_to(dt.datetime(2027, 1, 22, 0, 4, 10, tzinfo=world.tz))
    now = dt_util.utcnow()
    for call in (old._minute, old._gap_end, old._guard_due, old._new_day, old._window_opens):
        call(now)
    old.check_repairs()
    old.apply_night(night, [night_mod.Open("verge", 2, 5, False), night_mod.Log(Message("restart.live"))])
    old.set(mode=runtime.Mode.OFF)
    assert old.dismiss("budget_gone") is False
    await old.async_hourly()
    await old.async_refresh_plan()
    assert await actuator.async_do(old, night_mod.Open("verge", 2, 5, False)) is False
    await hass.async_block_till_done()
    assert len(world.driven) == n and len(world.log) == said and saves == read == [] and old.state is left
    assert not (old._gap_unsub or old._guard_unsub or old._open_unsub or old._daily)
    assert not [i for d, i in ir.async_get(hass).issues if d == runtime.const.DOMAIN]


@pytest.mark.parametrize("where", [(runtime.Runtime, "async_refresh_force"), (panel, "async_register"),
                                   (ConfigEntries, "async_forward_entry_setups")], ids=lambda w: w[1])
async def test_a_setup_that_fails_leaves_nothing_running_and_can_be_tried_again(hass: HomeAssistant, world: World,
                                                                                options, where):
    """In Live, with a pass under way: whichever step fails, nothing is driven until a setup succeeds."""
    await two_short_passes(world, options)
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    made, start, n = [], runtime.Runtime.async_start, len(world.driven)

    async def started(self):
        made.append(self)
        await start(self)

    with patch.object(runtime.Runtime, "async_start", started), patch.object(*where, side_effect=RuntimeError), \
            patch.object(panel, "async_unregister", wraps=panel.async_unregister) as page_gone:
        assert not await hass.config_entries.async_setup(world.entry.entry_id)
    assert world.entry.state is ConfigEntryState.SETUP_ERROR and len(made) == 1
    assert page_gone.called
    await world.minutes(2)
    failed = made[0]
    assert failed.closed and not (failed._unsub or failed._daily) and len(world.driven) == n
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    await world.minutes(15)
    assert world.entry.state is ConfigEntryState.LOADED
    assert [z for k, z, _ in world.driven[n:] if k == "Open"] == ["verge"]             # the night goes on, once
