"""The settings' coverage check (F-227, D-61): an average day of the hottest month against the window and the
tank. The nightly warning about real nights is F-228's."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import coverage as C
from sprink_o_matic.core.model import Supply, SupplyType


def _need(settings):
    """Lawn 0.7 x 4.5 mm (January, the hottest) x 300 m², Verge the same x 200 m²."""
    return sum(z.kc * 4.5 * z.area_m2 for z in settings.zones)


def test_the_hottest_month_and_its_night(settings):
    assert C.hottest_month(settings) == 1
    assert C.hot_night(settings, dt.date(2026, 12, 21)) == dt.date(2027, 1, 15)
    assert C.hot_night(settings, dt.date(2027, 1, 15)) == dt.date(2027, 1, 15)


def test_enough_window_and_tank_warn_of_nothing(settings):
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=40))
    c = C.check(s, 360)
    assert c.need_l == pytest.approx(_need(s)) and c.causes == () and c.pct >= 100


def test_a_short_window_is_named(settings):
    """63 minutes of watering (1575 L at 25 L/min) in a 30-minute window, less the 2-minute margin."""
    free = dataclasses.replace(settings, supply=Supply(SupplyType.UNLIMITED))
    c = C.check(free, 30)
    assert c.causes == ("window",) and c.tank_pct is None
    assert c.window_pct == pytest.approx(100 * 28 / (_need(free) / 25))
    assert "the window is too short" in C.say(c) and "January" in C.say(c)


def test_the_soak_takes_its_share_of_the_window(settings):
    """A 14-minute block then a 30-minute soak: 14 of every 44 minutes water."""
    soaked = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, soak_min=30),
                                 supply=Supply(SupplyType.UNLIMITED))
    c = C.check(soaked, 102)
    assert c.window_pct == pytest.approx(100 * 100 * 14 / 44 / (_need(soaked) / 25))


def test_a_tank_that_fills_too_slowly_is_named(settings):
    """1000 L above the reserve, plus 1 L/min over 6 hours less the house's 20 L/h: under the need."""
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=1))
    c = C.check(s, 360)
    assert c.causes == ("tank",)
    assert c.tank_pct == pytest.approx(100 * (1000 + 360 - 120) / _need(s))
    assert "the tank fills too slowly" in C.say(c) and "window" not in C.say(c)


def test_a_tank_counted_by_a_sensor_alone_is_not_checked(settings):
    assert C.check(settings, 360).tank_pct is None                 # no fixed rate: its fill isn't known here


def test_a_zone_without_a_flow_estimate_is_left_out_and_named(settings):
    s = settings.with_zone("verge", estimate_lpm=None, meter=True)
    c = C.check(s, 10)
    assert c.left_out == ("Verge",) and "Verge" in C.say(c)
    assert C.check(s.with_zone("lawn", estimate_lpm=None, meter=True), 10) is None
