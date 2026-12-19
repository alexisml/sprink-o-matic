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

from . import blocks, budget, tariff
from .budget import Money, Pace
from .force import Force, Kind
from .messages import Message, mm, suffix_estimated
from .model import Care, Settings, Zone, per_m2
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


# What held a zone back tonight, one word for the dashboard and comparisons.
# A watering says what set its size in Verdict.sized_by.
LIMITS: dict[Why, str] = {
    Why.WATER: "deficit", Why.NOT_DUE: "deficit", Why.NO_DEFICIT: "deficit",
    Why.NO_BUDGET: "money", Why.SPACED_OUT: "money",
    Why.RAIN_FORECAST: "rain", Why.RAIN_UNKNOWN: "rain", Why.SOIL_WET: "rain",
    Why.WATERED_LAST_NIGHT: "spacing", Why.RESTING: "spacing",
    Why.PAUSED: "user", Why.SKIPPED: "user", Why.NO_FLOW: "flow",
    Why.UNDER_MINIMUM: "deficit", Why.NOTHING_SHORT: "deficit", Why.NIGHT_MAX: "dose_max",
}


@dataclass(frozen=True)
class ZoneMemory:
    last_watered: dt.date | None = None    # night (date of the window's start)
    forecast_holds: int = 0                # nights in a row held for forecast rain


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
    force: Force | None = None             # a forced night (F-233): decided by the force rules
    done_mm: dict[str, float] = field(default_factory=dict)   # forced: what each zone already had that night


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
    estimated: bool = False                # the flow behind these litres is an estimate
    due_mm: float | None = None
    sized_by: str = ""                     # a watering: 'deficit', 'dose_max' or 'money'
    trace: tuple[Step, ...] = ()           # the checks that reached this verdict, in order
    extra_l: float = 0.0                   # forced: the litres past the zone's money, booked as extra (D-49)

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
                 "estimated": suffix_estimated(self.estimated)}
        elif self.why is Why.NOT_DUE:
            p = {"deficit": mm(self.deficit), "due": mm(self.due_mm)}
        elif self.why is Why.NO_BUDGET:
            p = {"left": f"{self.left_l:.0f}", "litres": f"{self.litres:.0f}"}
        elif self.why is Why.SPACED_OUT:
            p = {"deficit": mm(self.deficit), "threshold": mm(self.threshold)}
        elif self.why is Why.NO_FLOW:
            p = {"litres": f"{self.litres:.0f}"}
        elif self.why is Why.UNDER_MINIMUM:
            p = {"deficit": mm(self.deficit), "minimum": mm(self.threshold)}
        return Message(f"why.{self.why}", p)



@dataclass(frozen=True)
class Advice:
    """'At 80/20 the budget doesn't reach for zone A: pause zone B?'"""

    zone: str           # the one that runs short
    pause: tuple[str, ...]
    freed_l: float


def decide(settings: Settings, t: Tonight, memory: dict[str, ZoneMemory]
           ) -> tuple[dict[str, Verdict], dict[str, ZoneMemory], Advice | None]:
    yolo = t.care is Care.YOLO
    allowance = t.money.allowance_l
    verdicts: dict[str, Verdict] = {}
    new_memory = dict(memory)
    yesterday = t.night - dt.timedelta(days=1)
    for z in settings.zones:
        mem = memory.get(z.key, ZoneMemory())
        d = t.deficits.get(z.key)
        left = min(t.money.zone_left_l.get(z.key, 0.0), allowance)
        v = (_forced(settings, z, d, t, left, yolo) if t.force is not None
             else _zone(settings, z, d, t, mem, yesterday, left, yolo))
        if v.owes and not yolo:
            allowance -= v.budget_l
        verdicts[z.key] = v
        holds = mem.forecast_holds + 1 if v.why is Why.RAIN_FORECAST else 0
        new_memory[z.key] = dataclasses.replace(mem, forecast_holds=holds)
    return verdicts, new_memory, _advice(settings, t, verdicts)


def _zone(settings: Settings, z: Zone, d: float | None, t: Tonight, mem: ZoneMemory,
          yesterday: dt.date, left: float, yolo: bool) -> Verdict:
    """Every check is evaluated (pure); the first that stops is the verdict."""
    c = Checks()
    known = d is not None
    _holds(c, z, d, t)
    if not known:
        for name in ("pace", "due", "last_night", "soil", "rain_forecast", "dose", "money", "spacing", "size",
                     "flow", "if_watered"):
            c.gate(name, None, None, "", "needs the deficit, which is unknown")
        return Verdict(z.key, c.decided, trace=c.steps())
    return _normal(c, settings, z, d, t, mem, yesterday, left, yolo)


