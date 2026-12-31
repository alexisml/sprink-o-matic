"""Water someone else gives (F-213): watering done, and not ours to pay for. It comes off tonight's owed litres and
the dryness, never off the night's limit or the money. Whole nights run in the simulator's own step loop, with the
runs booked as Home Assistant's are."""
import dataclasses
import datetime as dt
import json
import pathlib

import pytest
from sprink_o_matic.core import night as N
from sprink_o_matic.core import report, water
from sprink_o_matic.core import state as S
from sprink_o_matic.core import tank as T
from sprink_o_matic.core.budget import Run
from sprink_o_matic.core.messages import Message, Past, render
from sprink_o_matic.core.model import Mode, SupplyType
from sprink_o_matic.core.night import Phase
from sprink_o_matic.core.water import Learned, Measured, Rate

TZ = dt.timezone(dt.timedelta(hours=-3))
NIGHT = dt.date(2026, 12, 17)
START = dt.datetime(2026, 12, 17, 0, 5, tzinfo=TZ)
END = dt.datetime(2026, 12, 17, 6, 30, tzinfo=TZ)
MIN = dt.timedelta(minutes=1)
ES = json.loads((pathlib.Path(report.__file__).parents[1] / "messages" / "es.json").read_text())


@pytest.fixture
def settings(settings):
    """No tank, rest for soaking: one thing at a time. The lawn's most is 10 mm x 300 m2."""
    return dataclasses.replace(settings, supply=dataclasses.replace(settings.supply, type=SupplyType.UNLIMITED),
                               waits=dataclasses.replace(settings.waits, soak_min=5))


def begin(settings, *, mode=Mode.LIVE, lawn=20.0, verge=0.0, **changes):
    s = dataclasses.replace(S.new(settings, START, fill_sensor=True), mode=mode,
                            deficits={"lawn": lawn, "verge": verge}, **changes)
    return S.begin_night(s, settings, NIGHT, END, S.Outlook())


def theirs(state, settings, zone, minutes, end=START + 30 * MIN, **kw):
    return S.book_outside(state, settings, zone, end, minutes, night=NIGHT, **kw)


def ours(state, settings, now=START, until=END):
    """The night goes on from `now`: Live's runs, each booked as its valve closes."""
    while state.night.phase is not Phase.DONE and now <= until:
        w = state.night.watering
        open_valves = frozenset({w.valve}) if w and now < w.ends else frozenset()
        available, filling = S.night_water(state, settings, now)
        snap = N.Snapshot(now=now, tank_available_l=available, tank_filling=filling, open_valves=open_valves,
                          wind_mean_kmh=0.0, gust_kmh=0.0)
        if w and now >= w.ends and not state.night.dry_run:
            state = S.book(state, settings, w.zone, now, w.minutes, "auto", night=NIGHT)
        night, acts = N.step(state.night, snap, settings, state.mode, water.flows(settings, state.learned))
        state = S.apply_night(state, settings, night, acts, "dry_run")
        now += MIN
    return state


def given(state, zone, source=None):
    return sum(r.litres for r in state.runs if r.zone == zone and source in (None, r.source))


def said(acts):
    return [render(a.message) for a in acts]


# ---- what is still owed ---------------------------------------------------------------------------------------

def test_it_comes_off_what_the_zone_is_still_owed(settings):
    st = begin(settings)
    assert st.night.owed_l == {"lawn": 3000}
    st, acts = theirs(st, settings, "lawn", 40)
    assert st.night.owed_l == {"lawn": 2000} and st.night.outside_l == {"lawn": 1000}
    assert said(acts) == ["Lawn: someone else watered about 1000 L, which doesn't count towards tonight's limit "
                          "or the budget; about 2000 L still owed there tonight"]
    step = st.night.trace.run[-1]
    assert (step.check, step.inputs["litres_l"], step.inputs["owed_l"]) == ("outside", 1000, {"lawn": 2000})
    st = ours(st, settings, START + 31 * MIN)
    assert (given(st, "lawn", "manual"), given(st, "lawn", "auto")) == (1000, 2000)
    assert st.nights[-1].outside_l == {"lawn": 1000} and st.nights[-1].short_l == {}


