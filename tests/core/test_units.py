"""Readings in the units the core works in, whatever unit Home Assistant gives them in."""
import pytest
from sprink_o_matic.core import units


@pytest.mark.parametrize(("kind", "value", "unit", "expected"), [
    ("speed", 10.0, "km/h", 10.0),
    ("speed", 10.0, "m/s", 36.0),
    ("speed", 10.0, "mph", 16.09344),
    ("speed", 10.0, "kn", 18.52),
    ("speed", 10.0, None, 10.0),                    # no unit given: taken as the core's unit
    ("speed", 3.0, "Beaufort", None),               # not a linear scale: can't be converted
    ("distance", 1.0, "in", 25.4),
    ("distance", 1.0, "cm", 10.0),
    ("distance", 2.0, "mm", 2.0),
    ("irradiance", 100.0, "BTU/(h⋅ft²)", 315.459),
    ("irradiance", 100.0, "W/m²", 100.0),
    ("distance", 1.0, "furlong", None),             # unknown unit: unknown reading
])
def test_converts_to_the_cores_units(kind, value, unit, expected):
    got = units.convert(kind, value, unit)
    assert got == pytest.approx(expected) if expected is not None else got is None
