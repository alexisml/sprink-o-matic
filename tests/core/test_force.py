"""Force irrigate (F-233, D-55, D-56): the planner's force rules, the money split, the extra booked apart,
the night's waits, and the figures a press would give. Made-up numbers throughout."""
import dataclasses
import datetime as dt
import json
import pathlib

import pytest
from sprink_o_matic.core import alerts, budget, night, planner, report, sim, tariff
from sprink_o_matic.core import force as F
from sprink_o_matic.core import state as S
from sprink_o_matic.core.budget import MonthUse, Run
from sprink_o_matic.core.messages import Message, render
from sprink_o_matic.core.model import Care, Mode, SupplyType
from sprink_o_matic.core.planner import Tonight, Why, ZoneMemory
from sprink_o_matic.core.water import Flow, Learned, Rate, Source

NIGHT = dt.date(2026, 12, 10)
ES = pathlib.Path(__file__).parents[2] / "custom_components" / "sprink_o_matic" / "messages" / "es.json"
FLOWS = {"lawn": Flow(25, Source.METER), "verge": Flow(25, Source.METER)}
UTC = dt.UTC
FORCE = F.Force(F.Kind.FORCE)
FULL = F.Force(F.Kind.FULL)


def tonight(settings, deficits, *, used=None, care=Care.NORMAL, **kw):
    money = budget.money(settings, NIGHT, MonthUse(used or {}), [], care=care)
    return Tonight(NIGHT, deficits, money, care=care, flows=kw.pop("flows", FLOWS), **kw)


def decide(settings, deficits, memory=None, **kw):
    v, _ = planner.decide(settings, tonight(settings, deficits, **kw), memory or {})
    return v


# ---- what is skipped, what still holds ----------------------------------------------------------------

@pytest.mark.parametrize("kw,memory", [
    (dict(forecast_rain_mm=20.0), None),                                      # rain expected
    (dict(), {"lawn": ZoneMemory(last_watered=NIGHT - dt.timedelta(days=1))}),  # watered last night: rest
    (dict(soil={"lawn": 80.0}), None),                                        # the soil reads wet
])
def test_force_waters_through_rest_nights_rain_and_wet_soil(settings, kw, memory):
    s = settings.with_zone("lawn", wet_mark=50)
    assert decide(s, {"lawn": 9.0, "verge": 0.0}, memory, **kw)["lawn"].why is not Why.WATER
    v = decide(s, {"lawn": 9.0, "verge": 0.0}, memory, force=FORCE, **kw)
    assert v["lawn"].why is Why.WATER and v["lawn"].dose_mm == 9.0


def test_force_waters_a_zone_short_of_its_due_mark_from_its_minimum_dose(settings):
    v = decide(settings, {"lawn": 6.0, "verge": 4.0}, force=FORCE)        # minimum dose 5 mm
    assert v["lawn"].why is Why.WATER and v["lawn"].dose_mm == 6.0 and v["lawn"].litres == 6 * 300
    assert v["verge"].why is Why.UNDER_MINIMUM


def test_force_full_waters_whatever_is_short_however_little(settings):
    v = decide(settings, {"lawn": 6.0, "verge": 0.4}, force=FULL)
    assert v["verge"].why is Why.WATER and v["verge"].dose_mm == 0.4 and v["verge"].litres == 80
    v = decide(settings, {"lawn": 6.0, "verge": 0.0}, force=FULL)
    assert v["verge"].why is Why.NOTHING_SHORT


def test_both_are_capped_at_the_zone_s_maximum_dose(settings):
    for f in (FORCE, FULL, F.Force(F.Kind.FULL, amount_mm=30.0)):
        v = decide(settings, {"lawn": 22.0, "verge": 15.0}, force=f)
        assert v["lawn"].dose_mm == 10 and v["verge"].dose_mm == 10, f


def test_the_cap_counts_what_the_zone_already_had_that_night(settings):
    v = decide(settings, {"lawn": 9.0, "verge": 9.0}, force=FULL, done_mm={"lawn": 7.0, "verge": 10.0})
    assert v["lawn"].dose_mm == 3.0
    assert v["verge"].why is Why.NIGHT_MAX
    v = decide(settings, {"lawn": 9.0, "verge": 0.0}, force=FORCE, done_mm={"lawn": 7.0})
    assert v["lawn"].why is Why.UNDER_MINIMUM                          # 3 mm left under the 5-mm minimum


