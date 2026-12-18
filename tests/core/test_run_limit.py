"""Our own run maximum (D-42, F-204): its default and the value an install
updated from an earlier version gets (Q-58, Q-95, both proposed)."""
import pytest

from custom_components.sprink_o_matic.core.model import Settings, Waits, block_max_on_update
from tests.conftest import GENERIC


def test_a_new_install_gets_15_minutes():
    plain = {**GENERIC, "waits": {}}
    assert Settings.from_dict(plain).waits.block_max_min == 15


@pytest.mark.parametrize("minutes", [2, 121])
def test_the_maximum_is_between_the_shortest_run_and_two_hours(minutes):
    with pytest.raises(ValueError, match="block_max_min"):
        Waits(block_max_min=minutes)


@pytest.mark.parametrize(("controller", "ours"), [(20, 19), (15, 14), (None, 15), (3, 3), (200, 120)])
def test_an_updated_install_keeps_its_runs(controller, ours):
    """The controller's limit less a minute, as each run was until now; 15 when it can't be read."""
    assert block_max_on_update(controller, run_min=3) == ours


@pytest.mark.parametrize(("controller", "cut"), [(None, False), (16, False), (15, False), (14, True)])
def test_a_controller_limit_under_ours_cuts_passes_short(controller, cut):
    assert Waits(block_max_min=14).cut_short_by(controller) is cut
