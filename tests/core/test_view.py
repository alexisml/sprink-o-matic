"""The panel's data (D-45): the simple view for every user, the debug view for administrators.

The recorded fixtures in tests/fixtures/panel are made here, so the frontend's tests use data the backend
really gives: set UPDATE_PANEL_FIXTURES=1 to write them again after a deliberate change."""
import dataclasses
import datetime as dt
import json
import os
import pathlib

import pytest
from sprink_o_matic.core import codec, messages, view
from sprink_o_matic.core import state as S
from sprink_o_matic.core.messages import Join, Message
from sprink_o_matic.core.model import Mode

from tests.core.test_sim import FIRST, TZ, run
from tests.core.test_sim import settings as _sim_settings  # noqa: F401 - the fixture

# Inputs as `Inputs.read_all` gives them (tests/ha/test_panel.py checks the shape against the real thing):
# a list of rows per input, one per entity; a multiple input has several; one here is stale
INPUTS = {
    "temperature": [{"entity": "sensor.t", "state": "28.0", "unit": "°C", "age_min": 0.5, "max_age_min": None,
                     "fresh": True}],
    "wind": [{"entity": "sensor.wind", "state": "9.0", "unit": "km/h", "age_min": 22.0, "max_age_min": 15,
              "fresh": False}],
    "pause_while_on": [{"entity": "switch.pump", "state": "off", "unit": None, "age_min": 300.0, "max_age_min": None,
                        "fresh": True},
                       {"entity": "switch.hose", "state": None, "unit": None, "age_min": None, "max_age_min": None,
                        "fresh": False}],
    "lawn.valve": [{"entity": "switch.valve_1", "state": "off", "unit": None, "age_min": 61.0, "max_age_min": None,
                    "fresh": True}],
}
FIXTURES = pathlib.Path(__file__).parents[1] / "fixtures" / "panel"
ROOT = pathlib.Path(__file__).parents[2] / "custom_components" / "sprink_o_matic"
settings = _sim_settings


@pytest.fixture
def after(settings):
    """Two summer days and nights, then the next evening: last night in the books."""
    res = run(settings, FIRST, 2)
    return res.state, dt.datetime.combine(FIRST + dt.timedelta(days=2), dt.time(20), TZ)


def _table(lang):
    if lang == "en":
        return None
    return json.loads((ROOT / "messages" / f"{lang}.json").read_text())


def test_simple_has_every_zone_in_order_and_what_each_needs(settings, after):
    state, now = after
    v = view.simple(settings, state, now)
    assert [z["key"] for z in v["zones"]] == ["lawn", "verge"]
    lawn = v["zones"][0]
    assert lawn["name"] == "Lawn" and lawn["deficit_mm"] == round(state.deficits["lawn"], 1)
    assert lawn["due_mm"] == 9 and lawn["paused"] is False and lawn["skipped"] is False
    assert lawn["water_l"] == round(state.water_l.get("lawn", 0.0))
    assert v["mode"] == state.mode.value and v["last_night"]["night"] == state.nights[-1].night.isoformat()
    assert v["money"]["spent"] == round(S.money(state, settings, now.date()).spent, 2)
    assert v["tank"]["capacity_l"] == 2000 and v["alert"] is None


def test_tonight_is_the_plan_until_the_night_begins_then_the_night(settings, after):
    state, now = after
    assert view.simple(settings, state, now)["tonight"]["night"] == state.nights[-1].night.isoformat()
    plan = S.Plan(now, dataclasses.replace(state.nights[-1], night=now.date()), 12.5)
    v = view.simple(settings, dataclasses.replace(state, plan=plan), now)["tonight"]
    assert v["plan"] is True and v["night"] == now.date().isoformat() and v["cost"] == 12.5
    assert S.shown_plan(dataclasses.replace(state, plan=plan)) is plan
    begun = dataclasses.replace(state, plan=plan, night=dataclasses.replace(state.night, night=now.date()))
    assert S.shown_plan(begun) is None and view.simple(settings, begun, now)["tonight"]["plan"] is False