def test_an_amount_waters_that_much_instead_whatever_the_dryness(settings):
    f = F.Force(F.Kind.FULL, amount_mm=4.0)
    v = decide(settings, {"lawn": 0.0, "verge": None}, force=f, rain_known=False)
    assert all(x.why is Why.WATER and x.dose_mm == 4.0 for x in v.values())


@pytest.mark.parametrize("kw,why", [
    (dict(paused=frozenset({"lawn"})), Why.PAUSED),
    (dict(skip=frozenset({"lawn"})), Why.SKIPPED),
    (dict(rain_known=False), Why.RAIN_UNKNOWN),
    (dict(flows={"lawn": None, "verge": None}), Why.NO_FLOW),
])
def test_what_still_holds_a_forced_zone(settings, kw, why):
    assert decide(settings, {"lawn": 9.0, "verge": 0.0}, force=FULL, **kw)["lawn"].why is why


def test_a_forced_zone_its_probes_carry_goes_on_without_rain_figures(settings):
    """Q-90: a press asks for more than the plan, so what stops holding the plan stops holding it too."""
    v = decide(settings, {"lawn": 9.0, "verge": 9.0}, force=FULL, rain_known=False, carried={"lawn": 9.0})
    assert v["lawn"].why is Why.WATER and v["lawn"].dose_mm <= settings.zone("lawn").dose_max_mm
    assert v["verge"].why is Why.RAIN_UNKNOWN


def test_the_trace_says_the_night_is_forced(settings):
    v = decide(settings, {"lawn": 9.0, "verge": 0.0}, force=FORCE)
    force = next(s for s in v["lawn"].trace if s.check == "force")
    assert "rest nights, rain, wind" in force.text and "Force" in force.text


# ---- money ---------------------------------------------------------------------------------------------

def test_force_runs_past_the_budget_and_splits_budget_from_extra(settings):
    spent = {"lawn": 60_000.0}                                          # the month's money gone for the lawn
    assert decide(settings, {"lawn": 9.0, "verge": 0.0}, used=spent)["lawn"].why is Why.NO_BUDGET
    v = decide(settings, {"lawn": 9.0, "verge": 0.0}, used=spent, force=FORCE)["lawn"]
    assert v.why is Why.WATER and v.litres == 2700
    assert v.extra_l == pytest.approx(2700 - v.budget_l) and v.extra_l > 0


def test_the_pool_pays_the_forced_zones_in_order_and_the_rest_is_extra(settings):
    """One pool (F-202): the lawn takes its 2700 L of the pool's 4000; the verge's 1800 gets the 1300 left,
    and its other 500 L are booked as extra."""
    t = tonight(settings, {"lawn": 9.0, "verge": 9.0}, force=FORCE)
    t = dataclasses.replace(t, money=dataclasses.replace(t.money, allowance_l=4000.0))
    v, _ = planner.decide(settings, t, {})
    assert (v["lawn"].litres, v["lawn"].budget_l, v["lawn"].extra_l) == (2700, 2700, 0)
    assert (v["verge"].litres, v["verge"].budget_l, v["verge"].extra_l) == (1800, 1300, 500)


def test_within_the_budget_nothing_is_extra(settings):
    v = decide(settings, {"lawn": 9.0, "verge": 0.0}, force=FORCE)["lawn"]
    assert v.extra_l == 0 and v.budget_l == v.litres


def test_yolo_books_nothing_as_extra(settings):
    v = decide(settings, {"lawn": 9.0, "verge": 0.0}, used={"lawn": 60_000.0}, care=Care.YOLO, force=FORCE)
    assert v["lawn"].extra_l == 0


def test_extra_litres_are_kept_out_of_the_normal_month_and_costed_on_top(settings):
    start = dt.datetime(2026, 12, 10, 1, tzinfo=UTC)
    runs = [Run(start, "lawn", 60, 1500.0, "auto"), Run(start, "verge", 40, 1000.0, "auto", extra_l=600.0)]
    use = budget.month_use(runs, dt.date(2026, 12, 1), dt.date(2027, 1, 1))
    assert use.irrigation_l == {"lawn": 1500.0, "verge": 400.0}
    cost, litres = budget.extra(runs, dt.date(2026, 12, 1), dt.date(2027, 1, 1), settings)
    house = settings.budget.expected_house_m3
    assert litres == 600 and cost == pytest.approx(tariff.added(house, 1.9, 600, settings.tariff))
    dry = [Run(start, "verge", 40, 1000.0, "dry_run", extra_l=600.0)]
    assert budget.extra(dry, dt.date(2026, 12, 1), dt.date(2027, 1, 1), settings) == (0.0, 0.0)


