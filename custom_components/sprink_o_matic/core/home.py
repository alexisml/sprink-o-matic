"""What the panel's Home says at a glance (D-73, F-232): how each zone is, how tonight is, and each zone's last days.

One meaning of a colour for the whole panel (docs/UX.md, 7), as a tone (core/fine.py), which never goes without its
words. What isn't fine is decided there, for the banner and the zones alike; here it is put in words.

Nothing is counted here: the days come from the nights and the runs that the state keeps anyway, and the rain from
what the water balance was given (`State.rain_days`)."""
from __future__ import annotations

import datetime as dt

from . import failed, fine
from . import state as S
from .fine import BAD, GOOD, OFF, WAIT, Reason
from .messages import Join, Message, Past, about
from .model import Mode, Settings
from .night import Stop, Summary, Wait, Watering, held_by
from .planner import Why

DAYS = 7
RAINED_MM = 1.0             # a day with less isn't marked as rain (writer's default)


def watering(state: S.State) -> Watering | None:
    """The pass that runs; none once the mode changed under its night."""
    return state.night.watering if fine.running(state) else None


def _said(tone: str, says: str, paper: bool = False, **params) -> dict:
    says = Message(f"panel.state.{says}", params)
    return {"tone": tone, "says": Message("panel.state.paper", {"says": says}) if paper else says}


def zone_state(state: S.State, zone: str, now: dt.datetime, why: list[Reason]) -> dict:
    """The colour of the zone's bar and the words beside it: the worst of the reasons that are about it (`why`, from
    `fine.reasons`), else what tonight does. A pause or a skip pressed while a night runs starts after it."""
    r = next((r for r in why if zone in r.zones), None)
    out = {"tone": r.tone, "says": r.state} if r else _fine(state, zone, now)
    later = "paused" if zone in state.paused else "skipped" if zone in state.skip else None
    if later and fine.running(state) and state.night.verdicts.get(zone) not in fine.BY_HAND:
        out["says"] = Message(f"panel.state.later.{later}", {"says": out["says"]})
    return out


def _fine(state: S.State, zone: str, now: dt.datetime) -> dict:
    if state.mode is Mode.OFF:
        return _said(OFF, "off")
    s, paper = fine.summary(state)
    if (w := watering(state)) and w.zone == zone:
        return _said(GOOD, "watering", paper, until=f"{w.ends.astimezone(now.tzinfo):%H:%M}")
    if s is None or zone not in s.verdicts:            # after a night, a new install or a new zone: not decided yet
        return _said(GOOD, "no_plan")
    if s.verdicts[zone] != Why.WATER:
        return _said(GOOD, "no_water", paper)
    if s is state.night and not s.owed_l.get(zone):
        return _said(GOOD, "watered", paper)
    return _said(WAIT, "water", paper)


# ---- the banner ----------------------------------------------------------------------------------

def banner(settings: Settings, state: S.State, now: dt.datetime, why: list[Reason]) -> dict:
    """How it is, always: a tone, a title, and what happens tonight. Green only with nothing in `why`
    (`fine.reasons`). In Off and Dry run the title is the mode, and grey: nothing is watered, so nothing is said to be
    in order, nor missing."""
    mode = {Mode.OFF: "off", Mode.DRY_RUN: "dry_run"}.get(state.mode)
    running, always = fine.running(state), [r for r in why if r.always]
    s, _ = fine.summary(state)
    waters = [k for k, v in s.verdicts.items() if v == Why.WATER] if s else []
    tonight = _running(settings, state, now) if running else None if any(r.instead for r in why) else _planned(
        settings, state, waters, [r for r in why if r.verdict], now)
    in_tonight = s is not None and tonight and not running and not waters      # its sentence has the zones' reasons
    told = [r for r in why if r.says and not (r.verdict and in_tonight)]
    bad = [r.says for r in told if r.tone == BAD]
    rest = [r.says for r in told if r.tone != BAD]

    def say(tone: str, title: str, *says: Message | None) -> dict:
        return {"tone": tone, "title": Message(f"panel.banner.{title}"), "says": [x for x in says if x]}

    if always:                                         # what stands beside the alert is on the page below
        return say(BAD, "problem", *(r.says for r in always if r.says and (not r.zones or always[0].zones)),
                   Message(f"panel.banner.mode.{mode}") if mode else None,
                   *(r.says for r in told if r.tone == BAD and r.instead))
    if mode:
        return say(OFF, mode, Message(f"panel.banner.says.{mode}"), *bad, tonight, *rest)
    if not why:
        return say(GOOD, "watering" if running else "good", tonight)
    title = "watering" if running and why[0].verdict and why[0].tone != BAD else why[0].title
    return say(why[0].tone, title, *bad, tonight, *rest)


def _running(settings: Settings, state: S.State, now: dt.datetime) -> Message:
    n = state.night
    if w := n.watering:
        return Message("panel.banner.would" if n.dry_run else "event.pass_started", {
            "zone": fine.name(settings, w.zone), "minutes": w.minutes, "end": f"{w.ends.astimezone(now.tzinfo):%H:%M}"})
    if says := fine.waits(state):
        return Message("panel.banner.sentence", {"says": says})
    return Message("panel.banner.between")


def _planned(settings: Settings, state: S.State, waters: list[str], held: list[Reason], now: dt.datetime) -> Message:
    plan, live = S.shown_plan(state), state.mode is Mode.LIVE
    if waters:
        start = min((p.start for p in plan.summary.passes), default=None)
        what = {"zones": Join(tuple(fine.name(settings, k) for k in waters), "comma")}
        if start is None:
            return Message("panel.banner.waters" if live else "panel.banner.would_water", what)
        return Message("panel.banner.waters_from" if live else "panel.banner.would_water_from",
                       what | {"start": f"{start.astimezone(now.tzinfo):%H:%M}"})
    if plan and held:
        return Message("panel.banner.none_held", {"why": Join(tuple(r.says.params["says"] for r in held), "joiner")})
    return Message("panel.banner.none" if plan else "panel.banner.no_plan")


