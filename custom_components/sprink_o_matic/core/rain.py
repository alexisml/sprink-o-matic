"""Where the rain that fell comes from (F-223, D-42), and how much of it counts.
Pure: the HA layer reads the entities and the forecast and passes them in."""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from enum import StrEnum

from . import units
from .clock import HOURLY_AT_MINUTE


class Source(StrEnum):
    GAUGE = "gauge"         # a rain sensor: a daily total or a rate
    FORECAST = "forecast"   # the weather entity's hourly forecast, kept hour by hour


GAUGES = ("rain_daily", "rain_rate")        # the inputs either of which is a gauge


def source(entities: dict) -> Source | None:
    """A gauge when one is set; the forecast only when there is none; never both (Q-92). None: neither,
    so every hour is a rain gap (F-008) and the settings form refuses it."""
    if any(entities.get(k) for k in GAUGES):
        return Source.GAUGE
    if entities.get("forecast"):
        return Source.FORECAST
    return None


def gauge_hour(daily_change: float | None, rate_mean: float | None) -> float | None:
    """A gauge's rain in one hour: the daily total's change, else the rate's mean (mm/h over an hour is
    mm). Never negative: a daily total resets at midnight. None: unknown."""
    mm = daily_change if daily_change is not None else rate_mean
    return None if mm is None else max(mm, 0.0)


def parse_forecast(items, unit: str | None) -> list[tuple[dt.datetime, float | None, float | None]]:
    """A weather entity's hourly forecast items as (time, mm, probability %) rows. An amount that is a
    number (a bool isn't) is converted out of the entity's `unit`; anything else is kept as given, and
    `forecast_hour` takes it as unknown. A row without a usable time is left out."""
    rows = []
    for f in items or []:
        try:
            mm = f.get("precipitation")
            if isinstance(mm, (int, float)) and not isinstance(mm, bool):
                mm = units.convert("distance", float(mm), unit)
            rows.append((dt.datetime.fromisoformat(f["datetime"]), mm, f.get("precipitation_probability")))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return rows


def forecast_hour(rows: list[tuple[dt.datetime, float | None, float | None]], start: dt.datetime) -> float | None:
    """The forecast's rain for the hour starting at `start`, from (time, mm, probability %) rows: as given,
    not weighted by its probability (Q-91). An hour listed without an amount: none expected. Not
    listed, or a figure that isn't a number: None (unknown)."""
    for t, mm, _p in rows:
        if t == start:
            if mm is None:
                return 0.0
            if isinstance(mm, bool) or not isinstance(mm, int | float) or not math.isfinite(mm):
                return None
            return max(float(mm), 0.0)
    return None


def effective(rain_mm: float, et0_mm: float | None = None) -> float:
    """How much of a rain counts in the balance and in the rain ahead: all of it, for now.
    The one place for an effective-rain rule (FAO-56 ignores daily rain under about 0.2 x ET0; the
    smart-controller test protocol credits 80 % of the rest), an open question for the owner."""
    return rain_mm


FORECAST_HOURLY = 2     # the weather entity's supported_features bit for an hourly forecast


def offers_hourly(features: int | None) -> bool:
    """Whether a weather entity can give the hourly forecast rain is read from. Unknown (not loaded
    yet): let it through; the record then shows gaps if it never answers."""
    return features is None or bool(features & FORECAST_HOURLY)


# ---- raining now (F-036, D-35) ---------------------------------------------------------------------
# The station's "raining" flag makes the night wait only when rain is also measured: a sprinkler's spray
# can fool the flag, not the gauge. Measured: the rain rate's current value at or above the minimum, or,
# when no rate can be read, the daily total's rise as a rate, at or above the minimum: the largest rate
# over the trailing 15, 30 and 60 minutes, each over the minutes its readings cover, so rain that has
# just started isn't diluted by the dry minutes before it. The daily total is read every minute, all
# day, so the hour is known when the window opens. Once measured, rain stays measured for HOLD_MIN
# minutes, so a gauge that reports seldom near the minimum doesn't flip the night every few minutes.
# A gauge measures nothing between its steps: a 0.2 mm tipping bucket at 0.4 mm/h tips first after 30
# minutes, and until then the flag is ignored and the night may water.

