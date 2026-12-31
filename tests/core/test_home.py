"""The panel's Home at a glance (core/home.py, D-73): the zones' states, the banner and the last days."""
from __future__ import annotations

import dataclasses
import datetime as dt
import json

import pytest
from sprink_o_matic.core import alerts, codec, failed, fine, guard, home, input_table, messages, warn
from sprink_o_matic.core import state as S
from sprink_o_matic.core.budget import Run, extra_months
from sprink_o_matic.core.messages import Message, Past
from sprink_o_matic.core.model import CARDS, Home, Mode, Supply, SupplyType
from sprink_o_matic.core.night import Phase, Stop, Summary, Wait
from sprink_o_matic.core.planner import Why

from tests.core.test_sim import TZ
from tests.core.test_sim import settings as _sim_settings  # noqa: F401 - the fixture
from tests.core.test_view import DRY_SPELL, ROOT, _begun, _everyday, _planned, _table, _window, scenes
from tests.core.test_view import after as _after  # noqa: F401 - the fixture

settings, after = _sim_settings, _after
TODAY = dt.date(2026, 1, 20)
WET = messages.render(Message("why.soil_wet"))                   # tonight, and of a night that is over
WAS_WET = messages.render(Past(Message("why.soil_wet")))


@pytest.fixture
def live(settings, after):
    state, now = after
    return _planned(settings, dataclasses.replace(state, mode=Mode.LIVE), now), now


def _said(d: dict) -> tuple[str, str]:
    return d["tone"], messages.render(d["says"])


def _with(state, zone, why):
    """The plan with another verdict for the zone."""
    s = state.plan.summary
    reasons = {**s.reasons, zone: Message("why.soil_wet")}               # any reason's words
    return dataclasses.replace(state, plan=dataclasses.replace(state.plan, summary=dataclasses.replace(
        s, verdicts={**s.verdicts, zone: str(why)}, reasons=reasons,
        passes=tuple(p for p in s.passes if p.zone != zone or why is Why.WATER))))


def _left_open(now):
    return {"lawn": guard.Ours(1, now, seen_on=True, closing_since=now, left_open=True, entity="switch.valve_1")}


def _state(settings, state, now, zone="lawn", **kw):
    return _said(next(z["state"] for z in _everyday(settings, state, now, **kw)["zones"] if z["key"] == zone))


# ---- a zone's state: one meaning of each colour, and always its word ----

@pytest.mark.parametrize(("why", "tone", "says"), [
    (Why.WATER, "wait", "Waters tonight"), (Why.NOT_DUE, "good", "Doesn't water tonight"),
    (Why.NOTHING_SHORT, "good", "Doesn't water tonight"), (Why.UNDER_MINIMUM, "good", "Doesn't water tonight"),
    (Why.RAIN_FORECAST, "wait", f"Waits: {WET}"), (Why.SOIL_WET, "wait", f"Waits: {WET}"),
    (Why.WATERED_LAST_NIGHT, "wait", f"Waits: {WET}"), (Why.RAIN_UNKNOWN, "bad", f"Doesn't water: {WET}"),
    (Why.NO_FLOW, "bad", f"Doesn't water: {WET}"), (Why.NO_BUDGET, "bad", f"Doesn't water: {WET}")])
def test_a_plans_verdict_is_a_colour_and_its_words(settings, live, why, tone, says):
    state, now = live
    assert _state(settings, _with(state, "lawn", why), now) == (tone, says)


def test_every_verdict_has_a_colour_and_a_place():
    """A verdict added later must be thought of here: which of the four it is."""
    waits = {Why.RAIN_FORECAST, Why.SOIL_WET, Why.WATERED_LAST_NIGHT, Why.RESTING, Why.SPACED_OUT, Why.TOO_SMALL,
             Why.NIGHT_MAX, Why.NO_DEFICIT, Why.WATER}
    assert waits | fine.NOT_NEEDED | fine.WRONG | fine.BY_HAND == set(Why)
    assert not waits & (fine.NOT_NEEDED | fine.WRONG | fine.BY_HAND)


def test_a_dry_runs_zone_says_so_and_offs_is_grey(settings, live):
    state, now = live
    assert _state(settings, dataclasses.replace(state, mode=Mode.DRY_RUN), now) == ("wait", "Waters tonight (dry run)")
    assert _state(settings, dataclasses.replace(state, mode=Mode.OFF), now) == ("off", "Off")


def test_paused_and_skipped_are_grey_and_a_valve_that_stays_open_is_red_over_all(settings, live):
    state, now = live
    paused = dataclasses.replace(state, paused=frozenset({"lawn"}))
    assert _state(settings, paused, now) == ("off", "Paused")
    assert _state(settings, dataclasses.replace(state, skip=frozenset({"lawn"})), now) == ("off", "Skipped tonight")
    assert _state(settings, dataclasses.replace(paused, ours=_left_open(now)), now) == ("bad", "its valve is still on")


