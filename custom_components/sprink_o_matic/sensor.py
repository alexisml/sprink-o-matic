"""What it is doing, the water need, the money, the water used, the tank."""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfLength, UnitOfVolume
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from . import simulate
from .core import budget, rain, report, tariff, water
from .core import force as force_mod
from .core import need as need_mod
from .core import state as S
from .core import tank as tank_mod
from .core.messages import Join, Message, Past, cents
from .core.model import Mode
from .core.night import Phase, under_way
from .entity import SprinkEntity
from .runtime import Runtime

MAX_STATE = 255


@dataclass(frozen=True)
class Spec:
    value: Callable[[Runtime, str | None], Any]
    attrs: Callable[[Runtime, str | None], dict] = lambda rt, z: {}
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None
    options: list[str] | None = None
    per_zone: bool = False
    precision: int | None = None


def _plan(rt: Runtime) -> S.Plan | None:
    """The plan, while it is for a night that hasn't begun."""
    return S.shown_plan(rt.state)


def _tonight(rt: Runtime, _z) -> str | None:
    if p := _plan(rt):
        return rt.text(report.plan(rt.settings, p, off=rt.state.mode is Mode.OFF))[:MAX_STATE]
    n = rt.state.night
    if not n.reasons:
        return None
    zones = tuple(Message("verdict", {"zone": z.name, "why": n.reasons[z.key]})
                  for z in rt.settings.zones if z.key in n.reasons)
    says = Join(zones, "joiner")
    return rt.text(says if under_way(n) else Past(says))[:MAX_STATE]


def _window_attr(rt: Runtime) -> dict:
    """The window of tonight or the next night (F-220): its edges, local, and what set each."""
    return {"window": report.window(rt.shown_window(), rt.tz)}


def _window_edge(which: str) -> Callable[[Runtime, str | None], dt.datetime | None]:
    def value(rt: Runtime, _z) -> dt.datetime | None:
        w = rt.shown_window()
        return None if w.problem else getattr(w, which)
    return value


def _window_edge_attrs(rt: Runtime, _z) -> dict:
    w = rt.shown_window()
    return {"night": w.night.isoformat(), "set_by": {"start": w.start_by, "end": w.end_by},
            "problem": w.problem.value if w.problem else None}


def _last_night(rt: Runtime, _z) -> str | None:
    return rt.text(report.last_night(rt.settings, rt.state.nights[-1]))[:MAX_STATE] if rt.state.nights else None


def _summary_attrs(rt: Runtime, _z) -> dict:
    """While it shows a plan: as of when, its cost, and the same per-zone rows as last night.
    Either way `trace`: how the plan (or tonight's decision, as the night goes) was reached."""
    w = rt.settings.waits
    pause = {"soak_min": w.soak_min, "soak_factor": w.soak_factor}      # the pause after each block
    if not (p := _plan(rt)):
        n = rt.state.night
        last = {"night": n.night.isoformat(), "trace": n.trace.compact()} if n.night else {}
        return {"plan": False, **pause} | last | _window_attr(rt) | _limit_attrs(rt) | _gone_attr(rt) \
            | _need_attr(rt)
    return _window_attr(rt) | _limit_attrs(rt) | _gone_attr(rt) | _need_attr(rt) | {
        "plan": True, **pause, "as_of": p.at.isoformat(timespec="minutes"), "night": p.summary.night.isoformat(),
            "cost": cents(p.cost), "assumes": "calm, the tank as reckoned now",
            "zones": report.zone_rows(rt.settings, p.summary), "trace": p.summary.trace.compact()}


def _gone_attr(rt: Runtime) -> dict:
    """F-230: when this billing month's money was first seen gone (a window's start), else None."""
    g = rt.state.gone
    gone = g.sent and g.at is not None and g.month == rt.money().start
    return {"budget_gone_at": g.at.isoformat(timespec="minutes") if gone else None}


def _need_attr(rt: Runtime) -> dict:
    """F-228: the plain statement of what the budget covers, None while it isn't known; and what cuts it (D-64)."""
    said, why = (f(rt.settings, rt.need) if rt.need else None for f in (need_mod.statement, need_mod.hint))
    return {"need": rt.text(said) if said else None, "need_limit": _need_limit(rt),
            "need_hint": rt.text(why) if why else None}


def _need_limit(rt: Runtime) -> str | None:
    """The key of what cuts the month's coverage most (need.LIMITS)."""
    return next(iter(rt.need.limited_by), None) if rt.need else None