RISE_WINDOWS_MIN = (15, 30, 60)   # the trailing windows its rise is taken over; the largest rate counts
# the readings kept: an hour is counted only minutes after its end, and until then its rain is told from them (D-95)
KEPT_MIN = 60 + HOURLY_AT_MINUTE + 3
RISE_MIN_SPAN_MIN = 15        # a window with less than this of readings tells nothing (just started)
HOLD_MIN = 15                 # rain measured stays measured this long
RATE_TOLERANCE = 1e-9         # a rate at the minimum counts, whatever unit it was converted from


def sample(samples, now: dt.datetime, value: float | None) -> list[tuple[dt.datetime, float]]:
    """The readings with this minute's added (an unknown one is skipped), kept for KEPT_MIN only."""
    start = now - dt.timedelta(minutes=KEPT_MIN)
    return [(t, v) for t, v in (*samples, *([(now, value)] if value is not None else [])) if t >= start]


def rise(samples, now: dt.datetime | None = None,
         max_age_min: float | None = None) -> tuple[float, float] | None:
    """(mm, minutes covered) the daily total rose over the trailing window (RISE_WINDOWS_MIN, back from the
    last reading) whose rate is largest, the longest of equal ones. None when no window covers
    RISE_MIN_SPAN_MIN, or (given `now`) when the last reading is older than `max_age_min` (the input table's
    age limit): a frozen gauge isn't 'no rain'."""
    if len(samples) < 2:
        return None
    if now is not None and max_age_min is not None and now - samples[-1][0] > dt.timedelta(minutes=max_age_min):
        return None
    last = samples[-1][0]
    best = None
    for minutes in RISE_WINDOWS_MIN:
        inside = [(t, v) for t, v in samples if t >= last - dt.timedelta(minutes=minutes)]
        span = (last - inside[0][0]).total_seconds() / 60
        if span < RISE_MIN_SPAN_MIN:
            continue
        got = (_risen(inside), span)
        if best is None or got[0] / got[1] >= best[0] / best[1]:          # a tie: the longer window
            best = got
    return best


def _risen(samples) -> float:
    """mm the daily total rose, from its running maximum: a drop and its return (5.3, 5.2, 5.3) add
    nothing. A drop to under half the maximum is the midnight reset, and its new total counts."""
    return sum(mm for _, mm in _rises(samples))


def _rises(samples) -> list[tuple[dt.datetime, float]]:
    """Each rise of the daily total, and when it was read (see `_risen`)."""
    out, top = [], samples[0][1] if samples else 0.0
    for t, v in samples[1:]:
        if v < top / 2:
            out, top = [*out, (t, v)], v
        elif v > top:
            out, top = [*out, (t, v - top)], v
    return out


def held(measured_now: bool | None, measured_at: dt.datetime | None, now: dt.datetime) -> bool | None:
    """Rain measured now, or within the last HOLD_MIN minutes (`measured_at`: when it last was)."""
    if measured_now:
        return True
    if measured_at is not None and now - measured_at < dt.timedelta(minutes=HOLD_MIN):
        return True
    return measured_now


def measured(min_mmh: float, rate_mmh: float | None, rose: tuple[float, float] | None) -> bool | None:
    """Rain measured now: the rate when it can be read, else the rise as a rate over the minutes it covers;
    None when neither can be had."""
    if rate_mmh is not None:
        return rate_mmh >= min_mmh - RATE_TOLERANCE
    if rose is not None:
        return rose[0] * 60 / rose[1] >= min_mmh - RATE_TOLERANCE
    return None


