import copy
import dataclasses

import pytest
from sprink_o_matic.core import water
from sprink_o_matic.core.model import Settings
from sprink_o_matic.core.water import Flow, Learned, Measured, Source

from tests.conftest import GENERIC


def _zones(settings, **kw):
    return dataclasses.replace(settings, zones=tuple(dataclasses.replace(z, **kw) for z in settings.zones))


def learn(*lpms, minutes=10.0, rec=None):
    """The zone's record after measured runs of these flows."""
    rec = rec or Learned()
    for lpm in lpms:
        rec = water.run(rec, None, minutes, Measured(lpm * minutes), ANY)[1]
    return rec


ANY = water.Bounds()
STEADY = (24, 25, 26, 25, 24, 26)         # median 25, a scaled MAD of 1.48: more than 4.4 away is an outlier


# ---- a zone's flow --------------------------------------------------------------------------------

def test_an_estimate_is_a_flow_flagged_estimated(settings):
    f = water.flow(settings, settings.zone("lawn"), {})
    assert f == Flow(25, Source.ESTIMATE) and f.estimated
    assert water.litres(14, f) == 350


def test_no_source_no_flow(settings):
    s = _zones(settings, estimate_lpm=None)
    assert water.flows(s, {}) == {"lawn": None, "verge": None}
    assert water.litres(14, None) is None


def test_the_estimate_stands_until_the_meter_measured_a_run(settings):
    lawn = settings.zone("lawn")
    f = water.flow(settings, lawn, {"lawn": learn(20, 22, 30)})
    assert f == Flow(22, Source.METER) and not f.estimated
    assert water.flow(settings, lawn, {"lawn": Learned(silent=2)}) == Flow(25, Source.ESTIMATE)


def test_the_normal_rate_is_the_median_of_the_last_20_runs():
    assert Learned().normal is None
    assert learn(20, 24).normal == 22
    rec = learn(*[19.5] * 4, *[20.0 + i / 100 for i in range(20)])
    assert len(rec.runs) == 20 and rec.normal == pytest.approx(20.095)


# ---- outliers ---------------------------------------------------------------------------------------

def test_nothing_is_judged_before_5_runs():
    rec = learn(25, 25, 25, 25, 90)
    assert not any(r.outlier for r in rec.runs)
    assert water.run(learn(25, 25, 25, 25), None, 10, Measured(800), ANY)[0].litres == 800
    assert water.run(learn(25, 25, 25, 25, 25), None, 10, Measured(800), ANY)[0].litres == 250


def test_an_outlier_is_credited_at_the_normal_rate_and_not_learned():
    rec = learn(*STEADY)
    got, after = water.run(rec, None, 10, Measured(400), ANY)
    assert got == water.Used(250, 400, False)              # the zone's litres; what the meter counted
    assert after.runs[-1].outlier and after.normal == rec.normal
    ok, _ = water.run(rec, None, 10, Measured(290), ANY)           # 4 L/min off: within 3 scaled MAD
    assert ok == water.Used(290, 290, False)


@pytest.mark.parametrize(("lpm", "outlier"), [(27.4, False), (27.6, True), (22.6, False), (22.4, True)])
def test_runs_all_alike_still_allow_a_tenth(lpm, outlier):
    """A MAD of 0 (a coarse meter reads the same every run) would make every other run an outlier."""
    assert learn(lpm, rec=learn(25, 25, 25, 25, 25)).runs[-1].outlier is outlier


def test_one_odd_run_among_the_first_doesnt_hide_the_next():
    """The MAD, unlike a standard deviation, isn't widened by the odd run itself."""
    assert learn(60, rec=learn(25, 24, 26, 90, 25)).runs[-1].outlier


def test_three_outliers_in_five_runs_restart_the_learning():
    rec = learn(40, 25, 41, rec=learn(*STEADY))
    assert rec.changed is None and rec.normal == 25
    got, rec = water.run(rec, None, 10, Measured(420), ANY)
    assert got.litres == 250                               # still the old rate: this run told it changed
    assert rec.changed == water.Changed(25, 41)
    assert [r.lpm for r in rec.runs] == [40, 41, 42] and rec.normal == 41
    assert not learn(43, 90, rec=rec).runs[-1].outlier          # nothing judged until 5 runs again
    assert learn(*[41] * 16, rec=rec).changed == rec.changed
    assert learn(*[41] * 17, rec=rec).changed is None            # 20 runs at the new rate: that is its flow now


