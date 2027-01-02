"""Tonight's limit, calculated from the budget (F-200, D-28, D-36, D-38, D-39, D-58).

    even night      = the litres the month's money still pays ÷ the watering nights left
    tonight's limit = even + the smaller of (factor − 1) × even and the catch-up minutes at the mean flow

The limit is in litres; minutes are only shown beside it, at the zones' mean flow weighted by their weights.
The watering nights left come from `budget.spread`: `expected` (the waterings the weather will ask for, at
most what the money pays) or `calendar` (the nights left in the billing month). Under `pacing`, with care
No reserve or No limit, and on a forced night there is no calculated limit. The absolute maximum per night is
always there (D-58), and so is the money left (F-063).

Pure: the evaporation ahead (`Ahead`) is read by the HA layer and handed in.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

from . import allot, budget, units
from .model import Care, Settings, Spread, Zone

AHEAD_DAYS_MOST = 7                 # forecast days used at most (D-58); then the month's normals
SCALE_DAYS = 30                     # the station's own ET0 against Hargreaves over this many days
SCALE_RANGE = (0.5, 2.0)            # a scale outside this is taken as a bad record: clamped


@dataclass(frozen=True)
class Ahead:
    """The days ahead, from the night's own date: each forecast day's ET0 and rain (mm), at most 7; the
    month's normals after.
    `source`: where the ET0 came from: 'entity' (an ET0 forecast entity), 'hargreaves' (the daily
    forecast's highs and lows, scaled to the station), or '' (no forecast: normals only)."""

    et0_mm: tuple[float, ...] = ()
    rain_mm: tuple[float, ...] = ()
    source: str = ""
    scale: float | None = None      # Hargreaves only: the station's ET0 ÷ Hargreaves over the last 30 days


@dataclass(frozen=True)
class Limit:
    """Tonight's limit and how it was reached, for the split, the trace and the sensors."""

    limit_l: float                  # math.inf: no calculated limit
    off: str = ""                   # why there is none: 'pacing' | 'no_brakes' | 'yolo' | 'force' | 'unlimited'
    spread: str = ""
    even_l: float | None = None
    nights: int | None = None       # the watering nights left
    asked: int | None = None        # expected: the waterings the weather will ask for (most of any zone)
    paid: float | None = None       # expected: the proper waterings of all zones the money pays
    catch_up_l: float | None = None
    mean_lpm: float | None = None   # the zones' mean flow, weighted by weight: minutes are shown at it
    days_left: int = 0
    ahead: Ahead = field(default_factory=Ahead)

    def minutes(self, litres: float | None) -> float | None:
        """Litres as minutes at the weighted mean flow, for reading only (D-58)."""
        if litres is None or math.isinf(litres) or not self.mean_lpm:
            return None
        return litres / self.mean_lpm


def mean_lpm(settings: Settings, flows: dict[str, float | None], paused: frozenset[str] = frozenset()
             ) -> float | None:
    """The mean flow of the zones not paused, each weighted by its weight (D-58)."""
    return allot.mean_flow([(flows[z.key], z.weight) for z in settings.zones
                            if z.key not in paused and flows.get(z.key)])


def asked(z: Zone, dryness_mm: float, *, settings: Settings, care: Care, month: int, days_left: int,
          ahead: Ahead, forecast_rain_mm: float = 0.0, rest_nights: int = 1) -> int:
    """The waterings the weather will ask of zone `z` from tonight to the month's end (D-36): its dryness
    now, plus kc × each day's ET0 (the forecast's, then the month's normal), less the rain ahead, less its
    due mark; divided by its normal dose; at most one per rest cycle. The care levels keep their meaning:
    Conservative +20% evaporation and no forecast; Flexible also counts the normal rain past the forecast."""
    b = settings.budget
    normal = b.et0_normal[month - 1]
    strict = care is Care.STRICT
    days = max(days_left, 0)                    # tonight's day and every day after it in the month
    use = () if strict else ahead.et0_mm[:days]
    loss = z.kc * (sum(use) + normal * (budget.DRY_SPELL if strict else 1.0) * (days - len(use)))
    rain = 0.0
    if not strict:
        rain = sum(ahead.rain_mm[:days]) if ahead.rain_mm else forecast_rain_mm
        covered = len(ahead.rain_mm[:days]) if ahead.rain_mm else budget.RAIN_AHEAD_DAYS
        if care is Care.RELAXED and b.rain_normal:
            rain += b.rain_normal[month - 1] / 30 * max(days - covered, 0)
    dose = budget.normal_dose_mm(z)
    need = dryness_mm + loss - rain - z.due_mm
    if need <= 0 or dose <= 0:
        return 0
    return min(math.ceil(need / dose), math.ceil(days_left / (rest_nights + 1)))


def tonight(settings: Settings, *, care: Care, pool_l: float, days_left: int, month: int,
            dryness: dict[str, float | None], flows: dict[str, float | None], paused: frozenset[str] = frozenset(),
            ahead: Ahead = Ahead(), forecast_rain_mm: float | None = None, forced: bool = False) -> Limit:
    """Tonight's calculated limit (F-200). `pool_l`: the litres the month's money still pays (inf with no limit, and
    where it pays any amount)."""
    spread = settings.budget.spread
    q = mean_lpm(settings, flows, paused)
    base = dict(spread=str(spread), mean_lpm=q, days_left=days_left, ahead=ahead)
    off = ("force" if forced else "yolo" if care is Care.YOLO else "no_brakes" if care is Care.NO_BRAKES
           else "pacing" if spread is Spread.PACING else "unlimited" if math.isinf(pool_l) else "")
    if off:
        return Limit(math.inf, off, **base)
    zones = [z for z in settings.zones if z.key not in paused]
    days = max(days_left, 1)
    if spread is Spread.CALENDAR:
        nights, n_asked, paid = days, None, None
    else:
        n_asked = max((asked(z, dryness.get(z.key) or 0.0, settings=settings, care=care, month=month,
                             days_left=days, ahead=ahead, forecast_rain_mm=forecast_rain_mm or 0.0,
                             rest_nights=max(0, int(settings.zone_setting(z.key, "rest_nights"))))
                       for z in zones), default=0)
        joint = sum(budget.normal_dose_mm(z) * z.area_m2 for z in zones)
        paid = math.floor(pool_l / joint) if joint > 0 else 0
        nights = min(n_asked, paid, days)
    nights = max(nights, 1)
    even = max(pool_l, 0.0) / nights
    n = settings.night
    room = (n.catch_up_factor - 1) * even
    if q:
        room = min(room, n.catch_up_max_min * q)
    return Limit(even + max(room, 0.0), "", even_l=even, nights=nights, asked=n_asked, paid=paid,
                 catch_up_l=max(room, 0.0), **base)


# ---- the absolute maximum's warnings (D-58) -----------------------------------------------------

@dataclass(frozen=True)
class Warning:
    kind: str                       # 'under_doses' | 'under_largest_dose' | 'over_window'
    max_l: float
    than_l: float                   # what it is compared with


def warnings(settings: Settings, window_min: float | None = None,
             flows: dict[str, float | None] | None = None) -> list[Warning]:
    """What doesn't make sense about the absolute maximum: under the sum of the zones' minimum doses, under
    the largest zone's minimum dose, or more than the window can deliver (its minutes at the fastest flow,
    the soaks left out: a generous bound)."""
    m, out = settings.night_max_l, []
    doses = [z.dose_min_mm * z.area_m2 for z in settings.zones]
    if doses and m < max(doses):
        out.append(Warning("under_largest_dose", m, max(doses)))
    elif doses and m < sum(doses):
        out.append(Warning("under_doses", m, sum(doses)))
    fastest = max((v for v in (flows or {}).values() if v), default=None)
    if window_min and fastest and m > window_min * fastest:
        out.append(Warning("over_window", m, window_min * fastest))
    return out


# ---- the evaporation ahead (D-58, Q-79, Q-80) -----------------------------------------------------

def day_et0(settings: Settings, ahead: Ahead, first: dt.date | None, day: dt.date) -> float:
    """One day's ET0, mm: the forecast's, whose days begin at `first`, else its month's normal."""
    at = (day - first).days if first is not None else -1
    return ahead.et0_mm[at] if 0 <= at < len(ahead.et0_mm) else settings.budget.et0_normal[day.month - 1]


def hargreaves(t_max: float, t_min: float, ra_mm: float) -> float:
    """Hargreaves-Samani daily ET0, mm: 0.0023 × Ra × (Tmean + 17.8) × √(Tmax − Tmin), Ra in mm/day."""
    spread = max(t_max - t_min, 0.0)
    return max(0.0023 * ra_mm * ((t_max + t_min) / 2 + 17.8) * math.sqrt(spread), 0.0)


def ra_day_mm(latitude: float, day_of_year: int) -> float:
    """Extraterrestrial radiation of a day, as mm/day of evaporation (FAO-56 Eq. 21, × 0.408)."""
    lat = math.radians(latitude)
    dr = 1 + 0.033 * math.cos(2 * math.pi * day_of_year / 365)
    dec = 0.409 * math.sin(2 * math.pi * day_of_year / 365 - 1.39)
    ws = math.acos(max(-1.0, min(1.0, -math.tan(lat) * math.tan(dec))))
    ra = 24 * 60 / math.pi * 0.0820 * dr * (ws * math.sin(lat) * math.sin(dec)
                                            + math.cos(lat) * math.cos(dec) * math.sin(ws))
    return 0.408 * ra


def scale(days: list[tuple[float, float, float, float]]) -> float | None:
    """The station's own ET0 ÷ Hargreaves over the days given: (station ET0 mm, Tmax, Tmin, Ra mm). None
    without any day; clamped to SCALE_RANGE."""
    est = sum(hargreaves(tx, tn, ra) for _, tx, tn, ra in days)
    own = sum(e for e, *_ in days)
    if not days or est <= 0:
        return None
    return min(max(own / est, SCALE_RANGE[0]), SCALE_RANGE[1])


def temperature_c(value, unit: str | None) -> float | None:
    """A forecast temperature in °C, from the entity's unit (°C, °F or K); None when it isn't a number."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    if unit in ("°F", "F"):
        return (value - 32) * 5 / 9
    if unit == "K":
        return value - 273.15
    return float(value)


@dataclass(frozen=True)
class Day:
    """One day of the daily forecast: highest and lowest °C, rain mm (× its probability when given)."""

    day: dt.date
    t_max: float | None
    t_min: float | None
    rain_mm: float | None


def parse_daily(items, temp_unit: str | None, rain_unit: str | None, tz: dt.tzinfo) -> list[Day]:
    """A weather entity's daily forecast items as Days (local dates). An item without a usable date is left
    out; one without temperatures keeps its rain."""
    out = []
    for f in items or []:
        try:
            day = dt.datetime.fromisoformat(f["datetime"]).astimezone(tz).date()
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        mm = f.get("precipitation")
        mm = units.convert("distance", float(mm), rain_unit) if isinstance(mm, (int, float)) \
            and not isinstance(mm, bool) else None
        prob = f.get("precipitation_probability")
        if mm is not None and isinstance(prob, (int, float)) and not isinstance(prob, bool):
            mm *= max(min(prob, 100), 0) / 100
        out.append(Day(day, temperature_c(f.get("temperature"), temp_unit), temperature_c(f.get("templow"),
                                                                                           temp_unit), mm))
    return out


def et0_entity_days(state: str | None, attributes: dict | None) -> list[float]:
    """An ET0 forecast entity's days, mm (the writer's reading, D-58 names no shape): its state is the
    coming day's ET0; an attribute `forecast`, when there is one, gives the days after it, each a number or
    an item with an `et0` number. Nothing usable, `nan` and `inf` included: an empty list, or the days before."""
    try:
        out = [float(state)]
    except (TypeError, ValueError):
        return []
    if not math.isfinite(out[0]):
        return []
    for item in (attributes or {}).get("forecast") or []:
        v = item.get("et0") if isinstance(item, dict) else item
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v < 0:
            break
        out.append(float(v))
    return out


def make_ahead(night: dt.date, latitude: float, daily: list[Day], entity_days: list[float],
               station: list[tuple[dt.date, float, float, float]]) -> Ahead:
    """The days ahead for `expected` (D-58): the ET0 forecast entity's days when it gives any; otherwise each
    daily forecast day's Hargreaves ET0 from its highs and lows, scaled by how the station's own ET0 compared
    with Hargreaves over its last 30 days (`station`: (date, ET0 mm, Tmax, Tmin)); at most 7 days from the
    night's date. Rain from the daily forecast. Without either: no days, the month's normals."""
    days = sorted((d for d in daily if d.day >= night), key=lambda d: d.day)[:AHEAD_DAYS_MOST]
    rain = tuple(d.rain_mm or 0.0 for d in days)
    if entity_days:
        return Ahead(tuple(entity_days[:AHEAD_DAYS_MOST]), rain, "entity")
    est = []
    for d in days:
        if d.t_max is None or d.t_min is None:
            break
        est.append(hargreaves(d.t_max, d.t_min, ra_day_mm(latitude, d.day.timetuple().tm_yday)))
    if not est:
        return Ahead((), rain, "")
    k = scale([(e, tx, tn, ra_day_mm(latitude, day.timetuple().tm_yday)) for day, e, tx, tn in station[-SCALE_DAYS:]])
    return Ahead(tuple(e * (k or 1.0) for e in est), rain, "hargreaves", k)
