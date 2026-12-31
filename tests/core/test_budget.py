import dataclasses
import datetime as dt
import math

import pytest
from sprink_o_matic.core import budget, codec, gone, tariff
from sprink_o_matic.core import state as S
from sprink_o_matic.core.budget import ClosedMonth, ExtremeState, MonthUse, Run
from sprink_o_matic.core.model import Care, Extreme, Tariff

D = dt.date


def test_billing_month_calendar():
    assert budget.billing_month(D(2026, 12, 16), 1) == (D(2026, 12, 1), D(2027, 1, 1))


def test_billing_month_from_a_reading_day():
    assert budget.billing_month(D(2026, 12, 16), 20) == (D(2026, 11, 20), D(2026, 12, 20))
    assert budget.billing_month(D(2026, 1, 3), 20) == (D(2025, 12, 20), D(2026, 1, 20))
    assert budget.billing_month(D(2026, 12, 20), 20) == (D(2026, 12, 20), D(2027, 1, 20))


def test_reading_day_must_exist_every_month():
    with pytest.raises(ValueError):
        budget.billing_month(D(2026, 2, 10), 30)


def test_ceiling_by_season(settings):
    assert budget.ceiling(D(2026, 12, 1), settings.budget) == 3000
    assert budget.ceiling(D(2026, 6, 1), settings.budget) == 1500


def _money(settings, day=D(2026, 12, 10), used=None, closed=(), **kw):
    return budget.money(settings, day, MonthUse(used or {}), list(closed), care=kw.pop("care", Care.NORMAL), **kw)


def test_month_allowance_is_the_tariff_edge_under_the_margin(settings):
    m = _money(settings)
    assert m.effective == pytest.approx(3000 * 0.85)
    assert m.limited_by == "month" and m.estimated
    assert m.allowance_l == pytest.approx(tariff.m3_affordable(10, 0, 2550, settings.tariff) * 1000)
    assert m.days_left == 22


def test_spent_is_irrigations_extra(settings):
    m = _money(settings, used={"lawn": 3000, "verge": 1000})
    assert m.spent == tariff.extra(14, 4, settings.tariff)
    assert m.irrigation_m3 == pytest.approx(4)


def test_one_pool_for_every_zone(settings):
    """F-202: no shares, no last-week rule; every zone draws from the month's one pool."""
    m = _money(settings, used={"lawn": 3000, "verge": 1000})
    assert not hasattr(m, "zone_left_l") and not hasattr(m, "shares")
    late = _money(settings, day=D(2026, 12, 26))
    assert late.allowance_l == pytest.approx(_money(settings).allowance_l)


@pytest.mark.parametrize("key", ["share", "share_extreme"])
def test_old_shares_are_refused_like_any_unknown_key(key):
    """No migration for design E (the owner, 2026-12-20): an old share is an unknown key."""
    from sprink_o_matic.core.model import Settings

    from tests.conftest import GENERIC

    old = {**GENERIC, "zones": [{**z, key: 0.5} for z in GENERIC["zones"]]}
    with pytest.raises(ValueError, match=key):
        Settings.from_dict(old)


def test_twelve_months_can_be_the_limit(settings):
    closed = [ClosedMonth(D(2026, m, 1), 30, 20, 1500) for m in range(1, 12)]   # 16 500 spent
    m = _money(settings, closed=closed)
    assert m.limited_by == "12_months"
    assert m.cap == pytest.approx(15000 * 0.85 - 16500 if 15000 * 0.85 > 16500 else 0)
    assert m.allowance_l == 0


def test_only_the_last_eleven_closed_months_count(settings):
    closed = [ClosedMonth(D(2025, 12, 1), 40, 30, 9000)] + [ClosedMonth(D(2026, m, 1), 10, 0, 0) for m in range(1, 12)]
    assert _money(settings, closed=closed).spent_12 == 0


