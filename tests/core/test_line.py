"""The line a soil probe learns from the soil as it dries (core/line.py, F-221, D-98). Made-up soils."""
import datetime as dt
import math
import random

import pytest
from sprink_o_matic.core import line as L

T0 = dt.datetime(2026, 3, 1, 12, 0, tzinfo=dt.UTC)
H = dt.timedelta(hours=1)
DUE = 8.0


def down(readings, *, soaked=True, step=1.0, start=T0):
    """A dry-down of (balance mm, reading %) hours."""
    got = None
    for i, (mm, pct) in enumerate(readings):
        got = L.add(got, start + i * H, mm, pct, step, soaked)
    return got


def dries(to, full=40.0, slope=2.0, start=0.0, n=40, **kw):
    return down([(mm := start + (to - start) * i / (n - 1), full - slope * mm) for i in range(n)], **kw)


def test_the_line_of_a_soil_that_dries_is_its_full_reading_and_its_points_a_mm():
    got = L.fit((dries(6.0),), DUE)
    assert (got.full, got.slope, got.off_mm) == pytest.approx((40, 2, 0), abs=1e-6)
    assert got.kind is L.Kind.SETTLED and got.sure == 1 and got.dried_mm == 6 and got.counts


def test_sums_give_the_same_line_as_all_the_readings():
    r = random.Random(1)
    pts = [(i * 0.1, 40 - 1.5 * i * 0.1 + r.gauss(0, 1)) for i in range(70)]
    mx, my = (sum(p[k] for p in pts) / len(pts) for k in (0, 1))
    slope = -sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)
    off = math.sqrt(sum((y - (my + slope * mx) + slope * x) ** 2 for x, y in pts) / len(pts)) / slope
    got = L.fit((down(pts),), DUE)
    assert (got.slope, got.full, got.off_mm) == pytest.approx((slope, my + slope * mx, off))


@pytest.mark.parametrize("to, kind, sure", [
    (1.9, None, None), (2.0, L.Kind.FIRST, 1 / 3), (3.0, L.Kind.FIRST, 0.5), (6.0, L.Kind.SETTLED, 1.0)])
def test_a_first_line_takes_a_quarter_of_the_due_mark_and_a_settled_one_three_quarters(to, kind, sure):
    got = L.fit((dries(to),), DUE)
    assert (got and got.kind, got and got.sure) == (kind, sure and pytest.approx(sure))


def test_drying_adds_up_over_dry_downs_cut_short_by_rain():
    short = dries(2.5)
    got = L.fit((short, short, short), DUE)
    assert got.kind is L.Kind.SETTLED and got.dried_mm == pytest.approx(2.5 * (1 + 2 ** (-2.5 / 16) + 2 ** (-5 / 16)))
    assert L.fit((dries(1.5),) * 5, DUE) is None                    # never one long enough to see the slope in


def test_the_slope_is_the_one_inside_the_dry_downs_not_between_them():
    """The second starts with the balance 3 mm off (rain the gauge missed): the slope is the same."""
    off = down([(3 + i * 0.1, 40 - 2 * i * 0.1) for i in range(41)], soaked=False)
    got = L.fit((dries(4.0), off), DUE)
    assert got.slope == pytest.approx(2.0)
    assert got.full == pytest.approx(40, abs=0.7)                   # one that began with the soil full says the level


def test_a_line_from_dry_downs_that_never_began_full_has_their_level():
    assert L.fit((dries(6.0, full=35, start=2.0, soaked=False),), DUE).full == pytest.approx(35)


def test_a_flat_probe_is_told_once_there_is_enough_drying_to_tell():
    flat = {"slope": 0.4, "step": 1.0}
    assert L.fit((dries(3.0, **flat),), DUE).kind is L.Kind.UNCLEAR
    got = L.fit((dries(6.0, **flat),), DUE)
    assert got.kind is L.Kind.FLAT and got.step_mm == pytest.approx(2.5) and not got.counts and got.sure == 0
    assert L.fit((dries(6.0, slope=0.4, step=0.1),), DUE).kind is L.Kind.SETTLED       # a fine one may move little
    assert L.fit((dries(6.0, slope=0.5, step=1.0),), DUE).kind is L.Kind.SETTLED       # 2 mm a step is the most