def raining_now(flag_set: bool, flag: bool | None, measured_now: bool | None,
                gauge_set: bool = False, silent_min: float | None = None) -> tuple[bool, str]:
    """Whether the night waits for rain, and why, in words for the trace. `gauge_set`: a rain rate or daily
    total is set, so unmeasured means not known yet (just started, or the gauge can't be read now).
    `silent_min`: the daily total hasn't reported for this long, past its age limit (one that reports only
    when it changes is silent all through a dry day)."""
    if flag_set:
        if not flag:
            return False, "rain flag unknown: no wait" if flag is None else "not raining now"
        if measured_now is None and silent_min is not None:
            return True, (f"rain flag on; the daily total hasn't reported for {silent_min:.0f} min, so the rain "
                          "measured is not known and the flag counts alone (the total must report at least "
                          f"every {RISE_MIN_SPAN_MIN} minutes, also when it doesn't change)")
        if measured_now is None and gauge_set:
            return True, ("rain flag on; the rain measured is not known yet (the gauge's readings don't cover "
                          f"{RISE_MIN_SPAN_MIN} minutes), so the flag counts alone")
        if measured_now is None:
            return True, "rain flag on; no rain gauge can be read to check it, so the flag counts alone"
        if measured_now:
            return True, "raining: rain flag on, and rain measured"
        return False, "rain flag on, but no rain measured: ignored (spray, not rain)"
    if measured_now:                                    # Q-76 (D-60): measured rain waits by itself
        return True, "raining: rain measured (no rain flag set)"
    return False, "not raining now"


# ---- the last rain, for the panel (D-95) -----------------------------------------------------------

RAINED_MM = 1.0                     # less isn't told as rain: a few drops, dew (writer's default, D-73)
APART = dt.timedelta(hours=6)       # this long without rain ends one: the next is another (writer's default)
STILL_MIN = 30                      # a daily total that rose this lately is rain that goes on (writer's default)

Rains = tuple[tuple[dt.datetime, float], ...]       # when each ended, and its mm


@dataclass(frozen=True)
class Now:
    """What the balance hasn't counted yet: whether it rains, and the daily total's rise since the last hour counted
    with when it first and last rose. A forecast's rain has no figure of its own until its hour is over."""

    raining: bool = False
    mm: float = 0.0
    start: dt.datetime | None = None
    at: dt.datetime | None = None
    forecast: bool = False


def add(rains: Rains, start: dt.datetime, end: dt.datetime, mm: float) -> Rains:
    """The rains kept, with what fell from `start` to `end`: more of the last one, or another. The one before the last
    is kept while the last may turn out to be a few drops."""
    if rains and start - rains[-1][0] < APART:
        return (*rains[:-1], (end, rains[-1][1] + mm))
    return (*told(rains)[-1:], (end, mm))


def told(rains: Rains) -> Rains:
    """Those that were rain and not a few drops."""
    return tuple(r for r in rains if r[1] >= RAINED_MM)


def now(samples, since: dt.datetime, at: dt.datetime, *, min_mmh: float, rate_mmh: float | None,
        rose: tuple[float, float] | None) -> Now:
    """The rain at `at` by the gauge, `since` the last hour counted. Without a rate, the rise over the last hour says
    that it rained enough, and its last step that it still does."""
    rises = _rises(samples)
    still = bool(rises) and at - rises[-1][0] <= dt.timedelta(minutes=STILL_MIN)
    raining = bool(measured(min_mmh, rate_mmh, rose)) and (still if rate_mmh is None else rate_mmh > 0)
    fell = sum(mm for t, mm in rises if t > since)
    return Now(raining, fell, *(span(samples, since, at) or (None, None)))


def span(samples, since: dt.datetime, until: dt.datetime) -> tuple[dt.datetime, dt.datetime] | None:
    """When the daily total first and last rose after `since`, up to `until`; None when it didn't. What it reads on
    the hour fell in the hour before, as in the recorder's hours."""
    rose = [t for t, _ in _rises(samples) if since < t <= until]
    return (rose[0], rose[-1]) if rose else None