def test_yolo_lifts_every_money_limit(settings):
    closed = [ClosedMonth(D(2026, m, 1), 30, 20, 1500) for m in range(1, 12)]
    m = _money(settings, closed=closed, care=Care.YOLO)
    assert m.yolo and math.isinf(m.allowance_l)


@pytest.mark.parametrize(("metered", "house"), [(3.0, 10), (15.0, 14.0)])
def test_the_supply_meters_house_is_never_under_the_usual_one(settings, metered, house):
    """Early in the month the meter saw only part of it (D-63): the house is what the meter saw less the
    irrigation, or the usual month if that is more; what was spent and what is left price it the same."""
    m = budget.money(settings, D(2026, 12, 3), MonthUse({"lawn": 1000}, metered_total_m3=metered), [],
                     care=Care.NORMAL)
    assert not m.estimated and m.house_m3 == house
    assert m.spent == tariff.extra(house + 1, 1, settings.tariff)


def test_a_forced_nights_extra_is_not_the_houses_water(settings):
    """The meter saw the extra (D-49) too: 37 = 12 the house + 10 the month's irrigation + 15 extra."""
    r = budget.Run(dt.datetime(2026, 12, 5, 1), "lawn", 100, 25_000, "auto", metered_l=25_000, extra_l=15_000)
    use = budget.month_use([r], D(2026, 12, 1), D(2027, 1, 1), 37.0)
    assert use.irrigation_l == {"lawn": 10_000} and budget.house_m3(use, settings.budget) == 12
    m = budget.money(settings, D(2026, 12, 20), use, [], care=Care.NORMAL)
    assert (m.house_m3, m.spent) == (12, tariff.extra(22, 10, settings.tariff))


def test_the_money_counts_what_the_meter_measured():
    """An outlier (D-63): the zone was credited 250 L, the meter counted 400."""
    r = budget.Run(dt.datetime(2026, 12, 5, 1), "lawn", 10, 250, "auto", metered_l=400)
    assert r.billed_l == 400 and dataclasses.replace(r, metered_l=None).billed_l == 250
    assert budget.month_use([r], D(2026, 12, 1), D(2027, 1, 1)).irrigation_l == {"lawn": 400}


def test_a_measured_runs_cost_is_the_measured_waters(settings):
    r = budget.Run(dt.datetime(2026, 12, 5, 1), "lawn", 10, 5000, "auto", metered_l=8000)
    assert budget.booking_cost([], r, settings) == tariff.added(10, 0, 8000, settings.tariff) > 0


# ---- backing off ----------------------------------------------------------------------------

def _pace(settings, deficit=4.0, left_l=2 * 9 * 300, days_left=16, care=Care.NORMAL, **kw):
    return budget.pace(settings.zone("lawn"), deficit, b=settings.budget, care=care, month=12,
                       days_left=days_left, left_l=left_l, **kw)


def test_pace_when_money_is_short(settings):
    p = _pace(settings)
    assert p.affordable == 2
    asked = math.ceil((4 + 0.7 * 4.2 * 16 - 9) / 9)
    assert p.asked == asked
    more = 0.7 * 4.2 * (16 / 2 - 16 / asked)
    assert p.threshold == round(min(9 + more, 18), 1)
    assert p.stretched


def test_pace_never_past_the_floor(settings):
    p = _pace(settings, left_l=1 * 9 * 300, days_left=30)
    assert p.threshold == 18


def test_pace_when_money_covers_it(settings):
    p = _pace(settings, left_l=100_000)
    assert (p.threshold, p.stretched) == (9, False)


def test_pace_no_money(settings):
    assert math.isinf(_pace(settings, left_l=100).threshold)


def test_pacing_compares_the_pool_with_every_zones_watering(settings):
    """F-202, D-39: the pool against one proper watering of all zones together."""
    joint = 9 * 300 + 7 * 200
    p = _pace(settings, left_l=2 * joint, joint_l=joint)
    assert p.affordable == 2 and p.stretched
    alone = _pace(settings, left_l=2 * joint)                 # this zone's own watering: more of them
    assert alone.affordable > p.affordable