def _holds(c: Checks, z: Zone, d: float | None, t: Tonight, *, amount: bool = False) -> None:
    """What holds a zone back, forced or not: the pause, 'skip tonight', the deficit known, the rain totals
    known. A forced amount (F-233) is the user's own figure: it needs neither the deficit nor the rain."""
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
    override = t.extreme and z.watch_extreme
    c.gate("rain_known", not t.rain_known and not override, Why.RAIN_UNKNOWN,
           "rain totals are known (an extreme day on a watched zone goes on without)",
           "rain totals known" if t.rain_known else
           "rain totals unknown, but an extreme day on a watched zone" if override else "rain totals unknown",
           rain_known=t.rain_known, extreme=t.extreme, watch_extreme=z.watch_extreme)


def _normal(c: Checks, settings: Settings, z: Zone, d: float, t: Tonight, mem: ZoneMemory,
            yesterday: dt.date, left: float, yolo: bool) -> Verdict:
    """A night's own checks, once the holds have passed (or not: all are evaluated, for the trace)."""
    p = budget.pace(z, d, b=settings.budget, care=t.care, month=t.night.month, days_left=t.money.days_left,
                    rest_nights=max(0, int(settings.zone_setting(z.key, "rest_nights"))),
                    left_l=left, forecast_rain_mm=t.forecast_rain_mm or 0.0)
    c.info("pace", f"the money left pays {num(p.affordable)} of the {p.asked} waterings the month asks"
           + (f"; due mark raised {num(z.due_mm)} -> {num(p.threshold)} mm" if p.stretched else "; due mark stays"),
           "if the money pays fewer waterings than the month asks, raise tonight's due mark (to the floor)",
           f"due mark {num(z.due_mm)} -> {num(p.threshold)} mm" if p.stretched else "",
           money_left_l=left, normal_dose_l=budget.normal_dose_mm(z) * z.area_m2, affordable=p.affordable,
           asked=p.asked, days_left=t.money.days_left, due_mm=z.due_mm, threshold_mm=p.threshold)
    rate = z.kc * settings.budget.et0_normal[t.night.month - 1]
    to_go = z.due_mm - d
    c.gate("due", d < z.due_mm, Why.NOT_DUE, "deficit >= due",
           f"deficit {num(d)} of {num(z.due_mm, ' mm')}: {num(to_go, ' mm')} to go, "
           f"{_days(to_go / rate if rate else math.inf)} at {num(rate, ' mm')}/day (the month's normal ET x kc)"
           if d < z.due_mm else f"deficit {num(d)} mm reached the due {num(z.due_mm, ' mm')}",
           deficit_mm=d, due_mm=z.due_mm, to_go_mm=max(to_go, 0.0), et_mm_day=rate)
    rest = max(0, int(settings.zone_setting(z.key, "rest_nights")))
    ago = (yesterday - mem.last_watered).days + 1 if mem.last_watered else None
    resting = ago is not None and 0 < ago <= rest
    c.gate("last_night", resting, Why.WATERED_LAST_NIGHT if ago == 1 else Why.RESTING,
           ("not watered (to a minimum dose) last night" if rest == 1 else
            f"not watered (to a minimum dose) in the last {rest} nights")
           if rest else "no rest nights (rest_nights 0)",
           ("watered last night" if ago == 1 else f"watered {ago} nights ago") + f", rests {rest}"
           if resting else f"last watered {mem.last_watered or 'never (that it knows)'}",
           last_watered=mem.last_watered, rest_nights=rest)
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
    broke = math.isinf(p.threshold) or left < min_l
    c.gate("money", False if yolo else broke, Why.NO_BUDGET, "the zone's money pays a minimum dose",
           "YOLO: no money check" if yolo else
           f"{num(left, ' L')} left for this zone {'is under' if broke else 'covers'} a minimum dose of "
           f"{num(min_l, ' L')}", money_left_l=left, min_dose_l=min_l)
    spaced = not yolo and d < p.threshold
    c.gate("spacing", spaced, Why.SPACED_OUT, "deficit >= the paced due mark",
           "YOLO: no pacing" if yolo else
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
           f"{num(flow.lpm, ' L/min')} ({'estimate' if flow.estimated else 'measured'})",
           flow_lpm=flow and flow.lpm, source=flow and ("estimate" if flow.estimated else "meter"))
    _if_watered(c, settings, t, trimmed, flow)
    why = c.decided or Why.WATER
    base = dict(deficit=d, threshold=p.threshold, left_l=left, pace=p, due_mm=z.due_mm, trace=c.steps())
    if why in (Why.PAUSED, Why.SKIPPED, Why.RAIN_UNKNOWN):
        return Verdict(z.key, why, d, trace=base["trace"])
    if why in (Why.NOT_DUE, Why.WATERED_LAST_NIGHT, Why.RESTING, Why.SOIL_WET, Why.RAIN_FORECAST):
        return Verdict(z.key, why, **base)
    if why in (Why.NO_BUDGET, Why.SPACED_OUT):
        return Verdict(z.key, why, dose_mm=dose, litres=litres, **base)
    if why is Why.NO_FLOW:
        return Verdict(z.key, why, dose_mm=dose, litres=trimmed, **base)
    return Verdict(z.key, why, dose_mm=dose, litres=round(trimmed), estimated=flow.estimated,
                   sized_by=sized_by, **base)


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
           f"{num(flow.lpm, ' L/min')} ({'estimate' if flow.estimated else 'measured'})",
           flow_lpm=flow and flow.lpm, source=flow and ("estimate" if flow.estimated else "meter"))
    _if_watered(c, settings, t, litres, flow)
    why = c.decided or Why.WATER
    base = dict(deficit=d, threshold=z.dose_min_mm, left_l=left, due_mm=z.due_mm, trace=c.steps())
    if why in (Why.PAUSED, Why.SKIPPED, Why.RAIN_UNKNOWN, Why.NO_DEFICIT):
        return Verdict(z.key, why, d, trace=base["trace"])
    if why is not Why.WATER:
        return Verdict(z.key, why, dose_mm=dose, litres=litres, **base)
    return Verdict(z.key, why, dose_mm=dose, litres=round(litres), estimated=flow.estimated,
                   sized_by="dose_max" if dose < want else "deficit",
                   extra_l=round(litres) - min(round(litres), budget_l), **base)