def test_between_our_passes_and_after_the_last(settings):
    st = ours(begin(settings), settings, until=START + 16 * MIN)                      # the first pass: 14 min
    assert st.night.owed_l == {"lawn": 2650} and st.night.watering is None
    st, _ = theirs(st, settings, "lawn", 26, START + 45 * MIN)
    assert st.night.owed_l == {"lawn": 2000}
    assert "2000 still owed of 2650" in st.night.trace.run[-1].text
    st = ours(st, settings, START + 46 * MIN)
    assert given(st, "lawn") == 3000
    after, acts = theirs(st, settings, "lawn", 10, END)                                # the night is done
    assert after.night is st.night and acts == [] and given(after, "lawn") == 3250


@pytest.mark.parametrize(("minutes", "left"), [(118, 50), (120, 0), (200, 0)])
def test_a_zone_given_all_of_it_is_done(settings, minutes, left):
    """Or all but less than a pass. The night then ends, and theirs counts as the zone's watering: it rests."""
    st, _ = theirs(begin(settings), settings, "lawn", minutes, START + 200 * MIN)
    assert st.night.owed_l == {"lawn": left}
    st = ours(st, settings, START + 201 * MIN)
    assert given(st, "lawn", "auto") == 0 and st.night.stopped is None
    assert st.memory["lawn"].last_watered == NIGHT


def test_theirs_and_ours_together_make_a_watering(settings):
    """Neither reaches the minimum dose (5 mm x 300 m2 = 1500 L) alone."""
    st, _ = theirs(begin(settings), settings, "lawn", 50)
    assert st.memory.get("lawn") is None or st.memory["lawn"].last_watered is None
    st = ours(dataclasses.replace(st, night=dataclasses.replace(st.night, owed_l={"lawn": 700.0})), settings,
              START + 31 * MIN)
    assert st.memory["lawn"].last_watered == NIGHT


@pytest.mark.parametrize(("measured", "off"), [
    (None, 1000), (Measured(1200), 1200), (Measured(None, silent=True), 1000),
    (Measured(200), 40 * 25 / 1.5)])                               # under its bound: not believed
def test_by_what_the_run_is_credited(settings, measured, off):
    """One path (F-214): the meter's litres, else the zone's flow x its minutes."""
    st, _ = theirs(begin(settings), settings, "lawn", 40, measured=measured)
    assert st.night.owed_l["lawn"] == pytest.approx(3000 - off) and st.runs[-1].litres == pytest.approx(off)


def test_an_outliers_extra_is_no_water_for_the_zone(settings):
    """A pool filled on the same meter meanwhile: billed, but the zone had its normal rate."""
    st = begin(settings, learned={"lawn": Learned(tuple(Rate(25.0) for _ in range(6)))})
    st, _ = theirs(st, settings, "lawn", 40, measured=Measured(2400))
    assert st.night.owed_l["lawn"] == 2000 and st.runs[-1].billed_l == 2400


def test_a_run_of_unknown_flow_changes_nothing(settings):
    s = settings.with_zone("verge", estimate_lpm=None)
    st = begin(s)
    after, acts = theirs(st, s, "verge", 40)
    assert after.night is st.night and acts == [] and after.runs[-1].litres is None


# ---- the night's limit is on our water ---------------------------------------------------------------------------

def limited(settings, litres):
    return dataclasses.replace(settings, night=dataclasses.replace(settings.night, max_l=litres))


