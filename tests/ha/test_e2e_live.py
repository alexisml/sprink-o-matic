"""End to end, Live (F-082, F-210–F-212, D-51–D-54): every safety path through the integration's own valve
driver and the fake controller (tests/ha/harness.py), the events on the bus, the built-in safety message,
the gate that stays shut outside Live, and the shipped blueprint."""
import datetime as dt
import pathlib
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.setup import async_setup_component

from custom_components.sprink_o_matic import actuator, const, notifier
from custom_components.sprink_o_matic.core import events as events_mod
from custom_components.sprink_o_matic.core import night as night_mod

from .harness import World

AT = dt.datetime(2027, 1, 20, 23, 0)          # installed: the first night is the 21st, from 00:05
NIGHT_OVER = dt.time(7, 30)
BLUEPRINT = pathlib.Path(__file__).parents[2] / "blueprints" / "automation" / "sprink_o_matic" / "messages.yaml"


def with_message(options: dict) -> dict:
    options["entities"]["notify"] = {"action": "notify.sprinklers_test", "data": {"title": "Sprinklers"}}
    return options


async def running(world: World, zone: str = "lawn") -> night_mod.Watering:
    """Until our pass of `zone` runs, its valve open."""
    await world.until(dt.time(0, 5))
    for _ in range(30):
        await world.minutes(1)
        w = world.rt.state.night.watering
        if w and w.zone == zone and w.seen_open:
            return w
    raise AssertionError(f"no {zone} pass")


def valve_calls(world: World) -> list:
    return [c for c in world.calls if c[0] in ("switch", "number")]


# ---- the events (D-51) -------------------------------------------------------------------------------------

async def test_a_live_night_announces_each_step_and_sends_no_safety_message(hass: HomeAssistant, world: World,
                                                                            options, sent):
    """The contract: one event type, its `type` and data, the mode and the sentence. A normal night sends
    no safety message (D-52); its passes are booked as our own ("auto")."""
    await world.install(with_message(options), at=AT)
    await world.go_live()
    await world.until(NIGHT_OVER)
    evs = [e for e in world.events if e["type"] != "alert_off" and e["type"] != "alert_on"]
    types = [e["type"] for e in evs]
    assert types[0] == "night_started" and types[-1] == "night_ended" and "pass_started" in types
    assert types.count("pass_started") == types.count("pass_ended") >= 1
    assert set(types) <= set(events_mod.TYPES)
    assert all(e["mode"] == "live" and isinstance(e["text"], str) and e["text"] for e in world.events)
    start = next(e for e in evs if e["type"] == "pass_started")
    assert set(start) == {"type", "zone", "valve", "minutes", "start", "end", "dry_run", "night", "mode", "text"}
    assert start["zone"] == "lawn" and start["dry_run"] is False and "Lawn" in start["text"]
    assert dt.datetime.fromisoformat(start["end"]) > dt.datetime.fromisoformat(start["start"])
    end = evs[-1]
    assert end["normal"] is True and end["delivered_l"]["lawn"] > 0
    assert sent == []
    assert {r.source for r in world.rt.state.runs if r.zone == "lawn"} == {"auto"}
    assert world.run_time == {}                       # no run-time number set: none is touched


async def test_a_dry_run_night_announces_too_but_nothing_is_sent_or_moved(hass: HomeAssistant, world: World,
                                                                          options, sent):
    """The gate (F-082): in Dry run the events still fire (mode dry_run), with an alert on and a message set;
    no valve, number or notify action is called."""
    await world.install(with_message(options), at=AT)
    await world.until(dt.time(0, 10))
    world.set("binary_sensor.stuck", "on")                                       # an alert, and a stop
    await world.until(NIGHT_OVER)
    types = [e["type"] for e in world.events]
    assert "night_started" in types and "alert_on" in types
    assert all(e["mode"] == "dry_run" for e in world.events)
    assert valve_calls(world) == [] and sent == [] and world.driven == []


async def test_off_sends_and_moves_nothing(hass: HomeAssistant, world: World, options, sent):
    await world.install(with_message(options), at=AT, mode="off")
    world.set("binary_sensor.stuck", "on")
    await world.until(NIGHT_OVER)
    assert valve_calls(world) == [] and sent == [] and world.driven == []


