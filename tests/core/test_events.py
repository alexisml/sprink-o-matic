"""The events on Home Assistant's bus (D-51) and which send the safety message (D-52)."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import events as E
from sprink_o_matic.core import night
from sprink_o_matic.core.messages import Message, render
from sprink_o_matic.core.model import Mode
from sprink_o_matic.core.night import Finished, Open, Phase, Stop

from tests.core.test_live import Controller, drive
from tests.core.test_night import START


def kinds(evs):
    return [e.type for e in evs]


def replay(settings, owed, **kw):
    """Every event of a night driven step by step, as the runtime derives them."""
    state, acts, _ = drive(settings, owed, **kw)
    return state, acts


def test_a_night_s_events_in_order(settings):
    old = night.NightState()
    state, acts, _ = drive(settings, {"lawn": 300}, minutes=1)
    began = night.begin(START.date(), state.window_end, {}, Mode.LIVE)
    assert kinds(E.night(old, began, [])) == ["night_started"]
    w = state.watering
    evs = E.night(dataclasses.replace(state, watering=None, passes=()), state,
                  [Open("lawn", 1, 12, dry_run=False)])
    (e,) = evs
    assert e.type == "pass_started"
    assert e.data == {"zone": "lawn", "valve": 1, "minutes": 12, "start": w.start.isoformat(),
                      "end": w.ends.isoformat(), "dry_run": False, "night": state.night.isoformat(), "mode": "live"}


def test_pass_ended_and_night_ended(settings):
    before, _, _ = drive(settings, {"lawn": 300}, minutes=12)
    after, acts, _ = drive(settings, {"lawn": 300}, minutes=14)
    assert before.watering and not after.watering and after.phase is Phase.DONE
    evs = E.night(before, after, [a for _, a in acts if isinstance(a, Finished)])
    assert kinds(evs) == ["pass_ended", "night_ended"]
    p, n = evs
    assert p.data["zone"] == "lawn" and p.data["minutes"] == 12 and p.data["litres"] == pytest.approx(300)
    assert render(p.message).endswith("watered 12 min, 300 L.")
    guess = dataclasses.replace(before, watering=dataclasses.replace(before.watering, estimated=True))
    assert render(E.night(guess, after, [])[0].message).endswith("watered 12 min, about 300 L.")      # D-74
    assert n.data["stopped"] is None and n.data["normal"] and n.data["delivered_l"] == {"lawn": 300.0}


@pytest.mark.parametrize("stopped, normal", [
    (None, True), (Stop.NO_TIME, True), (Stop.WINDOW_CLOSED, True), (Stop.WINDOW_EMPTY, True),
    (Stop.NO_SUN_TIMES, True), (Stop.CUT, False), (Stop.ANOTHER_VALVE, False), (Stop.VALVE_DID_NOT_CLOSE, False),
    (Stop.DEVICE_UNREACHABLE, False), (Stop.MODE_CHANGED, False),
])
def test_which_ends_are_normal(stopped, normal):
    assert E.normal_end(stopped) is normal


def test_the_safety_message_is_sent_for_exactly_three_things():
    """D-52: back in Live after a restart; a night stopped for anything but a normal end; an alert turning
    on, once per alert per night. A night starting, each pass and a normal end are events only."""
    sent: set = set()
    say = lambda ev: E.safety(ev, sent, dt.date(2026, 12, 17))            # noqa: E731
    assert say(E.Event("live_restart", {}, Message("restart.live"))) == Message("restart.live")
    assert say(E.Event("live_restart", {})) is None                          # the nights fail: nothing is promised
    assert say(E.Event("night_started", {})) is None
    assert say(E.Event("pass_started", {})) is None
    assert say(E.Event("pass_ended", {})) is None
    assert say(E.Event("night_ended", {"stopped": None, "normal": True})) is None
    assert say(E.Event("night_ended", {"stopped": "window_closed", "normal": True})) is None
    assert say(E.Event("night_ended", {"stopped": "valve_did_not_close", "normal": False})) == \
        Message("alert.night_stopped", {"reason": Message("stop.valve_did_not_close")})
    alert = E.Event("alert_on", {"key": "alert.rain_unknown"}, Message("alert.rain_unknown", {"input": "x"}))
    assert say(alert) == Message("alert.rain_unknown", {"input": "x"})
    assert say(alert) is None                                                 # once per alert per night
    assert say(E.Event("alert_off", {"key": "alert.rain_unknown"})) is None
    assert E.safety(alert, sent, dt.date(2026, 12, 18)) is not None          # a new night: once more


def test_every_event_type_is_listed_and_serializable(settings):
    assert set(E.TYPES) == {"night_started", "pass_started", "pass_ended", "night_ended", "alert_on", "alert_off",
                            "live_restart", "valve_switched_off", "force_cancelled", "budget_gone", "summary"}
    state, acts, _ = drive(settings, {"lawn": 300, "verge": 75}, mode=Mode.DRY_RUN, ctl=Controller())
    import json
    for e in E.night(night.NightState(), state, [a for _, a in acts]):
        json.dumps(e.data)


def test_a_stopped_night_and_its_alert_send_one_message():
    sent: set = set()
    night_date = dt.date(2026, 12, 17)
    stop = E.Event("night_ended", {"stopped": "device_unreachable", "normal": False})
    on = E.Event("alert_on", {"key": "alert.night_stopped"},
                 Message("alert.night_stopped", {"reason": Message("stop.device_unreachable")}))
    assert E.safety(stop, sent, night_date) is not None and E.safety(on, sent, night_date) is None
    unreachable = E.Event("alert_on", {"key": "alert.night_unreachable"}, Message("alert.night_unreachable"))
    assert E.safety(unreachable, sent, night_date) is None


def test_alert_transitions():
    a, b = Message("alert.a"), Message("alert.b")
    assert E.alert(None, None) == [] and E.alert(a, Message("alert.a", {"x": 1})) == []
    assert [(e.type, e.data) for e in E.alert(None, a)] == [("alert_on", {"key": "alert.a"})]
    assert [(e.type, e.data) for e in E.alert(a, b)] == [("alert_off", {"key": "alert.a"}),
                                                         ("alert_on", {"key": "alert.b"})]
    assert [e.type for e in E.alert(b, None)] == ["alert_off"]



def test_a_dry_run_night_never_sends_and_its_events_carry_its_own_mode(settings):
    """L3: Dry run → Live mid-window cuts the dry-run night ("the mode changed"): that end says nothing, and
    every event of that night is labelled dry_run, whatever the select says now."""
    stop = E.Event("night_ended", {"stopped": "mode_changed", "normal": False, "dry_run": True})
    assert E.safety(stop, set(), dt.date(2026, 12, 17)) is None
    state, acts, _ = drive(settings, {"lawn": 300}, mode=Mode.DRY_RUN)
    assert {e.data["mode"] for e in E.night(night.NightState(), state, [a for _, a in acts])} == {"dry_run"}


def test_an_alert_going_says_it_is_cleared():
    a = Message("alert.a")
    (off,) = E.alert(a, None)
    assert off.message == Message("event.alert_off", {"alert": a})


def test_the_once_a_night_runs_noon_to_noon():
    assert E.safety_day(dt.datetime(2026, 12, 18, 3, 0)) == dt.date(2026, 12, 17)
    assert E.safety_day(dt.datetime(2026, 12, 18, 13, 0)) == dt.date(2026, 12, 18)
