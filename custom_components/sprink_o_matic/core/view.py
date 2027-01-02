"""The panel's data (D-45, F-232): what its pages show, ready to draw.

Plain dicts of numbers, strings, lists and messages; `render` puts the words in, in one language. The
everyday view is for every user; the debug view, with the whole trace and the raw state, for administrators
(D-47). Reading entities is the Home Assistant layer's; it passes what it read in (`Read`).

The page decides nothing. Whatever has a rule comes decided: each sentence, how full a bar is, and each
thing a person may press as an action (`_action`): its label, the service it calls, the question to ask
first, whether it belongs behind a page of its own, and why it can't be pressed now."""
from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from . import budget, codec, dryness, fine, home, input_table, limit, messages, report, tank, tariff, water
from . import force as force_mod
from . import gone as gone_mod
from . import need as need_mod
from . import rain as rain_mod
from . import state as S
from . import warn as warn_mod
from .dryness import Dryness
from .messages import Join, Message, Name, Past, clock, figure
from .model import Care, Mode, Settings, Zone
from .night import NightWindow, Pass, by_estimate, mode_ends, under_way
from .trace import NightTrace, Step

PANEL_VERSION = 18          # the shape below; the page checks it
AMOUNT_STEP_MM = 0.5        # Force full's "this much instead"


def amount_limits(settings) -> dict[str, float]:
    """What Force full's "this much instead" takes: steps of 0.5 mm, up to the largest maximum dose."""
    return {"min": AMOUNT_STEP_MM, "step": AMOUNT_STEP_MM, "max": max(z.dose_max_mm for z in settings.zones)}


def amount_taken(settings, mm: float) -> bool:
    """An amount the page offers: within the limits, on a step."""
    limits = amount_limits(settings)
    steps = mm / limits["step"]
    return limits["min"] <= mm <= limits["max"] and abs(steps - round(steps)) < 1e-9


@dataclass(frozen=True)
class Read:
    """What the Home Assistant layer reads for the view: the installation, who asks, its entities' ids (a user
    may have renamed them; `<key>` or `<key>.<zone>`, left out when disabled), and what the runtime works out."""

    entry_id: str = ""
    admin: bool = False
    acts: bool = True                          # may control the integration (a read-only user may not)
    denied: frozenset[str] = frozenset()       # the entities this user may not control
    ids: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)            # a probe's entity -> its name
    alert: Message | None = None
    window: NightWindow | None = None                              # tonight's, or the next night's
    dryness: dict[str, Dryness] = field(default_factory=dict)      # the zones with soil probes
    ahead: limit.Ahead = limit.Ahead()                             # the evaporation ahead, as the plan last read it
    ahead_from: dt.date | None = None                              # ... and its first day
    force: dict[str, S.Plan] = field(default_factory=dict)         # each force button's plan, by its key
    refused: dict[force_mod.When, str] = field(default_factory=dict)     # why a force press is refused now
    need: need_mod.Need | None = None          # budget versus need (F-228), as last worked out
    warnings: tuple[warn_mod.Warn, ...] = ()   # the dismissable warnings that hold, not dismissed (D-62)
    lacks: tuple[input_table.Lack, ...] = ()   # the inputs that can't be read, and the repairs about one
    starting: bool = False                     # Home Assistant has just started: its entities may still be loading
    plan_failed: bool = False                  # the last try to make the plan failed
    rain: rain_mod.Now = rain_mod.Now()        # what fell since the last hour the balance counted (D-95)
    night_after: bool = False                  # ending the night under way leaves the next be (`S.regular_after`)

    @property
    def no_window(self) -> Message | None:
        """Why there is no time to water tonight."""
        return Message(f"stop.{self.window.problem.value}") if self.window and self.window.problem else None


READ_ONLY = Message("panel.refused.read_only")
UNLOADED = {"version": PANEL_VERSION, "loaded": False}             # the integration is reloading, or failed


def everyday(settings: Settings, state: S.State, now: dt.datetime, read: Read) -> dict:
    """Everything the pages for every user show: tonight, each zone, force irrigate, last night, the month's
    water and money, the tank and the alert."""
    if S.plan_lost(state, now, read.plan_failed):          # an old plan isn't tonight's
        state, read = dataclasses.replace(state, plan=None), dataclasses.replace(read, plan_failed=True)
    last_night, why = _last_night(settings, state), fine.reasons(settings, state, read)
    zones = [_zone(settings, state, now, read, z, why) for z in settings.zones]
    money = _money(settings, state, now, read)
    return {
        **outline(state, now, read),
        "banner": home.banner(settings, state, now, why),
        "cards": _cards(settings, money),
        "decimals": settings.home.decimals,
        "last": {"last_rain": home.last_rain(state, read.rain, now),
                 "last_watering": home.last_watering(settings, state, now)},
        "tonight": _tonight(settings, state, now, read),
        "zones": zones,
        "short_night": _short_night(settings, state),
        "force": _force(settings, state, read),
        "last_night": last_night,
        "water": _water(settings, state, now, read, last_night),
        "money": money,
        "tank": _tank(settings, state, now, read),
    }