def test_theirs_on_a_zone_not_due_leaves_the_others_all_of_theirs(settings):
    """The limit is 3000 L, the lawn is due 2500 L, and someone gives the verge 1000 L: the lawn still gets its
    2500 L, and the night's 3500 L are shown as such."""
    s = limited(settings, 3000).with_zone("lawn", due_mm=8)
    st, acts = theirs(begin(s, lawn=2500 / 300), s, "verge", 40)
    assert st.night.owed_l == {"lawn": 2500} and st.night.outside_l == {"verge": 1000}
    assert said(acts) == ["Verge: someone else watered about 1000 L, which doesn't count towards tonight's limit "
                          "or the budget; nothing more is owed there tonight"]
    step = st.night.trace.run[-1]
    assert "not counted towards tonight's limit" in step.text and step.inputs["litres_l"] == 1000
    st = ours(st, s, START + 31 * MIN)
    got = given(st, "lawn", "auto")
    assert got == pytest.approx(2500, abs=75) and given(st, "verge", "manual") == 1000     # under a pass is dropped
    sentence = render(report.last_night(s, st.nights[-1]))
    assert "; Verge: wasn't needed (0 of 7 mm), and about 1000 L by someone else. " in sentence
    assert sentence.endswith(f"In all about {got + 1000:.0f} L: about {got:.0f} L ours and about 1000 L by "
                             "someone else, which doesn't count towards the limit or the budget.")


def test_theirs_on_a_due_zone_leaves_the_rest_of_the_night_as_it_was(settings):
    s = limited(settings, 4000)
    st = begin(s, lawn=20.0, verge=9.0)
    owed = st.night.owed_l
    assert owed["lawn"] and owed["verge"] and sum(owed.values()) == pytest.approx(4000, abs=25)
    st, _ = theirs(st, s, "lawn", 160, START + 170 * MIN)                                  # 4000 L, all of the limit
    assert st.night.owed_l == {"lawn": 0, "verge": owed["verge"]}
    st = ours(st, s, START + 171 * MIN)
    assert given(st, "verge", "auto") == pytest.approx(owed["verge"], abs=75)              # under a pass is dropped


def test_every_run_of_theirs_comes_off_its_own_zone_alone():
    night = N.NightState(night=NIGHT, phase=Phase.WAITING, order=("lawn", "verge", "beds"), limit={"room_l": 1500},
                         owed_l={"lawn": 500.0, "verge": 400.0, "beds": 300.0})
    for zone in ("pots", "pots", "beds"):
        night, _ = N.outside(night, Run(START, zone, 16, 250.0, "manual", night=NIGHT), {})
    assert night.owed_l == {"lawn": 500, "verge": 400, "beds": 50} and night.outside_l == {"pots": 500, "beds": 250}


@pytest.mark.parametrize("zone", ["lawn", "verge"])
@pytest.mark.parametrize("minutes", [5, 30, 61, 100, 170])
@pytest.mark.parametrize("before", [0, 25, 90])
def test_ours_within_the_limit_and_both_within_the_dose(settings, zone, minutes, before):
    """Whenever it comes and however long: the dose is passed only by a run that passes it alone."""
    s = limited(settings, 4000)
    st = ours(begin(s, lawn=20.0, verge=9.0), s, until=START + before * MIN)
    while st.night.watering:                                                            # they wait for our pass
        before += 1
        st = ours(st, s, START + before * MIN, START + before * MIN)
    had = given(st, "lawn")
    end = START + (before + minutes) * MIN
    st, _ = theirs(st, s, zone, minutes, end)
    st = ours(st, s, end + MIN)
    assert given(st, "lawn") <= max(3000, minutes * 25 + had) + 1
    assert given(st, "lawn", "auto") + given(st, "verge", "auto") <= 4000 + 1


@pytest.mark.parametrize("table", [None, ES], ids=["en", "es"])
def test_a_state_of_255_characters_still_says_why_the_night_stopped(settings, table):
    """Two zones both watered in and left short, waits and the longest reason to stop: the total comes last."""
    s = N.Summary(NIGHT, {"lawn": "water", "verge": "water"}, {}, {"lawn": 1600.0, "verge": 1200.0},
                  {"lawn": 1400.0, "verge": 900.0}, {"soak": 125, "wind": 135}, None, True, True,
                  outside_l={"lawn": 1000.0, "verge": 1300.0})
    for why in N.Stop:
        text = render(report.last_night(settings, dataclasses.replace(s, stopped=str(why))), table)
        reason = render(Past(Message(f"stop.{why}")), table)
        assert reason in text[:255], text
        assert text.endswith(render(report.in_all(s), table))