# ---- the last days --------------------------------------------------------------------------------

def days(state: S.State, zone: str, today: dt.date) -> list[dict]:
    """The zone's last seven days, the oldest first, one mark a day: a night is the day it began on. The newest is
    today once its night is over, else yesterday."""
    nights = {s.night: s for s in state.nights}
    taken = {s.took for s in state.nights if s.took}
    last = today if today in nights or today in taken else today - dt.timedelta(days=1)
    rain = dict(state.rain_days)
    out = []
    for i in reversed(range(DAYS)):
        day = last - dt.timedelta(days=i)
        out.append({"day": day.isoformat(), **_day(state, zone, day, nights.get(day), rain.get(day, 0.0),
                                                       day in taken)})
    return out


def _day(state: S.State, zone: str, day: dt.date, night: Summary | None, rain_mm: float, taken: bool) -> dict:
    """The mark is what was done, else what went wrong, else what the zone waited for, else the rain; the sentence has
    all that happened. A watering cut short is never green."""
    runs = [r for r in state.runs if r.zone == zone and r.watering_night == day and r.minutes > 0]
    shown = [r for r in runs if r.real] or runs
    why = night.verdicts.get(zone) if night else None
    rained, says = rain_says(rain_mm), dry(night, zone)

    def mark(kind: str, tone: str, *says: Message | None) -> dict:
        told = tuple(x for x in (*says, rained) if x)
        return {"kind": kind, "tone": tone, "says": Past(Join(told, "comma")),
                "at": shown[0].when.isoformat() if shown else None}

    ended = _ended(night) if lost(night, zone) else None
    if shown:
        kind, tone = ("watered", GOOD) if shown[0].real else ("paper", OFF)
        return mark(kind, fine.worst((tone, ended[0])) if ended else tone, _given(shown), ended and ended[1])
    if ended and ended[0] != WAIT:
        return mark("problem" if ended[0] == BAD else "paused", ended[0], says)
    if why in fine.WRONG:
        return mark("problem", BAD, says)
    if ended:
        return mark("rained" if rained and held_by(night.waits_min) == Wait.RAIN else "waited", ended[0], says)
    if night is None and taken:
        return mark("paused", OFF, Message("panel.day.taken"))
    if night is None and failed.covers(state.failed, day):
        return mark("problem", BAD, Message("panel.day.stopped", {"why": Message(f"stop.{Stop.FAILED}")}))
    if why == Why.WATER:                               # nothing owed in the end, and nothing given
        return mark("waited", WAIT, says)
    tone = fine.verdict_tone(why) if why else OFF
    if tone == WAIT:
        return mark("rained", GOOD, says) if rained else mark("waited", WAIT, says)
    if why in fine.BY_HAND:
        return mark("paused", OFF, says)
    if rained:
        return mark("rained", GOOD)
    return mark("none" if why is None else "nothing", OFF, says)


def rain_says(mm: float) -> Message | None:
    """A day's rain, if it was enough to tell."""
    return Message("panel.day.rained", {"mm": f"{mm:.0f}"}) if mm >= RAINED_MM else None


def lost(night: Summary | None, zone: str) -> bool:
    """The night owed the zone water that it never gave."""
    return bool(night) and night.verdicts.get(zone) == Why.WATER and night.short_l.get(zone, 0.0) > 0


def dry(night: Summary | None, zone: str) -> Message:
    """What a night says of a zone it gave no water, or not all: why."""
    if (why := night.verdicts.get(zone) if night else None) is None:
        return Message("panel.day.none")
    if why == Why.WATER:                               # not lost: nothing owed in the end, and nothing given
        return _ended(night)[1] if lost(night, zone) else Message("panel.why.dropped")
    if why in fine.NOT_NEEDED:
        return Message("panel.day.nothing")
    how = "wont_water" if why in fine.WRONG else "paused" if why in fine.BY_HAND else "waited"
    return Message(f"panel.day.{how}", {"why": night.reasons[zone]})


def _ended(night: Summary) -> tuple[str, Message]:
    """Why the night left water owed, and its tone: what held it the longest, when its time ran out."""
    tone, held = fine.stop_tone(night.stopped, night.dry_run), held_by(night.waits_min)
    if tone == WAIT and held:
        return tone, Message("panel.day.waited", {"why": Message(f"wait.{held}")})
    return tone, Message("panel.day.stopped", {"why": Message(f"stop.{night.stopped or Stop.WINDOW_CLOSED}")})


def _given(runs: list) -> Message:
    """What the runs gave: the litres, or the minutes of those whose litres aren't known, and what of it isn't ours."""
    known, unknown = [r for r in runs if r.litres is not None], [r for r in runs if r.litres is None]
    parts = [Message("panel.day.litres", {"litres": f"{sum(r.litres for r in known):.0f}",
                                          "estimated": about(any(r.estimated for r in known))})] if known else []
    if unknown:
        parts.append(Message("panel.day.minutes", {"minutes": f"{sum(r.minutes for r in unknown):.0f}"}))
    theirs = sum(r.litres for r in known if r.outside)
    kind = "paper" if not runs[0].real else "theirs" if all(r.outside for r in runs) \
        else "part" if theirs else "watered"
    return Message(f"panel.day.{kind}", {"what": Join(tuple(parts), "and"), "theirs": f"{theirs:.0f}",
                                         "estimated": about(any(r.estimated for r in known if r.outside))})
