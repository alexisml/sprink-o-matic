"""The valves we opened, watched until each is seen closed (after the gate, L2).

A Live pass's own valve is the night's to close (night.py, D-54). Once no pass of ours runs on it (the night
stopped, the entry unloaded, a mode change, a valve that opened after the night gave up on it, a controller
back with the valve still running), a valve of ours that reports on is switched off here: at once, again
every CLOSE_RETRY for CLOSE_RETRY_FOR, then left on with an alert. A valve that reads neither on nor off
(the controller can't be reached) is not touched and stays ours.

When a valve stops being ours (the one place this rule lives; the manual's "In Live" says the same):
- **seen on, then seen off:** let go at once, and for good; turning it on again is someone else's doing;
- **never seen on** (the Open didn't take): ours only until its pass could have ended, `until` =
  asked open + OPEN_TIMEOUT + the pass's minutes + CLOSE_GRACE, or the night's window end if sooner. A late
  opener inside that is closed; after it the valve is the owner's, whatever it reads (G1, D-53: we never
  switch off a valve we didn't open);
- **seen on and never seen off** (unreadable since, or left on after the retries): ours until seen off.

A valve is known by the entity we opened (`entity`), so a zone given another valve, or removed, since, still
has ours read and closed, and never the new one."""
from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass

from .night import CLOSE_GRACE, CLOSE_RETRY, CLOSE_RETRY_FOR, OPEN_TIMEOUT, Close


@dataclass(frozen=True)
class Ours:
    valve: int
    opened: dt.datetime                  # when we asked it open
    until: dt.datetime | None = None     # never seen on: ours until then (see above)
    entity: str = ""                     # the valve's entity as opened ("" in old stores: the zone's current)
    seen_on: bool = False
    closing_since: dt.datetime | None = None
    close_sent: dt.datetime | None = None
    left_open: bool = False              # still on after CLOSE_RETRY_FOR: the alert


def opened(ours: dict[str, Ours], zone: str, valve: int, now: dt.datetime, *, minutes: float,
           window_end: dt.datetime | None = None, entity: str = "") -> dict[str, Ours]:
    until = now + OPEN_TIMEOUT + dt.timedelta(minutes=minutes) + CLOSE_GRACE
    if window_end is not None:
        until = min(until, window_end)
    return {**ours, zone: Ours(valve, now, until, entity)}


def loaded(ours: dict[str, Ours], now: dt.datetime) -> dict[str, Ours]:
    """A store saved before the hold existed: a valve never seen on has no end time; its hold ends now."""
    return {z: dataclasses.replace(o, until=now) if not o.seen_on and o.until is None else o
            for z, o in ours.items()}


def key(o: Ours) -> str | int:
    """What the valve is read by: its entity, or (old stores, core tests) its number."""
    return o.entity or o.valve


def step(ours: dict[str, Ours], *, open_valves: frozenset, closed_valves: frozenset,
         night_zone: str | None, now: dt.datetime) -> tuple[dict[str, Ours], list[Close]]:
    """`open_valves`/`closed_valves`: the valves (by `key`) reading on / off (anything else is unknown); `night_zone`:
    the zone of the night's own pass, if one runs (its valve is the night's to close)."""
    out: dict[str, Ours] = {}
    closes: list[Close] = []
    for zone, o in ours.items():
        on, off = key(o) in open_valves, key(o) in closed_valves
        if not o.seen_on and o.until is not None and now >= o.until:
            continue                                    # never seen on, its time is over: the owner's
        if on:
            o = dataclasses.replace(o, seen_on=True)
        if off and o.seen_on:
            continue                                    # seen closed: no longer ours
        if not on or zone == night_zone:             # off, unknown, or the night's: no close under way; if it
            out[zone] = dataclasses.replace(o, closing_since=None, close_sent=None, left_open=False)
            continue                                 # reads on again later, its retries start over
        since = o.closing_since or now
        if o.left_open:
            pass
        elif now - since > CLOSE_RETRY_FOR:              # asked at 0, 30 … 120 s, as the night does (D-54)
            o = dataclasses.replace(o, left_open=True)
        elif o.close_sent is None or now - o.close_sent >= CLOSE_RETRY:
            closes.append(Close(zone, o.valve))
            o = dataclasses.replace(o, closing_since=since, close_sent=now)
        out[zone] = o
    return out, closes


def given_up(ours: dict[str, Ours], zone: str) -> dict[str, Ours]:
    """The night asked it closed for CLOSE_RETRY_FOR already (D-54): left open, not asked again."""
    return {**ours, zone: dataclasses.replace(ours[zone], seen_on=True, left_open=True)}


def wake_at(ours: dict[str, Ours]) -> dt.datetime | None:
    """When a valve being closed is next asked, or given up on."""
    times = [o.close_sent + CLOSE_RETRY for o in ours.values() if o.close_sent and not o.left_open]
    return min(times, default=None)


def unclosed(ours: dict[str, Ours]) -> list[str]:
    return sorted(z for z, o in ours.items() if o.left_open)