def test_the_tank_still_limits_what_is_left_for_ours(settings):
    """Theirs is no money, but it is real water: the tank gave it."""
    s = dataclasses.replace(settings, supply=dataclasses.replace(settings.supply, type=SupplyType.TANK),
                            tank=dataclasses.replace(settings.tank, fill_lpm=None))
    alone = ours(begin(s), s)
    st, _ = theirs(begin(s), s, "verge", 40)
    st = ours(st, s, START + 31 * MIN)
    assert alone.tank.estimate_l == pytest.approx(st.tank.estimate_l, abs=150)
    assert given(st, "lawn", "auto") == pytest.approx(given(alone, "lawn", "auto") - 1000, abs=150)


# ---- not ours to pay for ----------------------------------------------------------------------------------------

def test_theirs_costs_nothing_but_can_raise_what_ours_costs(settings):
    """A tariff in blocks prices ours on top of the house's use, theirs included: past a block's edge each litre of
    ours costs more, those already given too, and the money left pays for fewer."""
    s = dataclasses.replace(settings, tariff=dataclasses.replace(
        settings.tariff, blocks=((10.0, 10), (float("inf"), 30)), flat=(), whole_block_from=None),
        budget=dataclasses.replace(settings.budget, expected_house_m3=5.0))
    st = S.new_day(dataclasses.replace(S.new(s, START), deficits={"lawn": 12.0, "verge": 0.0}), s, NIGHT)
    st = S.book(st, s, "lawn", START, 80, "auto", night=NIGHT)                                  # ours: 2 m3 on 5
    before = S.money(st, s, NIGHT)
    st, _ = S.book_outside(st, s, "lawn", START + 60 * MIN, 160, night=NIGHT)                   # theirs: 4 m3
    after = S.money(st, s, NIGHT)
    assert (before.irrigation_m3, after.irrigation_m3, after.outside_m3) == (2, 2, 4)
    assert after.spent - before.spent == pytest.approx(1 * (30 - 10))                   # 1 m3 of ours past 10
    assert after.allowance_l < before.allowance_l


@pytest.mark.parametrize("hour", [0.5, 9, 15, 22])
def test_theirs_is_watering_done_at_no_cost_at_any_hour(settings, hour):
    s = dataclasses.replace(settings, tariff=dataclasses.replace(settings.tariff, blocks=((float("inf"), 10),)))
    st = S.new_day(dataclasses.replace(S.new(s, START), deficits={"lawn": 12.0, "verge": 0.0}), s, NIGHT)
    at = dt.datetime(2026, 12, 17, tzinfo=TZ) + hour * dt.timedelta(hours=1)
    before = S.money(st, s, NIGHT)
    st, _ = S.book_outside(st, s, "lawn", at, 100, night=NIGHT)
    m = S.money(st, s, NIGHT)
    assert (m.spent, m.spent_12, m.irrigation_m3, m.allowance_l) == (0, 0, 0, before.allowance_l)
    assert (m.outside_m3, m.house_m3) == (2.5, before.house_m3 + 2.5)
    assert st.deficits["lawn"] == pytest.approx(12 - 2500 / 300) and st.water_l == {"lawn": 2500}
    closed = S.new_day(st, s, dt.date(2027, 1, 1)).closed[-1]
    assert (closed.cost, closed.irrigation_m3, closed.total_m3) == (0, 0, before.house_m3 + 2.5)