def test_pacing_with_less_than_every_zones_watering_waits_for_the_floor(settings):
    joint = 9 * 300 + 7 * 200
    p = _pace(settings, left_l=9 * 300, joint_l=joint)        # pays this zone once, not all of them
    assert p.affordable == 0 and p.threshold == 18


def test_estricto_asks_more_and_ignores_forecast(settings):
    normal = _pace(settings, forecast_rain_mm=20)
    strict = _pace(settings, forecast_rain_mm=20, care=Care.STRICT)
    assert strict.asked > normal.asked


def test_sin_freno_never_stretches(settings):
    assert _pace(settings, care=Care.NO_BRAKES).threshold == 9


def test_asked_at_most_every_other_night(settings):
    assert _pace(settings, deficit=25, days_left=6).asked == 3


def test_suave_counts_normal_rain_only_when_configured(settings):
    s2 = dataclasses.replace(settings, budget=dataclasses.replace(
        settings.budget, rain_normal=(90,) * 12))
    plain = _pace(settings, care=Care.RELAXED)
    with_rain = budget.pace(s2.zone("lawn"), 4.0, b=s2.budget, care=Care.RELAXED, month=12,
                            days_left=16, left_l=2 * 9 * 300)
    assert plain == _pace(settings)              # no table: same as Normal
    assert with_rain.asked < plain.asked


# ---- 'extreme' ----------------------------------------------------------------------------------

def test_extreme_on_after_five_days_off_after_three():
    ex, s = Extreme(), ExtremeState()
    for d in (16, 16, 16, 16):
        s = budget.extreme_day(s, d, ex)
    assert not s.on
    s = budget.extreme_day(s, 15, ex)
    assert s.on
    for d in (10, 10):
        s = budget.extreme_day(s, d, ex)
    assert s.on
    s = budget.extreme_day(s, 20, ex)              # back over: the count restarts
    for d in (10, 10):
        s = budget.extreme_day(s, d, ex)
    assert s.on
    assert not budget.extreme_day(s, 10, ex).on


def test_extreme_run_breaks():
    ex, s = Extreme(), ExtremeState()
    for d in (16, 16, 16, 16, 3, 16):
        s = budget.extreme_day(s, d, ex)
    assert not s.on and s.run == 1


def test_month_use_counts_only_real_runs_in_the_month():
    t = dt.datetime(2026, 12, 5, 1, 0)
    runs = [budget.Run(t, "lawn", 10, 250, "auto"), budget.Run(t, "lawn", 10, 250, "dry_run"),
            budget.Run(t, "verge", 4, None, "manual"), budget.Run(dt.datetime(2026, 11, 30), "lawn", 9, 99, "auto")]
    assert budget.month_use(runs, D(2026, 12, 1), D(2027, 1, 1)).irrigation_l == {"lawn": 250}


def test_month_use_says_each_zones_own_water_its_extra_included_and_which_is_estimated():
    """What the panel's Costs shows (D-72): the litres the cost is for, by the meter where there is one."""
    t = dt.datetime(2026, 12, 5, 1)
    use = budget.month_use([
        budget.Run(t, "lawn", 40, 800.0, "auto", metered_l=1000.0, extra_l=300.0),
        budget.Run(t, "lawn", 10, 100.0, "manual", estimated=True),
        budget.Run(t, "lawn", 10, 100.0, "dry_run", estimated=True),
        budget.Run(t, "verge", 10, 250.0, "auto", estimated=True)], D(2026, 12, 1), D(2027, 1, 1))
    assert use.ours_l == {"lawn": 1000.0, "verge": 250.0} and use.by_flow == {"verge"}
    assert use.irrigation_l == {"lawn": 700.0, "verge": 250.0} and use.estimated