def _days(n: float) -> str:
    return "under a day" if n < 1 else f"about {num(n)} days"


def _if_watered(c: Checks, settings: Settings, t: Tonight, litres: float, flow: Flow | None) -> None:
    """What a watering tonight would be, calm and the tank allowing: its passes as the night sizes
    them, the night they take with the pause after each, what it delivers and costs."""
    m = t.money

    def cost(litres: float) -> float:
        return tariff.added(m.house_m3, m.irrigation_m3, litres, settings.tariff)

    if flow is None:
        c.info("if_watered", f"{num(litres, ' L')}, ~${num(cost(litres))}; passes unknown without a flow",
               litres_l=litres, cost=cost(litres))
        return
    w = settings.waits
    passes = [r.minutes for b in blocks.lay([("zone", litres, flow.lpm)], w.block_max_min, w.run_min) for r in b]
    got = sum(passes) * flow.lpm
    span = sum(passes) + sum(w.pause_after(p)[0] for p in passes[:-1])
    dropped = litres - got
    c.info("if_watered", f"{num(got, ' L')} in {len(passes)} passes ({' + '.join(f'{p:g}' for p in passes)} min), "
           f"about {num(span, ' min')} of night with the pauses, ~${num(cost(got))}"
           + (f"; the last {num(dropped, ' L')} is under a {num(w.run_min)}-min pass and is dropped" if dropped > 0.5
              else "") + " (calm and the tank allowing: the night decides those per pass)",
           "passes as the night sizes them, this zone alone (blocks.lay: up to the block maximum, a "
           "remainder under a minimum pass dropped); the long wait after each",
           litres_l=got, dropped_l=dropped, passes=len(passes), pass_min=passes, night_min=span, cost=cost(got))