def test_outliers_spread_out_change_nothing():
    rec = learn(40, 25, 25, 40, 25, 25, 40, rec=learn(*STEADY))
    assert rec.changed is None and rec.normal == 25


# ---- short runs, and a meter that says nothing ---------------------------------------------------------

def test_a_short_run_is_credited_and_teaches_nothing():
    got, rec = water.run(Learned(), None, 4, Measured(100), ANY)
    assert got == water.Used(100, 100, False) and rec == Learned()
    assert water.run(learn(*STEADY), None, 4, Measured(300), ANY)[0].litres == 100        # judged all the same


def test_a_run_of_no_minutes_is_nothing():
    assert water.run(Learned(), Flow(25, Source.ESTIMATE), 0, Measured(30), ANY) == (
        water.Used(0.0, None, True), Learned())
    assert water.run(Learned(), None, 0, None, ANY) == (water.Used(None, None, False), Learned())


def test_a_silent_meter_counts_the_learned_rate_estimated():
    rec = learn(*STEADY)
    got, after = water.run(rec, Flow(25, Source.METER), 10, Measured(None, silent=True), ANY)
    assert got == water.Used(250, None, True)
    assert after.silent == 1 and after.runs == rec.runs
    assert water.run(after, None, 10, Measured(250), ANY)[1].silent == 0


def test_a_trickle_is_a_meter_that_isnt_moving():
    """A meter that counts less than 1 L/min while the zone runs isn't measuring it: learned, it would have the
    zone run for hours."""
    got, rec = water.run(Learned(), Flow(25, Source.ESTIMATE), 10, Measured(4), ANY)
    assert got == water.Used(250, None, True) and rec.silent == 1 and rec.runs == ()


def test_a_short_silent_run_or_one_not_measured_is_no_strike():
    f = Flow(25, Source.METER)
    assert water.run(Learned(), f, 3, Measured(None, silent=True), ANY) == (water.Used(75, None, True), Learned())
    assert water.run(Learned(), f, 10, Measured(None), ANY) == (water.Used(250, None, True), Learned())


def test_a_zone_no_meter_measures_is_as_its_flow_is():
    assert water.run(Learned(), Flow(25, Source.ESTIMATE), 10, None, ANY)[0] == water.Used(250, None, True)
    assert water.run(Learned(), Flow(25, Source.METER), 10, None, ANY)[0] == water.Used(250, None, False)


# ---- how far a meter is believed -------------------------------------------------------------------------

def test_a_low_meter_is_never_reckoned_with_under_the_bound(settings):
    """25 L/min estimated, 1.5: from 16.7 to 37.5 L/min is believed as it is."""
    lawn = settings.zone("lawn")
    b = water.bounds(settings, lawn)
    assert (b.still, b.least, b.high, b.most) == (1, pytest.approx(25 / 1.5), 37.5, 80)
    assert water.flow(settings, lawn, {"lawn": learn(17)}) == Flow(17, Source.METER)
    assert water.flow(settings, lawn, {"lawn": learn(2.5)}) == Flow(b.least, Source.ESTIMATE)
    assert water.flow(settings, lawn, {"lawn": learn(60)}) == Flow(60, Source.METER)      # it only shortens
    got, rec = water.run(Learned(), None, 10, Measured(25), b)
    assert got == water.Used(pytest.approx(b.least * 10), 25, True)
    assert rec.normal == 2.5                                    # what it says is kept
    low = learn(*[2.5] * 5)                                       # an outlier's credit too
    assert water.run(low, None, 10, Measured(200), b)[0].litres == pytest.approx(b.least * 10)


def test_one_low_run_of_a_good_meter_is_billed_what_was_credited(settings):
    got, _ = water.run(learn(*STEADY), None, 10, Measured(25), water.bounds(settings, settings.zone("lawn")))
    assert got == water.Used(250, 25, True) and got.billed_l == 250


def test_a_volume_no_zone_draws_is_refused(settings):
    b = water.bounds(settings, settings.zone("lawn"))
    got, rec = water.run(Learned(), Flow(25, Source.ESTIMATE), 10, Measured(810), b)
    assert got == water.Used(250, None, True) and rec == Learned(silent=1)
    assert water.run(Learned(), None, 10, Measured(790), b)[0].metered_l == 790
    big = _zones(settings, estimate_lpm=100)                       # its own estimate is over the usual most
    assert water.bounds(big, big.zones[0]).most == 150


