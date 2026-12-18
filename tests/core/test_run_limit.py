"""Our own run maximum (D-42, F-204): its default and the value an install
updated from an earlier version gets (Q-58, Q-95, both proposed)."""
import pytest

from custom_components.sprink_o_matic.core.model import Settings, Waits, block_max_default, block_max_from_controller
from tests.conftest import GENERIC


def test_a_new_install_gets_15_minutes():
    plain = {**GENERIC, "waits": {}}
    assert Settings.from_dict(plain).waits.block_max_min == 15


@pytest.mark.parametrize("minutes", [2, 121])
def test_the_maximum_is_between_the_shortest_run_and_two_hours(minutes):
    with pytest.raises(ValueError, match="block_max_min"):
        Waits(block_max_min=minutes)


@pytest.mark.parametrize(("controller", "ours"), [(20, 19), (15, 14), (4, 3), (200, 120)])
def test_an_updated_install_keeps_its_runs(controller, ours):
    """The controller's limit less a minute, as each run was until now, kept in range."""
    assert block_max_from_controller(controller, run_min=3) == ours


@pytest.mark.parametrize("controller", [None, 0, -1, 3, 3.5])
def test_a_limit_that_cant_give_a_valid_maximum_is_not_readable_yet(controller):
    """0 at boot, before the device reports, or a limit at or below the shortest run: keep waiting."""
    assert block_max_from_controller(controller, run_min=3) is None


@pytest.mark.parametrize(("run_min", "default"), [(3, 15), (15, 15), (20, 20), (150, 150)])
def test_the_default_is_never_under_the_shortest_run(run_min, default):
    assert block_max_default(run_min) == default


def test_an_install_with_a_long_shortest_run_still_loads():
    """A missing maximum loads as the default for its own run_min, not a fixed 15 below it."""
    s = Settings.from_dict({**GENERIC, "waits": {"run_min": 20}})
    assert s.waits.block_max_min == 20


@pytest.mark.parametrize(("controller", "cut"), [(None, False), (16, False), (15, False), (14, True)])
def test_a_controller_limit_under_ours_cuts_passes_short(controller, cut):
    assert Waits(block_max_min=14).cut_short_by(controller) is cut