def test_a_forced_night_s_runs_book_its_budget_first_then_extra(settings):
    st = S.new(settings, dt.datetime(2026, 12, 9, 12, tzinfo=UTC))
    ns = dataclasses.replace(night.NightState(night=NIGHT, phase=night.Phase.WATERING), force="force",
                             budget_l={"lawn": 1000.0})
    st = dataclasses.replace(st, night=ns, learned={})
    end = dt.datetime(2026, 12, 10, 1, tzinfo=UTC)
    st = S.book(st, settings, "lawn", end, 24, "auto", night=NIGHT)          # 600 L: inside the budget
    st = S.book(st, settings, "lawn", end + dt.timedelta(hours=1), 24, "auto", night=NIGHT)   # 400 + 200 extra
    assert [r.extra_l for r in st.runs] == [0.0, 200.0]
    assert st.night.budget_l == {"lawn": 0.0}
    st = S.book(st, settings, "lawn", end + dt.timedelta(hours=2), 4, "manual", night=NIGHT)  # by hand: never
    assert st.runs[-1].extra_l == 0.0


@pytest.mark.parametrize("mode,lawn", [(Mode.DRY_RUN, 2.0), (Mode.LIVE, None)])
def test_the_night_s_cap_counts_paper_water_in_dry_run_only(settings, mode, lawn):
    """What a zone already had that night, against its maximum dose: in Dry run its paper runs (the night is
    on paper, so its cap is too); in Live only real water, since paper water from earlier in Dry run never
    reached the soil."""
    st = dataclasses.replace(S.new(settings, dt.datetime(2026, 12, 9, 12, tzinfo=UTC)), mode=Mode.DRY_RUN,
                             learned={})
    st = S.book(st, settings, "lawn", dt.datetime(2026, 12, 10, 1, tzinfo=UTC), 24, "dry_run", night=NIGHT)
    assert st.runs[-1].litres == 600 and not st.runs[-1].real                 # 600 L on 300 m²: 2 mm
    got = S.done_mm(dataclasses.replace(st, mode=mode), settings, NIGHT)
    assert got.get("lawn") == lawn


# ---- the night ----------------------------------------------------------------------------------------

def _snap(now, **kw):
    return night.Snapshot(now=now, tank_available_l=5000, wind_mean_kmh=kw.pop("wind", 0.0),
                          gust_kmh=kw.pop("gust", 0.0), **kw)


@pytest.mark.parametrize("kw", [dict(wind=50.0, gust=80.0), dict(wind=None),
                                dict(raining=True, rain_rate_mmh=5.0, rain_gauge_set=True)])
def test_a_forced_night_does_not_wait_for_wind_or_rain(settings, kw):
    v = decide(settings, {"lawn": 9.0, "verge": 0.0}, force=FORCE)
    start = dt.datetime(2026, 12, 10, 3, tzinfo=UTC)
    plain = night.begin(NIGHT, start + dt.timedelta(hours=4), v, Mode.DRY_RUN)
    forced = night.begin(NIGHT, start + dt.timedelta(hours=4), v, Mode.DRY_RUN, force=FORCE)
    ns, _ = night.step(plain, _snap(start, **kw), settings, Mode.DRY_RUN, FLOWS)
    assert ns.phase is night.Phase.WAITING
    ns, acts = night.step(forced, _snap(start, **kw), settings, Mode.DRY_RUN, FLOWS)
    assert ns.phase is night.Phase.WATERING and any(isinstance(a, night.Open) for a in acts)


@pytest.mark.parametrize("kw,wait", [(dict(pause_on=True), "pause"), (dict(hold_on=True), "hold"),
                                     (dict(open_valves=frozenset({2})), "busy")])
def test_a_forced_night_still_waits_for_pause_hold_and_another_valve(settings, kw, wait):
    v = decide(settings, {"lawn": 9.0, "verge": 0.0}, force=FORCE)
    start = dt.datetime(2026, 12, 10, 3, tzinfo=UTC)
    forced = night.begin(NIGHT, start + dt.timedelta(hours=4), v, Mode.DRY_RUN, force=FORCE)
    ns, _ = night.step(forced, _snap(start, **kw), settings, Mode.DRY_RUN, FLOWS)
    assert ns.phase is night.Phase.WAITING and ns.reason == wait


def test_a_forced_night_keeps_each_zone_s_budget_part(settings):
    v = decide(settings, {"lawn": 9.0, "verge": 0.0}, used={"lawn": 60_000.0}, force=FORCE)
    ns = night.begin(NIGHT, None, v, Mode.LIVE, force=FORCE)
    assert ns.force == "force" and ns.budget_l == {"lawn": v["lawn"].budget_l}


