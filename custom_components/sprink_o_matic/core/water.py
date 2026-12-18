"""Where a zone's litres come from: one small interface for every water source.

A zone's flow comes from, in order:
- its own meter (`Zone.meter`): learned from each run, delta / minutes;
- a supply meter for every zone (`Settings.supply_meter`):
  - "pump", after the tank's pump: learned from runs where only that zone
    ran, delta minus the house's baseline over the same minutes;
  - "mains", before the tank: a delta during a run is not the zone's use,
    since the tank's float refills in bursts. Learned instead from whole
    refill cycles (tank.close_cycle) with one zone in them;
- an estimate (`Zone.estimate_lpm`), allowed only when no meter covers the
  zone. Every litre, mm and cost derived from it is flagged as estimated.

A zone with none of these, or with a meter that hasn't learned a flow yet,
has no flow and is never watered. A future pump power meter becomes one
more source here and nothing else changes.
"""
from __future__ import annotations

import enum
import statistics
from dataclasses import dataclass

from .model import Settings, TankSettings, Zone

MIN_RUN_MINUTES = 5.0     # a run shorter than this teaches nothing
MIN_FLOW_LPM = 1.0


class Source(enum.StrEnum):
    ZONE_METER = "zone_meter"
    PUMP_METER = "pump_meter"
    MAINS_METER = "mains_meter"
    ESTIMATE = "estimate"


@dataclass(frozen=True)
class Flow:
    lpm: float
    source: Source

    @property
    def estimated(self) -> bool:
        return self.source is Source.ESTIMATE


Learned = dict[str, tuple[float, ...]]      # zone -> last accepted flow samples, L/min


def source(settings: Settings, zone: Zone) -> Source | None:
    if zone.meter:
        return Source.ZONE_METER
    if settings.supply_meter:
        return Source.PUMP_METER if settings.supply_meter == "pump" else Source.MAINS_METER
    return Source.ESTIMATE if zone.estimate_lpm else None


def usable(f: Flow | None) -> Flow | None:
    """A flow that can water, or None: 0 or less L/min waters nothing (and must never be divided by)."""
    return f if f is not None and f.lpm > 0 else None


def flow(settings: Settings, zone: Zone, learned: Learned) -> Flow | None:
    """The zone's flow now, or None: no source, a meter that hasn't learned yet, or 0 or less."""
    src = source(settings, zone)
    if src is Source.ESTIMATE:
        return usable(Flow(zone.estimate_lpm, src))
    samples = learned.get(zone.key) if src else None
    return usable(Flow(statistics.median(samples), src)) if samples else None


def flows(settings: Settings, learned: Learned) -> dict[str, Flow | None]:
    return {z.key: flow(settings, z, learned) for z in settings.zones}


def litres(minutes: float, f: Flow | None) -> float | None:
    """Litres of a run; None when the flow is unknown."""
    return minutes * f.lpm if f else None


def run_flow(delta_l: float, minutes: float, tank: TankSettings, baseline_lpm: float = 0.0) -> float | None:
    """A meter's flow for one run where only this zone ran, or None if the run
    can't teach it. `baseline_lpm` is what else the meter saw meanwhile: 0 for a
    zone's own meter; for a pump meter, the house's draw (its rate in the
    minutes before the run, else `house_lph`)."""
    if minutes < MIN_RUN_MINUTES:
        return None
    lpm = delta_l / minutes - baseline_lpm
    return lpm if MIN_FLOW_LPM <= lpm <= tank.pump_max_lpm else None


def learn(learned: Learned, zone: str, lpm: float | None, tank: TankSettings) -> Learned:
    """Keep the last `flow_samples` accepted samples of a zone."""
    if lpm is None:
        return learned
    return {**learned, zone: (learned.get(zone, ()) + (lpm,))[-tank.flow_samples:]}
