"""The per-zone soil-water balance (the deficit), in mm.

    deficit += ET0 x Kc - rain - watering, kept within [-surplus, cap]

0 or below is 'full' (field capacity); positive is mm short. Above full the
surplus drains away; past the cap the model has no more resolution.
"""
from __future__ import annotations

from .model import Settings, Zone, per_m2


def clamp(deficit: float, zone: Zone) -> float:
    return max(-zone.surplus_mm, min(zone.cap_mm, deficit))


def hour(deficit: float, zone: Zone, *, et0_mm: float, rain_mm: float) -> float:
    """One hour of weather."""
    return clamp(deficit + et0_mm * zone.kc - rain_mm, zone)


def watered_mm(settings: Settings, zone_key: str, litres: float) -> dict[str, float]:
    """mm each zone gets from `litres` put on `zone_key` (including overspray)."""
    zone = settings.zone(zone_key)
    mm = per_m2(litres, zone.area_m2) or 0.0      # no area: the water credits nothing
    out = {zone.key: mm}
    if zone.overspray_to and zone.overspray_pct:
        out[zone.overspray_to] = out.get(zone.overspray_to, 0.0) + mm * zone.overspray_pct / 100
    return out


def credit(deficits: dict[str, float], settings: Settings, zone_key: str, litres: float) -> dict[str, float]:
    """The deficits after a watering of `litres` on `zone_key`."""
    out = dict(deficits)
    for key, mm in watered_mm(settings, zone_key, litres).items():
        out[key] = clamp(out.get(key, 0.0) - mm, settings.zone(key))
    return out


def rain_increment(previous_total: float | None, total: float | None) -> float | None:
    """Rain of the step from a daily-total counter that resets at midnight."""
    if total is None or previous_total is None:
        return None
    return total if total < previous_total else total - previous_total