def test_a_night_under_way_says_who_waters_who_waits_and_who_has_had_its_water(settings, live):
    state, now = live
    st, at = _begun(state, settings, now)
    assert _state(settings, st, at) == ("good", "Watering until 00:24")
    assert _state(settings, st, at, "verge") == ("wait", "Waters tonight")
    done = dataclasses.replace(st, night=dataclasses.replace(st.night, owed_l={**st.night.owed_l, "verge": 0.0}))
    assert _state(settings, done, at, "verge") == ("wait", "Didn't get water tonight")            # dropped: it had none
    given = dataclasses.replace(done, night=dataclasses.replace(done.night, delivered_l={"verge": 300.0}))
    assert _state(settings, given, at, "verge") == ("good", "Watered tonight")


@pytest.mark.parametrize("wait", [w for w in Wait if w is not Wait.SOAK])
def test_what_holds_the_night_is_said_by_the_zones_that_wait_and_by_the_banner(settings, live, wait):
    state, now = live
    st, at = _begun(state, settings, now, phase=Phase.WAITING, reason=str(wait), watering=None)
    tone, says = _state(settings, st, at)
    assert tone == "wait" and says.startswith("Waits")
    b = _everyday(settings, st, at, window=_window(now))["banner"]
    assert b["tone"] == "wait" and [messages.render(s) for s in b["says"]] == [f"{says}."]


def test_the_soak_between_two_passes_is_no_wait(settings, live):
    state, now = live
    st, at = _begun(state, settings, now, phase=Phase.WAITING, reason=str(Wait.SOAK), watering=None)
    assert fine.waits(st) is None and _state(settings, st, at) == ("wait", "Waters tonight")


def test_before_any_plan_the_zones_deficit_gives_the_colour(settings, live):
    state, now = live
    none = dataclasses.replace(state, plan=None)
    wet = dataclasses.replace(none, deficits={"lawn": 0.0, "verge": 99.0})
    assert [_state(settings, wet, now, z) for z in ("lawn", "verge")] == [
        ("good", "No plan yet"), ("wait", "No plan yet")]


# ---- the banner: always there, and it never says all is well over something that isn't ----

def _banner(settings, state, now, **kw):
    b = _everyday(settings, state, now, **kw)["banner"]
    return b["tone"], messages.render(b["title"]), " ".join(messages.render(s) for s in b["says"])


def test_all_in_order_says_what_happens_tonight(settings, live):
    state, now = live
    tone, title, says = _banner(settings, state, now)
    assert (tone, title) == ("good", "All in order")
    assert says.startswith("Tonight's watering, from 00:") and "Lawn" in says
    dry = _with(_with(state, "lawn", Why.NOT_DUE), "verge", Why.NOT_DUE)
    assert _banner(settings, dry, now) == ("good", "All in order", "No zone needs water tonight.")


def test_held_by_the_forecast_is_amber_with_why(settings, live):
    state, now = live
    held = _with(_with(state, "lawn", Why.RAIN_FORECAST), "verge", Why.NOT_DUE)
    tone, title, says = _banner(settings, held, now)
    assert (tone, title) == ("wait", "Waiting") and says == f"No watering tonight. Lawn: {WET}."


def test_a_zone_that_needs_water_and_wont_get_it_is_red(settings, live):
    state, now = live
    tone, title, says = _banner(settings, _with(state, "lawn", Why.RAIN_UNKNOWN), now)
    assert (tone, title) == ("bad", "There is a problem")
    assert says.startswith(f"Lawn: {WET}. Tonight's watering") and says.count(WET) == 1         # the other one waters
    none = _with(_with(state, "lawn", Why.RAIN_UNKNOWN), "verge", Why.NOT_DUE)
    assert _banner(settings, none, now)[2] == f"No watering tonight. Lawn: {WET}."             # and said once


def test_no_window_is_red_with_why(settings, live):
    state, now = live
    shut = dataclasses.replace(_window(now), end=_window(now).start - dt.timedelta(hours=1))
    assert _banner(settings, state, now, window=shut) == (
        "bad", "It won't water tonight", "No watering tonight: the window is empty tonight.")
    assert _state(settings, state, now, window=shut) == ("bad", "Doesn't water: the window is empty tonight")


@pytest.mark.parametrize(("mode", "title"), [(Mode.OFF, "Off"), (Mode.DRY_RUN, "Dry run")])
def test_off_and_dry_run_are_named_and_grey_and_an_alert_goes_first_with_the_mode_after(settings, live, mode, title):
    state, now = live
    state = dataclasses.replace(state, mode=mode)
    assert _banner(settings, state, now)[:2] == ("off", title)
    held = dataclasses.replace(state, ours=_left_open(now))
    alert = alerts.current(held, settings)
    tone, _, says = _banner(settings, held, now, alert=alert)
    assert tone == "bad" and says.startswith(messages.render(alert)) and f"{title}: no " in says


