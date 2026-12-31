"""Every reason why tonight, or a zone, isn't fine: the one place that knows them all (D-73, docs/UX.md, 7).

The panel's banner and the colour of each zone come from this list and from nothing else (core/home.py): the banner is
green only when the list is empty. So whatever is told anywhere as wrong, waiting, paused or unknown is added here, and
can't be left out of the banner. An alert, a warning, a verdict, an input or an end of a night that a later release adds
counts as not fine unless it is named below as one that is.

A tone is the meaning of a colour for the whole panel: `good`, fine; `wait`, due or waiting; `bad`, something is wrong
or won't happen; `off`, paused, off or on paper only."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import failed, input_table
from . import state as S
from .events import NORMAL_ENDS
from .messages import Join, Message, Past, figure
from .model import Mode, Settings
from .night import HOLDS, Phase, Stop, Summary, mode_ends, under_way
from .planner import Why

if TYPE_CHECKING:
    from .view import Read

GOOD, WAIT, BAD, OFF = "good", "wait", "bad", "off"
WORST_FIRST = (BAD, WAIT, OFF, GOOD)

NOT_NEEDED = frozenset({Why.NOT_DUE, Why.NOTHING_SHORT, Why.UNDER_MINIMUM})
WRONG = frozenset({Why.RAIN_UNKNOWN, Why.NO_FLOW, Why.NO_BUDGET})       # it needs water, and won't get it by itself
BY_HAND = frozenset({Why.PAUSED, Why.SKIPPED})
ENDED_BY_HAND = frozenset({Stop.CUT, Stop.MODE_CHANGED})
WIND = frozenset({"wind", "gust"})


@dataclass(frozen=True)
class Reason:
    tone: str
    title: str                          # the banner's, when this reason is the first
    says: Message | Past | None         # the banner's sentence; None: another line of the page says it
    zones: tuple[str, ...] = ()         # the zones it is about; none: the whole night
    state: Message | None = None        # the words beside those zones' bars
    verdict: bool = False               # the plan's or the night's own about one zone
    instead: bool = False               # nothing is watered, so it stands instead of what tonight would do
    always: bool = False                # whatever the mode: in Off and Dry run too it is the banner's colour


def verdict_tone(why: str) -> str:
    """What a verdict means for the zone, but for the one that waters it."""
    return GOOD if why in NOT_NEEDED else BAD if why in WRONG else OFF if why in BY_HAND else WAIT


def stop_tone(stopped: str | None, dry_run: bool = False) -> str:
    """What the end of a night that left water owed means: grey by hand or on paper, amber when its time ran out."""
    return OFF if dry_run or stopped in ENDED_BY_HAND else WAIT if stopped in NORMAL_ENDS else BAD


def worst(tones: tuple[str, ...]) -> str:
    return min(tones, key=WORST_FIRST.index, default=GOOD)


def running(state: S.State) -> bool:
    """A night is under way, and the mode hasn't changed under it."""
    return under_way(state.night) and not mode_ends(state.night, state.mode)


def waits(state: S.State) -> Message | None:
    """What holds the night under way between passes, as "Waits for the wind"; not the soak, a part of watering."""
    n = state.night
    if not under_way(n) or n.watering or n.phase is Phase.WATERING or n.reason not in HOLDS:
        return None
    return Message(f"panel.state.wait.{n.reason}")


def valve_held(state: S.State, zone: str) -> Message | None:
    """A valve we opened that should be closed and isn't yet (core/guard.py)."""
    if (o := state.ours.get(zone)) is None or not (o.left_open or o.closing_since):
        return None
    return Message("panel.valve.left_open" if o.left_open else "panel.valve.closing")


def over_max(lim: dict) -> Message | None:
    """The plan whose limit this is is held at the absolute maximum per night (D-58)."""
    return Message("panel.limit_plan_max", {"max_l": figure(lim.get('absolute_l') or 0)}) \
        if lim.get("reached_max") else None


def last_stopped(state: S.State) -> Past | None:
    """How the last night stopped, until the next one begins."""
    n = state.night
    return Past(Message(f"panel.last_stopped.{'dry_run' if n.dry_run else 'live'}",
                        {"says": Message(f"stop.{n.stopped}")})) if n.stopped else None


def summary(state: S.State) -> tuple[Summary | None, bool]:
    """What is decided for tonight, the night under way or the plan (None: nothing yet), and whether on paper."""
    if running(state):
        return state.night, state.night.dry_run
    plan = S.shown_plan(state)
    return plan.summary if plan else None, state.mode is Mode.DRY_RUN


def reasons(settings: Settings, state: S.State, read: Read) -> list[Reason]:
    """Why it isn't fine, the worst first; empty: all is in order. In Off nothing is due, so only what a person must
    know or did themself is left."""
    out = [Reason(BAD, "problem", read.alert, always=True)] if read.alert else []
    out += [Reason(BAD, "problem", _about(settings, state, z.key, held), (z.key,), held, always=True)
            for z in settings.zones if (held := valve_held(state, z.key))]
    if state.mode is not Mode.OFF:
        out += _night(settings, state, read) + _inputs(settings, state, read)
        out += [Reason(BAD if w.error else WAIT, "problem" if w.error else "warned", None) for w in read.warnings]
    out += _zones(settings, state)
    if not under_way(state.night) and (last := last_stopped(state)):
        out.append(Reason(stop_tone(state.night.stopped, state.night.dry_run), "short", last))
    return sorted(out, key=lambda r: WORST_FIRST.index(r.tone))


def _about(settings: Settings, state: S.State, zone: str, why: Message) -> Message:
    return Message("panel.banner.sentence", {"says": Message("verdict", {
        "zone": S.zone_name(state, settings, zone), "why": why})})