def _coverage(rt: Runtime, _z) -> int | None:
    return rt.need.projected.pct if rt.need and rt.need.projected else None


def _coverage_attrs(rt: Runtime, _z) -> dict:
    """F-228: the three horizons; what cuts the month's coverage, the most first; how sure it is."""
    if (n := rt.need) is None:
        return {}
    return {"month_so_far": need_mod.rows(n.so_far), "month_projected": need_mod.rows(n.projected),
            "normal_year": need_mod.rows(n.year) | {"upper_bound": n.upper_bound},
            "as_of": n.as_of.isoformat(timespec="minutes"), "since": n.since.isoformat() if n.since else None,
            "estimated": n.estimated, "limited_by": list(n.limited_by), "hint": _need_attr(rt)["need_hint"],
            "problem": n.problem, "missing_hours": n.missing_hours, "on_paper": n.on_paper,
            "tank_left_out": n.tank_left_out,
            "model_only": bool(rt.probes.zones)}


def _ceiling(which: str) -> Callable[[Runtime, str | None], float | None]:
    return lambda rt, _z: getattr(rt.need, which).season(rt.need.summer) if rt.need else None


def _ceiling_attrs(which: str) -> Callable[[Runtime, str | None], dict]:
    """The full or the good budget's ceilings, and the budget as set, side by side."""
    def attrs(rt: Runtime, _z) -> dict:
        if rt.need is None:
            return {}
        c, b = getattr(rt.need, which), rt.settings.budget
        return {"summer": c.summer, "winter": c.winter, "year": c.year, "budget_summer": b.summer,
                "budget_winter": b.winter, "budget_year": b.year, "upper_bound": rt.need.upper_bound,
                "as_of": rt.need.as_of.isoformat(timespec="minutes")} | (
                    {"good_pct": b.good_pct} if which == "good" else {})
    return attrs


def _last_night_attrs(rt: Runtime, _z) -> dict:
    """The last night in numbers, per zone (minutes, litres, mm, passes, start,
    end, why, what limited it). Its history is the recorder's."""
    if not rt.state.nights:
        return {}
    s = rt.state.nights[-1]
    return {"night": s.night.isoformat(), "dry_run": s.dry_run, "estimated": s.estimated, "stopped": s.stopped,
            "waits_min": dict(s.waits_min), "tank_fallback": s.tank_fallback,
            "tank_ignored": s.tank_ignored,
            "zones": report.zone_rows(rt.settings, s), "trace": s.trace.compact()}


def _money_attrs(rt: Runtime, _z) -> dict:
    m = rt.money()
    return {"month_start": m.start.isoformat(), "ceiling": m.ceiling, "cap": None if m.yolo else round(m.cap, 2),
            "limited_by": m.limited_by, "irrigation_m3": round(m.irrigation_m3, 3),
            "house_m3": m.house_m3, "outside_m3": round(m.outside_m3, 3), "estimated": m.estimated}


def _left(rt: Runtime, _z) -> float | None:
    return cents(rt.money().left)


def _left_attrs(rt: Runtime, _z) -> dict:
    """The one pool (F-202), in litres, and tonight's limit from it (F-200): litres with minutes beside them."""
    m = rt.money()
    return {"litres": None if m.unlimited else round(m.allowance_l), "unlimited": m.unlimited, "yolo": m.yolo,
            "estimated": m.estimated,
            "spread": str(rt.settings.budget.spread), "night_max_l": round(rt.settings.night_max_l)} | _limit_attrs(rt)


def _limit_attrs(rt: Runtime) -> dict:
    """Tonight's limit as the plan (else the night under way, else the last night) worked it out."""
    p = _plan(rt)
    lim = p.summary.limit if p else rt.state.night.limit
    return {f"night_{k}": v for k, v in lim.items() if k in ("limit_l", "limit_min", "limit_off", "even_l", "even_min",
                                                              "nights", "room_l", "room_min", "room_by")}


def _tank(rt: Runtime, _z) -> float:
    return round(tank_mod.level_l(rt.state.tank, dt_util.now(rt.tz), rt.settings.tank))