def outline(state: S.State, now: dt.datetime, read: Read) -> dict:
    """What needs no setting: the alert, the warnings and the mode. Alone, it is the view of an installation whose
    nights fail (F-236) on a setting its figures need too: it says so, with the button to the setting's page."""
    return {
        "version": PANEL_VERSION,
        "loaded": True,
        "banner": {"tone": fine.BAD, "title": Message("panel.banner.problem"),
                   "says": [read.alert] if read.alert else []},
        "at": now.isoformat(timespec="seconds"),
        "entry_id": read.entry_id,
        "admin": read.admin,
        "alert": read.alert and {"kind": read.alert.key.removeprefix("alert."), "text": read.alert},
        "warnings": [{"key": w.key, "says": Message(f"panel.warn.{w.kind}", w.params), "error": w.error,
                      "stays": w.stays, "settings": w.settings,
                      "act": _keep_off(read) if w.kind == "settings_held" and read.admin else None}
                     for w in read.warnings],
        "dismissed": _dismissed(state, read),
        "mode": _mode(state, read),
    }


def _cards(settings: Settings, money: dict | None) -> list[str]:
    """Home's figures, as chosen in the settings: each once, and none that this garden has nothing for."""
    c = settings.home
    lacks = {"tank": not settings.has_tank, "month_cost": money is None}
    return [k for k in dict.fromkeys((c.card_1, c.card_2, c.card_3, c.card_4)) if k and not lacks.get(k)]


# ---- what a person may press ------------------------------------------------------------------

# Owner's rule: every press asks first, except these. A force choice's own page, with its figures, is its
# question. A budget care is explained where it is chosen, and applied by Save: only No limit asks besides (D-71).
# Anything new asks, or it is named here.
AT_ONCE = frozenset({"skip", "pause", "budget_care.saved"})
ON_ITS_PAGE = frozenset({"force"})
ENDS_WATER = frozenset({"cut", "cancel_force"})       # a "Cancel" beside these would read as doing it (D-88)


def _action(kind: str, label: Any, domain: str, service: str, data: dict, *, ask: Message | None = None,
            confirm: Message | None = None, refused: Any = None) -> dict:
    """`asks`, what stands before the press: 'nothing', the question `ask` with what a yes does (`confirm`), or a
    'page' of its own with the figures. The page draws a 'page' press only there. `no`: the button that leaves it as it
    is, when it can't be called Cancel."""
    if {ask is None, confirm is None} != {kind in AT_ONCE | ON_ITS_PAGE}:
        raise ValueError(f"the press '{kind}' must ask first, or be named as one that doesn't")
    return {"label": label, "call": {"domain": domain, "service": service, "data": data},
            "asks": "page" if kind in ON_ITS_PAGE else "question" if confirm else "nothing",
            "ask": ask, "confirm": confirm, "no": Message("panel.go_back") if kind in ENDS_WATER else None,
            "refused": refused}


def _on_entity(read: Read, key: str, kind: str, label: Any, domain: str, service: str, *,
               ask: Message | None = None, confirm: Message | None = None, **data) -> dict:
    """A press on one of the integration's entities, as from any dashboard: the logbook sees it as usual."""
    ent = read.ids.get(key)
    why = None
    if not read.acts or ent in read.denied:
        why = READ_ONLY
    elif not ent:
        why = Message("panel.refused.no_entity")
    return _action(kind, label, domain, service, {"entity_id": ent, **data}, ask=ask, confirm=confirm, refused=why)


def _choices(read: Read, key: str, param: str, options: list[tuple[str, Message, Message | None]]) -> list[dict]:
    """A select's options: what each does, and its press, with what its question says a yes does. Without that,
    choosing it and pressing Save is all it takes."""
    out = []
    for value, says, confirm in options:
        label = Name(f"entity.select.{key}.state.{value}")
        out.append({"value": value, "says": says, "action": _on_entity(
            read, key, key if confirm else f"{key}.saved", label, "select", "select_option",
            ask=Message(f"panel.ask.{key}", {param: label}) if confirm else None, confirm=confirm, option=value)})
    return out


def _mode(state: S.State, read: Read) -> dict:
    """The mode, and for an administrator its choices (D-47)."""
    n = state.night

    def ends(m: Mode) -> Message | str:
        if not under_way(state.night) or not mode_ends(n, m):
            return ""
        return Message("panel.confirm.ends_dry_night" if n.dry_run else "panel.confirm.ends_night")

    def ask(m: Mode) -> Message:
        return Message(f"panel.confirm.mode.{m.value}", {
            "ends": ends(m), "forced": Message("panel.confirm.drops_force") if force_mod.dropped(state, m) else ""})
    return {"value": state.mode.value, "label": Name(f"entity.select.mode.state.{state.mode.value}"),
            "says": Message(f"panel.mode.{state.mode.value}"),
            "choices": _choices(read, "mode", "mode", [(m.value, Message(f"panel.mode.{m.value}"), ask(m))
                                                       for m in Mode]) if read.admin else None}


