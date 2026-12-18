"""Home Assistant's sunrise and sunset, as the core's sun table (F-220).

The core resolves the watering window over a table of sun times and imports nothing from Home Assistant;
this reads them from Home Assistant's home location, the same place the window has always used.
"""
from __future__ import annotations

import datetime as dt
import functools

from homeassistant.core import HomeAssistant
from homeassistant.helpers.sun import get_astral_event_date

from .core import night as night_mod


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