def _tank_attrs(rt: Runtime, _z) -> dict:
    t, now, s = rt.state.tank, dt_util.now(rt.tz), rt.settings.tank
    return {"available": round(tank_mod.available_l(t, now, s)), "reserve": s.reserve_l,
            "full_at": t.full_at.isoformat() if t.full_at else None, "filling": t.filling,
            "assumed_refill": s.fill_lpm is not None
            and t.source not in (tank_mod.Source.LEVEL, tank_mod.Source.FLOW)           # not while a sensor counts
            and not tank_mod.held(t),                                                   # nor a silent one's count
            # F-227: what sets the count (level, flow, rate or none), and whether a better way is set but stale
            # or untrusted; the fill rate in use and where it comes from
            "source": t.source.value, "calculated": t.calculated or t.ignored is not None,
            "sensor_ignored_since": t.ignored.since.isoformat() if t.ignored else None,
            **({"fill_lpm": round(t.fill_lpm, 1), "fill_from": "flow"} if t.fill_lpm is not None
               else {"fill_lpm": s.fill_lpm, "fill_from": "rate"} if t.source is tank_mod.Source.RATE
               else {"fill_lpm": None, "fill_from": None})}


def _deficit_attrs(rt: Runtime, z) -> dict:
    zone = rt.settings.zone(z)
    out = {"due_mm": zone.due_mm, "rain_known": rt.state.rain_known, "rain_source": rain.source(rt.entities),
           "filled_hours": len(rt.state.filled_hours), "extreme": rt.state.extreme.on,
           "last_hour": rt.state.last_hour.isoformat() if rt.state.last_hour else None}
    if (d := rt.dryness.get(z)) is not None:                # soil probes (F-221): both values, side by side
        r = lambda x: None if x is None else round(x, 1)     # noqa: E731
        out |= {"model_mm": r(rt.state.deficits.get(z, 0.0)), "probe_mm": r(rt.state.probe_now.get(z)),
                "trust": rt.settings.zone_setting(z, "trust"),
                "trust_used": rt.settings.zone_setting(z, "trust") if z in rt.state.probe_now else 0,
                "probes": [r | {"kind": p.kind.value} for r, p in zip(report.probe_rows(d), d.probes)]}
    return out


def _water_attrs(rt: Runtime, z) -> dict:
    """Whether any of it is estimated, and the zone's flow now: learned from its meter, or the estimate (F-214)."""
    f = water.flow(rt.settings, rt.settings.zone(z), rt.state.learned)
    return {"estimated": any(r.estimated for r in rt.state.runs if r.zone == z and r.real),
            "flow_lpm": f and round(f.lpm, 1), "flow_from": f and f.source.value}


def _force_value(key: str) -> Callable[[Runtime, str | None], Any]:
    def value(rt: Runtime, _z) -> float | None:
        p = rt.force_plans.get(key)
        return None if p is None else report.force_rows(rt.settings, p)["litres"]
    return value


def _force_attrs(key: str) -> Callable[[Runtime, str | None], dict]:
    """A force button's figures (F-233): what pressing it now would water, in all and per zone, the minutes,
    the cost split between the month's money and the extra past it; whether a press would be refused now. Once
    'tonight' is set with an amount, the figures are that amount's."""
    kind, when = next((k, w) for k, w, b in force_mod.BUTTONS if b == key)

    def attrs(rt: Runtime, _z) -> dict:
        out: dict[str, Any] = {"kind": kind.value, "when": when.value, "refused": force_mod.refused(rt.state, when)}
        f = force_mod.mark(rt.state)
        if when is force_mod.When.TONIGHT:
            out["pressed"] = f is not None and f.kind is kind
            out["amount_mm"] = f.amount_mm if out["pressed"] else None
        if (p := rt.force_plans.get(key)) is None:
            return out
        rows = report.force_rows(rt.settings, p)
        rows.pop("litres")                                   # the state
        return out | rows
    return attrs


def _extra(rt: Runtime) -> list[tuple[dt.date, float | None, float]]:
    return budget.extra_months(rt.state.runs, dt_util.now(rt.tz).date(), rt.settings)


def _extra_attrs(rt: Runtime, _z) -> dict:
    months = _extra(rt)
    return {"month_start": months[0][0].isoformat(), "litres": round(months[0][2]),
            "last_12_months": cents(tariff.total(c for _, c, _ in months)),
            "last_12_months_litres": round(sum(v for *_, v in months))}


