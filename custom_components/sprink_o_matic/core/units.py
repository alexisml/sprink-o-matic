"""The core's units: km/h, mm, mm/h, W/m², L and L/min. A reading in another unit Home Assistant reports is converted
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
    # the tank (F-227): its level in litres (a level in % is the tank's size's: inputs.py), its fill in L/min
    "volume": {"L": 1.0, "mL": 0.001, "m³": 1000.0, "gal": 3.785411784, "ft³": 28.316846592, "CCF": 2831.6846592},
    "flow": {"L/min": 1.0, "L/h": 1 / 60, "L/s": 60.0, "mL/s": 0.06, "m³/h": 1000 / 60, "m³/min": 1000.0,
             "m³/s": 60000.0, "gal/min": 3.785411784, "gal/h": 3.785411784 / 60, "gal/d": 3.785411784 / 1440,
             "ft³/min": 28.316846592},
}


def convert(kind: str, value: float, unit: str | None) -> float | None:
    """`value` of `kind` in `unit`, in the core's unit; unchanged without a unit, None for one unknown."""
    if unit is None or unit == "":
        return value
    factor = TO_CORE[kind].get(unit)
    return None if factor is None else value * factor