def test_a_drip_zones_meter_may_move_slowly(settings):
    drip = _zones(settings, estimate_lpm=0.8)
    b = water.bounds(drip, drip.zones[0])
    assert b.still == pytest.approx(0.08)
    assert water.run(Learned(), None, 10, Measured(8), b) == (water.Used(8, 8, False), Learned((water.Rate(0.8),)))


def test_without_an_estimate_no_flow_is_known(settings):
    """Nothing says whether its meter is right: what it measures is credited and kept, not used."""
    s = settings.with_zone("lawn", estimate_lpm=None)
    learned = {"lawn": learn(25)}
    assert water.flow(s, s.zone("lawn"), learned) is None
    b = water.bounds(s, s.zone("lawn"))
    assert water.run(Learned(), None, 10, Measured(250), b)[0] == water.Used(250, 250, False)
    (w,) = water.warnings(s, learned, {"lawn", "verge"})
    assert (w.kind, w.zone, w.params) == ("estimate_missing", "lawn", {"zone": "Lawn"})
    assert water.warnings(s, {}, set()) == []


@pytest.mark.parametrize(("litres", "metered", "estimated", "billed"), [
    (250, None, True, 250), (250, 400, False, 400), (250, 200, False, 200), (170, 25, True, 170),
    (None, None, False, None)])
def test_the_money_takes_the_more_only_from_a_meter_under_its_bound(litres, metered, estimated, billed):
    assert water.billed(litres, metered, estimated) == billed


def test_a_meter_and_an_estimate_that_disagree_are_said(settings):
    (w,) = water.warnings(settings, {"lawn": learn(2.5)}, set())
    assert (w.kind, w.zone, w.params) == ("meter_off", "lawn", {"zone": "Lawn", "measured": "2.5", "least": "16.7",
                                                               "most": "37.5"})
    assert [w.kind for w in water.warnings(settings, {"lawn": learn(40)}, set())] == ["meter_off"]
    assert water.warnings(settings, {"lawn": learn(17), "verge": learn(37)}, set()) == []


@pytest.mark.parametrize("factor", [1, 4])
def test_the_bound_is_kept_sensible(factor):
    with pytest.raises(ValueError, match="meter_factor"):
        Settings.from_dict(copy.deepcopy(GENERIC) | {"meter_factor": factor})


# ---- the warnings -----------------------------------------------------------------------------------

def test_the_run_warnings(settings):
    changed = learn(40, 41, 42, rec=learn(*STEADY))
    learned = {"lawn": changed, "verge": Learned(silent=3)}
    loose = dataclasses.replace(settings, meter_factor=2)
    a, b = water.warnings(loose, learned, set())
    assert (a.kind, a.zone, a.params) == ("flow_changed", "lawn", {"zone": "Lawn", "was": "25", "now": "41"})
    assert (b.kind, b.zone, b.params) == ("meter_silent", "verge", {"zone": "Verge", "runs": "3"})
    assert water.warnings(settings, {"lawn": Learned(silent=2)}, set()) == []


# ---- the settings -----------------------------------------------------------------------------------

def test_unknown_supply_meter_place_is_refused():
    d = copy.deepcopy(GENERIC) | {"supply_meter": "garden"}
    with pytest.raises(ValueError, match="not mains, pump or null"):
        Settings.from_dict(d)


def test_the_flags_from_before_the_meters_were_read_are_dropped():
    """`zones.*.meter` and `tank.flow_samples` were settings no reading used: an install that stored one loads."""
    d = copy.deepcopy(GENERIC)
    d["zones"][0]["meter"] = True
    d["tank"]["flow_samples"] = 9
    assert Settings.from_dict(d) == Settings.from_dict(GENERIC)
    assert d["zones"][0]["meter"] is True                    # the stored data is left alone


# ---- a flow that can't water: 0 or negative ------------------------------------------------------

@pytest.mark.parametrize("lpm", [0, -5])
def test_an_estimate_of_zero_or_less_is_no_flow_and_still_loads(lpm):
    """An install that saved one must still load; the zone is then 'no flow' and never watered."""
    raw = copy.deepcopy(GENERIC)
    raw["zones"][0]["estimate_lpm"] = lpm
    s = Settings.from_dict(raw)
    assert water.flow(s, s.zones[0], {}) is None
    assert s.form_errors() == ["zones.lawn.estimate_lpm: must be above 0 L/min"]


def test_settings_with_nothing_wrong_have_no_form_errors(settings):
    assert settings.form_errors() == []