def test_what_someone_else_watered_is_the_houses_water_not_irrigations(settings):
    """It costs the month nothing, and ours is priced on top of it, as the bill does (F-213)."""
    t, b = dt.datetime(2026, 12, 5, 9), settings.budget
    theirs, ours = budget.Run(t, "lawn", 60, 6000, "manual"), budget.Run(t, "lawn", 40, 1000, "auto")
    use = budget.month_use([theirs, ours], D(2026, 12, 1), D(2027, 1, 1))
    assert (use.irrigation_l, use.outside_l) == ({"lawn": 1000}, 6000)
    assert budget.house_m3(use, b) == b.expected_house_m3 + 6
    m = budget.money(settings, D(2026, 12, 6), use, [], care=Care.NORMAL)
    assert m.spent == tariff.extra(17, 1, settings.tariff) == budget.booking_cost([theirs], ours, settings)
    assert budget.booking_cost([], theirs, settings) == 0
    metered = dataclasses.replace(use, metered_total_m3=20.0)              # the meter saw all of it, once
    assert budget.house_m3(metered, b) == 19
    early = dataclasses.replace(use, metered_total_m3=8.0)                 # 1 m3 of the house's own so far
    assert budget.house_m3(early, b) == b.expected_house_m3 + 6


def test_extra_is_priced_past_what_someone_else_watered(settings):
    t = dt.datetime(2026, 12, 5, 9)
    runs = [budget.Run(t, "lawn", 60, 6000, "manual"), budget.Run(t, "lawn", 40, 1000, "auto", extra_l=400)]
    cost, litres = budget.extra(runs, D(2026, 12, 1), D(2027, 1, 1), settings)
    assert (cost, litres) == (pytest.approx(tariff.added(16, 0.6, 400, settings.tariff)), 400)


@pytest.mark.parametrize("metered, by_flow, by", [
    (None, False, ("house",)), (3.0, True, ("flow",)), (None, True, ("house", "flow")), (3.0, False, ())])
def test_the_money_says_what_makes_it_an_estimate(settings, metered, by_flow, by):
    use = MonthUse({"lawn": 250.0}, metered, by_flow)
    for care in (Care.NORMAL, Care.YOLO):
        m = budget.money(settings, D(2026, 12, 6), use, [], care=care)
        assert m.estimated_by == by and m.estimated == bool(by)


@pytest.mark.parametrize("this, before, cost, is_", [
    (False, False, 900, False), (True, False, 900, True), (False, True, 900, True),
    (False, True, 0, False)])                                              # an estimate of nothing is nothing, exactly
def test_the_12_months_are_an_estimate_when_any_of_them_is(settings, this, before, cost, is_):
    use = MonthUse({"lawn": 250.0}, 3.0, estimated=this)
    closed = [ClosedMonth(D(2026, 10, 1), 30, 20, cost, estimated=before), ClosedMonth(D(2026, 11, 1), 30, 20, 900)]
    m = budget.money(settings, D(2026, 12, 6), use, closed, care=Care.NORMAL)
    assert (m.estimated, m.estimated_12) == (this, is_)


def test_a_month_that_no_longer_counts_makes_no_estimate(settings):
    closed = [ClosedMonth(D(2025, 12, 1), 30, 20, 900, estimated=True),
              *(ClosedMonth(D(2026, m, 1), 30, 20, 900) for m in range(1, 12))]
    assert not budget.money(settings, D(2026, 12, 6), MonthUse({}, 3.0), closed, care=Care.YOLO).estimated_12


def test_estimated_litres_flag_the_month(settings):
    runs = [budget.Run(dt.datetime(2026, 12, 5, 1), "lawn", 10, 250, "auto", estimated=True)]
    use = budget.month_use(runs, D(2026, 12, 1), D(2027, 1, 1), metered_total_m3=3.0)
    assert use.estimated
    assert budget.money(settings, D(2026, 12, 6), use, [], care=Care.NORMAL).estimated


def test_dry_run_runs_never_count(settings):
    runs = [budget.Run(dt.datetime(2026, 12, 5, 1), "lawn", 10, 250, "dry_run")]
    assert budget.month_use(runs, D(2026, 12, 1), D(2027, 1, 1)).irrigation_l == {}


