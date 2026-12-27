"""The decision at the window's start: per zone, water tonight or not, and why.

Pure: everything it looks at arrives in `Tonight`; what it must remember
between nights is `ZoneMemory`, returned updated. The night itself
(waterings, waits) is night.py's.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import math
from dataclasses import dataclass, field

from . import allot, blocks, budget, dryness, tariff
from . import limit as limit_mod
from .budget import Money, Pace
from .force import Force, Kind
from .messages import Message, about, mm, render
from .model import Care, Settings, Spread, Zone, shortest_pass
from .trace import Checks, Step, num, step
from .water import Flow, usable


class Why(enum.StrEnum):
    WATER = "water"
    PAUSED = "paused"
    SKIPPED = "skipped"
    NO_DEFICIT = "no_deficit"
    RAIN_UNKNOWN = "rain_unknown"
    NOT_DUE = "not_due"
    WATERED_LAST_NIGHT = "watered_last_night"
    RESTING = "resting"                    # watered on an earlier night, within its rest nights
    SOIL_WET = "soil_wet"
    RAIN_FORECAST = "rain_forecast"
    NO_BUDGET = "no_budget"
    SPACED_OUT = "spaced_out"
    NO_FLOW = "no_flow"
    UNDER_MINIMUM = "under_minimum"        # forced (Force): short of the minimum dose (F-233)
    NOTHING_SHORT = "nothing_short"        # forced (Force full): not short at all
    NIGHT_MAX = "night_max"                # forced: the zone already had its maximum dose that night
    TOO_SMALL = "too_small"                # a short night's part under its minimum dose: dropped (F-201, D-58)


# What held a zone back tonight, one word for the dashboard and comparisons.
# A watering says what set its size in Verdict.sized_by.
LIMITS: dict[Why, str] = {
    Why.WATER: "deficit", Why.NOT_DUE: "deficit", Why.NO_DEFICIT: "deficit",
    Why.NO_BUDGET: "money", Why.SPACED_OUT: "money",
    Why.RAIN_FORECAST: "rain", Why.RAIN_UNKNOWN: "rain", Why.SOIL_WET: "rain",
    Why.WATERED_LAST_NIGHT: "spacing", Why.RESTING: "spacing",
    Why.PAUSED: "user", Why.SKIPPED: "user", Why.NO_FLOW: "flow",
    Why.UNDER_MINIMUM: "deficit", Why.NOTHING_SHORT: "deficit", Why.NIGHT_MAX: "dose_max",
    Why.TOO_SMALL: "limit",
}


@dataclass(frozen=True)
class ZoneMemory:
    last_watered: dt.date | None = None    # night (date of the window's start)
    forecast_holds: int = 0                # nights in a row held for forecast rain
    cut: dt.date | None = None             # the last night its part was cut short of its need (F-207)


@dataclass(frozen=True)
class Tonight:
    night: dt.date
    deficits: dict[str, float | None]
    money: Money
    care: Care = Care.NORMAL
    rain_known: bool = True
    forecast_rain_mm: float | None = None  # probability-weighted, next 48 h; None = no forecast
    soil: dict[str, float | None] = field(default_factory=dict)
    rain_source: str | None = None         # 'gauge', 'forecast' or None (F-223)
    rain_record_short: bool = False        # the forecast's record is younger than a day
    forecast_failed: bool = False          # the forecast is set but its call failed (F-224)
    fallbacks: dict[str, str] = field(default_factory=dict)   # input -> the fallback in use (F-224)
    skip: frozenset[str] = frozenset()
    paused: frozenset[str] = frozenset()
    flows: dict[str, Flow | None] = field(default_factory=dict)
    extreme: bool = False
    # zones with soil probes (F-221): (the own balance, the probes' mm or None, the trust %); `deficits` is
    # already the dryness used
    probes: dict[str, tuple[float, float | None, float]] = field(default_factory=dict)
    # the zones whose probes stand in for missing rain figures (Q-90): what those probes alone say (mm)
    carried: dict[str, float] = field(default_factory=dict)
    force: Force | None = None             # a forced night (F-233): decided by the force rules
    done_mm: dict[str, float] = field(default_factory=dict)   # forced: what each zone already had that night
    ahead: limit_mod.Ahead = field(default_factory=limit_mod.Ahead)   # the evaporation and rain ahead (F-200)
    outside_l: dict[str, float] = field(default_factory=dict)   # since last night, someone else's (F-213)
    outside_estimated: frozenset[str] = frozenset()     # the zones some of it is estimated for
    own_watering: frozenset[str] = frozenset()     # ... and the zones that got a minimum dose from ours alone


@dataclass(frozen=True)
class NightSplit:
    """The night's limit and its split (F-200, F-201), one object shared by every verdict of the night."""

    limit: limit_mod.Limit
    room_l: float                          # what there was: the smallest of the three below
    room_by: str                           # 'budget' | 'absolute_max' | 'money' | 'none'
    absolute_l: float                      # the absolute maximum (D-58)
    money_l: float                         # the pool left (inf: no limit by money)
    split: allot.Split | None = None       # None: no zone waters tonight

    @property
    def reached_max(self) -> bool:
        """The absolute maximum bound the night (D-58): a bug or a wrong setting; an error is shown."""
        return self.room_by == "absolute_max" and self.split is not None and not self.split.enough

    def summary(self) -> dict:
        """For the night's summary and the sensors: litres, with minutes beside them (D-58)."""
        lim = self.limit
        return {"limit_l": None if math.isinf(lim.limit_l) else round(lim.limit_l),
                "limit_min": _r(lim.minutes(lim.limit_l)), "limit_off": lim.off, "spread": lim.spread,
                "even_l": _r(lim.even_l), "even_min": _r(lim.minutes(lim.even_l)), "nights": lim.nights,
                "room_l": None if math.isinf(self.room_l) else round(self.room_l),
                "room_min": _r(lim.minutes(self.room_l)), "room_by": self.room_by,
                "absolute_l": round(self.absolute_l), "mean_lpm": _r(lim.mean_lpm, 1),
                "split": bool(self.split and not self.split.enough), "reached_max": self.reached_max}


