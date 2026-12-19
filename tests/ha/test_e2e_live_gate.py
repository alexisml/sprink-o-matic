"""End to end, Live, after the gate (L1–L4): a valve we opened is closed whatever happens to the night or the
entry; the messages say what really happened; what the suite didn't notice before (the state saved, the
pass-end wake)."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic.core import codec, guard
from custom_components.sprink_o_matic.core import night as night_mod

from .harness import World
from .test_e2e_live import AT, NIGHT_OVER, running, with_message

MODE = "select.sprink_o_matic_mode"


def asked(world: World) -> list[tuple[str, str]]:
    return [(k, z) for k, z, _ in world.driven]


def ended(world: World) -> dict:
    return [e for e in world.events if e["type"] == "night_ended"][-1]


# ---- L1: leaving Live during a pass ---------------------------------------------------------------------

@pytest.mark.parametrize("to", ["dry_run", "off"])
@pytest.mark.parametrize("timed", [False, True])
async def test_leaving_live_during_a_pass_closes_our_valve_and_says_so(hass: HomeAssistant, world: World,
                                                                       options, sent, to, timed):
    """F-054: the night is cut while still in Live, so our valve is switched off; the night's end is a Live
    one (its events say so) and the safety message says why (C-81)."""
    if timed:
        options["entities"]["zones"]["lawn"]["run_time"] = "number.run_time_1"
    await world.install(with_message(options), at=AT)
    if timed:
        world.set("number.run_time_1", "15")
    await world.go_live()
    await running(world)
    await world.select(MODE, to)
    await world.minutes(1)
    assert asked(world) == [("Open", "lawn"), ("Close", "lawn")]
    assert hass.states.get("switch.valve_1").state == "off"
    assert world.rt.state.night.stopped == "mode_changed"
    end = ended(world)
    assert end["mode"] == "live" and end["stopped"] == "mode_changed"
    assert [m["message"] for m in sent] == ["Tonight's watering stopped: the mode changed."]
    await world.until(NIGHT_OVER)
    assert asked(world) == [("Open", "lawn"), ("Close", "lawn")] and world.rt.state.ours == {}


async def test_a_close_of_our_valve_passes_the_gate_in_any_mode_and_nothing_else_does(
        hass: HomeAssistant, world: World, options):
    from custom_components.sprink_o_matic import actuator

    await world.install(options, at=AT)
    rt = world.rt
    assert await actuator.async_do(rt, night_mod.Close("lawn", 1)) is False          # not ours: refused
    rt.state = dataclasses.replace(rt.state, ours=guard.opened({}, "lawn", 1, dt_util.utcnow(), minutes=5))
    for mode in ("dry_run", "off"):
        await world.select(MODE, mode)
        assert await actuator.async_do(rt, night_mod.Close("lawn", 1)) is True
        assert await actuator.async_do(rt, night_mod.Open("lawn", 1, 5, False)) is False
    assert [c for c in world.calls if c[0] == "switch"] == [("switch", "turn_off")] * 2


# ---- L2: a stopped night, an entry gone ---------------------------------------------------------------

async def test_disabling_the_entry_mid_pass_closes_our_valve(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    await hass.config_entries.async_set_disabled_by(world.entry.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert asked(world)[-1] == ("Close", "lawn") and hass.states.get("switch.valve_1").state == "off"


async def test_removing_the_entry_mid_pass_closes_our_valve(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    await hass.config_entries.async_remove(world.entry.entry_id)
    await hass.async_block_till_done()
    assert asked(world)[-1] == ("Close", "lawn") and hass.states.get("switch.valve_1").state == "off"


async def test_a_reload_mid_pass_leaves_the_pass_to_the_night(hass: HomeAssistant, world: World, options):
    """An options save or a reload is not a stop: nothing is closed, the night goes on."""
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    assert asked(world) == [("Open", "lawn")] and hass.states.get("switch.valve_1").state == "on"
    await world.until(NIGHT_OVER)
    assert not world.rt.state.nights[-1].stopped or world.rt.state.nights[-1].stopped in (
        "no_time", "window_closed")


async def test_a_controller_back_with_our_valve_running_gets_it_closed(hass: HomeAssistant, world: World,
                                                                       options):
    """Unreachable mid-pass: the valve reads unavailable and nothing reaches it; the night stops. When the
    controller is back with the valve still on, it is switched off (C-88 was wrong)."""
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    world.disobeys = {"lawn": ("close",)}                 # unreachable: nothing reaches the valve
    world._timers.clear()                                 # and its run time never came: it runs on
    world.set("binary_sensor.online", "off")
    world.set("switch.valve_1", "unavailable")
    await world.minutes(night_mod.UNREACHABLE_WAIT_MIN + 5)
    assert world.rt.state.night.stopped in ("device_unreachable", "valve_did_not_close")
    back = len(world.driven)
    world.disobeys = {}
    world.set("binary_sensor.online", "on")
    world.set("switch.valve_1", "on")
    await world.minutes(1)
    assert asked(world)[back:][:1] == [("Close", "lawn")]
    assert hass.states.get("switch.valve_1").state == "off" and world.rt.state.ours == {}


async def test_a_valve_that_opens_after_the_night_gave_up_on_it_is_closed(hass: HomeAssistant, world: World,
                                                                          options):
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("open",)})
    await world.until(dt.time(0, 5))
    await world.minutes(night_mod.OPEN_TIMEOUT // dt.timedelta(minutes=1) + 2)
    assert world.rt.state.night.stopped == "valve_did_not_open"
    await world.minutes(5)                                    # inside its pass's time (12 min + 2 + 2)
    world.set("switch.valve_1", "on")                         # it opens at last
    await hass.async_block_till_done()
    assert asked(world)[-1] == ("Close", "lawn")              # at once, on its report, not at the next minute
    assert hass.states.get("switch.valve_1").state == "off"
    await world.minutes(1)


async def test_a_valve_of_ours_that_will_not_close_is_left_with_an_alert_and_a_message(
        hass: HomeAssistant, world: World, options, sent):
    await world.install(with_message(options), at=AT)
    await world.go_live({"lawn": ("open", "close")})
    await world.until(dt.time(0, 5))
    await world.minutes(night_mod.OPEN_TIMEOUT // dt.timedelta(minutes=1) + 2)
    world.set("switch.valve_1", "on")                         # opens late, and ignores every switch-off
    await world.minutes(5)
    closes = [t for k, z, t in world.driven if k == "Close"]
    assert len(closes) == 1 + 5                               # the night's at its stop, then the guard's five
    alert = hass.states.get("binary_sensor.sprink_o_matic_alert")
    assert alert.state == "on" and "still on after 2 minutes" in alert.attributes["text"]
    assert any("still on after 2 minutes" in m["message"] for m in sent)


# ---- L3, L4: what the messages say ------------------------------------------------------------------------

async def test_dry_run_to_live_mid_window_sends_nothing_for_the_dry_night(hass: HomeAssistant, world: World,
                                                                          options, sent):
    await world.install(with_message(options), at=AT)
    await world.until(dt.time(0, 10))
    assert world.rt.state.night.dry_run and world.rt.state.night.phase is not night_mod.Phase.DONE
    await world.select(MODE, "live")
    await world.minutes(3)
    end = ended(world)
    assert end["mode"] == "dry_run" and end["stopped"] == "mode_changed"
    assert sent == []


async def test_the_restart_message_waits_for_home_assistant_to_have_started(hass: HomeAssistant, world: World,
                                                                            options):
    """L4: at a real start the notify action may load after Sprink-O-Matic: the message goes once Home
    Assistant has started. A reload is no restart: no message."""
    got: list[dict] = []

    async def handle(call: ServiceCall) -> None:
        got.append(dict(call.data))

    await world.install(with_message(options), at=AT)
    await world.go_live()
    await world.restart(before_started=lambda: hass.services.async_register("notify", "sprinklers_test", handle))
    assert [m["message"] for m in got] == [
        "Sprink-O-Matic restarted in Live mode: tonight's watering will run as planned."]
    await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    assert len(got) == 1 and [e["type"] for e in world.events].count("live_restart") == 1


# ---- what the suite didn't notice ----------------------------------------------------------------------

async def test_a_pass_is_saved_as_it_starts(hass: HomeAssistant, world: World, options):
    """Home Assistant could die mid-pass: what runs, and the valve that is ours, are already in the store."""
    await world.install(options, at=AT)
    await world.go_live()
    w = await running(world)
    saved = await world.rt.store.async_load()
    assert saved["night"]["watering"]["zone"] == "lawn" and saved["night"]["watering"]["start"] == w.start.isoformat()
    assert saved["ours"]["lawn"]["valve"] == 1


async def test_without_a_run_time_number_our_valve_is_closed_at_the_pass_s_end_not_the_next_minute(
        hass: HomeAssistant, world: World, options):
    """The pass-end wake: the close comes at the pass's end (the harness's clock moves in 30 s steps)."""
    await world.install(options, at=AT)
    await world.go_live()
    w = await running(world)
    await world.until(w.ends.astimezone(world.tz) + dt.timedelta(minutes=2))
    (first, *_) = [t for k, z, t in world.driven if k == "Close" and z == "lawn"]
    assert dt.timedelta(seconds=-1) <= first - w.ends < dt.timedelta(seconds=30)


# ---- the forms -----------------------------------------------------------------------------------------------

async def test_the_forms_refuse_a_run_time_not_in_minutes_and_a_safety_message_that_isn_t_a_message(
        hass: HomeAssistant, options):
    from homeassistant import config_entries

    from custom_components.sprink_o_matic.const import DOMAIN

    from .conftest import ENTITIES
    hass.states.async_set("number.run_secs", "900", {"unit_of_measurement": "s"})
    hass.states.async_set("number.run_mins", "15", {"unit_of_measurement": "min"})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "settings"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": options["settings"]})
    flat = {k: v for k, v in ENTITIES.items() if k != "zones"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], flat | {"notify_action": "switch.turn_on"})
    assert r["errors"] == {"notify_action": "not_a_notify_action"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], flat)
    lawn = ENTITIES["zones"]["lawn"]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], lawn | {"run_time": "number.run_secs"})
    assert r["step_id"] == "zone" and r["errors"] == {"run_time": "run_time_unit"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], lawn | {"run_time": "number.run_mins"})
    assert r["errors"] == {}


async def test_a_run_time_number_changed_to_another_unit_keeps_the_valve_shut(hass: HomeAssistant, world: World,
                                                                             options):
    """C-80: a number in seconds would close the valve 60 times early; the actuator doesn't open it."""
    options["entities"]["zones"]["lawn"]["run_time"] = "number.run_time_1"
    await world.install(options, at=AT)
    world.set("number.run_time_1", "15")
    await world.go_live()
    hass.states.async_set("number.run_time_1", "900", {"unit_of_measurement": "s"})
    await world.until(dt.time(0, 10))
    assert ("Open", "lawn") not in asked(world) and hass.states.get("switch.valve_1").state == "off"
    assert world.rt.state.night.stopped == "valve_did_not_open"


