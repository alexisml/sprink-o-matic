"""The settings' coverage check (F-227, D-61): an average day of the hottest month against the window and the
tank. The nightly warning about real nights is F-228's."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import coverage as C
from sprink_o_matic.core.messages import render
from sprink_o_matic.core.model import Supply, SupplyType
from sprink_o_matic.core.warn import Dismissed


def _text(c):
    return " ".join(render(m) for m in C.says(c))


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
    """63 minutes of watering (1575 L at 25 L/min, one block of 14 after another, no soak) and the 2-minute
    margin in a 30-minute window."""
    free = dataclasses.replace(settings, supply=Supply(SupplyType.UNLIMITED))
    c = C.check(free, 30)
    assert c.causes == ("window",) and c.tank_pct is None
    assert c.window_pct == pytest.approx(100 * 30 / 65)
    assert "The window is too short" in _text(c) and "need about 1575 L" in _text(c) and "tank" not in _text(c)


def _at(pct, tank=None):
    return C.Coverage(1, 1000.0, pct, tank)


def _entry(pct):
    now = dt.datetime(2027, 1, 20, tzinfo=dt.UTC)
    return Dismissed(C.warn(_at(pct or 50.0)), now, now, pct=pct)


@pytest.mark.parametrize("now, kept", [
    (70.0, True), (65.0, True), (61.0, True),
    (60.9, False), (60.0, False), (59.9, False),     # shown as 60%, 10 points lower: back
    (95.0, True), (99.9, True),             # a rise short of 100% keeps it, at the figure dismissed
    (100.0, False),                         # full: off the list
])
def test_dismissed_at_70_it_comes_back_at_60_and_goes_at_100(now, kept):
    """D-62, the owner's: "if dismissed at 70, then lowers to 60, it comes back... but if lowers to 65, not"."""
    d = _entry(70.0)
    assert C.follow(_at(now), d) == (d if kept else None)


def test_the_tank_counts_as_the_window_does():
    d = _entry(70.0)
    assert C.follow(_at(100.0, tank=72.0), _entry(None)).pct == 72             # the lower of the two is remembered
    assert C.follow(_at(100.0, tank=61.0), d) == d and C.follow(_at(100.0, tank=60.0), d) is None


@pytest.mark.parametrize("dismissed, now, back", [(69.6, 60.4, False), (69.6, 59.9, True), (70.4, 60.6, True)])
def test_the_rule_goes_by_the_whole_percents_shown(dismissed, now, back):
    """Writer's default: 69% to 60% is 9 points, 70% to 60% is 10, whatever the decimals."""
    assert (C.follow(_at(now), _entry(dismissed)) is None) is back


def test_a_window_with_room_to_spare_is_shown_as_whole():
    assert C.warn(_at(180.0, tank=50.0)).params["window_pct"] == "100%"


@pytest.mark.parametrize("pct, shown", [(99.6, "99%"), (99.999, "99%"), (100.0, "100%"), (69.99, "69%"), (70.0, "70%")])
def test_a_shown_figure_is_rounded_down(pct, shown):
    c = _at(pct, tank=pct)
    assert (C.warn(c).params["window_pct"], C.warn(c).params["tank_pct"]) == (shown, shown)
    assert bool(c.causes) is (shown != "100%")
    if c.causes:
        assert _text(c).count(shown) == 2


def test_an_entry_without_a_figure_takes_the_coverage_found():
    assert C.follow(_at(72.0), _entry(None)).pct == 72.0
    assert C.follow(_at(100.0), _entry(None)) is None


def test_coverage_that_cant_be_told_or_no_entry_changes_nothing():
    assert C.follow(None, _entry(70.0)) == _entry(70.0) and C.follow(None, _entry(None)) == _entry(None)
    assert C.follow(_at(10.0), None) is None


def test_the_soaks_between_blocks_take_window_time(settings):
    """63 minutes of watering in 14-minute blocks: 5 blocks and 4 soaks of 30 minutes between them (none after
    the last), and the 2-minute margin: 185 minutes fit exactly, 184 don't."""
    soaked = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, soak_min=30),
                                 supply=Supply(SupplyType.UNLIMITED))
    assert _need(soaked) / 25 == pytest.approx(63)
    assert C.check(soaked, 185).causes == ()
    c = C.check(soaked, 184)
    assert c.causes == ("window",) and c.window_pct == pytest.approx(100 * 184 / 185)


def test_a_tank_that_fills_too_slowly_is_named(settings):
    """1000 L above the reserve, plus 1 L/min over 6 hours less the house's 20 L/h: under the need."""
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=1))
    c = C.check(s, 360)
    assert c.causes == ("tank",)
    assert c.tank_pct == pytest.approx(100 * (1000 + 360 - 120) / _need(s))
    assert "The tank fills too slowly" in _text(c) and "window" not in _text(c)


def test_a_tank_counted_by_a_sensor_alone_is_not_checked(settings):
    assert C.check(settings, 360).tank_pct is None                 # no fixed rate: its fill isn't known here


def test_a_zone_without_a_flow_estimate_is_left_out_and_named(settings):
    s = settings.with_zone("verge", estimate_lpm=None)
    c = C.check(s, 10)
    assert c.left_out == ("Verge",) and "Verge" in _text(c)
    assert C.check(s.with_zone("lawn", estimate_lpm=None), 10) is None