def _r(x: float | None, places: int = 0) -> float | None:
    return None if x is None or math.isinf(x) else round(x, places) if places else round(x)


@dataclass(frozen=True)
class Verdict:
    zone: str
    why: Why
    deficit: float | None = None
    threshold: float | None = None
    dose_mm: float = 0.0
    litres: float = 0.0                    # owed if WATER; what it would have been otherwise
    left_l: float | None = None            # the zone's money in litres
    pace: Pace | None = None
    estimated: bool = False                # no meter's flow is behind these litres: an estimate, or none known
    left_estimated: bool = False           # what was spent of the money is worked out, so what is left too
    due_mm: float | None = None
    sized_by: str = ""                     # a watering: 'deficit', 'dose_max' or 'money'
    trace: tuple[Step, ...] = ()           # the checks that reached this verdict, in order
    extra_l: float = 0.0                   # forced: the litres past the zone's money, booked as extra (D-49)
    joined: bool = False                   # not due, but joined a night another zone opened (F-203)
    part: allot.Given | None = None        # its part of the night's split (F-201)
    night: NightSplit | None = None        # the night's limit and split, shared by every verdict
    outside_l: float = 0.0                 # someone else's water since last night that made it this (F-213)
    outside_estimated: bool = False        # ... some of it by an estimated flow

    @property
    def cut(self) -> bool:
        """Given less than its need by the split (F-207): it doesn't rest the next night."""
        return self.part is not None and self.part.cut

    @property
    def budget_l(self) -> float:
        """The litres the month's money pays (a forced watering's first part)."""
        return self.litres - self.extra_l if self.owes else 0.0

    @property
    def owes(self) -> bool:
        return self.why is Why.WATER

    @property
    def limit(self) -> str:
        """What held the zone back tonight, as one word."""
        return self.sized_by or LIMITS[self.why]

    @property
    def text(self) -> Message:
        """Why, in words (without the zone)."""
        p: dict = {}
        if self.why is Why.WATER:
            p = {"litres": f"{self.litres:.0f}", "mm": mm(self.dose_mm),
                 "estimated": about(self.estimated)}
        elif self.why is Why.NOT_DUE:
            p = {"deficit": mm(self.deficit), "due": mm(self.due_mm)}
        elif self.why is Why.NO_BUDGET:
            p = {"left": f"{self.left_l:.0f}", "left_estimated": about(self.left_estimated, self.left_l),
                 "litres": f"{self.litres:.0f}", "estimated": about(self.estimated, self.litres)}
        elif self.why is Why.SPACED_OUT:
            p = {"deficit": mm(self.deficit), "threshold": mm(self.threshold)}
        elif self.why is Why.NO_FLOW:
            p = {"litres": f"{self.litres:.0f}", "estimated": about(self.estimated, self.litres)}
        elif self.why is Why.UNDER_MINIMUM:
            p = {"deficit": mm(self.deficit), "minimum": mm(self.threshold)}
        elif self.why is Why.TOO_SMALL:
            offered = self.part.offered_l if self.part else 0.0
            p = {"litres": f"{offered:.0f}", "estimated": about(self.estimated, offered)}
        why = Message(f"why.{self.why}", p)
        return Message("why.outside", {"why": why, "litres": f"{self.outside_l:.0f}",
                                       "estimated": about(self.outside_estimated)}) if self.outside_l else why


def decide(settings: Settings, t: Tonight, memory: dict[str, ZoneMemory]
           ) -> tuple[dict[str, Verdict], dict[str, ZoneMemory]]:
    """Each zone's verdict; then the nearly-due zones join (F-203), and the night is split within tonight's
    limit, the money left and the absolute maximum (F-200, F-201)."""
    yolo = t.care is Care.YOLO
    allowance = t.money.allowance_l
    verdicts: dict[str, Verdict] = {}
    new_memory = dict(memory)
    yesterday = t.night - dt.timedelta(days=1)
    joint = sum(budget.normal_dose_mm(z) * z.area_m2 for z in settings.zones if z.key not in t.paused)
    for z in settings.zones:
        mem = memory.get(z.key, ZoneMemory())
        d = t.deficits.get(z.key)
        if t.force is not None:                 # forced: the pool pays the zones in order, the rest is extra
            v = _forced(settings, z, d, t, allowance, yolo)
            if v.owes and not yolo:
                allowance -= v.budget_l
        else:
            v = _zone(settings, z, d, t, mem, yesterday, allowance, yolo, joint)
        verdicts[z.key] = v
    # joining (F-203); not under pacing, whose raised marks would stop a joining zone anyway (writer's default)
    if (t.force is None and any(v.owes for v in verdicts.values()) and settings.night.join_pct < 100
            and settings.budget.spread is not Spread.PACING):
        for z in settings.zones:
            v, d = verdicts[z.key], t.deficits.get(z.key)
            if v.why is Why.NOT_DUE and d is not None and d >= settings.night.join_pct / 100 * z.due_mm - 1e-9:
                verdicts[z.key] = _zone(settings, z, d, t, memory.get(z.key, ZoneMemory()), yesterday, allowance,
                                        yolo, joint, join=True)
    split = _split(settings, t, verdicts)
    if any(v.joined for v in split.values()) and not any(v.owes and not v.joined for v in split.values()):
        # every due zone dropped out: nobody joins, and the due zones are split again on their own (F-203)
        split = _split(settings, t, {k: _unjoined(v) if v.joined else v for k, v in verdicts.items()})
    # what set a dose, from before the split: it renames that when the night is short
    verdicts = {k: _with_theirs(settings.zone(k), v, t.outside_l.get(k, 0.0), k in t.outside_estimated,
                                k in t.own_watering, verdicts[k].sized_by) for k, v in split.items()}
    for z in settings.zones:
        mem, v = memory.get(z.key, ZoneMemory()), verdicts[z.key]
        holds = mem.forecast_holds + 1 if v.why is Why.RAIN_FORECAST else 0
        cut = (t.night if v.cut else None) if v.owes else mem.cut
        new_memory[z.key] = dataclasses.replace(mem, forecast_holds=holds, cut=cut)
    return verdicts, new_memory


