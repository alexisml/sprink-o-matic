"""Where the rain that fell comes from (F-223, D-42), and how much of it counts.
Pure: the HA layer reads the entities and the forecast and passes them in."""
from __future__ import annotations

import datetime as dt
import math
from enum import StrEnum


class Source(StrEnum):
    GAUGE = "gauge"         # a rain sensor: a daily total or a rate
    FORECAST = "forecast"   # the weather entity's hourly forecast, kept hour by hour


def source(entities: dict) -> Source | None:
    """A gauge when one is set; the forecast only when there is none; never both (Q-92). None: neither,
    so every hour is a rain gap (F-008) and the settings form refuses it."""
    if entities.get("rain_daily") or entities.get("rain_rate"):
        return Source.GAUGE
    if entities.get("forecast"):
        return Source.FORECAST
    return None


def gauge_hour(daily_change: float | None, rate_mean: float | None) -> float | None:
    """A gauge's rain in one hour: the daily total's change, else the rate's mean (mm/h over an hour is
    mm). Never negative: a daily total resets at midnight. None: unknown."""
    mm = daily_change if daily_change is not None else rate_mean
    return None if mm is None else max(mm, 0.0)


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