def _keep_off(read: Read) -> dict:
    """While the settings hold the watering (D-93) the mode is Off already, and the one it was comes back after: the
    list of modes has nothing to choose for whoever wants it to stay Off."""
    return _on_entity(read, "mode", "mode", Message("panel.keep_off"), "select", "select_option",
                      ask=Message("panel.ask.keep_off"), confirm=Message("panel.confirm.keep_off"), option="off")


# ---- the pages ----------------------------------------------------------------------------------

def _tonight(settings: Settings, state: S.State, now: dt.datetime, read: Read) -> dict:
    """The plan while the night hasn't begun; then the night itself, and what it is doing."""
    plan, n = S.shown_plan(state), state.night
    night = plan.summary.night if plan else n.night
    shown = plan.summary if plan else n if under_way(state.night) else None
    out = {"night": night.isoformat() if night else None, "plan": plan is not None,
           "litres": round(sum(shown.delivered_l.values())) if shown else None,         # planned, or given so far
           "minutes": round(sum(p.minutes for p in shown.passes)) if shown else None,
           "estimated": bool(shown and by_estimate(shown)),
           "passes": _passes(state, shown),
           "dry_run": state.mode is Mode.DRY_RUN if plan else n.dry_run,        # a plan is simulated in every mode
           "window": _window(read, now),
           "under_way": under_way(state.night), "phase": Name(f"entity.sensor.phase.state.{n.phase.value}"),
           "forced": bool(plan.summary.force if plan else n.force), "doing": None, "cost": None, "as_of": None,
           "cut": None, "limit": _limit(plan.summary.limit if plan else n.limit if under_way(state.night) else None,
                                         planned=plan is not None, off=state.mode is Mode.OFF)}
    if plan:
        return out | {"as_of": plan.at.isoformat(timespec="minutes"), "cost": messages.money(plan.cost),
                      "doing": _between(state, read, planned=True)}
    if under_way(state.night):
        cut = "cut_dry_run" if n.dry_run else "cut"
        ends = "cut_now" if read.night_after else cut
        out["cut"] = _on_entity(read, "cut", "cut", Name("entity.button.cut.name"), "button", "press",
                                ask=Message(f"panel.ask.{cut}"), confirm=Message(f"panel.confirm.{ends}"))
    return out | {"doing": _doing(settings, state, now) if under_way(state.night) else _between(state, read)}


def _passes(state: S.State, shown) -> list[dict]:
    """When each zone waters, for the timeline: the plan's passes, or the night's so far with the one that runs."""
    rows = [(p.zone, p.start, p.end, False) for p in shown.passes] if shown else []
    if w := home.watering(state):
        rows.append((w.zone, w.start, w.ends, True))
    return [{"zone": k, "start": a.isoformat(timespec="minutes"), "end": b.isoformat(timespec="minutes"), "now": now}
            for k, a, b, now in rows]


# What tonight's sentence says names the mode in every state but Live's: the first page has no mode on it (D-71).

def _between(state: S.State, read: Read, *, planned: bool = False) -> Message | None:
    """No night is under way: what the mode makes of the next one; without its plan yet, how the last one stopped."""
    n, no_window = state.night, read.no_window
    if state.mode is Mode.OFF:
        says = Message("panel.off" if planned else "panel.off.no_plan")
    elif state.mode is Mode.DRY_RUN:
        says = _on_paper(no_window, "plan" if planned else "night")
    else:
        says = no_window
    if planned or not n.stopped:
        return says
    last = fine.last_stopped(state)
    if state.mode is Mode.LIVE:
        return last
    return Message("panel.and_last", {"says": Message("panel.dry_run.night") if state.mode is Mode.DRY_RUN else says,
                                      "last": last})


def _on_paper(says: Message | None, otherwise: str = "night") -> Message:
    return Message("panel.dry_run.says", {"says": says}) if says else Message(f"panel.dry_run.{otherwise}")


def _limit(lim: dict | None, *, planned: bool = False, off: bool = False) -> dict | None:
    """Tonight's limit (F-200) in litres with its minutes beside it, what set the night's room, and the absolute
    maximum: the error when a night under way reached it, or, for a plan, that it will be held there (D-58).
    Neither in Off, as the alert and the repair. None without a plan or a night under way."""
    if not lim:
        return None
    reached = None
    if lim.get("reached_max") and not off:
        reached = fine.over_max(lim) if planned else Message(
            "alert.night_max_reached", {"max_l": figure(lim.get('absolute_l') or 0)})
    return {"litres": lim.get("limit_l"), "minutes": lim.get("limit_min"),
            "off": Message(f"panel.limit_off.{lim['limit_off']}") if lim.get("limit_off") else None,
            "room_l": lim.get("room_l"), "room_min": lim.get("room_min"),
            "by": Message(f"panel.room_by.{lim.get('room_by') or 'none'}"), "max_l": lim.get("absolute_l"),
            "reached": reached}


def _window(read: Read, now: dt.datetime) -> dict | None:
    """Tonight's window (or the next night's), and in words why there is none."""
    if read.window is None:
        return None
    w = report.window(read.window, now.tzinfo)
    return {k: w[k] for k in ("night", "start", "end")} | {"problem": read.no_window}


