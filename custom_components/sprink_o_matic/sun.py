"""Home Assistant's sunrise and sunset, as the core's sun table (F-220).

The core resolves the watering window over a table of sun times and imports nothing from Home Assistant;
this reads them from Home Assistant's home location, the same place the window has always used.
"""
from __future__ import annotations

import datetime as dt
import functools

from homeassistant.core import HomeAssistant
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from .core import coverage as coverage_mod
from .core import night as night_mod
from .core.model import Settings


def day(hass: HomeAssistant, date: dt.date) -> night_mod.Sun:
    """A date's sunrise and sunset; either None when the sun doesn't rise or set that day."""
    return night_mod.Sun(get_astral_event_date(hass, "sunrise", date), get_astral_event_date(hass, "sunset", date))


def table(hass: HomeAssistant) -> night_mod.SunTable:
    """The sun table for the core, read once per date."""
    return functools.lru_cache(maxsize=64)(functools.partial(day, hass))


def days(hass: HomeAssistant, first: dt.date, last: dt.date) -> dict[dt.date, night_mod.Sun]:
    """Every date from `first` to `last` (inclusive), for an executor job that can't call Home Assistant."""
    return {first + dt.timedelta(days=i): day(hass, first + dt.timedelta(days=i))
            for i in range((last - first).days + 1)}


def coverage(hass: HomeAssistant, settings: Settings) -> coverage_mod.Coverage | None:
    """The settings' coverage of an average day of the hottest month (D-61), on that night's window here; None
    when it can't be told (no zone with a flow estimate, no window that night)."""
    tz = dt_util.get_time_zone(hass.config.time_zone)
    w = night_mod.window(coverage_mod.hot_night(settings, dt_util.now(tz).date()), settings.window, tz, table(hass))
    return None if w.problem else coverage_mod.check(settings, w.minutes)
