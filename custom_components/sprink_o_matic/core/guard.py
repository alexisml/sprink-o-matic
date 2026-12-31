"""The valves we opened, watched until each has closed (after the gate, L2).

A Live pass's own valve is the night's to close (night.py, D-54). Once no pass of ours runs on it (the night
stopped, the entry unloaded, a mode change, a valve that opened after the night gave up on it, a controller
back with the valve still running), a valve of ours that reports on is switched off here: at once, again
every CLOSE_RETRY for CLOSE_RETRY_FOR, then left on with an alert. A valve that reads neither on nor off
(the controller can't be reached) is not touched and stays ours.

When a valve stops being ours (the one place this rule lives; the manual's "In Live" says the same):
- **seen on, then off for CLOSED_FOR** on end, with no pass of the night's on it: let go for good; turning it on
  again is someone else's doing. Off for less, or off and then unreadable, isn't closed: a controller's report can go
  off and on again while the water runs, also just after our own Close, and whoever let go then would leave a valve
  of ours open with nobody to close it. So a hand that turns it on again within CLOSED_FOR is taken for ours;
- **never seen on** (the Open didn't take): ours only until its pass could have ended, `until` =
  asked open + OPEN_TIMEOUT + the pass's minutes + CLOSE_GRACE, or the night's window end if sooner. A late
  opener inside that is closed; after it we never switch it off, whatever it reads (G1, D-53: by then it may be
  the owner's hand);
- **seen on and never closed since** (unreadable, or left on after the retries): ours until it closes.

**Whose water it is (D-66)** outlasts that hold. A pass given up with its valve never seen on leaves our open
outstanding (`Late`): until asked open + the longest the controller lets a run last + LATE_MARGIN, the valve
turning on is taken as that open reported late. The run is then ours, in the money and the limit, until the valve
has closed, by the same CLOSED_FOR; it isn't switched off. Past that time a run of ours would have ended by the
controller's own limit even if its report lagged by the margin, so it is someone else's.

A valve is known by the entity we opened (`entity`), so a zone given another valve, or removed, since, still
has ours read and closed, and never the new one. A valve renamed is followed (`renamed`)."""
from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass

from .night import CLOSE_GRACE, CLOSE_RETRY, CLOSE_RETRY_FOR, CLOSED_FOR, OPEN_TIMEOUT, UNREACHABLE_WAIT_MIN, Close

# A controller's report may lag by as long as a night waits for a controller it can't reach.
LATE_MARGIN = dt.timedelta(minutes=UNREACHABLE_WAIT_MIN)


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
    late_until: dt.datetime | None = None    # never seen on: turning on before then is ours to pay (`Late`)
    off_since: dt.datetime | None = None     # seen on, and reading off since then: closed after CLOSED_FOR
    told: tuple[str, ...] = ()           # why we switched it off, each said once: a flickering valve is closed often


@dataclass(frozen=True)
class Late:
    """An open of ours whose valve hadn't reported on when its hold ended."""

    opened: dt.datetime                  # when we asked it open
    until: dt.datetime                   # turning on from then on is someone else's
    seen_on: bool = False                # it did turn on: ours until it has closed
    off_since: dt.datetime | None = None # as in `Ours`


def opened(ours: dict[str, Ours], zone: str, valve: int, now: dt.datetime, *, minutes: float,
           window_end: dt.datetime | None = None, entity: str = "", limit_min: float = 0.0) -> dict[str, Ours]:
    """`limit_min`: the longest the controller lets a run last, as far as we know."""
    until = now + OPEN_TIMEOUT + dt.timedelta(minutes=minutes) + CLOSE_GRACE
    if window_end is not None:
        until = min(until, window_end)
    late = now + dt.timedelta(minutes=max(minutes, limit_min)) + LATE_MARGIN
    return {**ours, zone: Ours(valve, now, until, entity, late_until=late)}


def loaded(ours: dict[str, Ours], now: dt.datetime) -> dict[str, Ours]:
    """A store saved before the hold existed: a valve never seen on has no end time; its hold ends now. And one that
    read off when it was saved may not have stayed so."""
    return {z: dataclasses.replace(o, until=now if not o.seen_on and o.until is None else o.until, off_since=None)
            for z, o in ours.items()}


def key(o: Ours) -> str | int:
    """What the valve is read by: its entity, or (old stores, core tests) its number."""
    return o.entity or o.valve


