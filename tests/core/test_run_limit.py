"""Our own run maximum (D-42, F-204): its default and the value an install
updated from an earlier version gets (Q-58, Q-95, both proposed)."""
import signal

import pytest

from custom_components.sprink_o_matic.core import blocks
from custom_components.sprink_o_matic.core import fields as F
from custom_components.sprink_o_matic.core.model import (
    Settings,
    Waits,
    block_max_default,
    block_max_from_controller,
    block_max_range,
    block_max_to_store,
)
from tests.conftest import GENERIC


def test_a_new_install_gets_15_minutes():
    plain = {**GENERIC, "waits": {}}
    assert Settings.from_dict(plain).waits.block_max_min == 15


@pytest.mark.parametrize("minutes", [2, 121])
def test_the_maximum_is_between_the_shortest_run_and_two_hours(minutes):
    assert [p.path for p in F.check({**GENERIC, "waits": {"block_max_min": minutes}})] == ["waits.block_max_min"]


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


# ---- passes are whole minutes, so nothing may be sized under one ------------------------------

@pytest.fixture
def ends_quickly():
    """The planner runs on Home Assistant's event loop: a loop that never ends hangs it."""
    def stuck(*_):
        raise TimeoutError("did not end")
    old = signal.signal(signal.SIGALRM, stuck)
    signal.alarm(2)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, old)


@pytest.mark.parametrize("run_min", [0, 0.5])
def test_the_run_maximum_is_at_least_a_minute(run_min):
    assert block_max_range(run_min)[0] == 1
    assert block_max_default(run_min) == 15
    waits = {"run_min": run_min, "block_max_min": 0.5}
    assert [p.path for p in F.check({**GENERIC, "waits": waits})] == ["waits.block_max_min"]


def test_a_controller_limit_of_one_minute_gives_no_maximum():
    """Less a minute it is 0: not a valid maximum, so the update step keeps waiting."""
    assert block_max_from_controller(1, run_min=0) is None


def test_an_install_with_no_shortest_run_still_loads():
    assert Settings.from_dict({**GENERIC, "waits": {"run_min": 0}}).waits.block_max_min == 15


@pytest.mark.parametrize(("litres", "lpm", "per_pass", "run_min", "passes"), [
    (100, 10, 0.5, 0, []),             # a pass under a minute: none
    (105, 10, 14, 0, [10]),            # what's left is under a minute: dropped
    (100, 0, 14, 3, []),               # no flow
    (100, -5, 14, 3, []),
    (-50, 10, 14, 3, []),
])
def test_pass_sizing_always_ends(ends_quickly, litres, lpm, per_pass, run_min, passes):
    assert [r.minutes for b in blocks.lay([("z", litres, lpm)], per_pass, run_min) for r in b] == passes



@pytest.mark.parametrize(("limit", "final", "stored"), [(20, False, 19), (None, False, None), (0, False, None),
                                                          (None, True, 15), (0, True, 15), (20, True, 19)])
def test_what_the_update_step_stores(limit, final, stored):
    """None: keep waiting. At the end of the wait (final), the default."""
    assert block_max_to_store(limit, run_min=3, final=final) == stored


def test_the_run_maximum_is_pending_only_before_the_update_and_while_unset():
    from sprink_o_matic.core.model import block_max_pending
    assert block_max_pending(1, 2, {})
    assert not block_max_pending(1, 2, {"block_max_min": 14})          # the owner set it meanwhile
    assert not block_max_pending(2, 2, {}) and not block_max_pending(3, 2, {})
