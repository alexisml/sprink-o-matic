"""The settings change while a night is under way: the rest of it follows the new ones (F-232, D-68)."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import codec
from sprink_o_matic.core import fields as F
from sprink_o_matic.core import force as force_mod
from sprink_o_matic.core import night as night_mod
from sprink_o_matic.core import state as S
from sprink_o_matic.core.budget import Run
from sprink_o_matic.core.model import Mode, Settings
from sprink_o_matic.core.planner import ZoneMemory
from sprink_o_matic.core.rain import Source

from ..conftest import GENERIC

TZ = dt.timezone(dt.timedelta(hours=-3))
NIGHT = dt.date(2026, 12, 10)
START = dt.datetime(2026, 12, 10, 0, 5, tzinfo=TZ)
MIN = dt.timedelta(minutes=1)
WINDOW = {"start": {"at": "00:05"}, "end": {"at": "06:00"}}


def sun(day):
    return night_mod.Sun(dt.datetime.combine(day, dt.time(5, 30), TZ), dt.datetime.combine(day, dt.time(20), TZ))


def made(**changes) -> Settings:
    """The made-up settings with some changed, by path (a zone's by its key)."""
    data = F.copy({**GENERIC, "window": WINDOW, "supply": {"type": "unlimited"}})
    for path, value in changes.items():
        group, *rest = path.split("__")
        node = next(z for z in data["zones"] if z["key"] == rest[0]) if group == "zones" else data.setdefault(group, {})
        node[rest[-1]] = value
    return Settings.from_dict(data)


def fresh(settings: Settings, **changes) -> S.State:
    return dataclasses.replace(S.new(settings, START - 5 * MIN), mode=Mode.LIVE,
                               **{"deficits": {"lawn": 12.0, "verge": 10.0}} | changes)


def begun(settings: Settings, outlook: S.Outlook | None = None, **changes) -> S.State:
    w = night_mod.window(NIGHT, settings.window, TZ, sun)
    return S.begin_night(fresh(settings, **changes), settings, NIGHT, w.end, outlook or S.Outlook(), window=w, tz=TZ)


def ran(state: S.State, settings: Settings, zone: str, minutes: float, at: dt.datetime = START) -> S.State:
    """A pass of ours of `minutes` that began `at`, booked, off what the night owes."""
    lpm = settings.zone(zone).estimate_lpm
    state = S.book(state, settings, zone, at + minutes * MIN, minutes, "auto", night=NIGHT)
    n = state.night
    return dataclasses.replace(state, night=dataclasses.replace(
        n, owed_l={**n.owed_l, zone: n.owed_l[zone] - minutes * lpm},
        delivered_l={**n.delivered_l, zone: n.delivered_l.get(zone, 0.0) + minutes * lpm}))


def replan(state: S.State, was: Settings, settings: Settings, at: dt.datetime = START + 60 * MIN) -> S.State:
    return S.replan(state, was, settings, at, TZ, sun)


CHANGES = [{"night__max_l": 2000}, {"zones__lawn__dose_max_mm": 4}, {"zones__verge__area_m2": 90},
           {"budget__summer": 1, "budget__winter": 1, "budget__year": 1}, {"zones__verge__due_mm": 15},
           {"zones__lawn__max_night_l": 700}, {"zones__verge__weight": 3, "night__max_l": 2500},
           {"window__end": {"at": "02:00"}}]


def test_a_night_replanned_trusts_the_probes_as_it_began():
    """A young calibration had a part of the trust then; it isn't taken for a whole one, nor for what it has now."""
    was, new = made(probes__trust=80), made(probes__trust=80, zones__lawn__dose_max_mm=9)
    young = {"deficits": {"lawn": 12.0, "verge": 0.0}, "probe_now": {"lawn": 6.0}, "probe_sure": {"lawn": 0.5}}
    state = dataclasses.replace(begun(was, **young), probe_sure={"lawn": 1.0})
    got = replan(state, was, new, START + MIN).night
    assert got.owed_l["lawn"] == begun(new, **young).night.owed_l["lawn"] > 0
    assert begun(new, **young | {"probe_sure": {}}).night.owed_l.get("lawn", 0) != got.owed_l["lawn"]


@pytest.mark.parametrize("change", CHANGES, ids=str)
def test_a_change_before_any_water_gives_the_night_it_would_have_begun(change):
    was, new = made(), made(**change)
    got, whole = replan(begun(was), was, new, START + MIN).night, begun(new).night
    assert got.owed_l != begun(was).night.owed_l or got.window_end != begun(was).night.window_end
    assert ({k: v for k, v in got.owed_l.items() if v}, got.window_end, got.verdicts, got.reasons, got.limit) \
        == (whole.owed_l, whole.window_end, whole.verdicts, whole.reasons, whole.limit)


@pytest.mark.parametrize("change", CHANGES[:-1], ids=str)
def test_what_a_zone_had_tonight_comes_off_its_new_part(change):
    """Ours and someone else's, though both already lowered its dryness and ours the money."""
    was, new = made(), made(**change)
    state = ran(begun(was), was, "lawn", 20)
    state, _ = S.book_outside(state, was, "verge", START + 40 * MIN, 4, night=NIGHT)
    got, whole = replan(state, was, new).night, begun(new).night
    had = {"lawn": 500.0, "verge": 100.0}
    before = state.night.owed_l
    for z, litres in had.items():
        same = whole.owed_l.get(z, 0.0) == begun(was).night.owed_l[z]
        assert got.owed_l[z] == pytest.approx(before[z] if same else max(whole.owed_l.get(z, 0.0) - litres, 0.0)), z


def test_a_change_that_decides_nothing_tonight_moves_nothing():
    was = made()
    state = ran(begun(was), was, "lawn", 20)
    # hours of dryness since, a pause, a zone dropped tonight: none of it is the settings'
    state = dataclasses.replace(state, deficits={"lawn": 30.0, "verge": 30.0}, paused=frozenset({"verge"}),
                                night=dataclasses.replace(state.night, owed_l={**state.night.owed_l, "verge": 0.0}))
    for new in (made(waits__gust_kmh=30), made(zones__lawn__name="Front"), was):
        assert replan(state, was, new) is state


def test_a_lower_maximum_counts_what_was_given_and_the_pass_under_way():
    """1500 L given and 350 L under way of a new 1700 L: that pass ends as planned, and nothing else is owed."""
    was, new = made(), made(night__max_l=1700)
    state = ran(begun(was), was, "lawn", 60)
    w = night_mod.Watering("verge", 2, START + 61 * MIN, 14, 25.0, seen_open=True)
    state = dataclasses.replace(state, night=dataclasses.replace(state.night, watering=w))
    got = replan(state, was, new, START + 65 * MIN).night
    assert got.watering == w and got.owed_l == {"lawn": 0.0, "verge": 350.0}
    assert got.trace.run[-1].text.endswith("; lawn 0 still owed (was 1500), verge 350 still owed (was 2000)")
    assert got.limit["room_l"] == 1700 and "the settings changed" in got.trace.run[-1].text


def test_past_a_lower_maximum_the_last_zones_lose_first():
    def three(settings: Settings) -> Settings:
        return dataclasses.replace(settings, zones=(*settings.zones, dataclasses.replace(
            settings.zones[1], key="pots", name="Pots", valve=3)))
    was, new, dry = three(made(night__max_l=3000)), three(made(night__max_l=1500)), {"lawn": 12, "verge": 10, "pots": 9}
    state = ran(begun(was, deficits=dry), was, "lawn", 45)                   # 1125 L, more than its new part
    got, whole = replan(state, was, new).night, begun(new, deficits=dry).night
    assert got.owed_l["verge"] == whole.owed_l["verge"] and 0 < got.owed_l["pots"] < whole.owed_l["pots"]
    assert sum(got.owed_l.values()) == pytest.approx(375)


def test_a_higher_maximum_gives_the_rest_and_a_zone_not_due_before_may_water():
    was, new = made(night__max_l=1000), made()
    state = ran(begun(was), was, "lawn", 20)
    assert sum(replan(state, was, new).night.owed_l.values()) == pytest.approx(
        sum(begun(new).night.owed_l.values()) - 500)
    was = made(zones__verge__due_mm=15)
    assert "verge" not in begun(was).night.owed_l
    got = replan(begun(was), was, made()).night
    assert got.owed_l["verge"] == begun(made()).night.owed_l["verge"] and set(got.order) == {"lawn", "verge"}


@pytest.mark.parametrize(("window", "end"), [
    ({"start": {"at": "00:05"}, "end": {"at": "02:30"}}, dt.datetime(2026, 12, 10, 2, 30, tzinfo=TZ)),
    ({"start": {"at": "00:05"}, "end": {"at": "00:30"}}, START + 60 * MIN),                     # already over: now
    ({"start": {"at": "22:00"}, "end": {"at": "05:00"}}, dt.datetime(2026, 12, 10, 5, tzinfo=TZ)),   # last evening's
    ({"start": {"at": "03:00"}, "end": {"at": "05:00"}}, START + 60 * MIN),                     # not open yet: now
    ({"start": {"at": "00:05"}, "end": {"sun": "sunrise", "offset_min": -30}},
     dt.datetime(2026, 12, 10, 5, tzinfo=TZ)),
])
def test_the_night_ends_with_the_window_open_now(window, end):
    was = made()
    new = dataclasses.replace(was, window=made(window__start=window["start"], window__end=window["end"]).window)
    got = replan(begun(was), was, new).night
    assert got.window_end == end and got.owed_l == begun(was).night.owed_l
    if end == START + 60 * MIN:
        snap = night_mod.Snapshot(now=end, tank_available_l=float("inf"), wind_mean_kmh=0, gust_kmh=0)
        done, _ = night_mod.step(got, snap, new, Mode.LIVE, {})
        assert done.stopped == night_mod.Stop.WINDOW_CLOSED


def test_a_force_kept_for_another_night_isn_t_this_one_s():
    """This night began by its window, so a new window moves its end."""
    was, new = made(), made(window__end={"at": "02:00"})
    other = force_mod.Force(force_mod.Kind.FORCE, night=NIGHT + dt.timedelta(days=1), mode=Mode.LIVE)
    state = begun(was, forced=other)
    assert state.forced == other and not state.basis.pressed
    assert replan(state, was, new).night.window_end == begun(new).night.window_end


def test_the_money_spent_before_the_night_still_counts_as_it_is_replanned():
    spent = Run(START - 2 * dt.timedelta(days=1), "verge", 300.0, 14000.0, "auto", night=NIGHT - dt.timedelta(days=2))
    was, new = made(), made(zones__lawn__dose_max_mm=4)
    got, whole = replan(begun(was, runs=(spent,)), was, new).night, begun(new, runs=(spent,)).night
    assert {k: v for k, v in got.owed_l.items() if v} == {k: v for k, v in whole.owed_l.items() if v}
    assert whole.owed_l != begun(new).night.owed_l


def test_a_forced_night_keeps_its_force_and_its_own_end():
    was, new = made(), made(zones__lawn__area_m2=100, window__end={"at": "02:00"})
    force = force_mod.Force(force_mod.Kind.FULL, 4)
    at = dt.datetime(2026, 12, 10, 14, tzinfo=TZ)

    def pressed(settings):
        state = fresh(settings)
        return S.begin_forced(state, settings, S.now_window(state, settings, at, TZ, sun), S.Outlook(), force, tz=TZ)
    got, whole = replan(pressed(was), was, new, at + MIN).night, pressed(new).night
    assert got.owed_l == whole.owed_l == {"lawn": 400.0, "verge": 800.0} and got.budget_l == whole.budget_l
    assert got.window_end == at + dt.timedelta(hours=6) and got.force == "full"


def test_the_trust_changed_counts_with_the_probes_as_the_night_began():
    was, new = made(zones__lawn__dose_max_mm=20), made(zones__lawn__dose_max_mm=20, zones__lawn__trust=100)
    state = begun(was, probe_now={"lawn": 14.0})
    later = dataclasses.replace(state, probe_now={"lawn": 2.0})                                # it has been watered
    got, whole = replan(later, was, new).night, begun(new, probe_now={"lawn": 14.0}).night
    assert got.owed_l == whole.owed_l != state.night.owed_l


WATERED = {"lawn": ZoneMemory(last_watered=NIGHT - dt.timedelta(days=1))}


@pytest.mark.parametrize(("base", "began"), [
    ({}, {"skip": frozenset({"lawn"})}),
    ({"waits__rest_nights": 2}, {"memory": WATERED}),
    ({"waits__forecast_skip_mm": 5}, {"outlook": S.Outlook(forecast_rain_mm=5.5, rain_source=Source.GAUGE)}),
], ids=["skip", "rest nights", "forecast"])
def test_what_held_a_zone_when_the_night_began_still_holds_it(base, began):
    """The skip is spent, the memory written and the forecast gone by then: the night kept what it was decided from."""
    was, new = made(**base), made(**base, night__max_l=700)
    state = begun(was, **began)
    assert state.night.owed_l != begun(was).night.owed_l
    state = dataclasses.replace(state, skip=frozenset(), memory={})
    got, whole = replan(state, was, new, START + MIN).night, begun(new, **began).night
    assert {k: v for k, v in got.owed_l.items() if v} == {k: v for k, v in whole.owed_l.items() if v}
    assert got.verdicts == whole.verdicts and got.owed_l != state.night.owed_l


def test_a_night_that_is_over_isnt_opened_again():
    was, new = made(night__max_l=1000), made()
    state = begun(was)
    state = dataclasses.replace(state, night=dataclasses.replace(state.night, phase=night_mod.Phase.DONE))
    assert replan(state, was, new) is state


def test_another_setting_leaves_the_end_and_a_night_with_no_time_alone():
    was, new = made(), made(night__max_l=2000)
    late = night_mod.window(NIGHT, was.window, TZ, sun).end + 5 * MIN                 # its last pass still ending
    assert replan(begun(was), was, new, late).night.window_end == begun(was).night.window_end
    state = begun(was)
    state = dataclasses.replace(state, night=dataclasses.replace(state.night, no_window="no_time"))
    assert replan(state, was, new) is state


def test_a_zone_removed_or_added_since_the_night_began():
    """One removed (its part done: `zone_in_tonight` keeps the others) gives its share to nobody, and one added
    waits for the next night: neither moves what the others are owed."""
    was = made()
    state = ran(begun(was), was, "lawn", 120)
    alone = dataclasses.replace(was, zones=was.zones[1:])
    pots = dataclasses.replace(was.zones[0], key="pots", name="Pots", valve=3)
    for new in (alone, dataclasses.replace(was, zones=(*was.zones, pots))):
        got = replan(state, was, new)
        assert got.night.owed_l == state.night.owed_l and got.night.order == state.night.order


def test_no_night_or_one_begun_by_an_older_version_is_left_alone():
    was, new = made(), made(night__max_l=1000)
    assert replan(state := fresh(was), was, new) is state
    old = codec.dump(begun(was))
    del old["basis"]
    old = codec.load(S.State, old, strict=False)
    assert replan(old, was, new) is old
    stored = codec.load(S.State, codec.dump(begun(was)), strict=False)                   # a restart since
    assert replan(stored, was, new).night.owed_l == replan(begun(was), was, new).night.owed_l