@pytest.mark.parametrize(("rest", "most"), [(0, 16), (1, 8), (2, 6), (3, 4)])
def test_pacing_asks_at_most_one_watering_per_rest_cycle(settings, rest, most):
    """F-005, F-064: at most one watering every rest nights + 1, over the days left."""
    p = budget.pace(settings.zone("lawn"), 200.0, b=settings.budget, care=Care.NORMAL, month=12,
                    days_left=16, left_l=math.inf, rest_nights=rest)
    assert p.asked == most


def test_extreme_remembers_the_day_its_spell_began():
    ex, s = Extreme(), ExtremeState()
    for i, d in enumerate((16, 16, 16, 16, 16)):
        s = budget.extreme_day(s, d, ex, D(2026, 12, 1 + i))
    assert s.on and s.since == D(2026, 12, 5)
    s = budget.extreme_day(s, 10, ex, D(2026, 12, 6))
    assert s.on and s.since == D(2026, 12, 5)          # still the same spell
    for i in range(2):
        s = budget.extreme_day(s, 10, ex, D(2026, 12, 7 + i))
    assert not s.on and s.since is None


# ---- the month's money gone (F-230) ---------------------------------------------------------------

NIGHT = D(2026, 12, 10)
AT = dt.datetime(2026, 12, 10, 22, 0, tzinfo=dt.UTC)


def _m(*, spent=2000.0, cap=2550.0, allowance_l=1000.0, days_left=10, start=D(2026, 12, 1)):
    return budget.Money(start, days_left, 3000, cap, 10, ("house",), 50, spent, spent, cap, "month", allowance_l)


def _gone(settings, g=None, *, m=None, dryness=None, mode=None, extra_l=0.0, forced=False, paused=frozenset(),
          care=Care.NORMAL, night=NIGHT):
    from sprink_o_matic.core import gone
    from sprink_o_matic.core.model import Mode
    return gone.check(settings, g or gone.Gone(), night=night, at=AT, mode=mode or Mode.LIVE, care=care,
                      m=m or _m(), dryness={"lawn": 5.0, "verge": 3.0} if dryness is None else dryness,
                      paused=paused, extra_l=extra_l, forced=forced)


def test_gone_when_the_money_left_cannot_pay_the_cheapest_proper_watering(settings):
    # the verge's proper watering is the cheapest: 7 mm x 200 m2 = 1400 L
    assert _gone(settings, m=_m(allowance_l=1399)).sent == 1
    assert _gone(settings, m=_m(allowance_l=1400)).sent == 0
    # the ceiling reached, but what comes next is free: not gone
    assert _gone(settings, m=_m(allowance_l=math.inf, spent=2550)).sent == 0
    assert _gone(settings, m=_m(allowance_l=5000, spent=0.0, cap=0.0)).sent == 0
    g = _gone(settings, m=_m(allowance_l=1000))
    assert (g.at, g.spent, g.cap, g.days_left) == (AT, 2000.0, 2550.0, 10)
    # at the month's normal evaporation (4.2 mm/day in December, x kc 0.7): 10 days ahead
    assert {z.zone: (z.dryness_mm, z.due_mm, z.month_end_mm) for z in g.zones} == {
        "lawn": (5.0, 9, 34.4), "verge": (3.0, 7, 32.4)}


def test_gone_with_every_zone_paused_is_told_by_the_spending(settings):
    """No watering to pay for, so only the ceiling says it (the repair, D-62), unless what comes next is free."""
    every = frozenset({"lawn", "verge"})
    assert _gone(settings, m=_m(spent=2550), paused=every).now
    assert not _gone(settings, m=_m(spent=2549), paused=every).now
    assert not _gone(settings, m=_m(spent=2550, allowance_l=math.inf), paused=every).now