@pytest.mark.parametrize(("error", "tone", "title"), [(False, "wait", "Something to look at"),
                                                      (True, "bad", "There is a problem")])
def test_a_warning_not_dismissed_is_never_under_all_in_order(settings, live, error, tone, title):
    state, now = live
    w = dataclasses.replace(DRY_SPELL, error=error)
    assert _banner(settings, state, now, warnings=(w,))[:2] == (tone, title)


def test_a_new_install_has_no_plan_and_says_so(settings, live):
    _, now = live
    fresh = dataclasses.replace(S.new(settings, now), mode=Mode.LIVE)
    assert _banner(settings, fresh, now) == ("good", "All in order", "There is no plan for the next night yet.")


# ---- no reason is forgotten: whatever the backend can tell, the banner isn't green ----

STRINGS = json.loads((ROOT / "strings.json").read_text())
ALERTS = [k for k in messages.EN if k.startswith("alert.") and k != "alert.no_rain_input"]    # that one names a source
ABOUT_INPUTS = {"missing_entity", "disabled_entity", "no_statistics", "no_hourly_forecast", "no_run_time"}
WARNINGS = [k for k in STRINGS["issues"] if k not in ABOUT_INPUTS | {"setup_failed"}]         # that one has no panel


def _filled(key):
    return Message(key, {k: "1" for k in messages.placeholders(messages.EN[key])})


def _tone(settings, state, now, **kw):
    """The banner's; and with a reason, never without a word of it."""
    b = _everyday(settings, state, now, **kw)["banner"]
    assert b["title"] and all(messages.render(s) for s in b["says"])
    return b["tone"]


@pytest.mark.parametrize("mode", Mode)
@pytest.mark.parametrize("key", ALERTS)
def test_every_alert_makes_the_banner_red_in_every_mode(settings, live, key, mode):
    state, now = live
    v = _everyday(settings, dataclasses.replace(state, mode=mode), now, alert=_filled(key))["banner"]
    assert v["tone"] == "bad" and v["says"][0].key == key


@pytest.mark.parametrize("kind", WARNINGS)
def test_every_warning_keeps_the_banner_from_green(settings, live, kind):
    state, now = live
    assert _tone(settings, state, now) == "good"                      # what each of these tests starts from
    w = warn.Warn(kind, {"window_pct": "50%"})
    assert _tone(settings, state, now, warnings=(w,)) == "wait"
    assert _tone(settings, state, now, warnings=(dataclasses.replace(w, error=True),)) == "bad"


@pytest.mark.parametrize("planned", [True, False])
@pytest.mark.parametrize("stop", Stop)
def test_every_way_a_night_stops_keeps_the_banner_from_green_until_the_next_begins(settings, live, stop, planned):
    state, now = live
    over = dataclasses.replace(state.night, phase=Phase.DONE, stopped=str(stop), watering=None, dry_run=False)
    state = dataclasses.replace(state, night=over, deficits=dict.fromkeys(state.deficits, 0.0),
                                plan=state.plan if planned else None)
    tone, _, says = _banner(settings, state, now)
    assert tone != "good" and messages.render(Past(Message(f"stop.{stop}"))) in says
    assert tone == {Stop.CUT: "off", Stop.MODE_CHANGED: "off", Stop.NO_TIME: "wait", Stop.WINDOW_EMPTY: "wait",
                    Stop.NO_SUN_TIMES: "wait", Stop.WINDOW_CLOSED: "wait"}.get(stop, "bad")


@pytest.mark.parametrize("stop", Stop)
def test_no_way_a_night_stops_leaves_a_green_day_when_water_was_owed(settings, stop):
    for runs in ((), (_run(YESTERDAY),)):
        kind, tone, says = _marked(settings, nights=(_night(YESTERDAY, stopped=str(stop), short=500.0),), runs=runs)
        assert tone != "good" and messages.render(Past(Message(f"stop.{stop}"))) in says


@pytest.mark.parametrize("other", [Why.WATER, Why.NOT_DUE])
@pytest.mark.parametrize("why", [w for w in Why if w not in fine.NOT_NEEDED | {Why.WATER}])
def test_every_verdict_that_holds_a_zone_keeps_the_banner_from_green_and_names_it(settings, live, why, other):
    """Also when the other zone waters."""
    state, now = live
    tone, title, says = _banner(settings, _with(_with(state, "lawn", why), "verge", other), now)
    assert tone == fine.verdict_tone(why) != "good" and "Lawn: " in says and says.count("Lawn: ") == 1
    if other is Why.WATER and tone != "bad":
        assert title == "Not every zone waters tonight" and "Tonight's watering" in says


