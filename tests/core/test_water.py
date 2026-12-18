import copy
import dataclasses

import pytest
from sprink_o_matic.core import water
from sprink_o_matic.core.model import Settings
from sprink_o_matic.core.water import Flow, Source

from tests.conftest import GENERIC, with_supply_meter


def _zones(settings, **kw):
    return dataclasses.replace(settings, zones=tuple(dataclasses.replace(z, **kw) for z in settings.zones))


def test_an_estimate_is_a_flow_flagged_estimated(settings):
    f = water.flow(settings, settings.zone("lawn"), {})
    assert f == Flow(25, Source.ESTIMATE) and f.estimated
    assert water.litres(14, f) == 350


def test_no_source_no_flow(settings):
    s = _zones(settings, estimate_lpm=None)
    assert water.source(s, s.zone("lawn")) is None
    assert water.flows(s, {}) == {"lawn": None, "verge": None}
    assert water.litres(14, None) is None


def test_a_meter_has_no_flow_until_it_learns(settings):
    s = _zones(settings, estimate_lpm=None, meter=True)
    assert water.flow(s, s.zone("lawn"), {}) is None
    learned = {"lawn": (20.0, 22.0, 30.0)}
    f = water.flow(s, s.zone("lawn"), learned)
    assert f == Flow(22.0, Source.ZONE_METER) and not f.estimated


@pytest.mark.parametrize("meter,source", [("mains", Source.MAINS_METER), ("pump", Source.PUMP_METER)])
def test_a_supply_meter_covers_every_zone(settings, meter, source):
    s = with_supply_meter(settings, meter)
    assert {water.source(s, z) for z in s.zones} == {source}
    assert s.mains_meter                              # either one reads the house's month


def test_pump_meter_runs_take_off_the_house_baseline(settings):
    assert water.run_flow(330, 12, settings.tank, baseline_lpm=2.5) == 25


def test_unknown_supply_meter_kind_is_refused():
    d = copy.deepcopy(GENERIC) | {"supply_meter": "garden"}
    with pytest.raises(ValueError, match="not mains, pump or null"):
        Settings.from_dict(d)


@pytest.mark.parametrize("meter", ["zone", "mains"])
def test_an_estimate_is_refused_where_a_meter_covers_the_zone(meter):
    d = copy.deepcopy(GENERIC)
    if meter == "zone":
        d["zones"][0]["meter"] = True
    else:
        d["supply_meter"] = "pump"
    with pytest.raises(ValueError, match="estimate is only for a zone no meter covers"):
        Settings.from_dict(d)


def test_zone_meter_runs_teach_the_flow(settings):
    t = settings.tank
    assert water.run_flow(300, 12, t) == 25
    assert water.run_flow(100, 4, t) is None          # too short
    assert water.run_flow(2000, 10, t) is None        # above the pump
    learned = {}
    for lpm in (20, 21, 22, 23, 24, 25, 26, 27, None):
        learned = water.learn(learned, "lawn", lpm, t)
    assert learned["lawn"] == (21, 22, 23, 24, 25, 26, 27)


# ---- a flow that can't water: 0 or negative ------------------------------------------------------

@pytest.mark.parametrize("lpm", [0, -5])
def test_an_estimate_of_zero_or_less_is_no_flow_and_still_loads(lpm):
    """An install that saved one must still load; the zone is then 'no flow' and never watered."""
    raw = copy.deepcopy(GENERIC)
    raw["zones"][0]["estimate_lpm"] = lpm
    s = Settings.from_dict(raw)
    assert water.flow(s, s.zones[0], {}) is None
    assert s.form_errors() == ["zones.lawn.estimate_lpm: must be above 0 L/min"]


def test_a_learned_flow_of_zero_is_no_flow(settings):
    meters = with_supply_meter(settings)
    assert water.flow(meters, meters.zones[0], {"lawn": (0.0, 0.0, 0.0)}) is None


def test_settings_with_nothing_wrong_have_no_form_errors(settings):
    assert settings.form_errors() == []
