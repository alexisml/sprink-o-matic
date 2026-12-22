"""Waterings someone else does during the night (F-213): what they take off tonight's owed litres, and what they
leave of the night. Whole nights run in the simulator's own step loop, with the runs booked as Home Assistant's are."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import night as N
from sprink_o_matic.core import state as S
from sprink_o_matic.core import tank as T
from sprink_o_matic.core import water
from sprink_o_matic.core.budget import Run
from sprink_o_matic.core.messages import render
from sprink_o_matic.core.model import Mode, SupplyType
from sprink_o_matic.core.night import Phase
from sprink_o_matic.core.water import Learned, Measured, Rate

TZ = dt.timezone(dt.timedelta(hours=-3))
NIGHT = dt.date(2026, 12, 17)
START = dt.datetime(2026, 12, 17, 0, 5, tzinfo=TZ)
END = dt.datetime(2026, 12, 17, 6, 30, tzinfo=TZ)
MIN = dt.timedelta(minutes=1)


@pytest.fixture
def settings(settings):
    """No tank, rest for soaking: one thing at a time. The lawn's most is 10 mm x 300 m2."""
    return dataclasses.replace(settings, supply=dataclasses.replace(settings.supply, type=SupplyType.UNLIMITED),
                               waits=dataclasses.replace(settings.waits, soak_min=5))


def begin(settings, *, mode=Mode.LIVE, lawn=20.0, verge=0.0, **changes):
    s = dataclasses.replace(S.new(settings, START, fill_sensor=True), mode=mode,
                            deficits={"lawn": lawn, "verge": verge}, **changes)
    return S.begin_night(s, settings, NIGHT, END, S.Outlook())[0]


def theirs(state, settings, zone, minutes, end=START + 30 * MIN, **kw):
    return S.book_outside(state, settings, zone, end, minutes, night=NIGHT, **kw)


def ours(state, settings, now=START, until=END):
    """The night goes on from `now`: Live's runs, each booked as its valve closes."""
    while state.night.phase is not Phase.DONE and now <= until:
        w = state.night.watering
        open_valves = frozenset({w.valve}) if w and now < w.ends else frozenset()
        available, filling = S.tank_now(settings, S.night_tank(state), now)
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
    assert said(acts) == ["Lawn: someone else watered 1000 L (estimated); 2000 L still owed tonight"]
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


# ---- the night's limit ------------------------------------------------------------------------------------------

def limited(settings, litres):
    return dataclasses.replace(settings, night=dataclasses.replace(settings.night, max_l=litres))


def test_a_zone_not_due_leaves_the_others_theirs(settings):
    """Its water counts, and there is room for all."""
    st, acts = theirs(begin(settings), settings, "verge", 40)
    assert st.night.owed_l == {"lawn": 3000} and st.night.outside_l == {"verge": 1000} and acts == []
    assert "nothing was owed" in st.night.trace.run[-1].text


def test_with_theirs_the_night_never_passes_its_limit(settings):
    """4000 L tonight. The lawn, the driest, keeps its part; the last zone in the order gives way first."""
    s = limited(settings, 4000)
    st = begin(s, lawn=20.0, verge=9.0)
    owed = st.night.owed_l
    assert st.night.order == ("lawn", "verge") and sum(owed.values()) == pytest.approx(4000, abs=25)
    st, acts = theirs(st, s, "lawn", 160, START + 170 * MIN)                               # 4000 L, all of it
    assert st.night.owed_l == {"lawn": 0, "verge": 0}
    assert said(acts)[1] == f"Verge: {owed['verge']:.0f} L less tonight, to stay within the night's limit"


def test_the_last_in_the_order_gives_way_first_and_every_run_counts():
    """Two runs of 400 L on a zone owed nothing, in a night of 1500 L that owes 1200: 100 L over, then 400 more."""
    night = N.NightState(night=NIGHT, phase=Phase.WAITING, order=("lawn", "verge", "beds"), limit={"room_l": 1500},
                         owed_l={"lawn": 500.0, "verge": 400.0, "beds": 300.0})
    run = Run(START, "pots", 16, 400.0, "manual", night=NIGHT)
    night, acts = N.outside(night, run, {"beds": "Beds"})
    assert night.owed_l == {"lawn": 500, "verge": 400, "beds": 200}
    assert said(acts) == ["Beds: 100 L less tonight, to stay within the night's limit"]
    night, _ = N.outside(night, run, {})
    assert night.owed_l == {"lawn": 500, "verge": 200, "beds": 0} and night.outside_l == {"pots": 800}


@pytest.mark.parametrize("zone", ["lawn", "verge"])
@pytest.mark.parametrize("minutes", [5, 30, 61, 100, 170])
@pytest.mark.parametrize("before", [0, 25, 90])
def test_ours_and_theirs_within_the_dose_and_the_limit(settings, zone, minutes, before):
    """Whenever it comes and however long, unless theirs alone is past it."""
    s = limited(settings, 4000)
    st = ours(begin(s, lawn=20.0, verge=9.0), s, until=START + before * MIN)
    while st.night.watering:                                                            # they wait for our pass
        before += 1
        st = ours(st, s, START + before * MIN, START + before * MIN)
    had = given(st, "lawn") + given(st, "verge")
    end = START + (before + minutes) * MIN
    st, _ = theirs(st, s, zone, minutes, end)
    st = ours(st, s, end + MIN)
    assert given(st, "lawn") <= max(3000, minutes * 25 + had) + 1
    assert given(st, "lawn") + given(st, "verge") <= max(4000, had + minutes * 25) + 1


def test_a_forced_nights_money_pays_theirs_first(settings):
    """Its budget part goes down with theirs, so that no litre is paid twice by the month (D-49)."""
    st = begin(settings)
    st = dataclasses.replace(st, night=dataclasses.replace(st.night, force="force", budget_l={"lawn": 1400.0}))
    st, _ = theirs(st, settings, "lawn", 40)
    assert st.night.budget_l == {"lawn": 400} and st.runs[-1].extra_l == 0
    st = ours(st, settings, START + 31 * MIN)
    assert sum(r.extra_l for r in st.runs) == 1600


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