@pytest.mark.parametrize("slope, step", [(0.0, None), (-1.0, 1.0), (0.0, 1.0)])
def test_a_reading_that_stands_still_or_rises_as_the_soil_dries_is_flat(slope, step):
    got = L.fit((dries(6.0, slope=slope, step=step),), DUE)
    assert got.kind is L.Kind.FLAT and got.step_mm is None and got.slope == 0


def test_the_step_is_the_smallest_change_seen():
    d = None
    for i, step in enumerate((None, 3.0, 1.0, None, 2.0)):
        d = L.add(d, T0 + i * H, i * 1.5, 40 - i, step)
    assert d.step == 1.0
    assert L.fit((dries(6.0, step=4.0), dries(6.0, step=1.0)), DUE).step_mm == pytest.approx(0.5)


@pytest.mark.parametrize("noise, kind", [(7.6, L.Kind.SETTLED), (8.4, L.Kind.UNSTEADY)])
def test_readings_far_from_any_line_are_unsteady(noise, kind):
    got = L.fit((down([(i * 0.1, 40 - 2 * i * 0.1 + noise * (-1) ** i) for i in range(81)]),), DUE)
    assert got.kind is kind and got.off_mm == pytest.approx(noise / 2, abs=0.1)
    assert got.counts == (kind is L.Kind.SETTLED) and got.sure == (1 if got.counts else 0)


def test_dry_downs_at_levels_of_their_own_are_scatter_too():
    """Each straight, 8 points apart: 2 mm either side of a line between them."""
    got = L.fit((dries(1.0, full=32), dries(6.0, full=40)), DUE)
    short, long = 40 * 2 ** (-6 / 16), 40
    full = (32 * short + 40 * long) / (short + long)
    off = math.sqrt((short * (32 - full) ** 2 + long * (40 - full) ** 2) / (short + long)) / 2
    assert (got.full, got.off_mm) == pytest.approx((full, off))


def test_one_step_down_is_no_line_yet():
    """A flat probe's only step in 3 mm looks like a slope."""
    assert L.fit((dries(3.0, slope=0.6, step=1.0),), DUE).kind is L.Kind.UNCLEAR
    assert L.fit((dries(4.0, slope=0.5, step=1.0),), DUE).kind is L.Kind.FIRST          # two
    assert L.fit((dries(2.0, slope=0.5, step=0.5),), DUE).kind is L.Kind.FIRST
    assert L.fit((dries(3.0, slope=0.6, step=1.0),) * 3, DUE).kind is L.Kind.SETTLED     # three times over


def test_a_moved_probe_finds_its_line_again():
    """8 points lower from one dry-down to the next, its slope the same."""
    downs = (dries(5.0),) * 6
    says = []
    for _ in range(8):
        downs = L.keep(downs, dries(5.0, full=32), DUE)
        says.append(L.fit(downs, DUE).full)
    assert says == sorted(says, reverse=True) and says[0] > 37 and says[-1] == pytest.approx(32, abs=1.2)


def test_a_dry_down_too_short_to_say_anything_is_not_kept():
    assert L.keep((), dries(0.9), DUE) == () and L.keep((), None, DUE) == ()
    assert len(L.keep((), dries(1.0), DUE)) == 1
    many = ()
    for _ in range(L.DOWNS + 3):
        many = L.keep(many, dries(2.0), DUE)
    assert len(many) == L.DOWNS == 20
    assert L.fit((dries(0.5, full=20), dries(6.0)), DUE).full == pytest.approx(40)      # nor used, if it was


def test_the_level_weighs_hours_and_a_tenth_for_a_dry_down_that_did_not_begin_full():
    """A newer one of 6 mm has passed since the first: it counts for 2 ** (-6 / 16)."""
    got = L.fit((dries(4.0, full=36, n=20, soaked=False), dries(6.0, full=40, n=40)), DUE)
    old = 20 * 2 ** (-6 / 16) / 10
    assert got.full == pytest.approx((36 * old + 40 * 40) / (old + 40))


def test_nothing_seen_is_no_line():
    assert L.fit((), DUE) is None


def test_no_dry_down_gives_no_line_however_small_the_due_mark():
    assert L.fit((), 2.0) is None
