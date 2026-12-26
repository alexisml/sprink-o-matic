"""The settings' readers never raise on anything stored, and name what they can't use (F-226, F-236): every kind of
wrong thing at every place of the settings table (`tests/damage.py`). Through Home Assistant: `ha/test_damage.py`."""
import copy
import dataclasses
import datetime as dt
import functools
import json
import re

import pytest
from sprink_o_matic.core import codec, coverage, messages, report, water
from sprink_o_matic.core import fields as F
from sprink_o_matic.core import night as night_mod
from sprink_o_matic.core import state as S
from sprink_o_matic.core.force import Force, Kind
from sprink_o_matic.core.model import Settings

from tests.core.test_fields import ES, HOME, _within
from tests.core.test_window import steady
from tests.damage import GONE, WRONG, Damage, at, kinds, numbers, places, row_at, several, whole

WHOLE = whole()
PLACES = places(WHOLE)


NOW = dt.datetime(2027, 1, 20, 12, 0, tzinfo=dt.UTC)
MONTHS = (1, 6, 12)
SUN = steady(tz=dt.UTC)


@functools.cache                                       # many shapes read as the same settings
def _runs(read: str) -> None:
    """All that reads the settings later: they load, and the next night and one forced now are planned, stepped through
    to their end, and told, in the hottest month, the coldest and the last."""
    s = Settings.from_dict(json.loads(read))
    json.dumps(codec.dump(s), allow_nan=False, default=str)
    if (short := coverage.check(s, 300)) is not None:
        coverage.says(short)
    night_mod.year(s.window, dt.UTC, SUN, NOW.date(), s.waits.run_min)
    for month in MONTHS:
        now = NOW.replace(month=month)
        state = S.new_day(S.new(s, now, fill_sensor=False), s, now.date())
        S.hours(state, s, [S.Hour(now - dt.timedelta(hours=h)) for h in range(48)], dt.UTC)
        state = dataclasses.replace(S.tank_full(state, s, now), deficits={z.key: 300.0 for z in s.zones})
        for window, force in ((S.next_night(now, s, dt.UTC, SUN, state), None),
                              (S.now_window(state, s, now, dt.UTC, SUN), Force(Kind.FORCE))):
            p = S.plan(state, s, now, window, S.Outlook(), tz=dt.UTC, force=force)
            json.dumps([report.force_rows(s, p), p.cost], allow_nan=False)
            for table in (messages.EN, ES):
                messages.render(report.plan(s, p, off=False), table)
            begun = S.begin_night(state, s, window.night, window.end, S.Outlook(), window=window, tz=dt.UTC)
            S.apply_night(begun, s, *night_mod.step(begun.night, night_mod.Snapshot(
                window.start or now, 1000.0, 0.0, 0.0), s, begun.mode, water.flows(s, {})), "sim")


def _holds(d: Damage) -> tuple[dict, list[F.Problem]]:
    """What must be true of any settings stored; returns them as the forms show them, and what was left out."""
    stored = d.options.get("settings")
    before = repr(stored)
    with _within(5):
        refused, stops = F.check(stored), F.unusable(stored)
        plain, used, left = F.usable(stored, 0)
        F.minimal(plain), F.new_problems(plain, plain)
    assert repr(stored) == before, d.said                                       # only copies are changed
    if not stops:                                                               # what is let in works, all of it
        with _within(20):
            _runs(json.dumps(F.resolve(stored, HOME), allow_nan=False))
    assert _named(refused) == _named(left + F.check(plain)), d.said             # one rule: Configure names the same
    assert F.usable(plain, used)[1:] == (used, []), d.said                      # what is left can all be shown
    for table in (messages.EN, ES):
        said = [messages.render(F.refusal(p), table) for p in (refused, stops, left)]
        assert not re.search(r"Error|__|problem\.|options\.", " ".join(said)), (d.said, said)
    return plain, left


def _named(problems: list[F.Problem]) -> set[tuple]:
    """The settings refused, by their place. A key nothing can use, or two zones have, is one problem of the zones, and
    a window edge's time and sun event are one choice; what a part of another shape should hold is that part's."""
    named = {("zones",) if p.place[-1] == "key" or p.code in ("duplicate_key", "no_zones") else
             p.place[:2] if p.place[-1] in ("at", "sun") else p.place for p in problems}
    return {("settings",)} if ("settings",) in named else {
        at for at in named if not any(at[:n] in named for n in range(1, len(at)))}


def _same(place: tuple, value) -> object:
    """A value as it is compared: in its plain form where a row has it."""
    f = row_at(place)
    return value if f is None or value is None or value == [] else F.parse(f, value)