def _all_inputs(zones=("lawn", "verge")):
    """An entity for every input there is."""
    def given(specs, at):
        return {i.key: [f"{at}{i.key}"] if i.multiple else f"{at}{i.key}" for i in specs}
    return given(input_table.GLOBAL, "x.") | {"zones": {z: given(input_table.ZONE, f"{z}.") for z in zones}}


def _lacks(entities, now, gone=(), **kw):
    seen = {e: ("1", now) for _, _, e in input_table.chosen(entities) if e not in gone}
    return input_table.lacks(entities, seen, {}, now, **kw)


INPUTS = [(key, e) for key, _, e in input_table.chosen(_all_inputs())]


@pytest.mark.parametrize(("key", "entity"), INPUTS)
def test_every_input_that_cant_be_read_keeps_the_banner_from_green_and_is_named(settings, live, key, entity):
    state, now = live
    assert _lacks(_all_inputs(), now) == ()
    lacks = _lacks(_all_inputs(), now, gone={entity})
    assert [x.key for x in lacks] == [key]
    tone, title, says = _banner(settings, state, now, lacks=lacks)
    assert entity in says
    assert (tone, title) == (
        ("bad", "It won't water tonight") if key in fine.WIND else ("wait", "Something to look at"))
    assert ("Tonight's watering" in says) == (key not in fine.WIND)           # and nothing is promised without the wind


@pytest.mark.parametrize("down", ["device_online", "valve_stuck", "daily_cap", "valve.lawn"])
def test_a_controller_or_a_valve_that_cant_be_reached_is_red_and_holds_every_zone(settings, live, down):
    state, now = live
    lacks = _lacks(_all_inputs(), now, down=(down,))
    assert [x.kind for x in lacks] == [input_table.UNREACHABLE]
    tone, title, says = _banner(settings, state, now, lacks=lacks)
    assert (tone, title) == ("bad", "It won't water tonight") and says.startswith("The controller can't be reached (")
    assert _state(settings, state, now, "verge", lacks=lacks) == (
        "bad", "Doesn't water: the controller can't be reached")
    starting = _banner(settings, state, now, lacks=lacks, starting=True)            # its entities may still be loading
    assert starting[:2] == ("wait", "Waiting")


@pytest.mark.parametrize("kind", sorted(ABOUT_INPUTS))
def test_every_repair_about_an_input_keeps_the_banner_from_green_unless_it_was_ignored(settings, live, kind):
    state, now = live
    issue = input_table.Issue(kind, "forecast", "x.forecast")
    lacks = _lacks(_all_inputs(), now, issues=(issue,))
    tone, _, says = _banner(settings, state, now, lacks=lacks)
    assert tone == "wait" and "x.forecast" in says
    assert _lacks(_all_inputs(), now, issues=(issue,), ignored=frozenset({"x.forecast"})) == ()


@pytest.mark.parametrize(("value", "age_min", "reads"), [
    ("5", 0, True), ("5", 14, True), ("5", 16, False), ("unknown", 0, False), ("a lot", 0, False), ("nan", 0, False)])
def test_the_wind_is_read_only_when_it_is_a_number_and_not_old(value, age_min, reads):
    now = dt.datetime(2026, 1, 20, 12, tzinfo=dt.UTC)
    seen = {"s.wind": (value, now - dt.timedelta(minutes=age_min))}
    assert (input_table.lacks({"wind": "s.wind"}, seen, {}, now) == ()) == reads
    old = {"s.level": ("unknown", now - dt.timedelta(days=9))}                       # one with a fallback may be silent
    assert input_table.lacks({"tank_level": "s.level"}, old, {}, now) == ()


def test_without_the_wind_a_forced_night_still_waters(settings, live):
    state, now = live
    lacks = _lacks(_all_inputs(), now, gone={"x.wind"})
    assert _state(settings, state, now, lacks=lacks) == ("bad", "Doesn't water: no wind data")
    forced = dataclasses.replace(state, plan=dataclasses.replace(state.plan, summary=dataclasses.replace(
        state.plan.summary, force="full")))
    tone, title, says = _banner(settings, forced, now, lacks=lacks)
    assert (tone, title) == ("wait", "Something to look at") and "Tonight's watering" in says
    assert _state(settings, forced, now, lacks=lacks) == ("wait", "Waters tonight")


