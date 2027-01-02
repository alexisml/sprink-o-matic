"""What the dashboard, the panel, the logbook and the notifications say, as Messages, and the rows of figures
the sensors' attributes and the panel share.

Words come from messages.py's tables; numbers are formatted there too.
"""
from __future__ import annotations

import datetime as dt

from .dryness import Dryness
from .messages import Join, Message, Past, about, cents, clock, figure, money
from .model import Mode, Settings, per_m2
from .night import NightState, NightWindow, Summary, Wait, by_estimate, held_min
from .planner import Verdict, Why
from .state import Plan


def verdict(settings: Settings, v: Verdict) -> Message:
    return Message("verdict", {"zone": settings.zone(v.zone).name, "why": v.text})


def verdicts(settings: Settings, vs: dict[str, Verdict]) -> Join:
    return Join(tuple(verdict(settings, vs[z.key]) for z in settings.zones if z.key in vs), "joiner")


def _why(s: Summary, zone: str) -> Message | None:
    """Why the night gave the zone nothing by its own verdict; None for one it was to water."""
    return None if s.verdicts.get(zone) == Why.WATER else s.reasons.get(zone)


def _short(s: Summary, zone: str) -> Message | str:
    litres = s.short_l.get(zone)
    return Message("last_night.short", {"litres": figure(litres), "estimated": about(
        by_estimate(s, zone, theirs=True), litres)}) if litres else ""


def did(s: Summary, zone: str) -> Past:
    """What a finished night did for the zone: the water it gave, not what it was going to, or why none."""
    if (got := s.delivered_l.get(zone, 0.0)) > 0:
        return Past(Message("last_night.paper" if s.dry_run else "last_night.watered", {
            "litres": figure(got), "estimated": about(by_estimate(s, zone), got), "short": _short(s, zone)}))
    return Past(_why(s, zone) or Message("last_night.didnt_water"))


def zones(settings: Settings, s: Summary) -> tuple[str, ...]:
    """The zones a night's account names: those in the settings, then any removed since that got water in it (D-92),
    or its litres wouldn't add up."""
    return tuple(dict.fromkeys((*(z.key for z in settings.zones),
                                *(k for got in (s.delivered_l, s.outside_l) for k, litres in got.items() if litres))))


def last_night(settings: Settings, s: Summary, names: dict[str, str | Message] | None = None) -> Past:
    """`names`: what each zone is called (`state.zone_names`), for one removed since."""
    names, parts = {z.key: z.name for z in settings.zones} | (names or {}), []
    for key in zones(settings, s):
        name, got, theirs = names.get(key, key), s.delivered_l.get(key, 0.0), outside(s, key)
        if got > 0:
            parts.append(Message("last_night.zone", {
                "zone": name, "litres": figure(got), "estimated": about(by_estimate(s, key), got),
                "short": _short(s, key),
                "outside": Message("last_night.outside", {"outside": theirs}) if theirs else ""}))
        else:
            if (reason := _why(s, key)) and theirs:
                reason = Message("last_night.only_theirs", {"why": reason, "outside": theirs})
            reason = reason or theirs or Message("last_night.didnt_water")
            parts.append(Message("verdict", {"zone": name, "why": reason}))
    waits = Join(tuple(Message("last_night.wait", {"wait": Message(f"wait.{k}"), "minutes": v})
                       for k, v in sorted(s.waits_min.items())), "comma")
    return Past(Message("last_night.text", {
        "dry_run": Message("last_night.dry_run") if s.dry_run else "",
        "tank": Message("last_night.tank_ignored") if s.tank_ignored                 # first: a state is cut at 255
        else Message("last_night.tank_fallback") if s.tank_fallback else "",
        "zones": Join(tuple(parts), "list"),
        "waits": Message("last_night.waits", {"waits": waits}) if s.waits_min else "",
        "all": Message("last_night.all", {"all": theirs}) if (theirs := in_all(s)) else "",
        "stopped": Message("last_night.stopped", {"reason": Message(f"stop.{s.stopped}")}) if s.stopped else ""}))


def outside(s: Summary | NightState, zone: str) -> Message | None:
    """What someone else gave the zone during the night (F-213), in words; None for nothing."""
    litres = s.outside_l.get(zone, 0.0)
    return Message("outside", {"litres": figure(litres), "estimated": about(
        by_estimate(s, zone, ours=False, theirs=True), litres)}) if litres else None


def in_all(s: Summary | NightState) -> Message | None:
    """A night someone else watered in too: how much of it is ours, which is all that the limit and the budget
    count (D-66). None for a night that is all ours."""
    ours, theirs = sum(s.delivered_l.values()), sum(s.outside_l.values())
    return Message("outside.all", {
        "total": figure(ours + theirs), "estimated": about(by_estimate(s, theirs=True), ours + theirs),
        "ours": figure(ours), "ours_estimated": about(by_estimate(s), ours),
        "theirs": figure(theirs), "theirs_estimated": about(by_estimate(s, ours=False, theirs=True), theirs),
    }) if theirs else None