# ---- the press --------------------------------------------------------------------------------------------

def test_tonight_is_the_next_night_not_begun_and_the_latest_press_holds(settings):
    st = S.new(settings, dt.datetime(2026, 12, 9, 12, tzinfo=UTC))
    st = F.press_tonight(st, F.Force(F.Kind.FORCE), NIGHT)
    st = F.press_tonight(st, F.Force(F.Kind.FULL, amount_mm=3.0), NIGHT)
    assert st.forced == F.Force(F.Kind.FULL, amount_mm=3.0, night=NIGHT, mode=st.mode)
    assert F.cancel(st).forced is None


@pytest.mark.parametrize("pressed,now", [(Mode.DRY_RUN, Mode.LIVE), (Mode.LIVE, Mode.DRY_RUN)])
def test_a_tonight_holds_only_in_the_mode_it_was_pressed_in(settings, pressed, now):
    """F1: a press in Dry run is a simulation (D-56): it never waters for real in Live, and a Live press never
    becomes a simulation. A mode change drops the mark; a mark of another mode is never spent."""
    st = dataclasses.replace(S.new(settings, dt.datetime(2026, 12, 9, 12, tzinfo=UTC)), mode=pressed)
    st = F.press_tonight(st, F.Force(F.Kind.FULL), NIGHT)
    assert st.forced.mode is pressed and S.forced_for(st, NIGHT) == st.forced
    assert F.dropped(st, pressed) is None and F.dropped(st, now) == st.forced
    other = dataclasses.replace(st, mode=now)                      # say the mode moved without the drop
    assert F.mark(other) is None and S.forced_for(other, NIGHT) is None
    begun = S.begin_night(other, settings, NIGHT, None, S.Outlook(forecast_rain_mm=20.0))
    assert begun.night.force == "" and begun.forced is None


@pytest.mark.parametrize("phase,mode,refused", [
    (night.Phase.WATERING, Mode.DRY_RUN, "night_under_way"), (night.Phase.WAITING, Mode.LIVE, "night_under_way"),
    (night.Phase.DONE, Mode.LIVE, None), (night.Phase.IDLE, Mode.DRY_RUN, None), (night.Phase.DONE, Mode.OFF, "off"),
])
def test_now_is_refused_while_a_night_is_under_way_and_in_off(settings, phase, mode, refused):
    st = dataclasses.replace(S.new(settings, dt.datetime(2026, 12, 9, 12, tzinfo=UTC)), mode=mode,
                             night=night.NightState(night=NIGHT, phase=phase))
    assert F.refused(st, F.When.NOW) == refused
    assert F.refused(st, F.When.TONIGHT) == ("off" if mode is Mode.OFF else None)


# ---- 'now' goes by its own time, not by the window (D-89) --------------------------------------------------

TZ = dt.timezone(dt.timedelta(hours=-3))


def SUN(d):
    return night.Sun(dt.datetime.combine(d, dt.time(5, 30), TZ), dt.datetime.combine(d, dt.time(20), TZ))


LATE = dt.datetime(2026, 12, 9, 23, 25, tzinfo=TZ)                            # 40 min before the night of the 10th
MINUTE = dt.timedelta(minutes=1)
EIGHT = F.Force(F.Kind.FULL, amount_mm=8.0)
WHOLE = {"lawn": 2400.0, "verge": 1600.0}


def pressed(settings, at=LATE, force=EIGHT, **state):
    """'Now' pressed at `at`, both zones 8 mm short, the tank full; on paper, so that it needs no valve."""
    st = dataclasses.replace(S.tank_full(S.new(settings, at), settings, at), mode=Mode.DRY_RUN,
                             deficits={"lawn": 8.0, "verge": 8.0}, **state)
    return S.begin_forced(st, settings, S.now_window(st, settings, at, TZ, SUN), S.Outlook(), force, tz=TZ)


def run(st, settings, at, until, tank=float("inf"), stop=lambda st: False):
    """The minutes from `at` as Home Assistant takes them: the night due begins, else the one under way takes a step.
    Its water counts, as Live's does. Gives the state, and when each night began, or was used up."""
    began = {}
    while at < until and not stop(st):
        if due := S.night_due(st, settings, at, TZ, SUN):
            st = S.take(st, due.night) if due.taken else S.begin_night(
                st, settings, due.night, due.end, S.Outlook(), window=due, tz=TZ)
            began[due.night] = at
        elif night.under_way(st.night):
            snap = night.Snapshot(now=at, tank_available_l=tank, wind_mean_kmh=0.0, gust_kmh=0.0)
            st = S.apply_night(st, settings, *night.step(st.night, snap, settings, Mode.DRY_RUN, FLOWS), sim.SIM)
        at += MINUTE
    return st, began


