"""Tonight's limit from the budget (F-200, D-28, D-36, D-39, D-58), on the shared made-up settings: two
zones at 25 L/min, so the minutes shown are litres / 25."""
import dataclasses
import datetime as dt
import math

import pytest
from sprink_o_matic.core import limit
from sprink_o_matic.core.limit import Ahead
from sprink_o_matic.core.model import Care, Spread

FLOWS = {"lawn": 25.0, "verge": 25.0}


def spread(settings, how):
    return dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, spread=how))


def tonight(settings, pool_l, days_left=4, care=Care.NORMAL, **kw):
    return limit.tonight(settings, care=care, pool_l=pool_l, days_left=days_left, month=12,
                         dryness=kw.pop("dryness", {"lawn": 12.0, "verge": 8.0}), flows=kw.pop("flows", FLOWS), **kw)


def test_the_even_night_is_the_money_left_over_the_watering_nights_left(settings):
    lim = tonight(spread(settings, Spread.CALENDAR), 6000, days_left=4)
    assert lim.nights == 4 and lim.even_l == 1500
    assert lim.limit_l == 1800 and lim.minutes(lim.limit_l) == 72      # x 1.2 binds: + 300 L, under + 500


@pytest.mark.parametrize(("even_min", "limit_min"), [(50, 60), (200, 220), (100, 120)])
def test_catch_up_is_the_smaller_of_the_factor_and_the_minutes(settings, even_min, limit_min):
    lim = tonight(spread(settings, Spread.CALENDAR), even_min * 25 * 4, days_left=4)
    assert lim.minutes(lim.even_l) == pytest.approx(even_min)
    assert lim.minutes(lim.limit_l) == pytest.approx(limit_min)


def test_the_minutes_are_turned_into_litres_at_the_weighted_mean_flow(settings):
    s = spread(settings.with_zone("lawn", weight=3), Spread.CALENDAR)
    lim = tonight(s, 200 * 4 * 30, days_left=4, flows={"lawn": 40.0, "verge": 0.0 or 20.0})
    assert lim.mean_lpm == pytest.approx((3 * 40 + 20) / 4)
    assert lim.catch_up_l == pytest.approx(20 * lim.mean_lpm)


def test_the_watering_nights_left_come_from_the_spread_option(settings):
    cal = tonight(spread(settings, Spread.CALENDAR), 100_000, days_left=20)
    exp = tonight(settings, 100_000, days_left=20)
    assert cal.nights == 20 and cal.spread == "calendar"
    assert exp.spread == "expected" and exp.nights == min(exp.asked, exp.paid, 20) and exp.nights < 20
    assert tonight(spread(settings, Spread.PACING), 100_000).off == "pacing"


def test_expected_is_at_most_what_the_money_pays(settings):
    joint = 9 * 300 + 7 * 200
    lim = tonight(settings, 2 * joint, days_left=20)
    assert lim.paid == 2 and lim.nights == 2 and lim.even_l == joint


def test_expected_counts_the_forecast_evaporation_then_the_normals(settings):
    hot = tonight(settings, 10**7, days_left=20, ahead=Ahead((9.0,) * 7, (), "hargreaves", 1.0))
    mild = tonight(settings, 10**7, days_left=20, ahead=Ahead((1.0,) * 7, (), "hargreaves", 1.0))
    assert hot.asked > mild.asked
    strict = tonight(settings, 10**7, days_left=20, care=Care.STRICT, ahead=Ahead((1.0,) * 7, (), "entity"))
    assert strict.asked > mild.asked                    # Strict ignores the forecast, +20% on the normals
    wet = tonight(settings, 10**7, days_left=20, ahead=Ahead((1.0,) * 7, (30.0,) * 7, "entity"))
    assert wet.asked < mild.asked


def test_at_least_one_watering_night(settings):
    lim = tonight(settings, 5000, days_left=20, dryness={"lawn": 0.0, "verge": 0.0},
                  ahead=Ahead((0.0,) * 7, (50.0,) * 7, "entity"))
    assert lim.asked == 0 and lim.nights == 1 and lim.even_l == 5000


@pytest.mark.parametrize(("care", "off"), [(Care.NO_BRAKES, "no_brakes"), (Care.YOLO, "yolo")])
def test_no_brakes_and_yolo_have_no_calculated_limit(settings, care, off):
    lim = tonight(settings, 6000, care=care)
    assert math.isinf(lim.limit_l) and lim.off == off


@pytest.mark.parametrize("how", [Spread.EXPECTED, Spread.CALENDAR])
def test_money_that_pays_any_amount_sets_no_limit(settings, how):
    """Free water (or a budget no one could use up): only the absolute maximum bounds the night."""
    lim = tonight(spread(settings, how), math.inf)
    assert math.isinf(lim.limit_l) and lim.off == "unlimited" and lim.even_l is None


def test_a_forced_night_has_no_calculated_limit(settings):
    assert tonight(settings, 6000, forced=True).off == "force"


def test_the_absolute_maximum_default_is_the_max_doses_x_1_2(settings):
    assert settings.night_max_default() == round((10 * 300 + 10 * 200) * 1.2)
    assert settings.night_max_l == 6000
    s = dataclasses.replace(settings, night=dataclasses.replace(settings.night, max_l=4500))
    assert s.night_max_l == 4500


def test_the_absolute_maximum_warns_when_it_makes_no_sense(settings):
    def warned(max_l, **kw):
        s = dataclasses.replace(settings, night=dataclasses.replace(settings.night, max_l=max_l))
        return [w.kind for w in limit.warnings(s, **kw)]
    assert warned(6000) == []
    assert warned(2000) == ["under_doses"]                     # under 1500 + 1000 L
    assert warned(1000) == ["under_largest_dose"]              # under the lawn's 1500 L
    assert warned(6000, window_min=200, flows=FLOWS) == ["over_window"]       # 200 min x 25 L/min = 5000 L


def test_hargreaves_and_its_scale_to_the_station():
    ra = limit.ra_day_mm(-30.0, 355)                            # midsummer in the south: about 17 mm
    assert 16 < ra < 18.5
    e = limit.hargreaves(32, 18, ra)
    assert 5 < e < 8
    assert limit.scale([(e * 0.8, 32, 18, ra)] * 30) == pytest.approx(0.8)
    assert limit.scale([]) is None
    assert limit.scale([(100.0, 32, 18, ra)]) == 2.0            # a bad record is clamped


@pytest.mark.parametrize("bad", [math.nan, math.inf])
def test_an_et0_forecast_that_is_no_number_is_unknown(bad):
    assert limit.et0_entity_days(str(bad), {"forecast": [4.0]}) == []
    assert limit.et0_entity_days("5", {"forecast": [4.0, {"et0": bad}, 3.0]}) == [5.0, 4.0]


def test_a_day_s_evaporation_is_the_forecast_s_then_its_month_s_normal(settings):
    """The forecast's days begin at the night's date: today, before it, has the normal, as has every day after them."""
    normal = tuple(float(m) for m in range(1, 13))
    s = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, et0_normal=normal))
    day = lambda n: dt.date(2026, 1, 30) + dt.timedelta(days=n)                       # noqa: E731
    got = [limit.day_et0(s, Ahead((7.5, 8.5), (), "entity"), day(1), day(n)) for n in range(4)]
    assert got == [1.0, 7.5, 8.5, 2.0]
    assert limit.day_et0(s, Ahead((7.5, 8.5), (), "entity"), day(1), day(9)) == 2.0
    assert limit.day_et0(s, Ahead((7.5, 8.5), (), "entity"), None, day(0)) == 1.0
