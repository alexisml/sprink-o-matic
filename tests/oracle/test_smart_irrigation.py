"""Our ET0 against Smart Irrigation's hourly FAO-56 code (v2026.12.0), used as an oracle.

The two implement the same equation; they differ in four places:
Cd (we default to ASCE-EWRI 0.24/0.96, SI uses FAO-56's 0.34), the night's
cloudiness (we assume Rs/Rso 0.6, SI carries the afternoon's ratio or reads it
off humidity), the lowest daytime ratio (0.3 vs fcd 0.05), and the hours that
hold sunrise or sunset: we clamp the hour's solar angles to the sunset angle
(ASCE-EWRI), SI does not, so its Ra for those hours includes the part below
the horizon as negative. With the first three aligned, and away from the
sunrise and sunset hours, they must agree to rounding.
"""
import datetime as dt
import random

import pytest
from sprink_o_matic.core import et0
from sprink_o_matic.core.model import Site

from . import si_hourly_et as si

SITE = Site(latitude=-30.0, longitude=-60.0, elevation_m=10)
TZ = dt.timezone(dt.timedelta(hours=-3))


def ours_fao(when, t, rh, u, rs_wm2):
    return et0.et0_hour(site=SITE, when_mid=when, t_c=t, rh_pct=rh, wind_ms=u, solar_wm2=rs_wm2, cd=et0.CD_FAO56)


def theirs(when, t, rh, u, rs_wm2, site=SITE):
    return si.eto_hourly(t_c=t, rh_pct=rh, wind_2m=u, solar_rad_hr=rs_wm2 * 0.0036,
                         latitude_deg=site.latitude, longitude_deg=site.longitude,
                         doy=when.timetuple().tm_yday, hour_mid=when.hour + when.minute / 60,
                         tz_offset_h=when.utcoffset().total_seconds() / 3600, elevation_m=site.elevation_m,
                         cloudiness=1.35 * et0.NIGHT_RATIO - 0.35)


def test_example_19_both():
    ndiaye = Site(16 + 13 / 60, -(16 + 15 / 60), 8)
    when = dt.datetime(2026, 10, 1, 14, 30, tzinfo=dt.timezone(dt.timedelta(hours=-1)))
    ours = et0.et0_hour(site=ndiaye, when_mid=when, t_c=38, rh_pct=52, wind_ms=3.3, solar_wm2=2.45 / 0.0036,
                        cd=et0.CD_FAO56)
    assert ours == pytest.approx(theirs(when, 38, 52, 3.3, 2.45 / 0.0036, ndiaye), abs=1e-9)
    assert ours == pytest.approx(0.63, abs=0.005)


def daylight(when):
    """'day' (sun up the whole hour), 'edge' (sunrise or sunset inside it) or 'night'."""
    doy, h = when.timetuple().tm_yday, when.hour + when.minute / 60
    up = [si.solar_elevation_sin(SITE.latitude, SITE.longitude, doy, x, -3) > 0 for x in (h - 0.5, h + 0.5)]
    return "day" if all(up) else "edge" if any(up) else "night"


def test_extraterrestrial_radiation_all_year():
    edges = 0
    for doy in range(1, 366, 7):
        for hour in range(24):
            when = dt.datetime(2026, 1, 1, hour, 30, tzinfo=TZ) + dt.timedelta(days=doy - 1)
            ours = et0.ra_hour(SITE, when)
            theirs = max(0.0, si.extraterrestrial_radiation_hourly(SITE.latitude, SITE.longitude, doy, hour + 0.5, -3))
            if daylight(when) == "edge":
                edges += 1
                assert ours >= theirs - 1e-12      # theirs counts the dark part of the hour as negative
            else:
                assert ours == pytest.approx(theirs, abs=1e-9)
    assert edges > 0


def test_random_hours_agree_when_aligned():
    rnd = random.Random(1)
    n = 0
    for _ in range(3000):
        when = dt.datetime(2026, 1, 1, rnd.randrange(24), 30, tzinfo=TZ) + dt.timedelta(days=rnd.randrange(365))
        ra = et0.ra_hour(SITE, when)
        rso = 0.75 * ra
        rs = rnd.uniform(0.3, 1.0) * rso / 0.0036 if ra > 0.05 else 0.0
        if daylight(when) == "edge" or 0 < ra <= 0.05:
            continue                     # see the module docstring
        t, rh, u = rnd.uniform(-2, 38), rnd.uniform(15, 100), rnd.uniform(0, 8)
        assert ours_fao(when, t, rh, u, rs) == pytest.approx(theirs(when, t, rh, u, rs), abs=1e-9)
        n += 1
    assert n > 2000