def _doing(settings: Settings, state: S.State, now: dt.datetime) -> Message | None:
    """The night under way: the pass that runs, what it waits for, or why it stopped."""
    n = state.night
    if mode_ends(n, state.mode):                         # its next step ends it
        return Message("panel.mode_changed", {"mode": Name(f"entity.select.mode.state.{state.mode.value}")})
    if w := home.watering(state):
        return Message("panel.doing.dry_run" if n.dry_run else "event.pass_started", {
            "zone": S.zone_name(state, settings, w.zone), "minutes": w.minutes,
            "end": clock(w.ends.astimezone(now.tzinfo))})
    why = f"stop.{n.stopped}" if n.stopped else f"wait.{n.reason}"
    says = Message(why) if why in messages.EN else None
    return _on_paper(says) if n.dry_run else says


def _zone(settings: Settings, state: S.State, now: dt.datetime, read: Read, z, why: list[fine.Reason]) -> dict:
    used = S.used(state, settings, z.key)
    paused, skipped = z.key in state.paused, z.key in state.skip
    ours = state.ours.get(z.key)
    flow = water.flow(settings, z, state.learned)

    def toggle(kind: str, entity: str, on: bool, undo: str) -> dict:
        return _on_entity(read, f"{entity}.{z.key}", kind, Message(f"panel.{undo if on else kind}"), "switch",
                          "turn_off" if on else "turn_on")
    return {"key": z.key, "name": z.name, "weight": z.weight, "due_mm": z.due_mm,
            "deficit": messages.deficit(used, "deficit.card", due=messages.mm(z.due_mm)),
            "fraction": _fraction(used, z.due_mm), "paused": paused, "skipped": skipped,
            "state": home.zone_state(state, z.key, now, why), "days": home.days(state, z.key, now.date()),
            "deficit_id": read.ids.get(f"zone_deficit.{z.key}"),         # its sensor, for the chart of the last days
            "tonight": _zone_tonight(state, z.key),
            "valve_open": ours is not None and ours.seen_on,           # one we opened, as last read
            "water_l": round(state.water_l.get(z.key, 0.0)),
            "last_watering": home.zone_watering(settings, state, z.key, now),
            "flow": flow and {"lpm": round(flow.lpm, 1), "estimated": flow.estimated,       # measured, or not (F-214)
                              "says": Message(f"panel.flow.{flow.source}", {"lpm": figure(flow.lpm, ".3g")})},
            "probes": _probes(settings, state, now, read, z),
            "skip": toggle("skip", "zone_skip_tonight", skipped, "unskip"),
            "pause": toggle("pause", "zone_paused", paused, "resume")}


def _zone_tonight(state: S.State, zone: str) -> dict | None:
    """The zone's part of the plan, or of the night so far."""
    plan, n = S.shown_plan(state), state.night
    s = plan.summary if plan else n
    if zone not in s.verdicts:
        return None
    passes, says = [p for p in s.passes if p.zone == zone], s.reasons.get(zone)
    over = not plan and not under_way(n)
    return {"why": s.verdicts[zone], "says": Past(says) if says and over else says,
            "says_deficit": not over and says is not None and "deficit" in says.params,     # as it is now: said once
            "litres": round(s.delivered_l.get(zone, 0.0)),               # planned, or delivered so far
            "estimated": by_estimate(s, zone),
            "owed_l": round(n.owed_l[zone]) if not plan and zone in n.owed_l else None,
            "outside": report.outside(s, zone), **_times(passes)}


def _times(passes: list[Pass]) -> dict:
    return {"minutes": round(sum(p.minutes for p in passes)),
            "start": passes[0].start.isoformat(timespec="minutes") if passes else None,
            "end": passes[-1].end.isoformat(timespec="minutes") if passes else None}


def _dismissed(state: S.State, read: Read) -> list | None:
    """The dismissed list (D-62), newest first: for administrators (who dismiss and restore), else None."""
    if not read.admin:
        return None
    return [{"key": k, "says": Message(f"panel.warn.{d.warn.kind}", d.warn.params), "holds": d.holds,
             "at": d.at.date().isoformat()}
            for k, d in sorted(state.dismissed.items(), key=lambda kd: kd[1].at, reverse=True)]


def _short_night(settings: Settings, state: S.State) -> dict | None:
    """The last short night (F-201, D-58): the newest night kept with less than the zones needed, and how it
    was split by weight (its summary's `parts`; a night kept from before them: its trace's `allot` step, which
    only the newest night keeps). A night that ran no pass (no window, stopped before its first) is passed
    over: its split was planned, not watered. None when no night kept was short, or its split can't be read."""
    for s in reversed(state.nights):
        if not s.limit.get("split") or not s.passes:
            continue
        parts = s.limit.get("parts") or _traced_parts(s)
        if not parts:
            return None
        return {"night": s.night.isoformat(), "litres": s.limit.get("room_l"), "minutes": s.limit.get("room_min"),
                "zones": [{"key": k, "name": name, **parts[k],
                           "left": Past(messages.deficit(parts[k]["left_mm"], "deficit.left"))}
                          for k, name in S.zone_names(state, settings).items() if k in parts]}
    return None