SPECS: dict[str, Spec] = {
    "phase": Spec(lambda rt, z: rt.state.night.phase.value, lambda rt, z: {"reason": rt.state.night.reason},
                  device_class=SensorDeviceClass.ENUM, options=[p.value for p in Phase]),
    "summary": Spec(_tonight, _summary_attrs),
    "zone_deficit": Spec(lambda rt, z: round(S.used(rt.state, rt.settings, z), 2), _deficit_attrs,
                         unit=UnitOfLength.MILLIMETERS, state_class=SensorStateClass.MEASUREMENT, per_zone=True,
                         precision=1),
    "month_cost": Spec(lambda rt, z: cents(rt.money().spent), _money_attrs,
                       device_class=SensorDeviceClass.MONETARY, precision=0),
    "year_cost": Spec(lambda rt, z: cents(rt.money().spent_12), device_class=SensorDeviceClass.MONETARY,
                      precision=0),
    "budget_left": Spec(_left, _left_attrs, device_class=SensorDeviceClass.MONETARY, precision=0),
    "zone_water": Spec(lambda rt, z: round(rt.state.water_l.get(z, 0.0), 1), _water_attrs,
                       unit=UnitOfVolume.LITERS, device_class=SensorDeviceClass.WATER,
                       state_class=SensorStateClass.TOTAL_INCREASING, per_zone=True, precision=0),
    "tank": Spec(_tank, _tank_attrs, unit=UnitOfVolume.LITERS, device_class=SensorDeviceClass.VOLUME_STORAGE,
                 state_class=SensorStateClass.MEASUREMENT, precision=0),
    "last_night": Spec(_last_night, _last_night_attrs),
    "window_start": Spec(_window_edge("start"), _window_edge_attrs, device_class=SensorDeviceClass.TIMESTAMP),
    "window_end": Spec(_window_edge("end"), _window_edge_attrs, device_class=SensorDeviceClass.TIMESTAMP),
    # D-49, F-233: what forced nights cost past the month's money, this billing month; never in the ceilings
    "extra_cost": Spec(lambda rt, z: cents(_extra(rt)[0][1]), _extra_attrs, device_class=SensorDeviceClass.MONETARY,
                       precision=0),
    # F-228: how much of the need the budget covers, and the budgets that would meet all or a good part of it
    "budget_coverage": Spec(_coverage, _coverage_attrs, unit=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT,
                            precision=0),
    "budget_full": Spec(_ceiling("full"), _ceiling_attrs("full"), device_class=SensorDeviceClass.MONETARY,
                        precision=0),
    "budget_good": Spec(_ceiling("good"), _ceiling_attrs("good"), device_class=SensorDeviceClass.MONETARY,
                        precision=0),
    **{key: Spec(_force_value(key), _force_attrs(key), unit=UnitOfVolume.LITERS, precision=0)
       for *_, key in force_mod.BUTTONS},
}


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities([SprinkSensor(rt, entry.entry_id, key, z.key if spec.per_zone else None)
                        for key, spec in SPECS.items() if key != "tank" or rt.settings.has_tank   # F-227
                        for z in (rt.settings.zones if spec.per_zone else (None,))]
                       + [SimulationSensor(rt, entry.entry_id)])


class SprinkSensor(SprinkEntity, SensorEntity):
    platform_domain = "sensor"
    _unrecorded_attributes = frozenset({"trace"})        # large and only for the debug card

    def __init__(self, runtime: Runtime, entry_id: str, key: str, zone: str | None) -> None:
        super().__init__(runtime, entry_id, key, zone)
        self.spec = SPECS[key]
        self._attr_native_unit_of_measurement = self.spec.unit
        self._attr_device_class = self.spec.device_class
        self._attr_state_class = self.spec.state_class
        self._attr_options = self.spec.options
        self._attr_suggested_display_precision = self.spec.precision
        if self.spec.device_class is SensorDeviceClass.MONETARY:
            self._attr_native_unit_of_measurement = runtime.hass.config.currency

    @property
    def native_value(self):
        return self.spec.value(self.runtime, self.zone)

    @property
    def extra_state_attributes(self) -> dict:
        return self.spec.attrs(self.runtime, self.zone)


class SimulationSensor(SprinkEntity, SensorEntity):
    """The last simulation's cost, with its totals and notes; the day rows stay in the stored report."""

    platform_domain = "sensor"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 0

    def __init__(self, runtime: Runtime, entry_id: str) -> None:
        super().__init__(runtime, entry_id, "simulation")
        self.entry_id = entry_id
        self._attr_native_unit_of_measurement = runtime.hass.config.currency
        self._unrecorded_attributes = frozenset({"notes", "totals", "real", "settings_changed", "request", "gaps"})

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, simulate.signal(self.entry_id),
                                                      self.async_write_ha_state))

    def _report(self):
        return simulate.simulations(self.hass).reports.get(self.entry_id)

    @property
    def native_value(self):
        return cents(r.totals.cost) if (r := self._report()) else None

    @property
    def extra_state_attributes(self) -> dict:
        return simulate.summary(r, self.runtime.table) if (r := self._report()) else {}