def test_now_waters_all_of_it_past_the_window_s_opening_and_the_night_begins_after_it(settings):
    st, began = run(pressed(settings), settings, LATE, LATE + dt.timedelta(hours=6))
    forced, nxt = st.nights
    assert forced.force == "full" and forced.stopped is None and not forced.short_l
    assert forced.delivered_l == WHOLE
    assert forced.passes[0].start == LATE and forced.passes[-1].end.date() == NIGHT
    assert {r.watering_night for r in st.runs} == {forced.night} == {NIGHT - dt.timedelta(days=1)}
    assert began == {NIGHT: forced.passes[-1].end + MINUTE} and nxt.night == NIGHT and not nxt.force
    assert nxt.verdicts == {"lawn": "not_due", "verge": "not_due"} and st.deficits["lawn"] < 0.5      # what is left


def test_now_goes_on_past_the_window_s_close_and_takes_that_night_s_place(settings):
    short = dataclasses.replace(settings, window=dataclasses.replace(
        settings.window, end=dataclasses.replace(settings.window.end, sun=None, offset_min=0,
                                                               at=dt.time(0, 30), latest=None)))
    st = F.press_tonight(pressed(short), FORCE, NIGHT)
    st, began = run(dataclasses.replace(st, skip=frozenset({"lawn"})), short, LATE, LATE + dt.timedelta(hours=6))
    forced, = st.nights                                                         # the regular one never begins
    assert forced.delivered_l == WHOLE and forced.passes[-1].end.time() > dt.time(0, 30)
    assert began == {NIGHT: forced.passes[-1].end + MINUTE}
    assert forced.stopped is None and forced.took == st.night.took == NIGHT and st.night.night == forced.night
    assert st.forced is None and not st.skip                                    # spent on the night they were for


@pytest.mark.parametrize("ended,taken", [(0, True), (-2, True), (-3, False), (-60, False), (60, True)])
def test_a_night_whose_window_closed_with_nobody_there_isn_t_the_force_s_doing(settings, ended, taken):
    """Home Assistant was away when the window closed, `ended` minutes after the force: that night is just missed."""
    close = night.window(NIGHT, settings.window, TZ, SUN).end
    st = pressed(settings)
    st = dataclasses.replace(st, night=dataclasses.replace(st.night, phase=night.Phase.DONE,
                                                           ended=close + ended * MINUTE))
    due = S.night_due(st, settings, close + dt.timedelta(hours=2), TZ, SUN)
    assert (due and (due.night, due.taken, due.problem)) == ((NIGHT, True, None) if taken else None)
    assert bool(S.night_due(st, settings, close, TZ, SUN)) is taken                      # from the minute it closed
    regular = dataclasses.replace(st, night=dataclasses.replace(st.night, pressed=False))
    assert S.night_due(regular, settings, close + dt.timedelta(hours=2), TZ, SUN) is None


OPENS = dt.datetime.combine(NIGHT, dt.time(0, 5), TZ)


@pytest.mark.parametrize("stop", [s for s in night.Stop if s != night.Stop.FORCE_GAVE_UP])
@pytest.mark.parametrize("after,uses", [(-1, False), (0, True), (25, True)])
def test_a_now_stopped_once_the_window_is_open_uses_up_that_night(settings, stop, after, uses):
    """Whatever stopped it (D-89): what ends it says that nothing more is watered tonight. Giving up: below."""
    at = OPENS + after * MINUTE
    st = F.press_tonight(pressed(settings), FORCE, NIGHT)
    st, _ = run(st, settings, LATE, at)
    st = S.apply_night(st, settings, *night.cut(st.night, at, stop), sim.SIM)
    assert S.uses_up(st.night, night.window(NIGHT, settings.window, TZ, SUN)) is uses
    tomorrow = NIGHT + dt.timedelta(days=1)
    assert S.next_night(at, settings, TZ, SUN, st).night == (tomorrow if uses else NIGHT)
    st, began = run(st, settings, at, at + dt.timedelta(hours=8))
    assert list(began) == [NIGHT] and st.forced is None
    if uses:
        assert len(st.nights) == 1 and (st.nights[0].took, st.night.stopped) == (NIGHT, stop)
        assert S.next_night(at + dt.timedelta(hours=8), settings, TZ, SUN, st).night == tomorrow
        assert not S.take(st, NIGHT).plan and S.begun(st, NIGHT) and not S.begun(st, tomorrow)
    else:
        assert st.night.night == NIGHT and st.night.took is None and st.nights[-1].passes