def test_a_plan_that_couldnt_be_made_or_is_old_isnt_tonights(settings, live):
    state, now = live
    for kw, at in (({"plan_failed": True}, now), ({}, now + S.PLAN_OLD + dt.timedelta(minutes=1))):
        v = _everyday(settings, state, at, **kw)
        assert v["banner"]["tone"] == "bad" and v["tonight"]["passes"] == [] and not v["tonight"]["plan"]
        assert [messages.render(s) for s in v["banner"]["says"]] == [messages.EN["panel.banner.plan_failed"]]
        assert {messages.render(z["state"]["says"]) for z in v["zones"]} == {"No plan yet"}
    assert _tone(settings, state, now + S.PLAN_OLD) == "good"
    st, at = _begun(state, settings, now)                               # a night under way needs no plan
    assert _tone(settings, st, at, plan_failed=True) == "good"


def test_a_night_that_cant_go_on_waters_no_zone(settings, live):
    state, now = live
    st, at = _begun(state, settings, now, phase=Phase.WAITING, reason=str(Wait.WIND), watering=None)
    st = dataclasses.replace(st, failed=failed.Failure(st.night.night, failed.GO_ON, "x", "y"))
    assert _state(settings, st, at, alert=alerts.current(st, settings)) == ("bad", "Doesn't water: an error")


def test_a_night_whose_steps_work_again_says_what_it_does_beside_the_alert(settings, live):
    """What failed stays told (`failed.over`), but a zone being watered isn't one that doesn't water."""
    state, now = live
    st, at = _begun(state, settings, now)
    f = failed.Failure(st.night.night, failed.GO_ON, "x", "y")
    for f, tone, says in ((f, "bad", "Doesn't water: an error"), (failed.went_on(f), "good", "Watering until 00:24"),
                          (failed.again(failed.went_on(f), f.night), "bad", "Doesn't water: an error")):
        st = dataclasses.replace(st, failed=f)
        v = _everyday(settings, st, at, alert=alerts.current(st, settings))
        assert _said(next(z["state"] for z in v["zones"] if z["key"] == "lawn")) == (tone, says)
        assert v["banner"]["tone"] == "bad" and "couldn't go on" in messages.render(v["banner"]["says"][0])


def test_a_plan_held_at_the_absolute_maximum_is_red_above_as_below(settings, live):
    state, now = live
    s = state.plan.summary
    held = dataclasses.replace(state, plan=dataclasses.replace(state.plan, summary=dataclasses.replace(
        s, limit=s.limit | {"reached_max": True, "absolute_l": 6000.0})))
    v = _everyday(settings, held, now)
    assert v["banner"]["tone"] == "bad" and v["tonight"]["limit"]["reached"] in v["banner"]["says"]


def test_paused_and_skipped_zones_are_named_and_never_in_order(settings, live):
    state, now = live
    both = _planned(settings, dataclasses.replace(state, paused=frozenset({"lawn"}), skip=frozenset({"verge"})), now)
    assert _banner(settings, both, now) == (
        "off", "Paused", "No watering tonight. Lawn: paused · Verge: skipped tonight.")
    one = _planned(settings, dataclasses.replace(state, paused=frozenset({"lawn"})), now)
    tone, title, says = _banner(settings, one, now)
    assert (tone, title) == ("off", "Not every zone waters tonight") and says.endswith("Lawn: paused.")


def test_a_pause_or_a_skip_pressed_during_a_night_counts_from_the_next(settings, live):
    state, now = live
    st, at = _begun(state, settings, now)
    assert _state(settings, dataclasses.replace(st, skip=frozenset({"verge"})), at, "verge") == (
        "wait", "Waters tonight. The next night is skipped")
    paused = dataclasses.replace(st, paused=frozenset({"lawn"}))
    assert _state(settings, paused, at) == ("good", "Watering until 00:24. Paused from the next night")
    assert _tone(settings, paused, at) == "good"
    held = dataclasses.replace(paused, night=dataclasses.replace(
        st.night, watering=None, verdicts={**st.night.verdicts, "lawn": "paused"}))
    assert _state(settings, held, at) == ("off", "Paused")


def test_after_a_night_a_zone_that_is_due_keeps_the_banner_amber_until_there_is_a_plan(settings, live):
    state, now = live
    none = dataclasses.replace(state, plan=None, deficits=dict.fromkeys(state.deficits, 99.0))
    assert _banner(settings, none, now) == ("wait", "Waiting", "There is no plan for the next night yet.")
    assert _tone(settings, dataclasses.replace(none, deficits={}), now) == "wait"          # never worked out: not known


@pytest.mark.parametrize(("mm", "tone"), [(99.0, "wait"), (0.0, "good")])
def test_a_zone_added_since_the_plan_is_amber_when_it_is_due(settings, live, mm, tone):
    state, now = live
    s = state.plan.summary
    state = dataclasses.replace(state, deficits=state.deficits | {"verge": mm}, plan=dataclasses.replace(
        state.plan, summary=dataclasses.replace(s, verdicts={"lawn": str(Why.WATER)})))
    assert _state(settings, state, now, "verge") == (tone, "No plan yet")
    assert _banner(settings, state, now)[:2] == (
        (tone, "Not every zone waters tonight") if tone == "wait" else ("good", "All in order"))


