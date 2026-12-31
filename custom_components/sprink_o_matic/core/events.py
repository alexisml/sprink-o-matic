"""What the integration announces on Home Assistant's bus (D-51), and which of it sends the built-in safety
message (D-52).

One event type (the HA layer's `sprink_o_matic_event`), with a `type` and data: the same facts as the
sensors, every value JSON-ready (times as ISO strings). The HA layer adds `text`, the sentence in Home
Assistant's language, and sends `safety()`'s message only in Live (notifier.py)."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from . import failed
from . import gone as gone_mod
from .messages import Message, about, clock, figure
from .night import Finished, NightState, Phase, Stop

TYPES = ("night_started", "pass_started", "pass_ended", "night_ended", "alert_on", "alert_off", "live_restart",
         "valve_switched_off", "force_cancelled", "budget_gone", "summary")

# D-52: a normal end sends no safety message: finished with nothing owed, or out of time (the window's end,
# no time for a pass, no window tonight)
NORMAL_ENDS = frozenset({None, Stop.NO_TIME, Stop.WINDOW_CLOSED, Stop.WINDOW_EMPTY, Stop.NO_SUN_TIMES})


# the alerts a stopped night raises (core/alerts.py): its safety message already said it
STOP_ALERTS = ("alert.night_stopped", "alert.night_unreachable")


# a night that failed (F-236) says why itself: its end needs no message of its own
FAILED_ALERTS = tuple(f"alert.{kind}" for kind in (failed.START, failed.GO_ON))


def safety_day(now: dt.datetime) -> dt.date:
    """The 'night' an alert's once-a-night belongs to: noon to noon, so an alert by day isn't keyed to the
    night before (C-85)."""
    return (now - dt.timedelta(hours=12)).date()


@dataclass(frozen=True)
class Event:
    type: str
    data: dict[str, Any] = field(default_factory=dict)
    message: Any = None              # what it says, as a Message (rendered by the HA layer into `text`)


def _t(x: dt.datetime | dt.date | None) -> str | None:
    return x.isoformat() if x is not None else None


def normal_end(stopped: str | None) -> bool:
    return (Stop(stopped) if stopped else None) in NORMAL_ENDS


def night(old: NightState, new: NightState, actions: list, names: dict[str, str] | None = None) -> list[Event]:
    """The events between two states of the night (one step's), in order. `names`: each zone's name, for
    the sentences (the data keeps the zone's key)."""
    out: list[Event] = []
    name = (names or {}).get
    mode = "dry_run" if new.dry_run else "live"       # the night's own mode, not the select's (L3)
    started = new.night is not None and new.phase is not Phase.DONE and (
        old.night != new.night or (old.phase is Phase.DONE and new.phase is not Phase.DONE))
    if started:
        out.append(Event("night_started", {"night": _t(new.night), "window_end": _t(new.window_end),
                                           "dry_run": new.dry_run, "verdicts": dict(new.verdicts), "mode": mode,
                                           "force": new.force or None},     # a forced night (F-233): its kind
                         Message("event.night_started")))
    w0, w1 = old.watering, new.watering
    if w0 is not None and (w1 is None or (w1.zone, w1.start) != (w0.zone, w0.start)):
        p = next((p for p in reversed(new.passes) if (p.zone, p.start) == (w0.zone, w0.start)), None)
        ran = p.minutes if p else 0.0
        litres = p.litres if p else 0.0
        out.append(Event("pass_ended", {"zone": w0.zone, "valve": w0.valve, "start": _t(w0.start),
                                        "minutes": round(ran, 2), "litres": round(litres, 1),
                                        "dry_run": new.dry_run, "night": _t(new.night), "mode": mode},
                         Message("event.pass_ended", {"zone": name(w0.zone, w0.zone), "minutes": figure(ran),
                                                      "litres": figure(litres),
                                                      "estimated": about(w0.estimated, litres)})))
    if w1 is not None and (w0 is None or (w1.zone, w1.start) != (w0.zone, w0.start)):
        out.append(Event("pass_started", {"zone": w1.zone, "valve": w1.valve, "minutes": w1.minutes,
                                          "start": _t(w1.start), "end": _t(w1.ends), "dry_run": new.dry_run,
                                          "night": _t(new.night), "mode": mode},
                         Message("event.pass_started", {"zone": name(w1.zone, w1.zone), "minutes": w1.minutes,
                                                        "end": clock(w1.ends)})))
    if new.phase is Phase.DONE and old.phase is not Phase.DONE and new.night is not None:
        summary = next((a.summary for a in actions if isinstance(a, Finished)), None)
        delivered = summary.delivered_l if summary else new.delivered_l
        out.append(Event("night_ended", {"night": _t(new.night), "stopped": new.stopped, "mode": mode,
                                         "normal": normal_end(new.stopped), "dry_run": new.dry_run,
                                         "delivered_l": {k: round(v, 1) for k, v in delivered.items()},
                                         "short_l": {k: round(v, 1) for k, v in (summary.short_l if summary
                                                                                else {}).items()}},
                         Message("alert.night_stopped", {"reason": Message(f"stop.{new.stopped}")})
                         if new.stopped else Message("event.night_done")))
    return out


def gone(old: gone_mod.Gone, new: gone_mod.Gone, names: dict[str, str], url: str) -> list[Event]:
    """The month's money gone (F-230): a notice when the window's start sent one more this billing month."""
    if new.sent == 0 or (new.month, new.sent) == (old.month, old.sent):
        return []
    return [Event("budget_gone", gone_mod.data(new, url), gone_mod.message(new, names))]


def alert(old: Message | None, new: Message | None) -> list[Event]:
    """The alert sensor changed: off for the one that went, on for the one that came. The same alert with other
    figures is no change; a night that failed for another cause is (F-236)."""
    if (old.key if old else None) == (new.key if new else None) and (
            old == new or new.key not in FAILED_ALERTS):
        return []
    out = [Event("alert_off", {"key": old.key}, Message("event.alert_off", {"alert": old}))] if old else []
    return out + ([Event("alert_on", {"key": new.key}, new)] if new else [])


def safety(event: Event, sent: set, night_date: dt.date | None) -> Message | None:
    """D-52: the safety message for `event`, or None. `sent` keeps (night, alert key) already sent, so an
    alert says it once a night."""
    if event.data.get("dry_run"):
        return None                                     # a dry-run night says nothing (L3)
    if event.type == "live_restart":
        return event.message                            # none while the nights fail (F-236): it would promise one
    if event.type == "night_ended" and not event.data.get("normal", True):
        if event.data["stopped"] == Stop.FAILED:
            return None                                      # its alert says it, and why
        sent.update((night_date, k) for k in STOP_ALERTS)    # its alert, on next, says the same: not again
        return Message("alert.night_stopped", {"reason": Message(f"stop.{event.data['stopped']}")})
    if event.type == "alert_on":
        key = (night_date, event.data["key"])
        if key in sent:
            return None
        sent.add(key)
        return event.message
    return None