def test_a_now_that_finished_in_the_window_leaves_the_rest_of_it_to_the_night(settings):
    st = pressed(settings)
    w = night.window(NIGHT, settings.window, TZ, SUN)
    done = dataclasses.replace(st.night, phase=night.Phase.DONE, ended=OPENS + 25 * MINUTE)
    assert not S.uses_up(done, w) and not S.uses_up(dataclasses.replace(done, ended=None, stopped="cut"), w)
    assert S.uses_up(dataclasses.replace(done, stopped="cut"), w)
    assert not S.uses_up(dataclasses.replace(done, stopped="cut", pressed=False), w)              # a regular night


def test_a_force_for_a_later_night_outlives_the_night_that_was_used_up(settings):
    later = NIGHT + dt.timedelta(days=1)
    st = F.press_tonight(pressed(settings), FORCE, later)
    assert S.take(st, NIGHT).forced == st.forced
    assert S.take(st, later).forced is S.take(st, later + dt.timedelta(days=1)).forced is None


def test_only_the_last_night_says_it_took_another_s_place(settings):
    old = [night.Summary(NIGHT - dt.timedelta(days=n), {}, {}, {}, {}, {}, None, True, False) for n in (4, 3, 2, 1)]
    taken = S.take(dataclasses.replace(pressed(settings), nights=tuple(old)), NIGHT)
    assert taken.nights == (*old[:3], dataclasses.replace(old[3], took=NIGHT))
    unkept = S.take(dataclasses.replace(pressed(settings), nights=tuple(old[:3])), NIGHT)     # its end failed (F-236)
    assert unkept.nights == tuple(old[:3]) and unkept.night.took == NIGHT


@pytest.mark.parametrize("at,leaves", [(LATE, True), (OPENS - MINUTE, True), (OPENS, False),
                                       (OPENS + 9 * MINUTE, False)])
def test_ending_a_now_leaves_the_night_only_before_its_window(settings, at, leaves):
    st = pressed(settings)
    assert S.regular_after(st, settings, at, TZ, SUN) is leaves
    regular = dataclasses.replace(st, night=dataclasses.replace(st.night, pressed=False))
    over = dataclasses.replace(st, night=dataclasses.replace(st.night, phase=night.Phase.DONE))
    assert not any(S.regular_after(s, settings, LATE, TZ, SUN) for s in (regular, over))


def test_a_replay_doesn_t_begin_a_night_that_a_now_used_up(settings):
    """From today's state on, as the simulator starts: the stopped 'now' and the night whose place it took."""
    st = pressed(settings)
    at = OPENS + 25 * MINUTE
    st, _ = run(st, settings, LATE, at)
    st = S.apply_night(st, settings, *night.cut(st.night, at, night.Stop.CUT), sim.SIM)
    st = dataclasses.replace(st, deficits={"lawn": 9.0, "verge": 9.0}, last_hour=OPENS.replace(minute=0))
    inputs = sim.Inputs({}, lambda _: sim.Minute(), sim.no_forecast, SUN, raining_set=False)
    got = sim.run(settings, inputs, first=NIGHT, days=2, tz=TZ, state=st)
    assert [n.night for n in got.state.nights] == [NIGHT - dt.timedelta(days=1), NIGHT + dt.timedelta(days=1)]
    assert got.state.nights[0].took == NIGHT


def test_a_run_of_ours_is_the_night_s_that_opened_its_valve(settings):
    st, first = pressed(settings), NIGHT - dt.timedelta(days=1)

    def night_of(st, opened):
        return S.booked_to(st, opened, opened + MINUTE, settings, TZ, SUN)
    assert night_of(st, LATE) == night_of(st, OPENS + MINUTE) == first
    assert night_of(st, LATE - MINUTE) == first and night_of(st, LATE - dt.timedelta(days=2)) == first - dt.timedelta(
        days=2)                                                                                 # before it: the clock's
    at = dataclasses.replace(st, basis=dataclasses.replace(st.basis, at=OPENS + MINUTE))
    assert night_of(at, OPENS + MINUTE) == first and night_of(at, OPENS) == NIGHT                 # from that moment on
    assert night_of(S.new(settings, LATE), OPENS + MINUTE) == NIGHT                              # no night yet
    assert night_of(dataclasses.replace(st, basis=None), OPENS + MINUTE) == NIGHT


