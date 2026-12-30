"""What is kept between restarts, as an older release reads it (core/stored.py): made-up nights throughout."""
import copy
import dataclasses
import datetime as dt
import json

import pytest
from sprink_o_matic.core import night, stored
from sprink_o_matic.core import state as S
from sprink_o_matic.core.messages import EN

from tests.core.test_sim import settings as _settings  # noqa: F401 - the fixture

settings = _settings
NOW = dt.datetime(2027, 1, 20, 12, tzinfo=dt.UTC)
# the ways a night stops that 2026.12.8 has a sentence for; a new one needs an entry in `stored.NEAREST`
KNOWN = {"window_closed", "no_time", "window_empty", "no_sun_times", "device_offline", "device_unreachable",
         "valve_stuck", "daily_cap", "cut", "mode_changed", "failed", "valve_did_not_open", "valve_did_not_close",
         "another_valve"}


def _stopped(settings, stop):
    first = NOW.date()
    n = night.NightState(night=first, phase=night.Phase.DONE, stopped=stop, pressed=True, ended=NOW,
                         took=first + dt.timedelta(days=1))
    s = night.Summary(night=first, verdicts={}, reasons={}, delivered_l={}, short_l={"lawn": 500.0}, waits_min={},
                      stopped=stop, dry_run=False, estimated=False, took=n.took)
    return dataclasses.replace(S.new(settings, NOW), night=n, nights=(s, dataclasses.replace(s, stopped=None)))


@pytest.mark.parametrize("stop", [*night.Stop, None])
def test_every_stop_is_kept_as_one_the_release_before_knows_and_comes_back_whole(settings, stop):
    state = _stopped(settings, stop)
    data = json.loads(json.dumps(stored.dump(state)))
    kept = {n["stopped"] for n in (data["night"], *data["nights"])} - {None}
    assert kept <= KNOWN and all(f"stop.{k}" in EN for k in kept)
    before = copy.deepcopy(data)
    assert stored.load(data) == state and data == before


def test_only_a_stop_the_release_before_lacks_is_kept_under_two_names(settings):
    data = stored.dump(_stopped(settings, night.Stop.FORCE_GAVE_UP))
    assert (data["night"]["stopped"], data["night"]["stopped_as"]) == ("window_closed", "force_gave_up")
    assert [n.get("stopped_as") for n in data["nights"]] == ["force_gave_up", None]
    assert "stopped_as" not in stored.dump(_stopped(settings, night.Stop.CUT))["night"]


def test_a_store_without_nights_loads(settings):
    data = stored.dump(S.new(settings, NOW))
    assert stored.load(data) == S.new(settings, NOW)
    assert stored.load({k: v for k, v in data.items() if k not in ("night", "nights")}).nights == ()