def _night(settings: Settings, state: S.State, read: Read) -> list[Reason]:
    """The night as a whole."""
    if running(state):
        s, owed = state.night, _owed(settings, state)
        if failed.broke(state.failed, s.night):                       # the alert has the banner's sentence
            return [Reason(BAD, "problem", None, owed, _wont_water(state, Message(f"stop.{Stop.FAILED}")))]
        return [Reason(WAIT, "waiting", None, owed, _paper(says, s.dry_run))] \
            if (says := waits(state)) else []
    out = []
    if read.plan_failed:
        out.append(Reason(BAD, "problem", Message("panel.banner.plan_failed"), instead=True))
    if read.no_window:
        out.append(Reason(BAD, "wont_water", Message("panel.banner.no_window", {"why": read.no_window}),
                          _owed(settings, state), _wont_water(state, read.no_window), instead=True))
    if (plan := S.shown_plan(state)) and (reached := over_max(plan.summary.limit)):
        out.append(Reason(BAD, "problem", reached))
    return out


def _inputs(settings: Settings, state: S.State, read: Read) -> list[Reason]:
    """What can't be read (`Read.lacks`). The controller and the wind hold every watering, but for the wind a forced
    one; red, or amber while Home Assistant has just started and its entities may still be loading."""
    s, _ = summary(state)
    names = lambda some: Join(tuple(dict.fromkeys(x.name for x in some)), "comma")             # noqa: E731
    down = [x for x in read.lacks if x.kind == input_table.UNREACHABLE]
    wind = [] if s and s.force else [x for x in read.lacks if x.kind == input_table.UNREAD and x.key in WIND]
    out = []
    for some, kind in ((down, "unreachable"), (wind, "no_wind")):
        if some:
            tone, title = (WAIT, "waiting") if read.starting else (BAD, "problem" if running(state) else "wont_water")
            out.append(Reason(tone, title, Message(f"panel.lack.{kind}", {"names": names(some)}),
                              _owed(settings, state), _wont_water(state, Message(f"panel.why.{kind}")),
                              instead=not running(state)))
    others = [x for x in read.lacks if x not in (*down, *wind)]
    if read.starting and others:                 # one still loading isn't a fault yet (D-91)
        return [*out, Reason(WAIT, "waiting", Message("panel.lack.starting", {"names": names(others)}))]
    return out + [Reason(WAIT, "warned", Message(f"panel.lack.{kind}", {
        "names": names(x for x in others if x.kind == kind)})) for kind in dict.fromkeys(x.kind for x in others)]


def due(settings: Settings, state: S.State, zone: str) -> bool:
    """It needs water, as far as is known: a deficit never worked out isn't known not to."""
    return zone not in state.deficits or S.used(state, settings, zone) >= settings.zone(zone).due_mm


def _owed(settings: Settings, state: S.State) -> tuple[str, ...]:
    """The zones that wait for water tonight: what is still owed, what the plan waters, or without one the due ones."""
    s, _ = summary(state)
    if s is None:
        return tuple(z.key for z in settings.zones if due(settings, state, z.key) and not _by_hand(state, z.key))
    return tuple(k for k, why in s.verdicts.items()
                 if why == Why.WATER and (s is not state.night or state.night.owed_l.get(k)))


def _by_hand(state: S.State, zone: str) -> str | None:
    """Paused or skipped now, which counts from the next night: a night under way goes on as it was decided."""
    return "paused" if zone in state.paused else "skipped" if zone in state.skip else None


def _paper(says: Message, paper: bool) -> Message:
    return Message("panel.state.paper", {"says": says}) if paper else says


def _wont_water(state: S.State, why: Message) -> Message:
    return _paper(Message("panel.state.wont_water", {"why": why}), summary(state)[1])


def _zones(settings: Settings, state: S.State) -> list[Reason]:
    """What holds each zone: paused or skipped, the verdict it has tonight, or that nothing is decided for it yet."""
    s, paper = summary(state)
    on = running(state)
    some = s is not None and any(w == Why.WATER for w in s.verdicts.values())
    waiting, by_hand = ("some", "some") if some else ("held", "paused")
    out = []
    for z in settings.zones:
        k, why = z.key, s.verdicts.get(z.key) if s else None

        def about(tone: str, title: str, says: Message, state_: Message, zone: str = k) -> Reason:
            return Reason(tone, title, _about(settings, state, zone, says), (zone,), state_, verdict=True)

        hand = None if on else _by_hand(state, k)
        if hand or why in BY_HAND:
            hand = hand or ("paused" if why == Why.PAUSED else "skipped")
            out.append(about(OFF, by_hand, Message(f"why.{hand}"), Message(f"panel.state.{hand}")))
        elif state.mode is Mode.OFF:
            continue
        elif why is None:
            if due(settings, state, k):
                out.append(about(WAIT, waiting, Message("panel.why.no_plan"), Message("panel.state.no_plan")) if s else
                           Reason(WAIT, "held", None, (k,), Message("panel.state.no_plan")))
        elif why == Why.WATER:
            if on and not state.night.owed_l.get(k) and not got(state.night, k):
                out.append(about(WAIT, waiting, Message("panel.why.dropped"),
                                 _paper(Message("panel.state.dropped"), paper)))
        elif (tone := verdict_tone(why)) != GOOD:
            bad = tone == BAD
            out.append(about(tone, "problem" if bad else waiting, s.reasons[k], _wont_water(state, s.reasons[k]) if bad
                             else _paper(Message("panel.state.held", {"why": s.reasons[k]}), paper)))
    return out


def got(s: Summary, zone: str) -> bool:
    """The zone had water that night, ours or someone else's."""
    return s.delivered_l.get(zone, 0.0) + s.outside_l.get(zone, 0.0) > 0