@pytest.mark.parametrize("tank,left", [(0.0, {"lawn": 2400.0, "verge": 1600.0}), (float("inf"), {})])
def test_now_that_can_t_finish_gives_up_six_hours_after_the_press_and_says_what_was_left(settings, tank, left):
    st, _ = run(pressed(settings), settings, LATE, LATE + dt.timedelta(hours=7), tank,
                stop=lambda st: bool(st.nights))
    assert F.GIVES_UP_H == 6 and st.night.window_end == LATE + dt.timedelta(hours=6)
    s = st.nights[-1]
    assert st.night.reason == ("force_gave_up" if left else "")
    assert s.short_l == left and s.stopped == ("force_gave_up" if left else None)
    assert st.night.ended == (st.night.window_end if left else s.passes[-1].end)
    if left:
        before = dataclasses.replace(s, night=s.night - dt.timedelta(days=1), short_l={"lawn": 1.0})
        said = alerts.current(dataclasses.replace(st, nights=(before, s)), settings)
        assert render(said) == ("The forced watering stopped: it couldn't finish in 6 hours. "
                                "Still to water: Lawn 2400 L, Verge 1600 L.")


def test_a_pass_that_no_longer_fits_the_six_hours_is_giving_up_too(settings):
    st = pressed(settings)
    assert night._room(st.night, LATE) == 6 * 60 - 2
    at = st.night.window_end - 3 * MINUTE
    st, _ = run(st, settings, at, at + dt.timedelta(minutes=2))
    assert st.nights[0].stopped == "force_gave_up" and not st.nights[0].passes
    assert st.nights[0].trace.run[-1].inputs["room_min"] == 1                       # 3 min, less the margin of 2


@pytest.mark.parametrize("over,uses", [(-3, False), (-2, True), (-1, True), (0, True), (4, True)])
def test_giving_up_just_before_the_window_uses_up_that_night_and_its_alert_stays(settings, over, uses):
    """`over`: when its 6 hours end, in minutes from the window's opening. That night, beginning a minute later, would
    take the alert away."""
    at = OPENS + over * MINUTE - dt.timedelta(hours=F.GIVES_UP_H)
    st, began = run(pressed(settings, at=at), settings, at, OPENS + dt.timedelta(minutes=30), tank=0.0)
    assert st.nights[0].stopped == "force_gave_up" and list(began) == [NIGHT]
    assert (st.nights[0].took == NIGHT) is uses
    said = alerts.current(st, settings)
    assert (said is not None and said.key == "alert.force_gave_up") is uses


def test_giving_up_minutes_before_its_6_hours_end_counts_as_at_their_end(settings):
    """No pass fits any more: it stops there, before the window opens, though its hours end after."""
    st = pressed(settings, at=OPENS + MINUTE - dt.timedelta(hours=F.GIVES_UP_H))
    st, _ = run(st, settings, OPENS - 3 * MINUTE, OPENS + 30 * MINUTE)
    assert st.night.ended == OPENS - 3 * MINUTE and st.night.stopped == "force_gave_up" and st.night.took == NIGHT


def test_a_forced_tonight_keeps_the_window_s_end(settings):
    st = F.press_tonight(dataclasses.replace(S.new(settings, LATE), mode=Mode.DRY_RUN, deficits={"lawn": 6.0}),
                         FULL, NIGHT)
    due = night.window(NIGHT, settings.window, TZ, SUN)
    st = S.begin_night(st, settings, NIGHT, due.end, S.Outlook(), window=due, tz=TZ)
    assert st.night.force == "full" and st.night.window_end == due.end and not st.night.pressed
    assert not night.NightState().pressed                     # one stored by 2026.12.8 has no such mark
    st, _ = run(st, settings, due.start, due.end + MINUTE, tank=0.0)
    assert st.nights[-1].stopped == "window_closed"


@pytest.mark.parametrize("hour", [0, 6, 12, 18, 23])
def test_what_now_would_do_is_shown_whole_at_any_hour(settings, hour):
    no_tank = dataclasses.replace(settings, supply=dataclasses.replace(settings.supply, type=SupplyType.UNLIMITED))
    at = dt.datetime(2026, 12, 9, hour, 55, tzinfo=TZ)
    st = dataclasses.replace(S.new(no_tank, at), deficits={"lawn": 8.0, "verge": 8.0},
                             learned={k: Learned((Rate(f.lpm),) * 3) for k, f in FLOWS.items()})
    p = S.plan(st, no_tank, at, S.now_window(st, no_tank, at, TZ, SUN), S.Outlook(), tz=TZ, force=EIGHT)
    assert p.summary.delivered_l == WHOLE and not p.summary.short_l