# ---- the safety paths -------------------------------------------------------------------------------------

@pytest.mark.parametrize("entity, state, stopped, says, wait, closes", [
    ("binary_sensor.stuck", "on", "valve_stuck", "didn't close", 2, True),
    ("binary_sensor.online", "off", "device_unreachable", "reach", night_mod.UNREACHABLE_WAIT_MIN + 2, True),
])
async def test_a_controller_fault_mid_pass_stops_the_night_and_says_so_once(
        hass: HomeAssistant, world: World, options, sent, entity, state, stopped, says, wait, closes):
    """F-052: a fault while the lawn waters: the night stops (the controller unreachable: after its wait),
    asks the valve to close, opens nothing more; one safety message, though the alert says the same (D-52)."""
    await world.install(with_message(options), at=AT)
    await world.go_live()
    await running(world)
    world.set(entity, state)
    await world.minutes(wait)
    n = world.rt.state.night
    assert n.phase is night_mod.Phase.DONE and n.stopped == stopped
    assert (("Close", "lawn") in [(k, z) for k, z, _ in world.driven]) is closes
    assert hass.states.get("switch.valve_1").state == "off"
    await world.until(NIGHT_OVER)
    assert [(k, z) for k, z, _ in world.driven].count(("Open", "lawn")) == 1
    assert [k for k, _, _ in world.driven].count("Open") == 1
    assert len(sent) == 1 and sent[0]["title"] == "Sprinklers" and "stopped" in sent[0]["message"]
    assert says in sent[0]["message"]
    end = next(e for e in world.events if e["type"] == "night_ended")
    assert end["stopped"] == stopped and end["normal"] is False