def _traced_parts(s) -> dict:
    """The parts from the night's trace (`allot`), for a night kept from before the summary held them. The
    trace's figures were rounded already, so these may differ from the summary's by a litre or 0.1 mm."""
    got = next((st for st in s.trace.inputs if st.check == "allot"), None)
    rows = got.inputs.get("zones") if got else None
    if not rows:
        return {}
    dropped = set(got.inputs.get("dropped") or ())
    return {k: {"weight": r["weight"], "litres": round(r["litres_l"]), "left_mm": round(r["left_mm"], 1),
                "dropped": k in dropped or r["bound"] == "dropped"} for k, r in rows.items()}


def _probes(settings: Settings, state: S.State, now: dt.datetime, read: Read, zone: Zone) -> dict | None:
    """The soil probes' side of the zone's dryness (F-221), beside the balance's; None without probes. `waits`: what
    those that don't count in full wait for, or why, said once for the probes that share it; `short`: one of them in a
    few words; `how`: how it is worked out; `settings`: the page where the readings are typed, for who may."""
    if (d := read.dryness.get(zone.key)) is None:
        return None
    mm, trust = state.probe_now.get(zone.key), settings.zone_setting(zone.key, "trust")
    model = state.deficits.get(zone.key, 0.0)
    says = {"probe": "—" if mm is None else messages.deficit(mm, "deficit.alone"),
            "model": messages.deficit(model, "deficit.alone")}
    watch = state.probe_watch.get(zone.key, dryness.Watch())

    def loss(day: dt.date) -> float:
        return zone.kc * limit.day_et0(settings, read.ahead, read.ahead_from, day)
    memory = S.probe_memories(state, zone.key)
    waits = [dryness.wait(zone, p.line, memory.get(p.entity), watch, model, now, loss)
             if p.kind is dryness.Kind.MOISTURE else None for p in d.probes]
    Stage, Status = dryness.Stage, dryness.Status
    rows, groups = [], {}
    for r, p, w in zip(report.probe_rows(d), d.probes, waits):
        name, status = read.names.get(p.entity, p.entity), p.status
        if w is not None and (status, w.stage) in ((Status.LEARNING, Stage.ORDER), (Status.USED, Stage.FIRST)):
            status = w.stage
        rows.append(r | {"name": name, "learned": p.learned, "says": Message(f"panel.probe.{status}"),
                         "points": _points(zone, p), "stage": w and w.stage.value})
        if w is not None:
            groups.setdefault(w, []).append(name)
    first = min((w for w in waits if w), key=lambda w: FIRST_SAID.index(w.stage), default=None)
    by_probes = mm is not None and trust > 0
    return {"says": Message("panel.probes", says),
            "trust": trust, "trust_used": round(S.trust_used(state, settings, zone.key), 1),
            "probes": rows,
            "short": first and Message(f"panel.probes.short.{first.stage}", _figures(first, zone)),
            "waits": [{"stage": w.stage.value, "names": names if len(names) < len(rows) else [],
                       "says": _wait(w, zone, state.mode)} for w, names in groups.items()],
            "until": Message(f"panel.probes.until.{'others' if by_probes else 'balance'}") if any(
                w.stage is not Stage.FIRST for w in groups) else None,
            "how": Join((Message("panel.probes.how", {"drained": _hours(dryness.DRAINED)}),
                         Message("panel.probes.how.limit")), "space") if not dryness.typed(zone) and any(
                p.kind is dryness.Kind.MOISTURE for p in d.probes) else None,
            "skip_wait": Message("panel.probes.skip_wait") if read.admin and any(
                w.stage not in (Stage.ORDER, Stage.FLAT) for w in groups) else None,
            "settings": f"zones/{zone.key}?show=soaked_pct" if read.admin and groups else None}


# of a zone's probes, the one the closed card speaks for: what the user can solve, then what is further from counting
FIRST_SAID = tuple(dryness.Stage(x) for x in (
    "order", "flat", "unsteady", "soaking", "cap", "draining", "drying", "unclear", "first"))


def _points(zone: Zone, p: dryness.Probe) -> Message | None:
    """A probe's two readings, soaked and dry, each typed or by its line; None for a water balance, which has none."""
    if p.kind is not dryness.Kind.MOISTURE:
        return None

    def point(v: float | None, typed: float | None) -> Message:
        if v is None:
            return Message("panel.probe.point.none")
        by = "learned" if typed is None else "typed"
        return Message(f"panel.probe.point.{by}", {"value": messages.mm(round(v, 1))})
    return Message("panel.probe.points", {"soaked": point(p.soaked, zone.soaked_pct),
                                          "dry": point(p.dry, zone.dry_pct)})


def _hours(d: dt.timedelta) -> Any:
    return figure(d / dt.timedelta(hours=1))


def _figures(w: dryness.Wait, zone: Zone) -> dict:
    """The figures of a stage's sentences, those it has."""
    got = {"dried": w.dried_mm, "of": w.of_mm, "off": w.off_mm, "step": w.step_mm,
           "cap": zone.cap_mm if w.stage is dryness.Stage.CAP else None}
    return {k: messages.mm(v) for k, v in got.items() if v is not None} | (
        {} if w.sure is None else {"part": figure(round(100 * w.sure))})