def _with_theirs(z: Zone, v: Verdict, litres: float, estimated: bool, own_watering: bool, sized_by: str) -> Verdict:
    """The verdict names what someone else gave the zone since last night (F-213) where that made it: the zone is no
    longer due, rests though ours alone (`own_watering`) was no watering, or gets only the rest: a dose set by its
    dryness (`sized_by`), not by its maximum, the money or a short night."""
    counts = {Why.WATER: sized_by == "deficit" and v.dose_mm < z.dose_max_mm and not v.cut,
              Why.WATERED_LAST_NIGHT: not own_watering,
              Why.NOT_DUE: z.area_m2 > 0 and v.deficit is not None and v.deficit + litres / z.area_m2 >= z.due_mm}
    if not litres or not counts.get(v.why, False):
        return v
    return dataclasses.replace(v, outside_l=litres, outside_estimated=estimated, trace=v.trace + (step(
        "outside", "info", "someone else's water is watering done: it lowered the dryness, for none of the "
        "budget (F-213, D-66)", text=f"someone else gave it {num(litres, ' L')} since last night", litres_l=litres),))


def _unjoined(v: Verdict) -> Verdict:
    """A zone that joined a night every due zone then dropped out of: not due after all (F-203)."""
    return dataclasses.replace(v, why=Why.NOT_DUE, joined=False, dose_mm=0.0, litres=0.0, sized_by="", extra_l=0.0,
                               trace=v.trace + (step("join", "stop", "a zone joins only a night a due zone "
                                                     "waters (F-203)", str(Why.NOT_DUE),
                                                     text="every due zone would drop out with it: it doesn't join"),))


def night_limit(settings: Settings, t: Tonight) -> limit_mod.Limit:
    """Tonight's calculated limit (F-200), from what `t` holds."""
    flows = {k: (f.lpm if (f := usable(t.flows.get(k))) else None) for k in (z.key for z in settings.zones)}
    return limit_mod.tonight(settings, care=t.care, pool_l=t.money.allowance_l, days_left=t.money.days_left,
                             month=t.night.month, dryness=t.deficits, flows=flows, paused=t.paused, ahead=t.ahead,
                             forecast_rain_mm=t.forecast_rain_mm, forced=t.force is not None)


def _split(settings: Settings, t: Tonight, verdicts: dict[str, Verdict]) -> dict[str, Verdict]:
    """The zones that water share what there is tonight (F-201): the smallest of tonight's limit, the money
    left and the absolute maximum (a forced night: the absolute maximum alone, F-233). Every verdict gets the
    night's split; a zone whose part dropped out doesn't water (Why.TOO_SMALL)."""
    lim = night_limit(settings, t)
    forced = t.force is not None
    money_l = math.inf if forced or t.care is Care.YOLO else max(t.money.allowance_l, 0.0)
    absolute = settings.night_max_l
    # on a tie the absolute maximum is named: reaching it is what must be seen (D-58)
    room, by = min((absolute, "absolute_max"), (lim.limit_l, "budget"), (money_l, "money"), key=lambda x: x[0])
    if math.isinf(room):
        by = "none"
    owing = [z for z in settings.zones if verdicts[z.key].owes and usable(t.flows.get(z.key)) and z.area_m2 > 0]
    if not owing:
        night = NightSplit(lim, room, by, absolute, money_l)
        return {k: dataclasses.replace(v, night=night) for k, v in verdicts.items()}
    parts = [allot.Part(z.key, verdicts[z.key].deficit if verdicts[z.key].deficit is not None
                        else verdicts[z.key].dose_mm, verdicts[z.key].litres / z.area_m2, z.area_m2,
                        usable(t.flows.get(z.key)).lpm, z.weight, 0.0 if forced else z.dose_min_mm,
                        z.max_night_l if z.max_night_l is not None else math.inf)
             for z in owing]
    sp = allot.split(parts, room, shortest_pass(settings.waits.run_min))
    night = NightSplit(lim, room, by, absolute, money_l, sp)
    out = {}
    for k, v in verdicts.items():
        g = sp.given.get(k)
        if g is None and any(z.key == k for z in owing):        # never outside what there is (cannot happen)
            g = allot.Given(k, 0.0, 0, 0.0, v.deficit or 0.0, "dropped")
        if g is None:
            out[k] = dataclasses.replace(v, night=night)
            continue
        shown = not sp.enough or g.bound == "zone_max"          # the split changed something: say so
        trace = v.trace + ((_part_step(settings.zone(k), v, g, sp, night),) if shown else ())
        if g.bound == "dropped":
            out[k] = dataclasses.replace(v, why=Why.TOO_SMALL, part=g, night=night, trace=trace,
                                         sized_by="", extra_l=0.0)
            continue
        litres = g.litres if not sp.enough else min(v.litres, g.litres)
        if sp.enough and g.bound == "need":
            litres = v.litres                     # enough for everyone: the verdict's own litres, as before
        sized_by = v.sized_by if sp.enough and g.bound == "need" else "zone_max" if g.bound == "zone_max" \
            else {"money": "money", "absolute_max": "absolute_max"}.get(by, "limit")
        extra = max(litres - v.budget_l, 0.0) if forced else 0.0
        out[k] = dataclasses.replace(v, litres=litres, part=g, night=night, trace=trace, sized_by=sized_by,
                                     extra_l=extra)
    return out