async def test_a_valve_that_never_opens_says_so(hass: HomeAssistant, world: World, options, sent):
    """F-051 (the path itself: test_e2e_risks.py): one safety message, 'the valve didn't open'."""
    await world.install(with_message(options), at=AT)
    await world.go_live({"lawn": ("open",)})
    await world.until(dt.time(0, 5))
    await world.minutes(night_mod.OPEN_TIMEOUT // dt.timedelta(minutes=1) + 2)
    assert world.rt.state.night.stopped == "valve_did_not_open"
    await world.until(NIGHT_OVER)
    assert [m["message"] for m in sent] == ["Tonight's watering stopped: the valve didn't open."]


async def test_a_valve_that_never_closes_is_asked_for_two_minutes_then_the_night_stops(
        hass: HomeAssistant, world: World, options, sent):
    """D-54 (Q-66): no run-time number, so the night itself closes the valve at the pass's end; it stays
    open: asked again every 30 seconds for 2 minutes, then the night stops, opens nothing more, raises the
    alert and says 'the valve did not report closed'."""
    await world.install(with_message(options), at=AT)
    await world.go_live({"lawn": ("close",)})
    w = await running(world)
    await world.until(w.ends.astimezone(world.tz) + dt.timedelta(minutes=4))
    closes = [t for k, z, t in world.driven if k == "Close" and z == "lawn"]
    assert len(closes) == 5 and closes[0] >= w.ends - dt.timedelta(seconds=1)       # the clock: whole seconds
    assert abs(closes[-1] - closes[0] - night_mod.CLOSE_RETRY_FOR) <= dt.timedelta(seconds=1)
    assert world.rt.state.night.stopped == "valve_did_not_close"
    alert = hass.states.get("binary_sensor.sprink_o_matic_alert")
    assert alert.state == "on" and "the valve did not report closed" in alert.attributes["text"]
    await world.until(NIGHT_OVER)
    assert [k for k, _, _ in world.driven].count("Open") == 1
    assert [m["message"] for m in sent] == ["Tonight's watering stopped: the valve did not report closed."]


async def test_a_run_time_number_is_set_to_the_minutes_before_the_valve_opens(hass: HomeAssistant,
                                                                               world: World, options):
    """FAQ: the zone's run-time number gets the pass's minutes rounded up, then the switch is turned on; the
    controller's own timer closes it."""
    options["entities"]["zones"]["lawn"]["run_time"] = "number.run_time_1"
    await world.install(options, at=AT)
    world.set("number.run_time_1", "15")
    await world.go_live()
    w = await running(world)
    calls = [c for c in world.calls if c[0] in ("number", "switch")]
    assert calls[:2] == [("number", "set_value"), ("switch", "turn_on")]
    assert world.run_time["number.run_time_1"] == w.minutes
    await world.until(NIGHT_OVER)
    assert not world.rt.state.night.stopped or night_mod.Stop(world.rt.state.night.stopped) in (
        events_mod.NORMAL_ENDS)
    assert not [k for k, z, _ in world.driven if k == "Close" and z == "lawn"]     # its own timer closed it


async def test_another_valve_opening_during_a_pass_stops_the_night(hass: HomeAssistant, world: World, options,
                                                                   sent):
    """F-211: someone opens the verge's valve while the lawn waters: the night closes ours, opens nothing
    more (it never closes theirs), and says why."""
    await world.install(with_message(options), at=AT)
    await world.go_live()
    await running(world)
    world.set("switch.valve_2", "on")
    await world.minutes(2)
    assert world.rt.state.night.stopped == "another_valve"
    assert [(k, z) for k, z, _ in world.driven] == [("Open", "lawn"), ("Close", "lawn")]
    await world.until(NIGHT_OVER)
    assert [(k, z) for k, z, _ in world.driven] == [("Open", "lawn"), ("Close", "lawn")]
    assert hass.states.get("switch.valve_2").state == "on"                            # theirs: left alone
    assert [m["message"] for m in sent] == [
        "Tonight's watering stopped: another valve opened (someone else is watering)."]


async def test_another_valve_opening_in_the_gap_between_zones_stops_the_night(
        hass: HomeAssistant, world: World, options, sent):
    """D-53 (Q-65): the lawn's pass ends and, in the 30-second gap before the verge's, someone opens the
    verge's valve: the night stops; nothing of ours is open, so nothing is closed, and nothing more opens."""
    options["settings"]["waits"] = {**options["settings"].get("waits", {}), "block_max_min": 60.0}
    await world.install(with_message(options), at=AT, limit="61")     # the controller never ends a run early
    await world.go_live()
    hit: list = []

    @callback
    def gap(event) -> None:
        if event.data["type"] == "pass_ended" and not hit and world.rt.state.night.gap_until:
            hit.append(world.rt.state.night.gap_until)
            world.set("switch.valve_2", "on")

    hass.bus.async_listen(const.EVENT, gap)
    await world.until(NIGHT_OVER)
    assert hit, "no gap between two zones tonight"
    assert world.rt.state.nights[-1].stopped == "another_valve"
    opened = [z for k, z, t in world.driven if k == "Open" and t >= hit[0]]
    assert opened == []
    assert [m["message"] for m in sent] == [
        "Tonight's watering stopped: another valve opened (someone else is watering)."]


async def test_a_restart_mid_pass_in_live_says_so_and_the_night_goes_on(hass: HomeAssistant, world: World,
                                                                        options, sent):
    """F-212, D-52: Home Assistant restarts while the lawn waters. Back in Live it says so once (an event and
    the safety message); the pass it left running is tended (its valve is closed by its timer and booked
    once) and the night goes on."""
    await world.install(with_message(options), at=AT)
    await world.go_live()
    w = await running(world)
    await world.restart(down_min=1)
    assert world.rt.state.mode.value == "live"
    assert [e["type"] for e in world.events].count("live_restart") == 1
    assert [m["message"] for m in sent] == [
        "Sprink-O-Matic restarted in Live mode: tonight's watering will run as planned."]
    await world.until(NIGHT_OVER)
    last = world.rt.state.nights[-1]
    assert not last.stopped or night_mod.Stop(last.stopped) in events_mod.NORMAL_ENDS
    assert any(p.zone == "lawn" and p.start == w.start for p in last.passes)
    lawn = [r for r in world.rt.state.runs if r.zone == "lawn" and r.source == "auto"]
    assert len([r for r in lawn if abs(r.when - w.start) < dt.timedelta(minutes=2)]) == 1     # booked once
    assert len(sent) == 1


async def test_no_safety_message_when_none_is_set(hass: HomeAssistant, world: World, options, sent):
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("open",)})
    await world.until(NIGHT_OVER)
    assert world.rt.state.nights[-1].stopped == "valve_did_not_open" and sent == []
    assert not [c for c in world.calls if c[0] == "notify"]