def test_debug_has_the_whole_trace_the_gaps_the_inputs_and_the_state(settings, after):
    state, now = after
    d = view.debug(settings, state, now, inputs=INPUTS)
    trace = state.nights[-1].trace
    assert len(d["last_night"]["trace"]["run"]) == len(trace.run)
    step = d["last_night"]["trace"]["run"][0]
    assert set(step) >= {"check", "outcome", "rule", "inputs", "effect", "at", "text"}
    assert d["inputs"] == INPUTS and d["last_hour"] == state.last_hour.isoformat()
    rest = {k: v for k, v in d["state"].items() if k not in ("night", "plan", "nights")}
    loaded = codec.load(S.State, rest, strict=False)                          # the raw state, as stored
    assert (loaded.deficits, loaded.tank, loaded.memory) == (state.deficits, state.tank, state.memory)


def test_render_puts_words_in_place_of_messages_anywhere():
    data = {"a": Message("why.resting"), "b": [Join((Message("why.resting"), Message("why.resting")), "joiner")],
            "c": {"d": None, "e": 1.5}}
    out = view.render(data, None)
    assert out["a"] == messages.render(Message("why.resting")) and isinstance(out["b"][0], str)
    assert out["c"] == {"d": None, "e": 1.5}
    json.dumps(out)


@pytest.mark.parametrize(("name", "lang"), [("simple", "en"), ("simple", "es"), ("debug", "en")])
def test_the_recorded_fixtures_are_what_the_backend_gives(settings, after, name, lang):
    """The debug view's words are the trace's, in English in every language: one fixture."""
    state, now = after
    state = dataclasses.replace(state, mode=Mode.DRY_RUN)
    data = view.simple(settings, state, now) if name == "simple" else view.debug(
        settings, state, now, inputs=INPUTS)
    got = json.dumps(view.render(data, _table(lang)), indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    path = FIXTURES / (f"{name}.{lang}.json" if name == "simple" else f"{name}.json")
    if os.environ.get("UPDATE_PANEL_FIXTURES"):
        path.write_text(got)
    assert path.read_text() == got, "run with UPDATE_PANEL_FIXTURES=1 after a deliberate change"


# ---- review: no runs ledger and no repeated traces in debug; the ledger paged on request ----

def test_debug_leaves_out_the_runs_and_the_traces_it_already_shows(settings, after):
    state, now = after
    d = view.debug(settings, state, now, inputs=INPUTS)
    assert "runs" not in d["state"] and d["runs_count"] == len(state.runs) > 0
    assert d["state"]["night"]["trace"] is None and all(s["trace"] is None for s in d["state"]["nights"])
    assert len(json.dumps(view.render(d, None))) < 60_000


def test_the_ledger_is_paged_newest_first(settings, after):
    state, _ = after
    page = view.ledger(state, offset=0, limit=4)
    assert page["total"] == len(state.runs) and page["offset"] == 0 and len(page["runs"]) == 4
    assert page["runs"][0] == codec.dump(state.runs[-1])
    rest = view.ledger(state, offset=4, limit=1000)
    assert len(rest["runs"]) == len(state.runs) - 4 and rest["runs"][-1] == codec.dump(state.runs[0])
    assert view.ledger(state, offset=len(state.runs), limit=10)["runs"] == []


def test_the_simple_view_is_small(settings, after):
    state, now = after
    assert len(json.dumps(view.render(view.simple(settings, state, now), None))) < 4_000


def test_a_push_waits_for_a_change_worth_showing(settings, after):
    """The simple view is pushed when its content changes; the tank's figures count in 10 L steps (the
    house draws a litre at a time all day), and the time it was made doesn't count."""
    state, now = after
    made = view.render(view.simple(settings, state, now), None)
    a = {**made, "tank": {**made["tank"], "level_l": 1000, "available_l": 800}}
    b = {**a, "at": "later", "tank": {**a["tank"], "level_l": 1004, "available_l": 796}}
    assert view.TANK_PUSH_STEP_L == 10 and view.push_key(a) == view.push_key(b)
    c = {**a, "tank": {**a["tank"], "level_l": 1010}}
    assert view.push_key(a) != view.push_key(c)
    assert view.push_key({**a, "mode": "off"}) != view.push_key(a)