def _part_step(z: Zone, v: Verdict, g: allot.Given, sp: allot.Split, night: NightSplit) -> Step:
    """The zone's own line of the split (trace step `part`)."""
    lim = night.limit
    need_l = v.litres
    if sp.enough:
        text = (f"enough for everyone: its need, {num(g.litres, ' L')}" if g.bound == "need" else
                f"its own maximum for the night, {num(g.litres, ' L')} of a need of {num(need_l, ' L')}")
        decided, verdict = g.bound == "zone_max", "zone_max" if g.bound == "zone_max" else ""
    elif g.bound == "dropped":
        text = ("its part was under " + ("one shortest pass" if sp.thin else f"its minimum dose "
                                         f"({num(z.dose_min_mm, ' mm')})") + ": it drops out and the others "
                "share what there is")
        decided, verdict = True, str(Why.TOO_SMALL)
    else:
        text = (f"{num(g.litres, ' L')} = {num(g.mm, ' mm')} in {g.minutes} min of a need of {num(need_l, ' L')}"
                f"; it ends {num(g.left_mm, ' mm')} dry (level {num(sp.level)}, weight {num(z.weight)})"
                + (" (every part was under its minimum dose: each at least one shortest pass)" if sp.thin else ""))
        decided, verdict = g.bound != "need", "limit" if g.bound == "level" else g.bound
    return step("part", "stop" if decided else "pass", "a short night is split by weighted water-filling on "
                "dryness; a part under its minimum dose drops out (F-201, D-58)", verdict if decided else "",
                text=text, litres_l=g.litres, minutes=g.minutes, minutes_at_mean=_r(lim.minutes(g.litres), 1),
                mm=g.mm, left_mm=g.left_mm, bound=g.bound, weight=z.weight, level=sp.level)


def _zone(settings: Settings, z: Zone, d: float | None, t: Tonight, mem: ZoneMemory,
          yesterday: dt.date, left: float, yolo: bool, joint_l: float | None = None, join: bool = False) -> Verdict:
    """Every check is evaluated (pure); the first that stops is the verdict."""
    c = Checks()
    known = d is not None
    _holds(c, z, d, t)
    if not known:
        for name in ("pace", "due", "last_night", "soil", "rain_forecast", "dose", "money", "spacing", "size",
                     "flow", "if_watered"):
            c.gate(name, None, None, "", "needs the deficit, which is unknown")
        return Verdict(z.key, c.decided, trace=c.steps())
    return _normal(c, settings, z, d, t, mem, yesterday, left, yolo, joint_l, join)


def _holds(c: Checks, z: Zone, d: float | None, t: Tonight, *, amount: bool = False) -> None:
    """What holds a zone back, forced or not: the pause, 'skip tonight', the deficit known, the rain totals
    known or its soil probes alone saying it is due (Q-90). A forced amount (F-233) is the user's own figure: it needs
    neither the deficit nor the rain."""
    known = d is not None
    c.gate("paused", z.key in t.paused, Why.PAUSED, "the zone is not paused",
           "paused by you" if z.key in t.paused else "not paused")
    c.gate("skip_tonight", z.key in t.skip, Why.SKIPPED, "'skip tonight' is off",
           "'skip tonight' is on" if z.key in t.skip else "'skip tonight' is off")
    if z.key in t.probes:
        model_mm, probe_mm, trust = t.probes[z.key]
        c.info("dryness", f"balance {num(model_mm, ' mm')}, " + (
            f"probes {num(probe_mm, ' mm')}, trust {num(trust)} %: {num(d, ' mm')} used" if probe_mm is not None
            else "no usable, calibrated probe: the balance alone"),
               "dryness used = trust x the probes + (1 - trust) x the balance (F-221)",
               model_mm=model_mm, probe_mm=probe_mm, trust=trust, used_mm=d)
    if amount:
        c.info("deficit", f"an amount of {num(t.force.amount_mm, ' mm')} is watered instead: the deficit "
               f"({num(d, ' mm')}) and the rain totals don't decide it", deficit_mm=d)
        return
    c.gate("deficit", not known, Why.NO_DEFICIT, "the zone's deficit is known",
           f"deficit {num(d, ' mm')}" if known else "no deficit known yet (no balance)", deficit_mm=d)
    alone = None if t.rain_known else t.carried.get(z.key)              # Q-90: these probes decide, if any
    override = alone is None and t.extreme and z.watch_extreme
    due = alone is not None and dryness.due_alone(alone, z)
    c.gate("rain_known", not (t.rain_known or due or override), Why.RAIN_UNKNOWN,
           "rain totals are known (soil probes, or an extreme day, stand in)",
           "rain totals known" if t.rain_known else
           f"rain totals unknown: the soil probes alone say {num(alone)} of {num(z.due_mm, ' mm')}, "
           + ("due: the zone goes on, the missing hours counted as no rain in the balance's part" if due else
              "not due: the zone waits") if alone is not None else
           "rain totals unknown, but an extreme day on a watched zone" if override else "rain totals unknown",
           rain_known=t.rain_known, extreme=t.extreme, watch_extreme=z.watch_extreme,
           **({} if alone is None else {"probes_alone_mm": alone, "due_mm": z.due_mm}))