def renamed(ours: dict[str, Ours], late: dict[str, Late], old: str, new: str
            ) -> tuple[dict[str, Ours], dict[str, Late]]:
    """The valve's entity has another id from now on."""
    return ({z: dataclasses.replace(o, entity=new) if o.entity == old else o for z, o in ours.items()},
            {new if v == old else v: x for v, x in late.items()})


def _off(o: Ours | Late, on: bool, off: bool, now: dt.datetime) -> tuple[dt.datetime | None, bool]:
    """Since when a valve seen on reads off, and whether that is long enough for it to have closed."""
    closed = o.off_since is not None and now - o.off_since >= CLOSED_FOR
    return (o.off_since or now) if off and not on else None, closed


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
        if o.seen_on:
            since, closed = _off(o, on, off, now)
            if closed and zone != night_zone:
                continue                                # it has closed: no longer ours, whatever it reads now
            o = dataclasses.replace(o, off_since=since)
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


def orphans(ours: dict[str, Ours], zones: set[str], *, open_valves: frozenset, closed_valves: frozenset,
            now: dt.datetime) -> frozenset[int]:
    """The valves of ours whose zone is gone from the settings and that may still water, so that no other opens yet
    (D-92): on, or unreadable for as long as its run could last. Its entity may be gone with the zone, for good."""
    return frozenset(o.valve for zone, o in ours.items() if zone not in zones and (
        key(o) in open_valves or key(o) not in closed_valves and o.until is not None and now < o.until))


def unwatched(ours: dict[str, Ours], *, closed_valves: frozenset, now: dt.datetime) -> list[Close]:
    """What closes when the watch itself, or the count of the water, fails (F-236): every valve of ours that doesn't
    read off, whoever tends it, at every try. Only while a run of ours can last: with no watch nothing lets go of a
    valve that has closed, and later it may be the owner's hand."""
    return [Close(z, o.valve) for z, o in ours.items()
            if key(o) not in closed_valves and (o.late_until is None or now < o.late_until)]


def outstanding(late: dict[str, Late], before: dict[str, Ours], after: dict[str, Ours], *, open_valves: frozenset,
                closed_valves: frozenset, gone: frozenset = frozenset(), now: dt.datetime) -> dict[str, Late]:
    """The opens of ours still outstanding, by the valve's entity, once `step` made `after` of `before`: those whose
    hold ended unseen join, and one goes when its valve has closed, at its `until` when it never turned on or its
    entity is `gone`, or with a new Open."""
    held = {key(o) for o in after.values()}
    joined = {o.entity: Late(o.opened, o.late_until) for z, o in before.items()
              if z not in after and not o.seen_on and o.entity and o.late_until is not None}
    out = {}
    for valve, x in {**late, **joined}.items():
        if valve in held or (now >= x.until and (not x.seen_on or valve in gone)):
            continue
        x = dataclasses.replace(x, seen_on=x.seen_on or valve in open_valves)
        if x.seen_on:
            since, closed = _off(x, valve in open_valves, valve in closed_valves, now)
            if closed:
                continue
            x = dataclasses.replace(x, off_since=since)
        out[valve] = x
    return out


def is_ours(ours: dict[str, Ours], late: dict[str, Late], entity: str, zone: str) -> bool:
    """Whether the water of the valve `entity`, now `zone`'s, is ours: a valve we opened, whatever its zone has
    become since. An old store names no entity: then it goes by the zone."""
    return entity in late or any(o.entity == entity or not o.entity and z == zone for z, o in ours.items())


def why_closed(o: Ours) -> str:
    """Why a valve of ours, as it was before `step` asked it closed, is switched off: its message."""
    return "late_open" if not o.seen_on else "back_on" if o.off_since else "left_on"


def given_up(ours: dict[str, Ours], zone: str) -> dict[str, Ours]:
    """The night asked it closed for CLOSE_RETRY_FOR already (D-54): left open, not asked again."""
    return {**ours, zone: dataclasses.replace(ours[zone], seen_on=True, left_open=True)}


def wake_at(ours: dict[str, Ours], night_zone: str | None = None) -> dt.datetime | None:
    """When a valve being closed is next asked, or given up on, or one reading off has closed."""
    times = [o.close_sent + CLOSE_RETRY for o in ours.values() if o.close_sent and not o.left_open]
    times += [o.off_since + CLOSED_FOR for z, o in ours.items() if o.off_since and z != night_zone]
    return min(times, default=None)


def unclosed(ours: dict[str, Ours]) -> list[str]:
    return sorted(z for z, o in ours.items() if o.left_open)