async def test_in_live_a_zone_without_a_run_time_number_raises_a_repair(hass: HomeAssistant, world: World,
                                                                        options):
    """C-90: only Home Assistant closes such a valve; said loudly while in Live, gone outside it."""
    from homeassistant.helpers import issue_registry as ir

    options["entities"]["zones"]["lawn"]["run_time"] = "number.run_time_1"
    await world.install(options, at=AT)
    world.set("number.run_time_1", "15")

    def issues() -> set[str]:
        return {i for d, i in ir.async_get(hass).issues if d == "sprink_o_matic" and "no_run_time" in i}

    assert issues() == set()
    await world.go_live()
    await hass.async_block_till_done()
    assert issues() == {f"{world.entry.entry_id}_no_run_time_switch.valve_2"}
    await world.select(MODE, "dry_run")
    await hass.async_block_till_done()
    assert issues() == set()


@pytest.mark.parametrize("mode", ["live", "dry_run", "off"])
async def test_the_owner_s_own_watering_is_never_switched_off(hass: HomeAssistant, world: World, options, mode):
    """G1, D-53: we switch off only a valve we opened. An Open that didn't take is ours only until its pass
    could have ended; the owner turning that valve on by hand later, in any mode, is left alone. So is a
    valve of ours already seen closed, turned on again by hand."""
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("open",)})                  # the lawn ignores our Open
    await world.until(dt.time(0, 5))
    await world.minutes(night_mod.OPEN_TIMEOUT // dt.timedelta(minutes=1) + 2)
    assert world.rt.state.night.stopped == "valve_did_not_open"
    await world.minutes(20)                                   # past 2 + 12 + 2 minutes
    world.disobeys = {}
    if mode != "live":
        await world.select(MODE, mode)
    before = len(world.driven)
    world.set("switch.valve_1", "on")                         # the owner waters the lawn by hand
    await world.minutes(10)
    assert world.driven[before:] == [] and hass.states.get("switch.valve_1").state == "on"
    assert world.rt.state.ours == {}
    world.set("switch.valve_1", "off")
    await world.minutes(1)


@pytest.mark.parametrize("mode", ["live", "dry_run", "off"])
async def test_a_valve_of_ours_seen_closed_and_opened_by_hand_is_left_alone(hass: HomeAssistant, world: World,
                                                                          options, mode):
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    await world.until(NIGHT_OVER)
    assert world.rt.state.ours == {}
    if mode != "live":
        await world.select(MODE, mode)
    before = len(world.driven)
    world.set("switch.valve_1", "on")
    await world.minutes(10)
    assert world.driven[before:] == [] and hass.states.get("switch.valve_1").state == "on"
    world.set("switch.valve_1", "off")
    await world.minutes(1)


@pytest.mark.parametrize("change", ["other_valve", "zone_removed"])
async def test_ours_is_closed_by_the_valve_we_opened_after_the_zone_changes(hass: HomeAssistant, world: World,
                                                                           options, change):
    """A zone given another valve, or removed, while ours runs on: ours is closed, the new one never touched."""
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    world.disobeys = {"lawn": ("close",)}
    world._timers.clear()
    world.set("binary_sensor.online", "off")
    world.set("switch.valve_1", "unavailable")
    await world.minutes(night_mod.UNREACHABLE_WAIT_MIN + 3)
    zones = {**world.entry.options["entities"]["zones"]}
    settings = world.entry.options["settings"]
    if change == "other_valve":
        zones["lawn"] = {**zones["lawn"], "valve": "switch.valve_9"}
    else:
        del zones["lawn"]
        settings = {**settings, "zones": [{**z, "share": 1.0, "share_extreme": 1.0, "watch_extreme": True}
                                          for z in settings["zones"] if z["key"] != "lawn"]}
    world.set("switch.valve_9", "off")
    hass.config_entries.async_update_entry(world.entry, options={
        **world.entry.options, "settings": settings, "entities": {**world.entry.options["entities"], "zones": zones}})
    await hass.config_entries.async_reload(world.entry.entry_id)     # as an options save does
    await hass.async_block_till_done()
    assert world.rt.entities["zones"].get("lawn", {}).get("valve") in (None, "switch.valve_9")
    world.disobeys = {}
    world.set("binary_sensor.online", "on")
    world.set("switch.valve_1", "on")
    await world.minutes(2)
    assert hass.states.get("switch.valve_1").state == "off" and ("Close", "switch.valve_1") in asked(world)
    assert "switch.valve_9" not in [z for _, z in asked(world)] and world.rt.state.ours == {}


async def test_a_switch_off_by_the_guard_is_never_silent(hass: HomeAssistant, world: World, options):
    """Inside the hold after a switch-on that didn't take (2 min + the pass + 2 min), a valve turned on, by
    hand too, is switched off: the event says so, with why, and the logbook says until when."""
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("open",)})
    await world.until(dt.time(0, 5))
    await world.minutes(night_mod.OPEN_TIMEOUT // dt.timedelta(minutes=1) + 2)
    world.disobeys = {}
    until = world.rt.state.ours["lawn"].until
    world.set("switch.valve_1", "on")                         # by hand, inside the hold
    await hass.async_block_till_done()
    (ev,) = [e for e in world.events if e["type"] == "valve_switched_off"]
    assert (ev["zone"], ev["why"], ev["mode"]) == ("lawn", "late_open", "live")
    assert ev["until"] == until.isoformat()
    assert "Lawn" in ev["text"] and "by hand too" in ev["text"]
    assert any("by hand too" in line for line in world.log)
    await world.minutes(3)
    assert [e["type"] for e in world.events].count("valve_switched_off") == 1     # once, not per retry


async def test_a_valve_of_ours_left_on_after_a_stop_is_switched_off_with_an_event(hass: HomeAssistant,
                                                                                  world: World, options):
    await world.install(options, at=AT)
    await world.go_live()
    await running(world)
    world.disobeys = {"lawn": ("close",)}
    world._timers.clear()
    world.set("binary_sensor.online", "off")
    world.set("switch.valve_1", "unavailable")
    await world.minutes(night_mod.UNREACHABLE_WAIT_MIN + 3)
    world.disobeys = {}
    world.set("binary_sensor.online", "on")
    world.set("switch.valve_1", "on")
    await hass.async_block_till_done()
    (ev,) = [e for e in world.events if e["type"] == "valve_switched_off"]
    assert (ev["zone"], ev["why"]) == ("lawn", "left_on")
    await world.minutes(1)


async def test_a_store_from_before_the_hold_lets_a_never_opened_valve_go_at_start(hass: HomeAssistant,
                                                                                  world: World, options):
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("open",)})
    await world.until(dt.time(0, 5))
    await world.minutes(night_mod.OPEN_TIMEOUT // dt.timedelta(minutes=1) + 2)
    rt = world.rt
    rt.state = dataclasses.replace(rt.state, ours={"lawn": dataclasses.replace(rt.state.ours["lawn"], until=None)})
    await rt.store.async_save(codec.dump(rt.state))
    await world.restart()
    assert world.rt.state.ours == {}
    world.disobeys = {}
    before = len(world.driven)
    world.set("switch.valve_1", "on")
    await world.minutes(2)
    assert world.driven[before:] == []
    world.set("switch.valve_1", "off")
    await world.minutes(1)
