"""The settings as a whole: what they refuse, and their defaults."""
import pytest
from sprink_o_matic.core import fields as F
from sprink_o_matic.core.model import Settings

from tests.conftest import GENERIC

PLAIN = {k: v for k, v in GENERIC.items() if k not in ("supply", "tank")}


def test_the_supply_is_unlimited_by_default():
    """F-227 (Q-54): no supply and no tank set is an unlimited supply; a tank's settings without it are unused."""
    assert not Settings.from_dict(PLAIN).has_tank
    assert not Settings.from_dict({**PLAIN, "tank": {"capacity_l": 2000}}).has_tank


@pytest.mark.parametrize("tank", [{}, {"capacity_l": 0}, {"capacity_l": None}])
def test_a_tank_without_a_size_is_refused(tank):
    """F-227: with a tank, its size is required and above 0: the settings don't load, and the form says why."""
    data = {**PLAIN, "supply": {"type": "tank"}, "tank": tank}
    with pytest.raises(ValueError, match="tank.capacity_l"):
        Settings.from_dict(data)
    assert [p.path for p in F.check(data)] == ["tank.capacity_l"]