def _normal(c: Checks, settings: Settings, z: Zone, d: float, t: Tonight, mem: ZoneMemory,
            yesterday: dt.date, left: float, yolo: bool, joint_l: float | None = None,
            join: bool = False) -> Verdict:
    """A night's own checks, once the holds have passed (or not: all are evaluated, for the trace). `left`:
    the pool; `join`: the zone may join a night another zone opened (F-203)."""
    spread = settings.budget.spread
    p = budget.pace(z, d, b=settings.budget, care=t.care, month=t.night.month, days_left=t.money.days_left,
                    rest_nights=max(0, int(settings.zone_setting(z.key, "rest_nights"))),
                    left_l=left, forecast_rain_mm=t.forecast_rain_mm or 0.0, joint_l=joint_l)
    pacing = spread is Spread.PACING
    if not pacing:                              # D-39: the nightly limit spreads the money instead, never both
        p = dataclasses.replace(p, threshold=z.due_mm, stretched=False)
    c.info("pace", (f"budget.spread is {spread}: the nightly limit spreads the money, no pacing; " if not pacing
                    else "") + f"the pool pays {num(p.affordable)} waterings of every zone, the month asks "
           f"{p.asked} of this one" + (f"; due mark raised {num(z.due_mm)} -> {num(p.threshold)} mm" if p.stretched
                                       else "; due mark stays"),
           "pacing (budget.spread = pacing): if the pool pays fewer waterings of every zone than the month asks, "
           "raise tonight's due mark (to the floor)",
           f"due mark {num(z.due_mm)} -> {num(p.threshold)} mm" if p.stretched else "",
           money_left_l=left, normal_dose_l=budget.normal_dose_mm(z) * z.area_m2, joint_l=joint_l,
           affordable=p.affordable, asked=p.asked, days_left=t.money.days_left, due_mm=z.due_mm,
           threshold_mm=p.threshold, spread=str(spread))
    rate = z.kc * settings.budget.et0_normal[t.night.month - 1]
    to_go = z.due_mm - d
    mark = settings.night.join_pct / 100 * z.due_mm
    joins = join and d < z.due_mm and d >= mark - 1e-9
    c.gate("due", d < z.due_mm and not joins, Why.NOT_DUE,
           "deficit >= due (or, on a night another zone opened, >= the join mark: "
           f"{num(settings.night.join_pct)}% of due)",
           f"deficit {num(d)} mm, {num(d / z.due_mm * 100 if z.due_mm else None)}% of the due "
           f"{num(z.due_mm, ' mm')}: joins the night another zone opened (from {num(mark, ' mm')})" if joins else
           f"deficit {num(d)} of {num(z.due_mm, ' mm')}: {num(to_go, ' mm')} to go, "
           f"{_days(to_go / rate if rate else math.inf)} at {num(rate, ' mm')}/day (the month's normal ET x kc)"
           if d < z.due_mm else f"deficit {num(d)} mm reached the due {num(z.due_mm, ' mm')}",
           deficit_mm=d, due_mm=z.due_mm, to_go_mm=max(to_go, 0.0), et_mm_day=rate, join_mm=mark, joins=joins)
    rest = max(0, int(settings.zone_setting(z.key, "rest_nights")))
    ago = (yesterday - mem.last_watered).days + 1 if mem.last_watered else None
    was_cut = mem.cut is not None and mem.cut == mem.last_watered
    resting = ago is not None and 0 < ago <= rest and not was_cut
    c.gate("last_night", resting, Why.WATERED_LAST_NIGHT if ago == 1 else Why.RESTING,
           ("not watered (to a minimum dose) last night" if rest == 1 else
            f"not watered (to a minimum dose) in the last {rest} nights")
           + "; a watering cut short doesn't rest (F-207)" if rest else "no rest nights (rest_nights 0)",
           ("watered last night" if ago == 1 else f"watered {ago} nights ago") + f", rests {rest}"
           if resting else f"watered {mem.last_watered}, but cut short of its need: no rest (F-207)" if was_cut
           and ago is not None and 0 < ago <= rest else f"last watered {mem.last_watered or 'never (that it knows)'}",
           last_watered=mem.last_watered, rest_nights=rest, cut=mem.cut)
    soil = t.soil.get(z.key)
    wet = bool(z.wet_mark) and soil is not None and soil >= z.wet_mark
    c.gate("soil", wet, Why.SOIL_WET, "soil moisture under the wet mark (no sensor or mark: passes)",
           "no soil mark set" if not z.wet_mark else "no soil reading" if soil is None else
           f"soil {num(soil)} % {'at or over' if wet else 'under'} the wet mark {num(z.wet_mark)} %",
           soil=soil, wet_mark=z.wet_mark)
    f, w = t.forecast_rain_mm, settings.waits
    held = mem.forecast_holds >= w.forecast_max_holds
    rain = f is not None and f >= w.forecast_skip_mm and f >= d / 2
    c.gate("rain_forecast", rain and not held, Why.RAIN_FORECAST,
           "hold if forecast >= skip mark and >= half the deficit, at most max_holds nights in a row",
           ("forecast unavailable (the weather service didn't answer): no hold" if t.forecast_failed else
            "no forecast") if f is None else
           f"forecast {num(f, ' mm')}: " + ("under the skip mark " + num(w.forecast_skip_mm, " mm")
                                             if f < w.forecast_skip_mm else
                                             f"under half the deficit ({num(d / 2, ' mm')})" if f < d / 2 else
                                             f"enough, but already held {mem.forecast_holds} nights" if held else
                                             "enough to wait for it"),
           forecast_mm=f, skip_mm=w.forecast_skip_mm, half_deficit_mm=d / 2,
           holds=mem.forecast_holds, max_holds=w.forecast_max_holds)
    dose = min(z.dose_max_mm, max(z.dose_min_mm, d))
    litres = dose * z.area_m2
    c.info("dose", f"dose {num(dose, ' mm')}" + (f" (deficit {num(d)} clamped to {num(z.dose_min_mm)}-"
                                                  f"{num(z.dose_max_mm, ' mm')})" if dose != d else "")
           + f" = {num(litres, ' L')} on {num(z.area_m2, ' m2')}",
           "deficit clamped to [dose_min, dose_max]", f"dose {num(dose)} mm" if dose != d else "",
           deficit_mm=d, dose_min_mm=z.dose_min_mm, dose_max_mm=z.dose_max_mm, area_m2=z.area_m2, litres_l=litres)
    min_l = z.dose_min_mm * z.area_m2
    broke = (pacing and math.isinf(p.threshold)) or left < min_l
    c.gate("money", False if yolo else broke, Why.NO_BUDGET, "the pool pays this zone a minimum dose",
           "care No limit: no money check" if yolo else
           f"{num(left, ' L')} left in the pool {'is under' if broke else 'covers'} a minimum dose of "
           f"{num(min_l, ' L')}", money_left_l=left, min_dose_l=min_l)
    spaced = not yolo and pacing and d < p.threshold
    c.gate("spacing", spaced, Why.SPACED_OUT, "deficit >= the paced due mark",
           "care No limit: no pacing" if yolo else f"budget.spread is {spread}: no pacing" if not pacing else
           f"deficit {num(d)} {'under' if spaced else 'reached'} the paced mark {num(p.threshold, ' mm')}",
           deficit_mm=d, threshold_mm=p.threshold)
    sized_by = "money" if not yolo and left < litres else "dose_max" if d > z.dose_max_mm else "deficit"
    trimmed = litres if yolo else min(litres, left)
    c.info("size", f"{num(trimmed, ' L')}, set by {sized_by}"
           + (" (cut to the money left)" if sized_by == "money" else ""),
           "litres = dose x area, at most the money left",
           f"cut to {trimmed:.0f} L by money" if sized_by == "money" else "", sized_by=sized_by, litres_l=trimmed)
    flow = usable(t.flows.get(z.key))
    c.gate("flow", flow is None, Why.NO_FLOW, "a flow is known (learned from the meter, else the estimate)",
           "no flow known" if flow is None else
           f"about {num(flow.lpm, ' L/min')}" if flow.estimated else f"{num(flow.lpm, ' L/min')} (measured)",
           flow_lpm=flow and flow.lpm, source=flow and ("estimate" if flow.estimated else "meter"))
    _if_watered(c, settings, t, trimmed, flow)
    why = c.decided or Why.WATER
    base = dict(deficit=d, threshold=p.threshold, left_l=left, pace=p, due_mm=z.due_mm, trace=c.steps(),
                joined=joins, estimated=flow is None or flow.estimated, left_estimated=t.money.estimated)
    if why in (Why.PAUSED, Why.SKIPPED, Why.RAIN_UNKNOWN):
        return Verdict(z.key, why, d, trace=base["trace"])
    if why in (Why.NOT_DUE, Why.WATERED_LAST_NIGHT, Why.RESTING, Why.SOIL_WET, Why.RAIN_FORECAST):
        return Verdict(z.key, why, **base)
    if why in (Why.NO_BUDGET, Why.SPACED_OUT):
        return Verdict(z.key, why, dose_mm=dose, litres=litres, **base)
    if why is Why.NO_FLOW:
        return Verdict(z.key, why, dose_mm=dose, litres=trimmed, **base)
    return Verdict(z.key, why, dose_mm=dose, litres=round(trimmed), sized_by=sized_by, **base)