# ---- the blueprint (D-51) --------------------------------------------------------------------------------

async def test_the_blueprint_loads_and_sends_the_events_it_is_set_for(hass: HomeAssistant, sent):
    """The shipped blueprint is a valid automation blueprint; an automation from it sends each chosen event's
    sentence through the chosen action, in the chosen modes only."""
    from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, async_validate_config_item
    from homeassistant.components.blueprint import models
    from homeassistant.util.yaml import load_yaml_dict

    bp = models.Blueprint(load_yaml_dict(str(BLUEPRINT)), expected_domain="automation",
                          schema=AUTOMATION_BLUEPRINT_SCHEMA)
    assert set(bp.inputs) == {"types", "modes", "send"}
    use = {"use_blueprint": {"path": "sprink_o_matic/messages.yaml", "input": {
        "types": ["pass_started", "night_ended"],
        "send": [{"action": "notify.sprinklers_test", "data": {"message": "{{ text }}", "title": "{{ event.type }}"}}],
    }}, "id": "sprink_messages", "alias": "Sprinkler messages"}
    conf = models.BlueprintInputs(bp, use).async_substitute()
    assert await async_validate_config_item(hass, "sprink_messages", conf) is not None
    assert await async_setup_component(hass, "automation", {"automation": [conf]})
    await hass.async_block_till_done()
    for data in ({"type": "pass_started", "mode": "live", "text": "Lawn: watering 12 min, until 00:17."},
                 {"type": "pass_started", "mode": "dry_run", "text": "not in Live"},
                 {"type": "night_started", "mode": "live", "text": "not chosen"},
                 {"type": "night_ended", "mode": "live", "text": "Tonight's watering is done."}):
        hass.bus.async_fire(const.EVENT, data)
        await hass.async_block_till_done()
    assert [(m["title"], m["message"]) for m in sent] == [
        ("pass_started", "Lawn: watering 12 min, until 00:17."), ("night_ended", "Tonight's watering is done.")]


async def test_a_failed_valve_call_is_logged_and_the_night_acts_on_the_valve(hass: HomeAssistant, world: World,
                                                                            options):
    """F-210: the run-time number refuses its value: the call fails and is logged, the valve isn't switched
    on, and the night stops as for any valve that never opens."""
    from homeassistant.exceptions import HomeAssistantError

    options["entities"]["zones"]["lawn"]["run_time"] = "number.run_time_1"
    await world.install(options, at=AT)

    async def refuse(call: ServiceCall) -> None:
        raise HomeAssistantError("out of range")

    hass.services.async_register("number", "set_value", refuse)
    await world.go_live()
    with patch.object(actuator._LOGGER, "warning") as warned:
        await world.until(dt.time(0, 5))
        await world.minutes(night_mod.OPEN_TIMEOUT // dt.timedelta(minutes=1) + 2)
    assert world.rt.state.night.stopped == "valve_did_not_open"
    assert ("switch", "turn_on") not in world.calls
    (args,) = [c.args for c in warned.call_args_list]
    assert args[:3] == ("%s of %s failed: %s", "Open", "switch.valve_1") and str(args[3]) == "out of range"


async def test_a_failed_safety_message_is_logged_and_nothing_else_changes(hass: HomeAssistant, world: World,
                                                                         options):
    from homeassistant.exceptions import HomeAssistantError

    async def refuse(call: ServiceCall) -> None:
        raise HomeAssistantError("phone away")

    hass.services.async_register("notify", "sprinklers_test", refuse)
    await world.install(with_message(options), at=AT)
    await world.go_live({"lawn": ("open",)})
    with patch.object(notifier._LOGGER, "warning") as warned:
        await world.until(NIGHT_OVER)
    assert world.rt.state.nights[-1].stopped == "valve_did_not_open"
    (args,) = [c.args for c in warned.call_args_list]
    assert args[1:3] == ("notify", "sprinklers_test") and str(args[3]) == "phone away"
