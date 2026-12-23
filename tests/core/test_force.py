"""Force irrigate (F-233, D-55, D-56): the planner's force rules, the money split, the extra booked apart,
the night's waits, and the figures a press would give. Made-up numbers throughout."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import budget, night, planner, tariff
from sprink_o_matic.core import force as F
from sprink_o_matic.core import state as S
from sprink_o_matic.core.budget import MonthUse, Run
from sprink_o_matic.core.model import Care, Mode
from sprink_o_matic.core.planner import Tonight, Why, ZoneMemory
from sprink_o_matic.core.water import Flow, Source

NIGHT = dt.date(2026, 12, 10)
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