def _said(settings, deficits, **kw):
    """What each zone's line says beside its litres, in a plan of 'now' at noon."""
    at = dt.datetime(2026, 12, 9, 12, tzinfo=TZ)
    st = dataclasses.replace(S.tank_full(S.new(settings, at), settings, at), deficits=deficits,
                             learned={k: Learned((Rate(f.lpm),) * 3) for k, f in FLOWS.items()}, **kw)
    p = S.plan(st, settings, at, S.now_window(st, settings, at, TZ, SUN), S.Outlook(), tz=TZ, force=FULL)
    got = report.force_rows(settings, p)["zones"]
    return {z: (got[z]["litres"], (said := report.held(p.summary, z)) and render(said)) for z in got}


def test_a_zone_s_line_says_what_cuts_its_water_and_nothing_when_it_gets_it_all(settings):
    dry_tank = dataclasses.replace(settings, tank=dataclasses.replace(
        settings.tank, capacity_l=2000.0, reserve_l=0.0, fill_lpm=None, float_band_l=None, house_lph=0.0))
    tank, small = "The tank doesn't hold enough for the rest.", "Too little for the shortest pass."
    assert _said(settings, {"lawn": 2.0, "verge": 0.0}) == {"lawn": (600, None), "verge": (0, "nothing short")}
    assert _said(settings, {"lawn": 2.0, "verge": 0.1}) == {"lawn": (600, None), "verge": (0, small)}
    lawn, verge = _said(dry_tank, {"lawn": 6.0, "verge": 5.0}).values()
    assert 0 < lawn[0] < 1800 or 0 < verge[0] < 1000
    assert {lawn[1], verge[1]} <= {None, tank} and tank in (lawn[1], verge[1])
    none = dataclasses.replace(dry_tank, tank=dataclasses.replace(dry_tank.tank, reserve_l=2000.0))
    assert _said(none, {"lawn": 6.0, "verge": 5.0}) == {"lawn": (0, tank), "verge": (0, tank)}


def test_a_zone_the_time_cuts_says_so(settings):
    v = {"lawn": "water", "verge": "watered_last_night"}
    s = night.Summary(NIGHT, v, {"verge": "resting"}, {"lawn": 100.0}, {"lawn": 50.0}, {"soak": 300}, None,
                      True, False)
    assert render(report.held(s, "lawn")) == "There isn't time for the rest."
    assert report.held(s, "verge") == "resting"                                 # whatever the verdict: its own reason


@pytest.mark.parametrize("table", [None, json.loads(ES.read_text())])
def test_the_words_have_the_hours_it_gives_up_after(table):
    for key in ("stop.force_gave_up", "alert.force_gave_up"):
        assert f" {F.GIVES_UP_H} h" in render(Message(key, {"left": ""}), table)


def test_amount_only_with_force_full_and_above_zero():
    with pytest.raises(ValueError):
        F.Force(F.Kind.FORCE, amount_mm=3.0)
    with pytest.raises(ValueError):
        F.Force(F.Kind.FULL, amount_mm=0.0)


def test_the_four_buttons():
    assert [(k, w) for k, w, _ in F.BUTTONS] == [
        (F.Kind.FORCE, F.When.NOW), (F.Kind.FORCE, F.When.TONIGHT),
        (F.Kind.FULL, F.When.NOW), (F.Kind.FULL, F.When.TONIGHT)]
    assert [key for *_, key in F.BUTTONS] == ["force_now", "force_tonight", "force_full_now", "force_full_tonight"]


def test_a_press_whose_cost_needs_a_lost_price_says_it_isnt_known(settings):
    s = dataclasses.replace(settings, tariff=dataclasses.replace(settings.tariff, blocks=((float("inf"), None),)))
    now = dt.datetime(2026, 12, 10, 0, 5, tzinfo=UTC)
    st = dataclasses.replace(S.tank_full(S.new(s, now), s, now), deficits={"lawn": 9.0, "verge": 9.0})
    p = S.plan(st, s, now, (now, now + dt.timedelta(hours=6)), S.Outlook(), force=FULL)
    assert sum(p.summary.delivered_l.values()) > 0
    assert (p.cost, p.extra_cost) == (None, None) and p.budget_cost == 0           # the money pays none of it