def _wait(w: dryness.Wait, zone: Zone, mode: Mode) -> Join:
    """What a probe waits for, or why it doesn't count, in sentences."""
    Stage = dryness.Stage

    def say(key: str, **params: Any) -> Message:
        return Message(f"panel.probes.wait.{key}", params)
    said = [say(w.stage.value, **_figures(w, zone))]
    if w.stage is Stage.SOAKING:
        said = [say("soaking", rain=figure(dryness.SOAK_RAIN_MM), date=messages.date(w.by)),
                *([say("dry_run")] if mode is Mode.DRY_RUN else [])]
    elif w.stage is Stage.DRAINING:
        said = [say("draining", drained=_hours(dryness.DRAINED), hours=figure(w.hours)),
                say("first_after", of=messages.mm(w.of_mm))]
    elif w.stage is Stage.DRYING and w.by:
        said.append(say("by", date=messages.date(w.by)))
    elif w.stage is Stage.FLAT:
        said = [say("flat", **_figures(w, zone)) if w.step_mm is not None else say("flat.none"), say("flat.do")]
    return Join(tuple(said), "space")


def _force(settings: Settings, state: S.State, read: Read) -> dict:
    """Force irrigate (F-233): the four choices with their figures, and what is set for tonight. The choice
    set for tonight carries its amount, in its figures and its press alike (`force.asked`)."""
    f = force_mod.mark(state)
    return {"mode": Message(f"panel.force.{state.mode.value}"),
            "set": f and {"label": force_mod.label(f), "night": f.night.isoformat() if f.night else None,
                          "cancel": _action("cancel_force", Message("panel.cancel_force"), "sprink_o_matic",
                                            "cancel_force", {"config_entry_id": read.entry_id},
                                            ask=Message("panel.ask.cancel_force"),
                                            confirm=Message("panel.confirm.cancel_force"),
                                            refused=None if read.acts else READ_ONLY)},
            "choices": [force_choice(settings, read, asked, when, read.force.get(key))
                        for key, (asked, when) in force_mod.asked(state).items()]}


def figures(settings: Settings, plan: S.Plan) -> dict:
    """What a plan would water and cost, zone by zone."""
    rows = report.force_rows(settings, plan)
    s = plan.summary
    return {k: rows[k] for k in ("start", "as_of", "minutes", "litres")} | {
        "cost": messages.money(plan.cost),
        "budget_cost": messages.money(plan.budget_cost), "extra_cost": messages.money(plan.extra_cost),
        "extra": bool(messages.cents(plan.extra_cost)), "estimated": by_estimate(s),
        "zones": [{"key": z.key, "name": z.name, "says": report.held(s, z.key), "estimated": by_estimate(s, z.key),
                   **{k: rows["zones"][z.key][k] for k in ("mm", "litres", "minutes")}} for z in settings.zones]}


def force_choice(settings: Settings, read: Read, f: force_mod.Force, when: force_mod.When,
                 plan: S.Plan | None) -> dict:
    """One way to force: what it would water and cost, and its press. With an amount, the same shape for that
    amount, so the page draws it the same way."""
    key = next(k for kind, w, k in force_mod.BUTTONS if (kind, w) == (f.kind, when))
    call = {"config_entry_id": read.entry_id, "when": when.value, "full": f.kind is force_mod.Kind.FULL}
    if f.amount_mm is not None:
        call["amount_mm"] = f.amount_mm
    why = read.refused.get(when)
    return {"key": key, "kind": f.kind.value, "when": when.value, "label": Name(f"entity.button.{key}.name"),
            "figures": figures(settings, plan) if plan else None,
            "amount": {"mm": f.amount_mm, **amount_limits(settings)} if f.kind is force_mod.Kind.FULL else None,
            "press": _action("force", Name(f"entity.button.{key}.name"), "sprink_o_matic", "force", call,
                             refused=(why and Name(f"exceptions.force_{why}.message")) if read.acts else READ_ONLY)}


def _last_night(settings: Settings, state: S.State) -> dict | None:
    if not state.nights:
        return None
    s = state.nights[-1]
    rows, names = report.zone_rows(settings, s), S.zone_names(state, settings)
    return {"night": s.night.isoformat(), "dry_run": s.dry_run, "estimated": by_estimate(s), "forced": bool(s.force),
            "stopped": s.stopped and Past(Message(f"stop.{s.stopped}")),
            "waits": [{"says": Past(Message(f"wait.{k}")), "minutes": v} for k, v in sorted(s.waits_min.items())],
            "outside": report.in_all(s),
            "zones": [{"key": key, "name": names.get(key, key), "says": report.did(s, key),
                       "outside": report.outside(s, key),
                       **{k: row[k] for k in ("litres", "mm", "minutes", "start", "end", "short_l")}}
                      for key, row in rows.items()]}