def test_a_green_banner_has_nothing_that_isnt_fine_on_its_page(settings, after):
    """Of every scene the page's own tests draw, in Live or not."""
    seen = set()
    for name, v in scenes(settings, after).items():
        zones = {z["state"]["tone"] for z in v["zones"]}
        seen.add(v["banner"]["tone"])
        if v["banner"]["tone"] == "good":
            assert not v["alert"] and not v["warnings"] and not (v["tonight"]["limit"] or {}).get("reached"), name
            assert not zones & {"bad", "off"}, name
    assert seen == {"good", "wait", "bad", "off"}


# ---- the last seven days ----

NOON = dt.datetime.combine(TODAY, dt.time(12), TZ)


def _night(day, why=Why.WATER, stopped=None, waits=None, short=None):
    return Summary(night=day, verdicts={"lawn": str(why)}, reasons={"lawn": Message("why.soil_wet")}, delivered_l={},
                   short_l={"lawn": short} if short else {}, waits_min=waits or {}, stopped=stopped, dry_run=False,
                   estimated=False)


def _run(day, source="auto", litres=300.0, estimated=False, minutes=12):
    return Run(dt.datetime.combine(day, dt.time(1), TZ), "lawn", minutes, litres, source, estimated, night=day)


def _marked(settings, day=TODAY - dt.timedelta(days=1), **kw):
    """Yesterday's mark, in a state with only what is given."""
    state = dataclasses.replace(S.new(settings, NOON), **kw)
    d = home.days(state, "lawn", TODAY)[-1]
    assert d["day"] == day.isoformat()
    return d["kind"], d["tone"], messages.render(d["says"])


YESTERDAY = TODAY - dt.timedelta(days=1)
WINDY = _night(YESTERDAY, stopped="window_closed", waits={"rain": 5, "wind": 90}, short=500.0)