def test_free_water_gives_no_second_notice_and_no_extra(settings):
    """Money was added since the first notice, which would allow a second; but the water is free now."""
    first = _gone(settings, m=_m(allowance_l=1000))
    assert _gone(settings, first, m=_m(allowance_l=1000), extra_l=500).sent == 2
    assert _gone(settings, first, m=_m(allowance_l=math.inf), extra_l=500).sent == 1
    assert _gone(settings, first, m=_m(allowance_l=math.inf, cap=5000.0)).sent == 1


def test_gone_counts_only_zones_not_paused(settings):
    # the verge paused: the lawn's 2700 L is the cheapest proper watering left
    assert _gone(settings, m=_m(allowance_l=2000), paused=frozenset({"verge"})).sent == 1
    assert [z.zone for z in _gone(settings, m=_m(allowance_l=2000), paused=frozenset({"verge"})).zones] == ["lawn"]


def test_gone_only_while_a_zone_is_due_or_will_be_this_month(settings):
    # 3 days left, 2 after tonight: 3 x 4.2 x 0.7 = 8.82 mm to come
    m = _m(days_left=3)
    assert _gone(settings, m=m, dryness={"lawn": -4.0, "verge": -2.0}).sent == 0     # a month of rain: quiet
    assert _gone(settings, m=m, dryness={"lawn": -4.0, "verge": -1.8}).sent == 1     # the verge reaches 7


def test_gone_says_nothing_in_the_last_nights(settings):
    assert _gone(settings, m=_m(days_left=3)).sent == 1
    assert _gone(settings, m=_m(days_left=2)).sent == 0
    assert _gone(settings, m=_m(days_left=1)).sent == 0


def test_gone_at_most_twice_a_month_the_second_after_money_was_added(settings):
    first = _gone(settings)
    assert first.sent == 1
    assert _gone(settings, first) == first                         # nothing added: no second
    second = _gone(settings, first, extra_l=800.0)                 # a forced night watered past the budget
    assert second.sent == 2 and second.at == first.at
    assert _gone(settings, first, m=_m(cap=2600, spent=2600)).sent == 2     # a higher ceiling
    assert _gone(settings, second, extra_l=2000.0) == second       # twice is all
    nxt = _gone(settings, second, m=_m(start=D(2027, 1, 1)), night=D(2027, 1, 10))
    assert (nxt.month, nxt.sent) == (D(2027, 1, 1), 1)             # a new billing month starts again


def test_gone_quiet_in_off_on_a_forced_night_in_yolo_or_with_the_setting_off(settings):
    from sprink_o_matic.core.model import Mode
    assert _gone(settings, mode=Mode.OFF).sent == 0
    assert _gone(settings, mode=Mode.DRY_RUN).sent == 1
    assert _gone(settings, forced=True).sent == 0
    assert _gone(settings, care=Care.YOLO).sent == 0
    off = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, notify_gone=False))
    assert _gone(off).sent == 0


def test_gone_says_what_it_found(settings):
    from sprink_o_matic.core import gone, messages
    """With no sum of money: it is sent to people with no format of theirs to write one in (D-90)."""
    text = messages.render(gone.message(_gone(settings), {"lawn": "Lawn", "verge": "Verge"}))
    assert text == ("This month's irrigation budget is used up, with 10 days left. "
                    "Lawn: 5 of 9 mm now, 34.4 mm by the month's end without water · "
                    "Verge: 3 of 7 mm now, 32.4 mm by the month's end without water")


# ---- a lost price (F-061) ----------------------------------------------------------------

LOST = Tariff(100, ((5, None), (10, 100)), ((15, 10), (math.inf, 70)))


def _with(settings, tariff_, *, ceiling=3000, year=20000, house=3):
    b = dataclasses.replace(settings.budget, summer=ceiling, winter=ceiling, year=year, expected_house_m3=house)
    return dataclasses.replace(settings, tariff=tariff_, budget=b)