def inputs(settings: Settings, t: Tonight, verdicts: dict[str, Verdict]) -> tuple[Step, ...]:
    """The night-level picture before any zone: what the engine aims for, how the
    month's money is split between zones and how tonight used it, and the weather."""
    m, b = t.money, settings.budget
    left_money = 0.0 if math.isinf(m.cap) else max(m.cap - m.spent, 0.0)
    zones = settings.zones
    objectives = step(
        "objectives", "info", "keep each zone's deficit under its due mark, in doses of dose_min-dose_max, "
        "inside the month's ceiling less the margin and the 12-month cap",
        text="YOLO: water what the zones need, no money limit" if m.yolo else (
            f"keep each zone under its due mark ({', '.join(f'{z.name} {num(z.due_mm)} mm' for z in zones)}) "
            f"with doses of {', '.join(f'{num(z.dose_min_mm)}-{num(z.dose_max_mm)}' for z in zones)} mm; "
            f"spend at most ${num(m.cap)} this month (ceiling ${num(m.ceiling)} less {num(b.margin * 100)}% "
            f"margin{', held down by the 12-month cap' if m.limited_by == '12_months' else ''}): "
            f"${num(m.spent)} spent, ${num(left_money)} = {num(m.allowance_l, ' L')} left, {m.days_left} days "
            f"to go; 12 months ${num(m.spent_12)} of ${num(b.year)}; care {t.care}"),
        care=t.care, month=m.start, days_left=m.days_left, ceiling=m.ceiling, margin=b.margin, cap=m.cap,
        limited_by=m.limited_by, spent=m.spent, left_money=left_money, allowance_l=m.allowance_l,
        year=b.year, spent_12=m.spent_12, house_m3=m.house_m3, estimated=m.estimated,
        zones={z.key: {"due_mm": z.due_mm, "dose_min_mm": z.dose_min_mm, "dose_max_mm": z.dose_max_mm,
                       "area_m2": z.area_m2, "kc": z.kc} for z in zones})
    rows, parts = {}, []
    for z in zones:
        flow, share, got = usable(t.flows.get(z.key)), m.shares.get(z.key, 0.0), m.zone_left_l.get(z.key, 0.0)
        dose_l = budget.normal_dose_mm(z) * z.area_m2
        rows[z.key] = {"share": share, "set": z.share_extreme if t.extreme and z.share_extreme is not None
                       else z.share, "left_l": got, "left_mm": per_m2(got, z.area_m2),
                       "left_min": flow and got / flow.lpm, "waterings": got / dose_l if dose_l > 0 else None}
        parts.append(f"{z.name} {num(share * 100)}%" + (" (paused)" if z.key in t.paused else "")
                     + f" -> {num(got, ' L')} = {num(per_m2(got, z.area_m2), ' mm')}"
                     + (f" = {num(got / flow.lpm, ' min')}" if flow else "")
                     + f", ~{num(got / dose_l if dose_l > 0 else None)} waterings")
    last_week = m.days_left <= budget.LAST_WEEK_DAYS
    distribution = step(
        "distribution", "info", "the month's litres split by share (extreme shares on an extreme day; a paused "
        "zone's share goes to the others); in the last 7 days the first zone may use what the others left",
        text="YOLO: no split" if m.yolo else "; ".join(parts) + (
            ". Last week: the first zone may also use what the others left" if last_week else
            ". A share a zone doesn't use tonight stays its own for later nights"),
        extreme=t.extreme, last_week=last_week, zones=rows)
    took, allowance, used = {}, m.allowance_l, []
    for z in zones:
        if (v := verdicts.get(z.key)) is None:
            continue
        take = v.litres if v.owes else 0.0
        took[z.key] = {"took_l": take, "could_l": min(m.zone_left_l.get(z.key, 0.0), allowance), "why": v.why}
        used.append(f"{z.name} takes {num(take, ' L')}" if take else f"{z.name} takes nothing ({v.why})")
        if v.owes and not m.yolo:
            allowance -= take
    split = step("split", "info", "each zone may use its share, at most what is left of the month's litres "
                 "after the zones before it tonight", text="; ".join(used) + (
                     "" if m.yolo else f"; {num(allowance, ' L')} of the month's litres stay for later nights"),
                 zones=took, after_l=allowance)
    weather = step("weather", "info", "forecast rain: probability-weighted, next 48 h", text=(
        f"rain totals {'known' if t.rain_known else 'unknown'}{_rain_from(t)}; "
        f"forecast {num(t.forecast_rain_mm, ' mm')} in 48 h" + ("; an extreme day" if t.extreme else "")),
        rain_known=t.rain_known, rain_source=t.rain_source, rain_record_short=t.rain_record_short,
        forecast_mm=t.forecast_rain_mm, extreme=t.extreme,
        deficits_mm=t.deficits, soil=t.soil)
    if not t.fallbacks:
        return objectives, distribution, split, weather
    fallback = step("fallback", "info", "an input that can't be read uses its fallback (F-224)",
                    text="; ".join(f"{k}: {v}" for k, v in t.fallbacks.items()), **t.fallbacks)
    return objectives, distribution, split, weather, fallback


def _rain_from(t: Tonight) -> str:
    if t.rain_source == "forecast":
        return " (from the forecast" + (", its record shorter than a day)" if t.rain_record_short else ")")
    return " (no rain source)" if t.rain_source is None else ""


def _advice(settings: Settings, t: Tonight, verdicts: dict[str, Verdict]) -> Advice | None:
    """Only advice: the system never pauses a zone itself."""
    if not t.extreme or t.care is Care.YOLO:
        return None
    for z in settings.zones:
        p = verdicts[z.key].pace
        if z.watch_extreme and p and p.affordable < p.asked:
            others = tuple(o.key for o in settings.zones if o.key != z.key and o.key not in t.paused)
            if others:
                return Advice(z.key, others, sum(t.money.zone_left_l.get(o, 0.0) for o in others))
    return None


def remember_watered(memory: dict[str, ZoneMemory], zone: str, night: dt.date) -> dict[str, ZoneMemory]:
    return {**memory, zone: dataclasses.replace(memory.get(zone, ZoneMemory()), last_watered=night)}