def _forced(settings: Settings, z: Zone, d: float | None, t: Tonight, left: float, yolo: bool) -> Verdict:
    """A forced night's zone (F-233, D-55, D-56). The holds stay; rest nights, the soil's wet mark, the rain
    forecast (and, in the night, measured rain and wind) and the money are skipped. Force waters a zone at
    or over its minimum dose, Force full one short by any amount, or the amount given; each at most its
    maximum dose for the night, less what it already had that night. Past the zone's money is extra."""
    f = t.force
    amount = f.amount_mm is not None
    c = Checks()
    _holds(c, z, d, t, amount=amount)
    c.info("force", f"{f.name}: rest nights, rain, wind, the soil's wet mark and the money don't hold it; "
           "the pause, 'skip tonight', rain totals unknown, the tank, a known flow and the safety limits do",
           "a forced night (F-233)", kind=str(f.kind), amount_mm=f.amount_mm)
    if d is None and not amount:
        for name in ("short", "dose", "size", "flow", "if_watered"):
            c.gate(name, None, None, "", "needs the deficit, which is unknown")
        return Verdict(z.key, c.decided, trace=c.steps())
    done = t.done_mm.get(z.key, 0.0)
    cap = max(z.dose_max_mm - done, 0.0)
    want = f.amount_mm if amount else d
    dose = min(cap, max(want, 0.0))
    if f.kind is Kind.FORCE:
        short = d < z.dose_min_mm
        c.gate("short", short or dose < z.dose_min_mm, Why.UNDER_MINIMUM if short or done < z.dose_max_mm
               else Why.NIGHT_MAX, "Force: at or over the minimum dose (after what the zone already had tonight)",
               f"deficit {num(d)} mm, minimum {num(z.dose_min_mm, ' mm')}" + (
                   f", {num(done, ' mm')} already tonight" if done else ""),
               deficit_mm=d, dose_min_mm=z.dose_min_mm, done_mm=done)
    else:
        c.gate("short", want <= 0 or cap <= 0, Why.NOTHING_SHORT if want <= 0 else Why.NIGHT_MAX,
               "Force full: short by any amount, under the night's maximum dose",
               (f"amount {num(want, ' mm')}" if amount else f"deficit {num(d, ' mm')}")
               + (f", {num(done, ' mm')} already tonight" if done else ""), want_mm=want, done_mm=done)
    litres = dose * z.area_m2
    c.info("dose", f"dose {num(dose, ' mm')}" + (f" (capped at {num(cap, ' mm')})" if dose < want else "")
           + f" = {num(litres, ' L')} on {num(z.area_m2, ' m2')}",
           "the deficit (or the amount), at most the zone's maximum dose for the night",
           deficit_mm=d, dose_max_mm=z.dose_max_mm, done_mm=done, litres_l=litres)
    budget_l = litres if yolo else max(min(litres, left), 0.0)
    extra = litres - budget_l
    c.info("size", f"{num(litres, ' L')}: {num(budget_l, ' L')} from the month's money"
           + (f", {num(extra, ' L')} past it, booked as extra" if extra > 0.5 else ""),
           "a forced night runs past the budget: the month's money first, the rest extra (D-49)",
           money_left_l=left, budget_l=budget_l, extra_l=extra)
    flow = usable(t.flows.get(z.key))
    c.gate("flow", flow is None, Why.NO_FLOW, "a flow is known (learned from the meter, else the estimate)",
           "no flow known" if flow is None else
           f"about {num(flow.lpm, ' L/min')}" if flow.estimated else f"{num(flow.lpm, ' L/min')} (measured)",
           flow_lpm=flow and flow.lpm, source=flow and ("estimate" if flow.estimated else "meter"))
    _if_watered(c, settings, t, litres, flow)
    why = c.decided or Why.WATER
    base = dict(deficit=d, threshold=z.dose_min_mm, left_l=left, due_mm=z.due_mm, trace=c.steps(),
                estimated=flow is None or flow.estimated, left_estimated=t.money.estimated)
    if why in (Why.PAUSED, Why.SKIPPED, Why.RAIN_UNKNOWN, Why.NO_DEFICIT):
        return Verdict(z.key, why, d, trace=base["trace"])
    if why is not Why.WATER:
        return Verdict(z.key, why, dose_mm=dose, litres=litres, **base)
    return Verdict(z.key, why, dose_mm=dose, litres=round(litres),
                   sized_by="dose_max" if dose < want else "deficit",
                   extra_l=round(litres) - min(round(litres), budget_l), **base)


