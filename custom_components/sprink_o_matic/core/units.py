"""The core's units: km/h, mm, mm/h and W/m². A reading in another unit Home Assistant reports is converted
here; one in a unit that can't be converted reads as unknown (its fallback applies).

The hourly statistics are converted by the recorder (the input table's `units`), except irradiance,
which the recorder can't convert. Live states (the night's wind and gust) and the forecast's rain
come in the entity's own unit and are converted here."""
from __future__ import annotations

TO_CORE: dict[str, dict[str, float]] = {
    "speed": {"km/h": 1.0, "m/s": 3.6, "mph": 1.609344, "kn": 1.852, "ft/s": 1.09728, "m/min": 0.06,
              "mm/s": 0.0036, "in/s": 0.09144},
    "distance": {"mm": 1.0, "cm": 10.0, "in": 25.4, "m": 1000.0},
    "irradiance": {"W/m²": 1.0, "BTU/(h⋅ft²)": 3.15459},
    "rate": {"mm/h": 1.0, "in/h": 25.4, "mm/d": 1 / 24, "in/d": 25.4 / 24},     # rain rate, mm/h
}


def convert(kind: str, value: float, unit: str | None) -> float | None:
    """`value` of `kind` in `unit`, in the core's unit; unchanged without a unit, None for one unknown."""
    if unit is None or unit == "":
        return value
    factor = TO_CORE[kind].get(unit)
    return None if factor is None else value * factor