def _water(settings: Settings, state: S.State, now: dt.datetime, read: Read, last_night: dict | None) -> dict:
    """The billing month's water (D-72): ours, by zone, as the cost counts it (`Run.billed_l`). What someone else
    gave is told apart (D-66), and a dry run's is in no figure. The last night's is as its own page has it."""
    use = S.month_use(state, settings, now.date())
    start, end = budget.billing_month(now.date(), settings.budget.reading_day)
    names = S.zone_names(state, settings)
    zones = [{"key": k, "name": names.get(k, k), "litres": round(use.ours_l.get(k, 0.0)), "estimated": k in use.by_flow}
             for k in dict.fromkeys((*(z.key for z in settings.zones), *use.ours_l))]
    return {"month": Message(f"month.{start.month}"), "month_start": start.isoformat(),
            "litres": sum(z["litres"] for z in zones), "estimated": bool(use.by_flow), "zones": zones,
            "outside_l": round(use.outside_l), "outside_estimated": use.outside_by_flow,
            "on_paper": any(not r.real and start <= r.when.date() < end for r in state.runs),
            "last_night": last_night and {"litres": sum(z["litres"] for z in last_night["zones"]),
                                          **{k: last_night[k] for k in ("night", "dry_run", "estimated")}},
            "need": need_mod.statement(settings, read.need) if read.need else None,
            "need_limit": next(iter(read.need.limited_by), None) if read.need else None,
            "need_hint": need_mod.hint(settings, read.need) if read.need else None}


def _money(settings: Settings, state: S.State, now: dt.datetime, read: Read) -> dict | None:
    """The billing month, the last 12 months, what is kept apart as extra (D-49), and the budget's care. None when
    the water is free and nothing was paid in the 12 months: the money then says and decides nothing (D-72)."""
    m, year = S.money(state, settings, now.date()), settings.budget.year
    if settings.tariff.free and not m.spent_12:
        return None
    extra = budget.extra_months(state.runs, now.date(), settings)

    g = state.gone.this_month(m.start)
    return {"days_left": m.days_left,
            "spread": {"label": Name(f"selector.budget_spread.options.{settings.budget.spread}"),
                       "says": Message(f"settings.option.budget_spread.{settings.budget.spread}")},
            "gone": {"sent": g.sent, "at": g.at.astimezone(now.tzinfo).isoformat(timespec="minutes")
                     if g.at and settings.budget.notify_gone else None,
                     "says": Message(f"panel.gone.{min(g.sent, gone_mod.MAX_A_MONTH)}" if settings.budget.notify_gone
                                     else "panel.gone.off")},
            "spent": messages.money(m.spent, "month_cost"), "cap": None if m.yolo else messages.money(m.cap),
            "left": None if m.yolo else messages.money(m.left, "budget_left"),
            "fraction": None if m.yolo else _fraction(m.spent, m.cap),
            "limit": Message("panel.limit.12_months") if m.limited_by == "12_months" else None,
            "spent_12": messages.money(m.spent_12, "year_cost"), "year": messages.money(year),
            "fraction_12": _fraction(m.spent_12, year), "estimated_by": list(m.estimated_by),
            "estimated_12": m.estimated_12,
            "extra": messages.money(extra[0][1], "extra_cost"),
            "extra_12": messages.money(tariff.total(c for _, c, _ in extra)),
            "care": {"value": state.care.value, "label": Name(f"entity.select.budget_care.state.{state.care.value}"),
                     "says": care_says(settings, state.care),
                     "note": Message(f"panel.care_note.{'pacing' if settings.budget.spread == 'pacing' else 'limit'}"),
                     "choices": _choices(read, "budget_care", "care", [
                         (c.value, says := care_says(settings, c), Message("panel.confirm.budget_care", {
                             "was": Name(f"entity.select.budget_care.state.{state.care.value}"),
                             "care": Name(f"entity.select.budget_care.state.{c.value}"), "says": says})
                          if c is Care.YOLO else None) for c in Care])}}


def care_says(settings: Settings, care: Care) -> Message:
    """What a budget care does here (F-064): the first three differ in the weather they count on, which spreading
    the money by the calendar never looks at, and Flexible only by the normal rain, when it is set. The
    days said are those that `limit.asked` or `budget.pace` takes from the forecast."""
    b = settings.budget
    if care in (Care.NO_BRAKES, Care.YOLO):
        return Message(f"panel.care.{care.value}")
    if b.spread == "calendar":
        return Message("panel.care.calendar")
    if care is Care.RELAXED and not b.rain_normal:
        return Message("panel.care.relaxed.no_rain")
    return Message(f"panel.care.{care.value}.{b.spread}", {"more": figure((budget.DRY_SPELL - 1) * 100)}
                   if care is Care.STRICT else
                   {"days": budget.RAIN_AHEAD_DAYS if b.spread == "pacing" else limit.AHEAD_DAYS_MOST})