def _days(n: float) -> str:
    return "under a day" if n < 1 else f"about {num(n)} days"


def _if_watered(c: Checks, settings: Settings, t: Tonight, litres: float, flow: Flow | None) -> None:
    """What a watering tonight would be, calm and the tank allowing: its passes as the night sizes
    them, the night they take with the pause after each, what it delivers and costs."""
    m = t.money

    def cost(litres: float) -> float | None:
        return tariff.added(m.house_m3, m.irrigation_m3, litres, settings.tariff)

    if flow is None:
        c.info("if_watered", f"{num(litres, ' L')}, about ${num(cost(litres))}; passes unknown without a flow",
               litres_l=litres, cost=cost(litres))
        return
    w = settings.waits
    passes = [r.minutes for b in blocks.lay([("zone", litres, flow.lpm)], w.block_max_min, w.run_min) for r in b]
    got = sum(passes) * flow.lpm
    span = sum(passes) + sum(w.pause_after(p)[0] for p in passes[:-1])
    dropped = litres - got
    c.info("if_watered", f"{num(got, ' L')} in {len(passes)} passes ({' + '.join(f'{p:g}' for p in passes)} min), "
           f"about {num(span, ' min')} of night with the pauses, about ${num(cost(got))}"
           + (f"; the last {num(dropped, ' L')} is under a {num(w.run_min)}-min pass and is dropped" if dropped > 0.5
              else "") + " (calm and the tank allowing: the night decides those per pass)",
           "passes as the night sizes them, this zone alone (blocks.lay: up to the longest pass, a "
           "remainder under the shortest pass dropped); the long wait after each",
           litres_l=got, dropped_l=dropped, passes=len(passes), pass_min=passes, night_min=span, cost=cost(got))


def inputs(settings: Settings, t: Tonight, verdicts: dict[str, Verdict]) -> tuple[Step, ...]:
    """The night-level picture before any zone: what the engine aims for, tonight's limit from the budget
    (F-200), how the night is split between the zones (F-201), and the weather."""
    m, b = t.money, settings.budget
    left_money = 0.0 if m.yolo else m.left
    zones = settings.zones
    objectives = step(
        "objectives", "info", "keep each zone's deficit under its due mark, in doses of dose_min-dose_max, "
        "inside the month's ceiling less the margin and the 12-month cap",
        text="care No limit: water what the zones need, no money limit" if m.yolo else (
            f"keep each zone under its due mark ({', '.join(f'{z.name} {num(z.due_mm)} mm' for z in zones)}) "
            f"with doses of {', '.join(f'{num(z.dose_min_mm)}-{num(z.dose_max_mm)}' for z in zones)} mm; "
            f"spend at most ${num(m.cap)} this month (ceiling ${num(m.ceiling)} less {num(b.margin * 100)}% "
            f"margin{', held down by the 12-month cap' if m.limited_by == '12_months' else ''}): "
            f"${num(m.spent)} spent, ${num(left_money)} = {num(m.allowance_l, ' L')} left, {m.days_left} days "
            f"to go; 12 months ${num(m.spent_12)} of ${num(b.year)}; care {render(Message(f'care.{t.care}'))}"),
        care=t.care, month=m.start, days_left=m.days_left, ceiling=m.ceiling, margin=b.margin, cap=m.cap,
        limited_by=m.limited_by, spent=m.spent, left_money=left_money, allowance_l=m.allowance_l,
        year=b.year, spent_12=m.spent_12, house_m3=m.house_m3, estimated=m.estimated,
        zones={z.key: {"due_mm": z.due_mm, "dose_min_mm": z.dose_min_mm, "dose_max_mm": z.dose_max_mm,
                       "area_m2": z.area_m2, "kc": z.kc, "weight": z.weight} for z in zones})
    night = next((v.night for v in verdicts.values() if v.night is not None), None)
    if night is None:                               # verdicts made without the split (a test's hand-made ones)
        lim = night_limit(settings, t)
        money_l = math.inf if t.force is not None or t.care is Care.YOLO else max(m.allowance_l, 0.0)
        night = NightSplit(lim, min(lim.limit_l, money_l, settings.night_max_l), "", settings.night_max_l, money_l)
    limit_step = _limit_step(night)
    allot_step = _allot_step(settings, night, verdicts)
    weather = step("weather", "info", "forecast rain: probability-weighted, next 48 h", text=(
        f"rain totals {'known' if t.rain_known else 'unknown'}{_rain_from(t)}; "
        f"forecast {num(t.forecast_rain_mm, ' mm')} in 48 h" + ("; an extreme day" if t.extreme else "")),
        rain_known=t.rain_known, rain_source=t.rain_source, rain_record_short=t.rain_record_short,
        forecast_mm=t.forecast_rain_mm, extreme=t.extreme,
        deficits_mm=t.deficits, soil=t.soil)
    if not t.fallbacks:
        return objectives, limit_step, allot_step, weather
    fallback = step("fallback", "info", "an input that can't be read uses its fallback (F-224)",
                    text="; ".join(f"{k}: {v}" for k, v in t.fallbacks.items()), **t.fallbacks)
    return objectives, limit_step, allot_step, weather, fallback