@pytest.mark.parametrize("place", PLACES, ids=lambda p: ".".join(map(str, p)))
def test_one_wrong_thing_anywhere_is_named_and_nothing_else_changes(place):
    for d in kinds(WHOLE, place):
        plain, left = _holds(d)
        named = {p.place for p in left} | {p.place for p in F.check(plain)}
        where, now = d.at[1:], at(d.options, d.at)
        if not where:
            continue
        kept = F.value_at(plain, where)
        if now is not GONE and (row := row_at(where)) and not (row.nullable and now in (None, "", "  ", [])):
            assert where in named or kept is not None and _same(where, now) == kept, d.said
        for other in PLACES:                                       # all the rest is as it was
            other = other[1:]
            if row_at(other) is None or other[:len(where)] == where[:len(other)] or where[:-1] == other[:-1] \
                    and d.said.endswith("one part up") or other[-1] == "key" and place[-1] == "key":
                continue
            if where[:1] == ("zones",) and len(where) < 3 or where[:1] == other[:1] == ("window",):
                continue                                           # the zones move up; an edge is whole
            assert F.value_at(plain, other) == _same(other, F.value_at(d.options["settings"], other)), (d.said, other)


@pytest.mark.parametrize("f", [f for f in F.FIELDS if f.per_zone and f.kind == "number"], ids=lambda f: f.path)
def test_every_zone_at_an_end_of_a_range_is_named_or_runs(f):
    """One small zone hides among the others: the night's figures are made of all of them together."""
    for said, value in numbers(f).items():
        options = copy.deepcopy(WHOLE)
        for z in options["settings"]["zones"]:
            z[f.name] = value
        _holds(Damage(f"every {f.path}: {said}", (), options, None))


@pytest.mark.parametrize("seed", range(40))
def test_several_wrong_things_at_once_are_named(seed):
    for d in several(WHOLE, seed, 50):
        _holds(d)


def test_every_row_is_damaged_in_every_way():
    """What the tests above stand on: the places come from the table, and each gets every wrong value."""
    assert {row_at(p[1:]) for p in PLACES} - {None} == set(F.FIELDS)
    for place in PLACES:
        said = {d.said.split(": ")[1] for d in kinds(WHOLE, place)}
        assert not WRONG.keys() - said and (at(WHOLE, place) is GONE or {"missing", "nested", "as text"} <= said), place


@pytest.mark.parametrize("wrong", ["lots", None, "", [], 5, "inf"])
def test_a_zone_copied_by_hand_keeps_its_values_apart(wrong):
    """Two zones have one key: each keeps its own area, and the copy gets a key, so that it can be put right."""
    settings = copy.deepcopy(WHOLE["settings"])
    settings["zones"].append(settings["zones"][0] | {"name": "Copied", "area_m2": wrong})
    assert F.unusable(settings)                                                 # they'd share a valve and a balance
    plain, _, left = F.usable(settings, 7)
    assert [z["key"] for z in plain["zones"]] == ["lawn", "verge", "zone_8"]
    assert plain["zones"][0]["area_m2"] == 300 and plain["zones"][2].get("area_m2") == (5 if wrong == 5 else None)
    assert [p.place for p in left if p.code == "bad_key"] == [("zones", 2, "key")]
    assert {p.place for p in left + F.check(plain)} >= ({("zones", 2, "area_m2")} if wrong != 5 else set())


def test_a_key_of_spaces_is_none():
    settings = copy.deepcopy(WHOLE["settings"])
    settings["zones"][0]["key"], settings["zones"][1]["key"] = "  ", " verge "
    plain, _, left = F.usable(settings, 0)
    assert [z["key"] for z in plain["zones"]] == ["zone_1", "verge"] and [p.path for p in left] == ["zones.zone_1.key"]
    assert [p.path for p in F.unusable(settings)] == ["zones.1.key"]
    assert F.number_zones(settings, None, 0)[0]["zones"][0]["key"] == "zone_1"


@pytest.mark.parametrize("stored", [10 ** 40, 10 ** 9, -3, 2.0, True, "7", None, [7]])
def test_a_highest_zone_number_that_is_none_counts_from_the_zones(stored):
    """A longer one would give a key whose number nothing reads back, so the next zone's would be the same."""
    assert F.highest_given(stored) == 0 and F.highest_given(7) == 7


@pytest.mark.parametrize(("path", "written", "read"), [
    ("tariff.flat", "5 50\n10 100", [[5, 50], [10, 100]]), ("tariff.flat", "  ", []),
    ("budget.summer_months", 5, [5]), ("budget.summer", "3000", 3000), ("budget.reading_day", "4", 4)])
def test_what_is_accepted_loads_however_it_is_written(path, written, read):
    """The check took these and the model didn't: the setup stopped, and nothing said why."""
    section, name = path.split(".")
    ways = [Settings.from_dict(F.resolve(WHOLE["settings"] | {section: WHOLE["settings"][section] | {name: v}}, HOME))
            for v in (written, read)]
    assert ways[0] == ways[1] and not F.unusable(WHOLE["settings"] | {
        section: WHOLE["settings"][section] | {name: written}})
