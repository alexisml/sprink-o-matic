"""What is kept between restarts, as an older release reads it (core/stored.py): made-up nights throughout."""
import copy
import dataclasses
import datetime as dt
import json

import pytest
from sprink_o_matic.core import night, stored
from sprink_o_matic.core import state as S
from sprink_o_matic.core.messages import EN

from tests.core.test_sim import settings as _settings  # noqa: F401 - the fixture

settings = _settings
NOW = dt.datetime(2027, 1, 20, 12, tzinfo=dt.UTC)
# the ways a night stops that 2026.12.8 has a sentence for; a new one needs an entry in `stored.NEAREST`
KNOWN = {"window_closed", "no_time", "window_empty", "no_sun_times", "device_offline", "device_unreachable",
         "valve_stuck", "daily_cap", "cut", "mode_changed", "failed", "valve_did_not_open", "valve_did_not_close",
         "another_valve"}


def _stopped(settings, stop):
    first = NOW.date()
    n = night.NightState(night=first, phase=night.Phase.DONE, stopped=stop, pressed=True, ended=NOW,
                         took=first + dt.timedelta(days=1))
    s = night.Summary(night=first, verdicts={}, reasons={}, delivered_l={}, short_l={"lawn": 500.0}, waits_min={},
                      stopped=stop, dry_run=False, estimated=False, took=n.took)
    return dataclasses.replace(S.new(settings, NOW), night=n, nights=(s, dataclasses.replace(s, stopped=None)))


@pytest.mark.parametrize("stop", [*night.Stop, None])
def test_every_stop_is_kept_as_one_the_release_before_knows_and_comes_back_whole(settings, stop):
    state = _stopped(settings, stop)
    data = json.loads(json.dumps(stored.dump(state)))
    kept = {n["stopped"] for n in (data["night"], *data["nights"])} - {None}
    assert kept <= KNOWN and all(f"stop.{k}" in EN for k in kept)
    before = copy.deepcopy(data)
    assert stored.load(data, S.new(settings, NOW)) == (state, ()) and data == before


def test_only_a_stop_the_release_before_lacks_is_kept_under_two_names(settings):
    data = stored.dump(_stopped(settings, night.Stop.FORCE_GAVE_UP))
    assert (data["night"]["stopped"], data["night"]["stopped_as"]) == ("window_closed", "force_gave_up")
    assert [n.get("stopped_as") for n in data["nights"]] == ["force_gave_up", None]
    assert "stopped_as" not in stored.dump(_stopped(settings, night.Stop.CUT))["night"]


def _kept(settings) -> tuple[dict, S.State]:
    """A state with something in each part, and what the store has of it."""
    run = S.Run(NOW - dt.timedelta(days=1), "lawn", 12.0, 300.0, "auto", night=NOW.date())
    st = dataclasses.replace(
        _stopped(settings, night.Stop.CUT), mode=S.Mode.LIVE, deficits={"lawn": 7.5, "verge": 2.0},
        last_hour=NOW, runs=(run, dataclasses.replace(run, zone="verge")), names={"lawn": "Lawn"},
        paused=frozenset({"verge"}))
    return json.loads(json.dumps(stored.dump(st))), st


def test_the_stops_are_the_only_thing_a_missing_night_needs(settings):
    data = stored.dump(S.new(settings, NOW))
    st, lost = stored.load({k: v for k, v in data.items() if k != "nights"}, S.new(settings, NOW))
    assert (st, lost) == (S.new(settings, NOW), ())             # a later field: an older release's store has none


def test_every_field_is_in_one_part_and_each_part_has_its_words():
    named = [f for part in stored.PARTS.values() for f in part]
    assert sorted(named) == sorted(f.name for f in dataclasses.fields(S.State))
    assert all(f"stored.{part}" in EN for part in (*stored.PARTS, stored.ALL))
    assert stored.WATERING <= {*stored.PARTS, stored.ALL}


@pytest.mark.parametrize("name", [f.name for f in dataclasses.fields(S.State)])
@pytest.mark.parametrize("bad", [None, "?", 5, [None], {"a": None}], ids=str)
def test_a_part_that_cant_be_read_is_named_and_the_rest_stays(settings, name, bad):
    """Whatever a field has, the state loads, saves and loads again; what changed is its own part's, and it is named."""
    data, st = _kept(settings)
    fresh = S.new(settings, NOW)
    got, lost = stored.load(data | {name: bad}, fresh)
    part = next(p for p, fields in stored.PARTS.items() if name in fields)
    assert set(lost) <= {part}
    changed = {f.name for f in dataclasses.fields(S.State) if getattr(got, f.name) != getattr(st, f.name)}
    assert changed <= set(stored.PARTS[part])
    assert lost or changed <= {name}
    assert stored.load(json.loads(json.dumps(stored.dump(got))), fresh) == (got, ())


@pytest.mark.parametrize("name", ["installed", "mode", "deficits", "last_hour", "tank", "runs", "night"])
def test_an_empty_value_where_one_is_required_is_not_taken_for_one(settings, name):
    data, _ = _kept(settings)
    got, lost = stored.load(data | {name: None}, fresh := S.new(settings, NOW))
    assert len(lost) == 1 and getattr(got, name) == getattr(fresh, name)
    assert stored.load({k: v for k, v in data.items() if k != name}, fresh)[1] == lost        # nor a missing one