def _tank(settings: Settings, state: S.State, now: dt.datetime, read: Read) -> dict | None:
    """The tank's page; None with an unlimited supply (F-227): there is no tank to show."""
    if not settings.has_tank:
        return None
    t, ts = state.tank, settings.tank
    level = tank.level_l(t, now, ts) if tank.known(t) else None               # never known: it isn't 0
    return {"level_l": None if level is None else round(level), "available_l": round(tank.available_l(t, now, ts)),
            "capacity_l": round(ts.capacity_l), "reserve_l": round(ts.reserve_l), "filling": t.filling,
            "estimated": t.calculated or t.source is not tank.Source.LEVEL,       # counted, not read
            "fraction": _fraction(level, ts.capacity_l),
            "full_at": t.full_at.astimezone(now.tzinfo).isoformat(timespec="minutes") if t.full_at else None,
            "full": _on_entity(read, "tank_full", "tank_full", Name("entity.button.tank_full.name"), "button",
                               "press", ask=Message("panel.ask.tank_full"),
                               confirm=Message("panel.confirm.tank_full", {"litres": figure(ts.capacity_l)}))}


def _fraction(part: float | None, whole: float) -> float:
    """How full a bar is, 0 to 1 (0 when it isn't known)."""
    return round(min(max((part or 0.0) / whole, 0.0), 1.0), 2) if whole > 0 else 0.0


def debug(settings: Settings, state: S.State, now: dt.datetime, *, inputs: dict[str, list[dict]]) -> dict:
    """The whole trace of tonight (or of the plan) and of last night, the gaps of the last 24 hours, each
    input as read now (`inputs`: `Inputs.read_all`, a list of rows per input) and the raw state. Asked for,
    never pushed. The raw state leaves out the runs ledger (`ledger`, paged) and the traces shown above."""
    plan = S.shown_plan(state)
    n = state.night
    night = plan.summary.night if plan else n.night
    return {
        "version": PANEL_VERSION,
        "at": now.isoformat(timespec="seconds"),
        "tonight": {"night": night.isoformat() if night else None,
                    "plan": plan is not None, "phase": n.phase.value, "reason": n.reason,
                    "trace": trace(plan.summary.trace if plan else n.trace)},
        "last_night": ({"night": state.nights[-1].night.isoformat(), "trace": trace(state.nights[-1].trace)}
                       if state.nights else None),
        "last_hour": state.last_hour.isoformat() if state.last_hour else None,
        "gaps": {"filled_hours": [h.isoformat() for h in state.filled_hours],
                 "rain_gaps": [h.isoformat() for h in state.rain_gaps],
                 "missing": [[h.isoformat(), key] for h, key in state.gaps]},
        "inputs": inputs,
        "runs_count": len(state.runs),
        "state": _raw(state),
    }


TANK_PUSH_STEP_L = 10     # the tank's figures count for a push in steps this big (the house draws all day)


def push_key(shown: dict) -> dict:
    """What decides whether the everyday view is pushed again: its content, without the times it and its
    figures were made (`at`, every `as_of`), with the tank's litres in TANK_PUSH_STEP_L steps."""
    key = _without_as_of({k: v for k, v in shown.items() if k != "at"})
    if isinstance(tank := key.get("tank"), dict):
        key["tank"] = {k: round(v / TANK_PUSH_STEP_L) if isinstance(v, (int, float)) and k.endswith("_l") else v
                       for k, v in tank.items() if k != "fraction"}
    return key


def _without_as_of(x):
    if isinstance(x, dict):
        return {k: _without_as_of(v) for k, v in x.items() if k != "as_of"}
    if isinstance(x, list):
        return [_without_as_of(v) for v in x]
    return x


def ledger(state: S.State, *, offset: int = 0, limit: int = 100) -> dict:
    """The booked runs, newest first, `limit` from `offset`."""
    runs = state.runs[::-1][offset:offset + limit]
    return {"total": len(state.runs), "offset": offset, "runs": [codec.dump(r) for r in runs]}


def _raw(state: S.State) -> dict:
    """The stored state without the runs and without the traces (each is in the view once already), nor the settings
    that last worked, which are the settings."""
    raw = codec.dump(state)
    raw.pop("runs", None)
    raw.pop("options", None)
    if raw.get("night"):
        raw["night"]["trace"] = None
    if raw.get("plan"):
        raw["plan"]["summary"]["trace"] = None
    for s in raw.get("nights") or []:
        s["trace"] = None
    return raw


def trace(t: NightTrace) -> dict:
    """A trace whole, as a tree: the inputs, each zone's checks, then what the night did."""
    return {"inputs": [_step(s) for s in t.inputs], "zones": {k: [_step(s) for s in v] for k, v in t.zones.items()},
            "run": [_step(s) for s in t.run], "dropped": t.dropped}


def words(table: dict[str, str]) -> dict[str, str]:
    """The page's own words, in the table's language, by key without 'panel.'."""
    return {k.removeprefix("panel."): table.get(k, v) for k, v in messages.EN.items() if k.startswith("panel.")}


def render(obj: Any, table: dict[str, str] | None) -> Any:
    """`obj` for the panel: every message in the language of `table` (None: English), its figures marked."""
    if isinstance(obj, (Message, Join, Name, Past, messages.Figure)):
        return messages.render(obj, table, write=messages.marked)
    if isinstance(obj, dict):
        return {k: render(v, table) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [render(v, table) for v in obj]
    return obj


def _step(s: Step) -> dict:
    d = dataclasses.asdict(s)
    return {k: (v.isoformat() if isinstance(v, dt.datetime) else codec.dump(v)) for k, v in d.items()}
