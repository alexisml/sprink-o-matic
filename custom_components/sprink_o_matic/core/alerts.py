"""The one alert, by priority (F-094). Pure: the state, the settings and
what Home Assistant reads now are passed in; the alert sensor only shows it."""
from __future__ import annotations

import datetime as dt

from . import failed as failed_mod
from . import guard, input_table, rain, stored
from . import state as S
from .messages import Figure, Join, Message, deficit, figure, moment
from .model import Mode, Settings
from .night import Stop
from .state import State

STATION_GAP_HOURS = 6        # more hours of the last 24 filled from the normal than this: tell the user
# a night stopped by the controller raises the alert until the next night begins (F-050, D-42); so does a
# valve that never opened (F-051, Live only)
CONTROLLER_STOPS = frozenset({Stop.DEVICE_UNREACHABLE, Stop.VALVE_STUCK, Stop.DAILY_CAP, Stop.VALVE_DID_NOT_OPEN,
                              Stop.VALVE_DID_NOT_CLOSE})


def names(entities: dict, friendly: dict[str, str]) -> dict[str, str]:
    """What each set input is called, for the alerts: its entity's name (`friendly`, by entity id), or the
    entity id. A zone's valve is 'valve.<zone>'; 'rain' is the rain source's input (F-223)."""
    def name(ids) -> str:
        return ", ".join(friendly.get(e, e) for e in ([ids] if isinstance(ids, str) else ids))

    out = {i.key: name(v) for i in input_table.GLOBAL if (v := entities.get(i.key))}
    out |= {f"valve.{z}": name(e["valve"]) for z, e in entities.get("zones", {}).items() if e.get("valve")}
    src = rain.source(entities)
    if src is rain.Source.GAUGE:
        out["rain"] = out.get("rain_daily") or out["rain_rate"]
    elif src is rain.Source.FORECAST:
        out["rain"] = out["forecast"]
    return out


def tank_warnings(state: State, settings: Settings, tz: dt.tzinfo | None) -> list[tuple[str, dict[str, str]]]:
    """What holds of the tank's sensors, with its figures: one failed (`S.tank_failure`), one is ignored
    (`S.tank_ignored`)."""
    def at(when: dt.datetime) -> Figure:
        return moment(when.astimezone(tz))

    out = []
    if failed := S.tank_failure(state, settings):
        low = {"read": figure(state.tank.level_heard.value)} if failed[0] == "tank_held_low" else {}
        out.append((failed[0], {"since": at(failed[1]), **low}))
    if kind := S.tank_ignored(state, settings):
        out.append((kind, {"since": at(state.tank.ignored.since), "read": figure(state.tank.ignored.read_l)}))
    return out


def tank(state: State, settings: Settings, tz: dt.tzinfo | None) -> Message | None:
    """The first of `tank_warnings`; none in Off. The logbook says the fallback and the ignored sensor too."""
    held = tank_warnings(state, settings, tz) if state.mode is not Mode.OFF else []
    return Message(f"alert.{held[0][0]}", held[0][1]) if held else None


def current(state: State, settings: Settings, controller_limit_min: float | None = None,
            block_max_pending: bool = False, names: dict[str, str] | None = None,
            tz: dt.tzinfo | None = None, unusable: Join | None = None) -> Message | None:
    """The first alert that applies, or None. `block_max_pending`: an updated install still waiting for
    its run maximum (runtime's update step); the controller-limit alert waits for it. `names`: what each
    input is called (see names()); an input without one shows its key.
    `unusable`: the stored settings that hold the watering, as they can't be used, in words (`fields.refusal`)."""
    names = names or {}

    def called(keys) -> str:
        return ", ".join(names.get(k, k) for k in keys)

    left = [z for z in guard.unclosed(state.ours)        # a valve of ours we couldn't close: first of all,
            if state.night.stopped != Stop.VALVE_DID_NOT_CLOSE]   # unless tonight's stop already says so
    if left:
        zones = S.zone_names(state, settings)
        return Message("alert.valve_left_open", {"zones": Join(tuple(zones.get(z, z) for z in left), "comma")})
    if stored.holds(state.lost):                                   # D-93: until the mode is chosen again
        return Message("alert.state_lost", {"parts": stored.parts(state.lost)})
    if unusable is not None:                                       # ... until the settings can be used
        return Message(f"alert.{stored.held(state)}", {"why": unusable})
    if state.failed is not None and state.mode is not Mode.OFF:     # F-236: until a night works
        return failed_mod.message(state.failed)
    if (stopped := state.night.stopped) in CONTROLLER_STOPS:
        if stopped == Stop.DEVICE_UNREACHABLE and state.night.down:
            return Message("alert.night_unreachable", {"inputs": called(state.night.down)})
        return Message("alert.night_stopped", {"reason": Message(f"stop.{stopped}")})
    if stopped == Stop.NO_SUN_TIMES:              # F-220, Q-23: until the next night begins
        return Message("alert.night_stopped", {"reason": Message(f"stop.{stopped}")})
    if stopped == Stop.FORCE_GAVE_UP:             # D-89: until the next night begins
        left = state.nights[-1].short_l
        return Message("alert.force_gave_up", {"left": Join(tuple(
            Message("zone_litres", {"zone": z.name, "litres": figure(left[z.key])})
            for z in settings.zones if z.key in left), "comma")})
    if state.night.ended_early and state.mode is not Mode.OFF:     # Q-96: a run closed early; until the next night
        zone, ran, minutes = state.night.ended_early[-1]
        name = S.zone_name(state, settings, zone)
        return Message("alert.run_ended_early", {"zone": name, "ran": figure(ran), "minutes": minutes})
    # D-58: a wrong setting or a bug; until the next night begins
    if state.night.limit.get("reached_max") and state.mode is not Mode.OFF:
        return Message("alert.night_max_reached", {"max_l": figure(state.night.limit.get('absolute_l') or 0)})
    if not state.rain_known:
        source = names.get("rain") or Message("alert.no_rain_input")
        held = S.rain_held(state, settings)
        if len(held) == len(settings.zones):
            return Message("alert.rain_unknown", {"input": source})
        if held:                                                # Q-90: the others go on by their probes
            return Message("alert.rain_unknown_some", {"input": source, "zones": ", ".join(
                settings.zone(z).name for z in held)})
        return Message("alert.rain_unknown_probes", {"input": source})
    if (failed := tank(state, settings, tz)) is not None:       # F-227; after the rain's, which stop every watering
        return failed
    if len(state.filled_hours) > STATION_GAP_HOURS:
        if missing := S.gap_inputs(state):
            return Message("alert.station_gaps", {"hours": len(state.filled_hours), "inputs": called(missing)})
        return Message("alert.station_gaps_unnamed", {"hours": len(state.filled_hours)})   # gaps from before 1e
    keys = {z.key: z.name for z in settings.zones}
    if lost := [keys[z] for z, w in state.probe_watch.items() if w.lost and z in keys]:      # F-221
        return Message("alert.probes_lost", {"zones": ", ".join(lost)})
    if apart := [z for z, w in state.probe_watch.items() if w.apart and z in keys and z in state.probe_now]:
        z = apart[0]
        return Message("alert.probe_disagrees", {
            "zone": keys[z], "probe": deficit(figure(state.probe_now[z]), "deficit.alone"),
            "model": deficit(figure(state.deficits.get(z, 0.0)), "deficit.alone")})
    w = settings.waits
    if not block_max_pending and w.cut_short_by(controller_limit_min):
        return Message("alert.controller_limit", {"limit": figure(controller_limit_min, "g"),
                                                  "block_max": figure(w.block_max_min, "g")})
    return None