def test_a_due_zone_they_watered_is_fine_and_says_why(settings):
    """Due with 12 mm; in the evening someone gives it 10 mm. Nothing more tonight, for no money."""
    st = dataclasses.replace(S.new(settings, START, fill_sensor=True), mode=Mode.LIVE,
                             deficits={"lawn": 12.0, "verge": 0.0})
    evening = dt.datetime(2026, 12, 16, 21, tzinfo=TZ)
    st, _ = S.book_outside(st, settings, "lawn", evening, 120, night=NIGHT - dt.timedelta(days=1))
    st = S.begin_night(st, settings, NIGHT, END, S.Outlook())
    assert st.night.owed_l == {}
    assert render(st.night.reasons["lawn"]) == "not needed (2 of 9 mm): about 3000 L by someone else since last night"
    assert render(st.night.reasons["verge"]) == "not needed (0 of 7 mm)"
    assert S.money(st, settings, NIGHT).spent == 0


@pytest.mark.parametrize(("lawn", "ago"), [(6.0, 1), (12.0, 2)])
def test_theirs_is_not_named_where_it_made_no_difference(settings, lawn, ago):
    """A zone that wouldn't be due without it either; or water from before last night."""
    st = dataclasses.replace(S.new(settings, START, fill_sensor=True), deficits={"lawn": lawn, "verge": 0.0})
    day = NIGHT - dt.timedelta(days=ago)
    st, _ = S.book_outside(st, settings, "lawn", dt.datetime.combine(day, dt.time(21), TZ), 24, night=day)
    st = S.begin_night(st, settings, NIGHT, END, S.Outlook())
    assert "someone else" not in render(st.night.reasons["lawn"])


@pytest.mark.parametrize(("lawn", "litres", "named"), [(13.5, 2850, True), (14.0, 3000, False), (20.0, 3000, False)])
def test_a_zone_they_watered_in_part_says_so_where_it_gets_less_for_it(settings, lawn, litres, named):
    """Its most is 3000 L, 10 mm: from 14 mm on, less their 4, it gets that with theirs or without."""
    st = dataclasses.replace(S.new(settings, START, fill_sensor=True), mode=Mode.LIVE,
                             deficits={"lawn": lawn, "verge": 0.0})
    st, _ = S.book_outside(st, settings, "lawn", dt.datetime(2026, 12, 16, 21, tzinfo=TZ), 48,
                           night=NIGHT - dt.timedelta(days=1))
    st = S.begin_night(st, settings, NIGHT, END, S.Outlook())
    assert st.night.owed_l == {"lawn": litres}
    assert render(st.night.reasons["lawn"]).endswith(": about 1200 L by someone else since last night") is named


@pytest.mark.parametrize("held_by", ["limit", "money"])
def test_a_zone_held_back_by_the_limit_or_the_money_does_not_name_theirs(settings, held_by):
    """It gets what there is, with their water or without."""
    s = limited(settings, 2000) if held_by == "limit" else dataclasses.replace(
        settings, budget=dataclasses.replace(settings.budget, summer=20.0),                       # 2 m3 at 10
        tariff=dataclasses.replace(settings.tariff, blocks=((float("inf"), 10),), flat=(), whole_block_from=None))
    st = S.new_day(dataclasses.replace(S.new(s, START, fill_sensor=True), mode=Mode.LIVE,
                                       deficits={"lawn": 13.5, "verge": 0.0}), s, NIGHT)
    evening = dt.datetime(2026, 12, 16, 21, tzinfo=TZ)
    st, _ = S.book_outside(st, s, "lawn", evening, 48, night=NIGHT - dt.timedelta(days=1))
    st = S.begin_night(st, s, NIGHT, END, S.Outlook())
    assert 0 < st.night.owed_l["lawn"] <= 2100
    assert "someone else" not in render(st.night.reasons["lawn"])


