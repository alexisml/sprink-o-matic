"""Hourly reference evapotranspiration (FAO-56 Penman-Monteith, Eq. 53).

The one ET0 implementation: the live integration and every replay call
`et0_hour`. Location-free and unit-explicit.

Two published variants differ only in the wind term's bulk surface
resistance coefficient Cd:

- ASCE-EWRI (2005) standardised hourly: 0.24 by day, 0.96 by night. The
  default (`CD_ASCE`); the balance was validated against a soil sensor
  with it.
- FAO-56 (1998) Example 19: 0.34 always (`CD_FAO56`). Used to check the
  equation against the published worked example and against Smart
  Irrigation's code.

Units in: °C, %, m/s at 2 m (the station's height is not known; it is read
as if at 2 m), W/m² mean over the hour, kPa. Out: mm for the hour, never
negative (dew is not water in the root zone).
"""
from __future__ import annotations

import datetime as dt
import math

from .model import Site

CD_ASCE = (0.24, 0.96)   # (day, night)
CD_FAO56 = (0.34, 0.34)

SOLAR_CONSTANT = 0.0820          # MJ m-2 min-1 (Eq. 28)
SIGMA_HOURLY = 2.043e-10         # MJ K-4 m-2 h-1 (Eq. 39, /24)
ALBEDO = 0.23
NIGHT_RATIO = 0.6                # Rs/Rso assumed when the sun is down (FAO-56: 0.4-0.6 humid)


def pressure_kpa(elevation_m: float) -> float:
    """Atmospheric pressure from elevation (Eq. 7)."""
    return 101.3 * ((293 - 0.0065 * elevation_m) / 293) ** 5.26


def svp(t_c: float) -> float:
    """Saturation vapour pressure, kPa (Eq. 11)."""
    return 0.6108 * math.exp(17.27 * t_c / (t_c + 237.3))


def ra_hour(site: Site, when_mid: dt.datetime) -> float:
    """Extraterrestrial radiation of the hour centred on `when_mid`, MJ m-2 h-1 (Eq. 28-33).

    `when_mid` is an aware local datetime; its UTC offset gives the time
    zone's central meridian (Lz), the clock time is the hour's midpoint.
    """
    lat = math.radians(site.latitude)
    j = when_mid.timetuple().tm_yday
    dr = 1 + 0.033 * math.cos(2 * math.pi * j / 365)
    dec = 0.409 * math.sin(2 * math.pi * j / 365 - 1.39)
    b = 2 * math.pi * (j - 81) / 364
    sc = 0.1645 * math.sin(2 * b) - 0.1255 * math.cos(b) - 0.025 * math.sin(b)
    offset_h = when_mid.utcoffset().total_seconds() / 3600
    lz, lm = -15 * offset_h, -site.longitude       # FAO: degrees west of Greenwich
    t = when_mid.hour + when_mid.minute / 60 + when_mid.second / 3600
    w = math.pi / 12 * ((t + 0.06667 * (lz - lm) + sc) - 12)
    ws = math.acos(max(-1.0, min(1.0, -math.tan(lat) * math.tan(dec))))
    w1 = max(-ws, min(ws, w - math.pi / 24))
    w2 = max(-ws, min(ws, w + math.pi / 24))
    ra = 12 * 60 / math.pi * SOLAR_CONSTANT * dr * (
        (w2 - w1) * math.sin(lat) * math.sin(dec) + math.cos(lat) * math.cos(dec) * (math.sin(w2) - math.sin(w1)))
    return max(0.0, ra)


def et0_hour(
    *,
    site: Site,
    when_mid: dt.datetime,
    t_c: float,
    rh_pct: float,
    wind_ms: float,
    solar_wm2: float | None,
    p_kpa: float | None = None,
    cd: tuple[float, float] = CD_ASCE,
    night_ratio: float = NIGHT_RATIO,
) -> float:
    """Reference ET of one hour, mm."""
    rs = max(0.0, solar_wm2 or 0.0) * 0.0036              # W/m2 mean -> MJ/m2/h
    ra = ra_hour(site, when_mid)
    rso = (0.75 + 2e-5 * site.elevation_m) * ra
    es = svp(t_c)
    ea = es * min(100.0, max(0.0, rh_pct)) / 100
    ratio = min(1.0, max(0.3, rs / rso)) if (ra > 0.05 and rso > 0) else night_ratio
    rn = (1 - ALBEDO) * rs - SIGMA_HOURLY * (t_c + 273.16) ** 4 * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * ratio - 0.35)
    g = 0.1 * rn if rn > 0 else 0.5 * rn
    delta = 4098 * es / (t_c + 237.3) ** 2
    gamma = 0.000665 * (p_kpa if p_kpa else pressure_kpa(site.elevation_m))
    c = cd[0] if rn > 0 else cd[1]
    u = max(0.0, wind_ms)
    et0 = (0.408 * delta * (rn - g) + gamma * 37 / (t_c + 273) * u * (es - ea)) / (delta + gamma * (1 + c * u))
    return max(0.0, et0)


def normal_hour(et0_normal: tuple[float, ...], month: int) -> float:
    """Stand-in for an hour with no station data: the month's normal daily ET0 / 24."""
    return et0_normal[month - 1] / 24