def _litres(lim: limit_mod.Limit, litres: float | None) -> str:
    """Litres, with the minutes beside them at the weighted mean flow (D-58)."""
    if litres is None or math.isinf(litres):
        return "none"
    mins = lim.minutes(litres)
    return num(litres, " L") + (f" (about {num(mins, ' min')})" if mins is not None else "")


def _limit_step(night: NightSplit) -> Step:
    """Trace step `limit` (F-200): tonight's limit, how it was reached, and what bounds the night."""
    lim = night.limit
    off = {"pacing": "budget.spread is pacing: no nightly limit, pacing spreads the waterings",
           "no_brakes": "care No reserve: no nightly limit; the month's and the 12 months' money still apply",
           "yolo": "care No limit: no nightly limit and no money limit",
           "force": "a forced night: no nightly limit (F-233)",
           "unlimited": "the money left pays any amount of water: no nightly limit (F-061)"}
    if lim.off:
        text = off[lim.off]
    else:
        nights = (f"{lim.nights} watering nights left (the calendar's)" if lim.spread == "calendar" else
                  f"{lim.nights} watering nights left: the smaller of {lim.asked} the weather will ask "
                  f"and {num(lim.paid)} the money pays")
        ahead = lim.ahead
        src = {"entity": "an ET0 forecast entity", "hargreaves": "the daily forecast's highs and lows "
               f"(Hargreaves, x {num(ahead.scale)} to the station)"}.get(ahead.source)
        text = (f"even night {_litres(lim, lim.even_l)} = the money left over {nights}; catch-up up to "
                f"{_litres(lim, lim.catch_up_l)}: tonight's limit {_litres(lim, lim.limit_l)}"
                + (f"; evaporation ahead from {src}, {len(ahead.et0_mm)} days, then the month's normals"
                   if src and lim.spread == "expected" else ""))
    by = {"budget": "tonight's limit", "money": "the money left", "absolute_max": "the absolute maximum",
          "none": "nothing"}.get(night.room_by, night.room_by)
    text += (f"; the night may use {_litres(lim, night.room_l)}, set by {by}"
             f" (absolute maximum {_litres(lim, night.absolute_l)})")
    if night.reached_max:
        text += "; the absolute maximum was reached: a wrong setting, or a bug"
    return step("limit", "stop" if night.reached_max else "info",
                "even night = money left / watering nights left (budget.spread); + the smaller of x factor and "
                "+ minutes; the night never passes it, the money left or the absolute maximum (F-200, D-58)",
                "absolute_max" if night.reached_max else "", text=text, **night.summary(),
                asked=lim.asked, paid=lim.paid, catch_up_l=lim.catch_up_l, days_left=lim.days_left,
                ahead_source=lim.ahead.source, ahead_days=len(lim.ahead.et0_mm), ahead_scale=lim.ahead.scale)


def _allot_step(settings: Settings, night: NightSplit, verdicts: dict[str, Verdict]) -> Step:
    """Trace step `allot` (F-201): the level and each zone's part."""
    sp, lim = night.split, night.limit
    if sp is None:
        return step("allot", "info", "the zones that water share the night by weighted water-filling on dryness",
                    text="no zone waters tonight", level=None, zones={})
    rows = {}
    for z in settings.zones:
        if (g := sp.given.get(z.key)) is None:
            continue
        v = verdicts[z.key]
        rows[z.key] = {"weight": z.weight, "litres_l": round(g.litres, 1),
                       "minutes": g.minutes if g.minutes is not None else _r(lim.minutes(g.litres), 1),
                       "mm": round(g.mm, 2), "left_mm": round(g.left_mm, 2), "bound": g.bound} | (
                           {"joined": True} if v.joined else {})
    parts = "; ".join(f"{settings.zone(k).name} {num(r['litres_l'], ' L')} ({r['bound']})"
                      + (", joined" if r.get("joined") else "") for k, r in rows.items())
    if sp.enough:
        text = f"enough for everyone, each gets its need: {parts}"
    else:
        text = (f"short night: {_litres(lim, night.room_l)} shared at level {num(sp.level)}"
                + (" (every part was under its minimum dose: each at least one shortest pass)" if sp.thin else "")
                + f": {parts}" + (f"; dropped: {', '.join(sp.dropped)}" if sp.dropped else ""))
    return step("allot", "info", "the zones that water share the night by weighted water-filling on dryness: "
                "each ends level / weight dry; a part under its minimum dose drops out (F-201, D-58)",
                text=text, level=sp.level, enough=sp.enough, thin=sp.thin, room_l=night.room_l,
                dropped=list(sp.dropped), zones=rows)


def _rain_from(t: Tonight) -> str:
    if t.rain_source == "forecast":
        return " (from the forecast" + (", its record shorter than a day)" if t.rain_record_short else ")")
    return " (no rain source)" if t.rain_source is None else ""


def remember_watered(memory: dict[str, ZoneMemory], zone: str, night: dt.date) -> dict[str, ZoneMemory]:
    return {**memory, zone: dataclasses.replace(memory.get(zone, ZoneMemory()), last_watered=night)}