@pytest.mark.parametrize(("have", "want"), [
    ({}, ("none", "off", "no record")),
    ({"runs": (_run(YESTERDAY), _run(YESTERDAY))}, ("watered", "good", "watered, 600 L")),
    ({"runs": (_run(YESTERDAY, "manual"),)}, ("watered", "good", "watered by someone else, 300 L")),
    ({"runs": (_run(YESTERDAY, "dry_run"),)}, ("paper", "off", "dry run: would have watered 300 L")),
    ({"runs": (_run(YESTERDAY),), "rain_days": ((YESTERDAY, 4.0),)},
     ("watered", "good", "watered, 300 L, rained 4 mm")),
    ({"rain_days": ((YESTERDAY, 4.0),)}, ("rained", "good", "rained 4 mm")),
    ({"rain_days": ((YESTERDAY, 0.4),), "nights": (_night(YESTERDAY, Why.NOT_DUE),)},
     ("nothing", "off", "didn't need water")),
    ({"nights": (WINDY,)}, ("waited", "wait", "waited: wind")),
    ({"nights": (WINDY,), "rain_days": ((YESTERDAY, 1.2),)}, ("waited", "wait", "waited: wind, rained 1 mm")),
    ({"nights": (_night(YESTERDAY, stopped="window_closed", waits={"rain": 90}, short=500.0),),
      "rain_days": ((YESTERDAY, 9.0),)}, ("rained", "wait", "waited: raining, rained 9 mm")),
    # only rain that held the night makes it a day of rain, though it rained; and 1 mm is rain
    ({"nights": (_night(YESTERDAY, stopped="window_closed", waits={"busy": 90}, short=500.0),),
      "rain_days": ((YESTERDAY, 9.0),)}, ("waited", "wait", "waited: another watering running, rained 9 mm")),
    ({"rain_days": ((YESTERDAY, home.RAINED_MM),)}, ("rained", "good", "rained 1 mm")),
    # a run of no time is no watering, and one of a minute is; less than a litre owed is still owed
    ({"runs": (_run(YESTERDAY, minutes=0),)}, ("none", "off", "no record")),
    ({"runs": (_run(YESTERDAY, minutes=1),)}, ("watered", "good", "watered, 300 L")),
    ({"nights": (_night(YESTERDAY, stopped="cut", short=0.5),)}, ("paused", "off", "the night stopped: cut by hand")),
    # the soak between passes is a part of watering: it never held the night, however long
    ({"nights": (_night(YESTERDAY, stopped="window_closed", waits={"soak": 78, "wind": 25}, short=500.0),)},
     ("waited", "wait", "waited: wind")),
    ({"nights": (_night(YESTERDAY, stopped="window_closed", waits={"soak": 78}, short=500.0),)},
     ("waited", "wait", "the night stopped: the window closed with water still owed")),
    ({"nights": (_night(YESTERDAY, stopped="no_time", short=500.0),)},
     ("waited", "wait", "the night stopped: no time left in the window")),
    ({"nights": (_night(YESTERDAY, Why.SOIL_WET),), "rain_days": ((YESTERDAY, 9.0),)},
     ("rained", "good", f"waited: {WAS_WET}, rained 9 mm")),
    ({"nights": (_night(YESTERDAY),)}, ("waited", "wait", "got no water in the end")),
    ({"nights": (_night(YESTERDAY, Why.SOIL_WET),)}, ("waited", "wait", f"waited: {WAS_WET}")),
    ({"nights": (_night(YESTERDAY, Why.PAUSED),)}, ("paused", "off", WAS_WET)),
    ({"nights": (_night(YESTERDAY, Why.NO_FLOW),)}, ("problem", "bad", f"didn't water: {WAS_WET}")),
    ({"nights": (_night(YESTERDAY, stopped="valve_did_not_open", short=500.0),)},
     ("problem", "bad", "the night stopped: the valve didn't open")),
    ({"nights": (_night(YESTERDAY, stopped="cut", short=500.0),)}, ("paused", "off", "the night stopped: cut by hand")),
    # part of its water, and the night stopped: what was done, never green, and both in words
    ({"nights": (_night(YESTERDAY, stopped="valve_did_not_open", short=500.0),), "runs": (_run(YESTERDAY),)},
     ("watered", "bad", "watered, 300 L, the night stopped: the valve didn't open")),
    ({"nights": (WINDY,), "runs": (_run(YESTERDAY),)}, ("watered", "wait", "watered, 300 L, waited: wind")),
    ({"nights": (_night(YESTERDAY, stopped="cut", short=500.0),), "runs": (_run(YESTERDAY),)},
     ("watered", "off", "watered, 300 L, the night stopped: cut by hand")),
    ({"nights": (_night(YESTERDAY, stopped="another_valve"),), "runs": (_run(YESTERDAY),)},      # it had all of its own
     ("watered", "good", "watered, 300 L")),
    # litres that aren't known are said so, and someone else's told apart
    ({"runs": (_run(YESTERDAY, litres=None),)}, ("watered", "good", "watered, 12 min of unknown litres")),
    ({"runs": (_run(YESTERDAY), _run(YESTERDAY, litres=None))},
     ("watered", "good", "watered, 300 L and 12 min of unknown litres")),
    ({"runs": (_run(YESTERDAY), _run(YESTERDAY, "manual", 200.0))},
     ("watered", "good", "watered, 500 L, of it 200 L by someone else")),
    ({"runs": (_run(YESTERDAY, estimated=True), _run(YESTERDAY, "manual", 200.0))},             # each by its own runs
     ("watered", "good", "watered, about 500 L, of it 200 L by someone else")),
    # nights that never began, on an error: no record of them, and not nothing
    ({"failed": failed.Failure(YESTERDAY - dt.timedelta(days=1), failed.START, "x", "y", last=YESTERDAY)},
     ("problem", "bad", "the night stopped: an error")),
])
def test_a_day_is_one_mark_and_its_sentence(settings, have, want):
    assert _marked(settings, **have) == want


def test_seven_days_end_yesterday_until_tonight_is_over(settings):
    state = S.new(settings, NOON)
    days = [d["day"] for d in home.days(state, "lawn", TODAY)]
    assert len(days) == home.DAYS and days == sorted(days) and days[-1] == YESTERDAY.isoformat()
    over = dataclasses.replace(state, nights=(_night(TODAY),))
    assert home.days(over, "lawn", TODAY)[-1]["day"] == TODAY.isoformat()


def test_the_rain_of_a_day_is_what_the_balance_was_given(settings, after):
    """Kept as the hours are applied, by local day, for no longer than the panel shows; it survives a restart."""
    state, _ = after
    first = state.last_hour + dt.timedelta(hours=1)
    rows = [S.Hour(first + dt.timedelta(hours=i), t_c=20.0, rh_pct=50.0, wind_kmh=5.0, solar_wm2=0.0, rain_mm=0.5)
            for i in range(24 * 12)]
    got = S.hours(state, settings, rows, TZ)
    assert len(got.rain_days) == S.RAIN_DAYS_KEPT > home.DAYS
    dry = [dataclasses.replace(r, rain_mm=0.0, start=r.start + dt.timedelta(days=12)) for r in rows[:24 * 6]]
    assert len(S.hours(got, settings, dry, TZ).rain_days) == S.RAIN_DAYS_KEPT - 6         # days, not rainy days
    assert got.rain_days[-2][1] == pytest.approx(12.0)
    assert codec.load(S.State, codec.dump(got)).rain_days == got.rain_days