@pytest.mark.parametrize(("theirs_l", "ours_l", "named"), [(2500, 0, True), (1000, 1000, True), (500, 2500, False)])
def test_a_zone_that_rests_names_theirs_where_ours_alone_was_no_watering(settings, theirs_l, ours_l, named):
    """The lawn's least is 5 mm, 1500 L."""
    yesterday = NIGHT - dt.timedelta(days=1)
    st = dataclasses.replace(S.new(settings, START, fill_sensor=True), mode=Mode.LIVE,
                             deficits={"lawn": 25.0, "verge": 0.0})
    at = dt.datetime.combine(yesterday, dt.time(5), TZ)
    if ours_l:
        st = S.book(st, settings, "lawn", at, ours_l / 25, "auto", night=yesterday)
    st, _ = S.book_outside(st, settings, "lawn", at, theirs_l / 25, night=yesterday)
    st = S.begin_night(st, settings, NIGHT, END, S.Outlook())
    assert st.night.verdicts["lawn"] == "watered_last_night"
    assert ("by someone else" in render(st.night.reasons["lawn"])) is named


def test_a_forced_nights_money_is_for_ours_alone(settings):
    """The month pays the first 1400 L of ours, whatever theirs was: their water costs the month nothing."""
    st = begin(settings)
    st = dataclasses.replace(st, night=dataclasses.replace(st.night, force="force", budget_l={"lawn": 1400.0}))
    st, _ = theirs(st, settings, "lawn", 40)
    assert st.night.budget_l == {"lawn": 1400} and st.runs[-1].extra_l == 0
    st = ours(st, settings, START + 31 * MIN)
    assert given(st, "lawn", "auto") == 2000 and sum(r.extra_l for r in st.runs) == 600


# ---- ours, after the fact (D-66) ---------------------------------------------------------------------------------

def late(state, settings, zone, minutes, end=START + 30 * MIN):
    return S.book_late(state, settings, zone, end, minutes, night=NIGHT)


def test_a_late_run_of_ours_counts_in_the_limit_and_the_money(settings):
    """A pass an earlier night gave up on ran after all, with another night under way: ours, so it is in what this
    night gives and in the month's cost, and the zone gets only the rest."""
    st, acts = late(begin(settings), settings, "lawn", 40)
    assert (st.night.owed_l, st.night.delivered_l, st.night.outside_l) == ({"lawn": 2000}, {"lawn": 1000}, {})
    assert st.runs[-1].source == "auto" and S.money(st, settings, NIGHT).irrigation_m3 == 1
    assert said(acts) == ["Lawn: a late run of ours gave it about 1000 L, which counts towards tonight's limit "
                          "and the budget; about 2000 L still owed there tonight"]
    st = ours(st, settings, START + 31 * MIN)
    assert given(st, "lawn") == 3000 and st.nights[-1].delivered_l == {"lawn": 3000}


def test_it_comes_off_the_last_zone_first(settings):
    """Three zones and a full room: a late run its own zone owed nothing for takes the last one's, then the middle's."""
    n = dataclasses.replace(begin(settings).night, order=("lawn", "verge", "far"),
                            owed_l={"lawn": 1000, "verge": 600, "far": 400}, limit={"room_l": 2000})
    run = Run(START, "other", 20, 500, "auto", night=NIGHT)
    n, _ = N.late(n, run, {})
    assert n.owed_l == {"lawn": 1000, "verge": 500, "far": 0}


@pytest.mark.parametrize("book", [N.outside, N.late])
def test_a_run_no_meter_counted_marks_the_nights_total(settings, book):
    """D-74: the night's own figures have the mark if any part of them is worked out from a flow."""
    n = begin(settings, verge=20.0).night
    assert not n.estimated
    run = Run(START, "verge", 16, 250.0, "manual" if book is N.outside else "auto", night=NIGHT)
    assert not book(n, run, {})[0].estimated
    after, (log,) = book(n, dataclasses.replace(run, estimated=True), {"verge": "Verge"})
    its, not_its = (dict(ours=not x, theirs=x) for x in (book is N.outside, book is N.late))
    assert N.by_estimate(after, **its) and not N.by_estimate(after, **not_its)
    assert [N.by_estimate(after, z, **its) for z in ("lawn", "verge")] == [False, True]
    assert after.estimated and "about 250 L" in render(log.message) and "; about " in render(log.message)