def zone_rows(settings: Settings, s: Summary) -> dict[str, dict]:
    """Per zone, the night in numbers: what ran, why, and what held it back.
    A watering left short is held back by the night (its stop, else its
    longest wait); otherwise by what the planner said."""
    waits = held_min(s.waits_min)
    held = s.stopped or max(waits, key=waits.get, default=None)
    rows, areas = {}, {z.key: z.area_m2 for z in settings.zones}
    for key in zones(settings, s):
        ps = [p for p in s.passes if p.zone == key]
        litres = sum(p.litres for p in ps)
        rows[key] = {
            "why": s.verdicts.get(key), "limited_by": held if s.short_l.get(key) else s.limits.get(key),
            "passes": len(ps), "minutes": round(sum(p.minutes for p in ps)), "litres": round(litres),
            "mm": None if (got := per_m2(litres, areas.get(key, 0.0))) is None else round(got, 1),
            "start": ps[0].start.isoformat(timespec="minutes") if ps else None,
            "end": ps[-1].end.isoformat(timespec="minutes") if ps else None,
            "short_l": round(s.short_l.get(key, 0)), "outside_l": round(s.outside_l.get(key, 0.0))}
    return rows


def force_rows(settings: Settings, p: Plan) -> dict:
    """What a force press would do (F-233), from its plan: the litres in all (the one total: the zones' own are
    rounded each, so their sum can differ by a litre), the minutes, the cost split between the month's
    money and the extra past it, and each zone's share."""
    s, zones = p.summary, {}
    for z in settings.zones:
        ps = [x for x in s.passes if x.zone == z.key]
        got = s.delivered_l.get(z.key, 0.0)
        zones[z.key] = {"litres": round(got), "mm": round(got / z.area_m2, 1) if z.area_m2 else None,
                        "minutes": round(sum(x.minutes for x in ps)), "passes": len(ps),
                        "budget_litres": round(p.budget_l.get(z.key, 0.0)),
                        "extra_litres": round(p.extra_l.get(z.key, 0.0)), "why": s.verdicts.get(z.key)}
    return {"litres": round(sum(s.delivered_l.values())), "night": s.night.isoformat(),
            "start": p.start.isoformat(timespec="minutes") if p.start else None,
            "as_of": p.at.isoformat(timespec="minutes"), "minutes": round(sum(x.minutes for x in s.passes)),
            "cost": cents(p.cost), "budget_cost": cents(p.budget_cost), "extra_cost": cents(p.extra_cost),
            "assumes": "calm, the tank as reckoned now", "zones": zones}


def held(s: Summary, zone: str) -> Message | None:
    """What a plan's zone says beside its litres: why it gets none, or what cuts them; None when it gets them all."""
    if s.verdicts.get(zone) != Why.WATER:
        return s.reasons.get(zone)
    if s.short_l.get(zone):
        return Message("panel.held.tank" if Wait.TANK in s.waits_min else "panel.held.time")
    return None if s.delivered_l.get(zone) else Message("panel.held.shortest")


def probe_rows(d: Dryness) -> list[dict]:
    """A zone's soil probes (F-221), each with its reading and whether it was used."""
    return [{"entity": p.entity, "reading": p.value, "age_min": p.age_min,
             "mm": None if p.mm is None else round(p.mm, 1),
             "soaked": None if p.soaked is None else round(p.soaked, 1),
             "dry": None if p.dry is None else round(p.dry, 1),
             "status": p.status.value} for p in d.probes]


def window(w: NightWindow, tz: dt.tzinfo) -> dict:
    """A resolved window (F-220): its edges, local, what set each, and why there is none."""
    def edge(t: dt.datetime | None) -> str | None:
        return t.astimezone(tz).isoformat(timespec="minutes") if t else None
    return {"night": w.night.isoformat(), "start": edge(w.start), "end": edge(w.end),
            "set_by": {"start": w.start_by, "end": w.end_by}, "problem": w.problem.value if w.problem else None}


def plan(settings: Settings, p: Plan, *, off: bool) -> Message:
    """'Plan for tonight (as of 21:12): Lawn 70 min in 5 passes, 00:05-02:12,
    about 2800 L, about $ 103 · Verge: not needed (9.9 of 10 mm)'. In Off it says so."""
    s, parts = p.summary, []
    for z in settings.zones:
        ps = [x for x in s.passes if x.zone == z.key]
        if ps:
            litres = sum(x.litres for x in ps)
            parts.append(Message("plan.zone", {
                "zone": z.name, "minutes": figure(sum(x.minutes for x in ps)), "passes": len(ps),
                "start": clock(ps[0].start), "end": clock(ps[-1].end),
                "litres": figure(litres), "estimated": about(by_estimate(s, z.key), litres)}))
        elif z.key in s.reasons:
            parts.append(Message("verdict", {"zone": z.name, "why": s.reasons[z.key]}))
    return Message("plan.text", {"off": Message("plan.off") if off else "", "at": clock(p.at),
                                 "forced": Message("plan.forced") if s.force else "",
                                 "zones": Join(tuple(parts), "joiner"),
                                 "cost": Message("plan.cost", {"cost": money(p.cost), "estimated": about(True, p.cost)})
                                 if p.cost is None or p.cost > 0.5 else ""})


def after_restart(mode: Mode) -> Message | None:
    """The mode survives a restart as it was; coming back in Live says so, once."""
    return Message("restart.live") if mode is Mode.LIVE else None