@pytest.mark.parametrize("name", sorted({f.name for f in dataclasses.fields(S.State)} - stored.ALWAYS))
def test_one_that_an_older_release_never_stored_costs_no_other(settings, name):
    data, st = _kept(settings)
    fresh = S.new(settings, NOW)
    got, lost = stored.load({k: v for k, v in data.items() if k != name}, fresh)
    assert (got, lost) == (dataclasses.replace(st, **{name: getattr(fresh, name)}), ())


def test_an_empty_value_inside_a_part_is_found_too(settings):
    data, _ = _kept(settings)
    data["deficits"]["lawn"] = None
    got, lost = stored.load(data, fresh := S.new(settings, NOW))
    assert lost == ("dryness",)
    assert (got.deficits, got.last_hour) == (fresh.deficits, fresh.last_hour)     # worked out again from the station


@pytest.mark.parametrize(("change", "part"), [
    ({"rain_days": [["2027-01-19"]]}, "weather"), ({"rain_days": [["2027-01-19", True]]}, "weather"),
    ({"last_hour": 5}, "dryness"), ({"deficits": {"lawn": "4.0"}}, "dryness"),
    ({"deficits": {"lawn": True}}, "dryness"), ({"night": {"outages": "2"}}, "night"),
    ({"last_hour": "2027-01-20T11:00:00"}, "dryness"), ({"last_hour": "2027-01-20"}, "dryness"),   # no time zone
    ({"rains": [["2027-01-19T09:00:00", 3.0]]}, "weather")])
def test_a_value_of_another_kind_or_length_is_no_value(settings, change, part):
    data, _ = _kept(settings)
    assert stored.load(data | change, S.new(settings, NOW))[1] == (part,)


def test_the_settings_that_last_worked_are_kept_as_they_are(settings):
    kept = {"settings": {"budget": {"summer": 3000}, "zones": [{"key": "lawn"}]}, "entities": {"gust": None}}
    data, _ = _kept(settings)
    got, lost = stored.load(data | {"options": kept}, S.new(settings, NOW))
    assert (got.options, lost) == (kept, ())


@pytest.mark.parametrize("bad", [{}, {"$message": 5, "params": {}}, {"$message": "why.cut", "params": None},
                                 {"$message": "why.cut", "params": {"x": {"$join": 5, "sep": "comma"}}},
                                 {"$message": "why.cut", "params": {"x": {"$name": None}}},
                                 {"$message": "why.cut", "params": {"x": "1"}, "figures": {"x": 5}}])
def test_a_damaged_sentence_is_found_too(settings, bad):
    data, _ = _kept(settings)
    data["night"]["reasons"] = {"lawn": bad}
    assert stored.load(data, S.new(settings, NOW))[1] == ("night",)


def test_what_is_lost_and_watering_rests_on_ends_the_way_back(settings):
    """Off until it is chosen again, whatever the settings had put off."""
    held = dataclasses.replace(S.new(settings, NOW), mode=S.Mode.OFF, held=S.Mode.LIVE)
    assert stored.after(held, ("tank",)).held is None and stored.after(held, ("weather",)).held is S.Mode.LIVE
    assert stored.holds(("weather", "tank")) and not stored.holds(("weather",)) and not stored.holds(())


@pytest.mark.parametrize("part", sorted(stored.WATERING))
def test_each_part_that_watering_rests_on_turns_the_mode_off(settings, part):
    live = dataclasses.replace(S.new(settings, NOW), mode=S.Mode.LIVE)
    assert stored.after(live, (part,)).mode is S.Mode.OFF


def test_the_parts_that_watering_rests_on():
    """How much, when, for what money, which valves, and what the person said."""
    assert stored.WATERING == {"mode", "dryness", "watered", "books", "tank", "night", "valves", "choices", "all"}


def test_one_run_that_cant_be_read_leaves_the_others(settings):
    data, st = _kept(settings)
    data["runs"][0]["minutes"] = None
    got, lost = stored.load(data, S.new(settings, NOW))
    assert got.runs == st.runs[1:] and lost == ("books",)


@pytest.mark.parametrize("data", [[], "x", 3, [1]], ids=str)
def test_a_store_that_is_no_state_starts_over(settings, data):
    fresh = S.new(settings, NOW)
    assert stored.load(data, fresh) == (fresh, (stored.ALL,))


def test_what_was_lost_before_is_still_told(settings):
    data, st = _kept(settings)
    fresh = S.new(settings, NOW)
    first = stored.after(*stored.load(data | {"tank": None}, fresh))
    assert (first.mode, first.lost) == (S.Mode.OFF, ("tank",))            # nothing waters on a tank nobody knows
    again = stored.after(*stored.load(json.loads(json.dumps(stored.dump(first))) | {"probe_now": 3}, fresh))
    assert again.lost == ("tank", "probes")
    kept = stored.after(*stored.load(data | {"probe_now": 3}, fresh))
    assert (kept.mode, kept.lost) == (st.mode, ("probes",))               # watering doesn't rest on it
    assert stored.after(st, ()) is st