@pytest.mark.parametrize("ceiling", [0, 3000])
def test_a_bill_that_isnt_known_pays_for_nothing(settings, ceiling):
    s, use = _with(settings, LOST, ceiling=ceiling), MonthUse({"lawn": 5000.0})
    m = budget.money(s, dt.date(2027, 1, 21), use, [], care=Care.NORMAL)
    assert (m.spent, m.spent_12, m.allowance_l, m.unlimited) == (None, None, 0, False)
    assert gone.money_gone(s, m, ["lawn"]) and gone.money_gone(s, m, [])
    assert budget.money(s, dt.date(2027, 1, 21), use, [], care=Care.YOLO).unlimited


@pytest.mark.parametrize("stored", [-999999999900.0, 1e12, None])
def test_a_month_closed_at_no_real_cost_is_priced_again(settings, stored):
    """A lost price closed it so; its m3 are known, so the tariff as it is now prices it."""
    month = codec.load(ClosedMonth, {"start": "2027-01-01", "total_m3": 25.0, "irrigation_m3": 15.0, "cost": stored})
    assert month.cost is None
    day = dt.date(2027, 2, 10)
    s = _with(settings, Tariff(0, (), ((math.inf, 10),)), year=200)
    m = budget.money(s, day, MonthUse({}), [month], care=Care.NORMAL)
    assert m.spent_12 == 150 and m.limited_by == "12_months"
    assert m.cap == pytest.approx(200 * (1 - s.budget.margin) - 150)
    still = budget.money(_with(settings, LOST, year=200), day, MonthUse({}), [dataclasses.replace(
        month, total_m3=8.0, irrigation_m3=5.0)], care=Care.NORMAL)
    assert still.cap == pytest.approx(200 * (1 - s.budget.margin))                 # still unknown: counts 0 there
    assert still.spent == 0 and still.spent_12 is None                             # but the year's cost isn't known


def test_a_month_without_irrigation_closes_at_nothing_whatever_its_bill(settings):
    s = _with(settings, LOST)
    st = S.new_day(S.new(s, dt.datetime(2027, 1, 10, tzinfo=dt.UTC)), s, dt.date(2027, 1, 10))
    assert S.new_day(st, s, dt.date(2027, 2, 1)).closed[-1].cost == 0


def test_a_month_whose_bill_fell_gives_the_twelve_months_nothing(settings):
    """Passing into a cheaper block billed whole saves on the house's water: the year's money doesn't grow."""
    falls = Tariff(0, (), ((15, 10), (30, 50), (math.inf, 0)), 15)
    s = _with(settings, falls, year=1000, house=26)
    st = dataclasses.replace(S.new_day(S.new(s, dt.datetime(2027, 1, 10, tzinfo=dt.UTC)), s, dt.date(2027, 1, 10)),
                             runs=(Run(dt.datetime(2027, 1, 12, tzinfo=dt.UTC), "lawn", 200, 5000.0, "auto"),))
    st = S.new_day(st, s, dt.date(2027, 2, 1))
    assert st.closed[-1].cost == 0
    m = budget.money(s, dt.date(2027, 2, 1), MonthUse({}), list(st.closed), care=Care.NORMAL)
    assert m.cap == pytest.approx(min(3000, 1000) * (1 - s.budget.margin))
    now = budget.money(s, dt.date(2027, 1, 20), MonthUse({"lawn": 5000.0}), [], care=Care.NORMAL)
    assert now.spent == 0 and now.unlimited and not gone.money_gone(s, now, ["lawn"])


def test_costs_past_a_lost_price_are_unknown(settings):
    s = _with(settings, LOST)
    run = Run(dt.datetime(2027, 1, 12, tzinfo=dt.UTC), "lawn", 200, 5000.0, "auto", extra_l=1000.0)
    assert budget.booking_cost([], run, s) is None
    assert budget.extra([run], dt.date(2027, 1, 1), dt.date(2027, 2, 1), s) == (None, 1000.0)
    assert tariff.total([1.0, None]) is None and tariff.total([1.0, 2.0]) == 3 and tariff.total([]) == 0
