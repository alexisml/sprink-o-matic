"""ET0 against FAO-56 Example 19 (N'Diaye, Senegal, 1 October), the published worked example."""
import datetime as dt

import pytest
from sprink_o_matic.core import et0
from sprink_o_matic.core.model import Site

NDIAYE = Site(latitude=16 + 13 / 60, longitude=-(16 + 15 / 60), elevation_m=8)
TZ = dt.timezone(dt.timedelta(hours=-1))       # the example's clock: Lz = 15 degrees west
DAY = dt.datetime(2026, 10, 1, 14, 30, tzinfo=TZ)
NIGHT = dt.datetime(2026, 10, 1, 2, 30, tzinfo=TZ)
NIGHT_RATIO = (0.728 + 0.35) / 1.35            # the example's night fcd 0.728, as Rs/Rso


def test_extraterrestrial_radiation_of_the_daylight_hour():
    assert et0.ra_hour(NDIAYE, DAY) == pytest.approx(3.543, abs=0.001)
    assert et0.ra_hour(NDIAYE, NIGHT) == 0.0


def test_constants_of_the_example():
    assert et0.svp(38) == pytest.approx(6.625, abs=0.001)
    assert 0.000665 * et0.pressure_kpa(8) == pytest.approx(0.0673, abs=0.0001)


def test_example_19_daylight_hour():
    v = et0.et0_hour(site=NDIAYE, when_mid=DAY, t_c=38, rh_pct=52, wind_ms=3.3,
                     solar_wm2=2.450 / 0.0036, cd=et0.CD_FAO56)
    assert v == pytest.approx(0.63, abs=0.005)


def test_example_19_night_hour():
    v = et0.et0_hour(site=NDIAYE, when_mid=NIGHT, t_c=28, rh_pct=90, wind_ms=1.9,
                     solar_wm2=0, cd=et0.CD_FAO56, night_ratio=NIGHT_RATIO)
    assert v == pytest.approx(0.0, abs=0.005)    # published: 0.00 mm


def test_asce_coefficients_give_more_by_day():
    kw = dict(site=NDIAYE, when_mid=DAY, t_c=38, rh_pct=52, wind_ms=3.3, solar_wm2=680)
    assert et0.et0_hour(**kw, cd=et0.CD_ASCE) > et0.et0_hour(**kw, cd=et0.CD_FAO56)


def test_missing_solar_reads_as_dark_and_never_negative():
    v = et0.et0_hour(site=NDIAYE, when_mid=NIGHT, t_c=10, rh_pct=99, wind_ms=0, solar_wm2=None)
    assert v == 0.0


def test_southern_summer_noon_beats_winter_noon():
    south = Site(-30.0, -60.0, 10)                  # the shared made-up site (tests/conftest.py)
    tz = dt.timezone(dt.timedelta(hours=-3))
    kw = dict(site=south, t_c=25, rh_pct=60, wind_ms=2, solar_wm2=800)
    jan = et0.et0_hour(when_mid=dt.datetime(2026, 1, 15, 13, 30, tzinfo=tz), **kw)
    jul = et0.et0_hour(when_mid=dt.datetime(2026, 7, 15, 13, 30, tzinfo=tz), **kw)
    assert et0.ra_hour(south, dt.datetime(2026, 1, 15, 13, 30, tzinfo=tz)) > \
        et0.ra_hour(south, dt.datetime(2026, 7, 15, 13, 30, tzinfo=tz))
    assert jan > 0 and jul > 0


def test_normal_hour():
    assert et0.normal_hour(tuple(range(1, 13)), 12) == pytest.approx(12 / 24)
