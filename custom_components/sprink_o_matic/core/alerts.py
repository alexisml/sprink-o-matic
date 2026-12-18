"""The one alert, by priority (F-094). Pure: the state, the settings and
what Home Assistant reads now are passed in; the alert sensor only shows it."""
from __future__ import annotations

from .messages import Message
from .model import Settings
from .night import Stop
from .state import State

STATION_GAP_HOURS = 6        # more hours of the last 24 filled from the normal than this: tell the user
# a night stopped by the controller raises the alert until the next night begins (F-050, D-42)
CONTROLLER_STOPS = frozenset({Stop.DEVICE_UNREACHABLE, Stop.VALVE_STUCK, Stop.DAILY_CAP})


def current(state: State, settings: Settings, controller_limit_min: float | None = None,
            block_max_pending: bool = False) -> Message | None:
    """The first alert that applies, or None. `block_max_pending`: an updated install still waiting for
    its run maximum (runtime's update step); the controller-limit alert waits for it."""
    if (stopped := state.night.stopped) in CONTROLLER_STOPS:
        return Message("alert.night_stopped", {"reason": Message(f"stop.{stopped}")})
    if not state.rain_known:
        return Message("alert.rain_unknown")
    if len(state.filled_hours) > STATION_GAP_HOURS:
        return Message("alert.station_gaps", {"hours": len(state.filled_hours)})
    w = settings.waits
    if not block_max_pending and w.cut_short_by(controller_limit_min):
        return Message("alert.controller_limit", {"limit": f"{controller_limit_min:g}",
                                                  "block_max": f"{w.block_max_min:g}"})
    return None