# ---- the figures ----

def test_homes_figures_are_the_nights_and_the_last_of_each_unless_chosen(settings, live):
    state, now = live
    assert _everyday(settings, state, now)["cards"] == ["limit", "water", "last_rain", "last_watering"]
    four = dataclasses.replace(settings, home=Home("tank", "water", "water", "month_cost"))
    assert _everyday(four, state, now)["cards"] == ["tank", "water", "month_cost"]


def test_a_figure_this_garden_has_nothing_for_is_left_out(settings, live):
    state, now = live
    chosen = dataclasses.replace(settings, home=Home("tank", "water", None, None),
                                 supply=Supply(SupplyType.UNLIMITED))
    assert _everyday(chosen, state, now)["cards"] == ["water"]


@pytest.mark.parametrize("lang", ["en", "es", "es-419"])
def test_the_planned_water_has_one_name_on_home_and_where_it_is_chosen(lang):
    """D-77: the figure's title, and its option in each of the four settings."""
    told = json.loads((ROOT / "translations" / f"{lang}.json").read_text())["selector"]
    options = {v["options"]["water"] for k, v in told.items() if k.startswith("home_card")}
    assert options == {_table(lang[:2])["panel.page.figure.water"]}


def test_a_figure_that_isnt_one_is_refused():
    with pytest.raises(ValueError, match="home.card_1"):
        Home(card_1="weather")
    with pytest.raises(ValueError, match="home.card_1"):
        Home(card_1=None)
    assert all(Home(card_4=c).card_4 == c for c in CARDS)


def test_the_panel_is_told_the_decimals_of_money_chosen_and_nothing_else_changes(settings, live):
    """D-90: None, what every stored setting up to 2026.12.9 loads as, leaves them to Home Assistant."""
    state, now = live
    before = _everyday(settings, state, now)
    assert before["decimals"] is None
    chosen = dataclasses.replace(settings, home=Home(decimals=0))
    assert _everyday(chosen, state, now) == before | {"decimals": 0}


def test_each_sum_that_a_sensor_shows_says_which(settings, live):
    state, now = live
    money = _everyday(settings, state, now)["money"]
    assert {k: v.value.partition("@")[2] for k, v in money.items() if getattr(v, "kind", "") == "m"} == {
        "spent": "month_cost", "left": "budget_left", "spent_12": "year_cost", "extra": "extra_cost",
        "cap": "", "year": "", "extra_12": ""}


def test_the_extra_of_this_month_is_apart_from_the_twelve(settings, live):
    state, now = live
    before = now.replace(day=1) - dt.timedelta(days=10)
    runs = tuple(Run(at, "lawn", 60, 2000.0, "auto", extra_l=x) for at, x in ((now, 400.0), (before, 1600.0)))
    state = dataclasses.replace(state, runs=runs)
    (_, this, _), (_, last, _), *_ = extra_months(runs, now.date(), settings)
    money = _everyday(settings, state, now)["money"]
    assert 0 < this < last
    assert (money["extra"], money["extra_12"]) == (messages.money(this, "extra_cost"), messages.money(this + last))


# ---- the night's timeline ----

def test_the_timeline_has_the_plans_passes_then_the_nights_with_the_one_that_runs(settings, live):
    state, now = live
    plan = _everyday(settings, state, now)["tonight"]
    assert len(plan["passes"]) == len(state.plan.summary.passes) and not any(p["now"] for p in plan["passes"])
    assert plan["litres"] == round(sum(state.plan.summary.delivered_l.values())) > 0
    st, at = _begun(state, settings, now)
    night = _everyday(settings, st, at)["tonight"]
    assert [(p["zone"], p["now"]) for p in night["passes"]] == [("lawn", True)] and night["litres"] == 0


def test_the_day_whose_night_a_forced_now_used_up_says_so(settings):
    """Its own mark, not "no record" (D-89); water given that day, by whoever, still comes first."""
    before = YESTERDAY - dt.timedelta(days=1)
    forced = dataclasses.replace(_night(before, stopped="cut"), took=YESTERDAY)
    want = ("paused", "off", "a forced watering took its place")
    assert _marked(settings, nights=(forced,)) == want
    assert _marked(settings, nights=(forced,), runs=(_run(YESTERDAY, "manual"),))[0] == "watered"
    today = dataclasses.replace(S.new(settings, NOON), nights=(dataclasses.replace(forced, took=TODAY),))
    last = home.days(today, "lawn", TODAY)[-1]
    assert (last["day"], last["kind"]) == (TODAY.isoformat(), "paused")            # today's place is taken: it is over
