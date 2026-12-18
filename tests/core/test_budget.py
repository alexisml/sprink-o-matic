import dataclasses
import datetime as dt
import math

import pytest
from sprink_o_matic.core import budget, tariff
from sprink_o_matic.core.budget import ClosedMonth, ExtremeState, MonthUse
from sprink_o_matic.core.model import Care, Extreme

from tests.conftest import with_supply_meter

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


def test_shares_are_ceilings_in_litres(settings):
    m = _money(settings, used={"lawn": 3000, "verge": 1000})
    whole = 4000 + m.allowance_l
    assert m.zone_left_l["lawn"] == pytest.approx(min(0.6 * whole - 3000, m.allowance_l))
    assert m.zone_left_l["verge"] == pytest.approx(min(0.4 * whole - 1000, m.allowance_l))


def test_extreme_and_paused_shares(settings):
    assert _money(settings, extreme_on=True).shares == pytest.approx({"lawn": 0.75, "verge": 0.25})
    m = _money(settings, paused=frozenset({"verge"}))
    assert m.shares == {"lawn": 1.0, "verge": 0.0}
    assert m.zone_left_l["verge"] == 0


def test_last_week_the_first_zone_takes_what_is_left(settings):
    early = _money(settings, day=D(2026, 12, 10))
    late = _money(settings, day=D(2026, 12, 26))
    assert late.days_left == 6
    assert late.zone_left_l["lawn"] == pytest.approx(late.allowance_l)
    assert early.zone_left_l["lawn"] < early.allowance_l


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
    assert m.yolo and math.isinf(m.allowance_l) and math.isinf(m.zone_left_l["verge"])


def test_mains_meter_plans_against_at_least_the_usual_house(settings):
    s = with_supply_meter(settings)
    m = budget.money(s, D(2026, 12, 3), MonthUse({"lawn": 1000}, metered_total_m3=3.0), [], care=Care.NORMAL)
    assert not m.estimated
    assert m.house_m3 == 10                      # 2 m3 seen so far, planned as 10
    assert m.spent == tariff.extra(3, 1, s.tariff)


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


def test_estimated_litres_flag_the_month(settings):
    s = with_supply_meter(settings)
    runs = [budget.Run(dt.datetime(2026, 12, 5, 1), "lawn", 10, 250, "auto", estimated=True)]
    use = budget.month_use(runs, D(2026, 12, 1), D(2027, 1, 1), metered_total_m3=3.0)
    assert use.estimated
    assert budget.money(s, D(2026, 12, 6), use, [], care=Care.NORMAL).estimated


def test_dry_run_runs_never_count(settings):
    runs = [budget.Run(dt.datetime(2026, 12, 5, 1), "lawn", 10, 250, "dry_run")]
    assert budget.month_use(runs, D(2026, 12, 1), D(2027, 1, 1)).irrigation_l == {}


@pytest.mark.parametrize(("rest", "most"), [(0, 16), (1, 8), (2, 6), (3, 4)])
def test_pacing_asks_at_most_one_watering_per_rest_cycle(settings, rest, most):
    """F-005, F-064: at most one watering every rest nights + 1, over the days left."""
    p = budget.pace(settings.zone("lawn"), 200.0, b=settings.budget, care=Care.NORMAL, month=12,
                    days_left=16, left_l=math.inf, rest_nights=rest)
    assert p.asked == most