def test_past_what_its_zone_is_owed_it_comes_off_the_last_zones(settings):
    st = begin(settings, verge=20.0)
    n = st.night
    assert n.order == ("lawn", "verge") and set(n.owed_l) == {"lawn", "verge"}
    total = sum(n.owed_l.values())
    tight = dataclasses.replace(st, night=dataclasses.replace(n, limit={**n.limit, "room_l": round(total)}))
    minutes = (n.owed_l["lawn"] + 200) / 25
    after, _ = late(tight, settings, "lawn", minutes)
    assert after.night.owed_l == {"lawn": 0, "verge": pytest.approx(n.owed_l["verge"] - 200)}
    assert sum(after.night.owed_l.values()) + sum(after.night.delivered_l.values()) == pytest.approx(total)
    roomy = dataclasses.replace(st, night=dataclasses.replace(n, limit={**n.limit, "room_l": round(total) + 500}))
    assert late(roomy, settings, "lawn", minutes)[0].night.owed_l == {"lawn": 0, "verge": n.owed_l["verge"]}


def test_a_late_run_of_ours_joins_the_nights_own_passes(settings):
    st = ours(begin(settings), settings, until=START + 16 * MIN)
    first = st.night.passes
    st, _ = late(st, settings, "lawn", 10, START + 40 * MIN)
    assert len(first) == 1 and st.night.passes == (*first, N.Pass("lawn", START + 30 * MIN, 10, 250))
    rows = report.zone_rows(settings, ours(st, settings, START + 41 * MIN).nights[-1])
    assert rows["lawn"]["litres"] == 3000


def test_once_the_night_is_over_a_late_run_is_only_booked(settings):
    """The night that asked for it stopped when it gave the pass up: nothing is owed to take it off."""
    st = begin(settings)
    night, _ = N.cut(st.night, START + MIN)
    st, acts = late(dataclasses.replace(st, night=night), settings, "lawn", 40)
    assert st.night is night and acts == [] and S.money(st, settings, NIGHT).irrigation_m3 == 1


# ---- until it is booked -------------------------------------------------------------------------------------------

def test_nothing_opens_until_theirs_is_booked(settings):
    """Its valve is closed, but the litres are not off what is owed yet."""
    st = begin(settings)
    snap = N.Snapshot(now=START, tank_available_l=5000, wind_mean_kmh=0.0, gust_kmh=0.0, unbooked=True)
    flows = water.flows(settings, {})
    night, acts = N.step(st.night, snap, settings, Mode.LIVE, flows)
    assert (night.watering, night.reason, acts) == (None, "busy", [])
    assert "not counted yet" in night.trace.run[-1].text
    night, _ = N.step(night, dataclasses.replace(snap, unbooked=False), settings, Mode.LIVE, flows)
    assert night.watering.zone == "lawn"


# ---- a dry run, the tank ----------------------------------------------------------------------------------------

def test_a_dry_run_plans_as_live_would_and_books_nothing_real(settings):
    st, _ = theirs(begin(settings, mode=Mode.DRY_RUN), settings, "lawn", 40)
    st = ours(st, settings, START + 31 * MIN)
    assert (given(st, "lawn", "manual"), given(st, "lawn", "dry_run")) == (1000, 2000)
    assert st.water_l == {"lawn": 1000}


def test_theirs_comes_off_a_dry_runs_own_tank_too(settings):
    """It is real water: the real tank gave it, and Live would find that much less."""
    s = dataclasses.replace(settings, supply=dataclasses.replace(settings.supply, type=SupplyType.TANK))
    st = begin(s, mode=Mode.DRY_RUN)
    st, _ = theirs(st, s, "lawn", 20)
    assert (st.tank.estimate_l, st.dry_tank.estimate_l) == (1500, 1500)
    assert T.known(st.dry_tank) is not None


def test_off_only_books_it(settings):
    st, acts = theirs(begin(settings, mode=Mode.OFF), settings, "lawn", 40)
    assert st.night.outside_l == {} and acts == [] and given(st, "lawn", "manual") == 1000
