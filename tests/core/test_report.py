import datetime as dt
import json
import pathlib

import pytest
from sprink_o_matic.core import codec, messages, report
from sprink_o_matic.core.messages import EN, Join, Message, placeholders, render
from sprink_o_matic.core.model import Mode
from sprink_o_matic.core.night import Pass, Summary, by_estimate

PACKAGE = pathlib.Path(__file__).resolve().parents[2] / "custom_components" / "sprink_o_matic"
ES = json.loads((PACKAGE / "messages" / "es.json").read_text())


def test_money_and_mm():
    assert messages.money(1240.4) == "$ 1 240"
    assert messages.money(15000) == "$ 15 000"
    assert messages.mm(6.0) == "6" and messages.mm(9.14) == "9.1"


def _summary(**kw):
    base = dict(night=dt.date(2026, 12, 17), verdicts={"lawn": "water", "verge": "not_due"},
                reasons={"verge": Message("why.not_due", {"deficit": "6", "due": "10"})},
                delivered_l={"lawn": 1725.0}, short_l={"lawn": 15.0}, waits_min={"wind": 25},
                stopped=None, dry_run=False, estimated=False)
    return Summary(**base | kw)


def test_last_night(settings):
    msg = report.last_night(settings, _summary())
    assert render(msg) == "Lawn 1725 L (15 L short); Verge: wasn't needed (6 of 10 mm). Waits: wind 25 min."
    assert render(msg, ES) == "Lawn 1725 L (faltaron 15 L); Verge: no hizo falta (6 de 10 mm). Esperas: viento 25 min."


def test_last_night_dry_run_stopped_and_estimated(settings):
    s = _summary(verdicts={"lawn": "water", "verge": "paused"}, reasons={"verge": Message("why.paused")},
                 delivered_l={}, short_l={"lawn": 700.0}, waits_min={}, stopped="device_offline", dry_run=True)
    assert render(report.last_night(settings, s)) == \
        "Dry run. Lawn: didn't water; Verge: was paused. Stopped: the controller was offline."
    s = _summary(estimated=True, waits_min={})
    assert render(report.last_night(settings, s)).startswith("Lawn about 1725 L (about 15 L short); ")


def test_what_a_finished_night_did_for_a_zone_is_what_it_gave(settings):
    """Not what it was going to: the reason kept is the plan's."""
    kept = {"lawn": Message("why.water", {"litres": "1740", "mm": "6", "estimated": ""})}
    said = lambda **kw: render(report.did(_summary(reasons=kept, **kw), "lawn"), ES)              # noqa: E731
    assert said() == "regó 1725 L (faltaron 15 L)"
    assert said(dry_run=True, short_l={}) == "habría regado 1725 L"
    assert said(delivered_l={}) == "no regó"
    assert render(report.did(_summary(), "verge"), ES) == "no hizo falta (6 de 10 mm)"
    assert render(report.did(_summary(), "gone")) == "didn't water"


def _two(**kw):
    """The lawn's flow metered, the verge's estimated, and someone else's water by an estimated flow on the lawn."""
    return _summary(**{
        "verdicts": {"lawn": "water", "verge": "water"}, "reasons": {}, "waits_min": {}, "estimated": True,
        "delivered_l": {"lawn": 1700.0, "verge": 600.0}, "short_l": {"lawn": 40.0, "verge": 30.0},
        "outside_l": {"lawn": 90.0}, "by_flow": frozenset({"verge"}), "outside_by_flow": frozenset({"lawn"}),
        "passes": (Pass("lawn", dt.datetime(2026, 12, 17, 1), 60, 1700.0),
                   Pass("verge", dt.datetime(2026, 12, 17, 2), 30, 600.0))} | kw)


def test_each_figure_has_its_own_mark(settings):
    """D-74: a metered zone's litres aren't "about" because another's are; a total is when any part of it is."""
    s = _two()
    assert render(report.last_night(settings, s)) == (
        "Lawn 1700 L (about 40 L short), and about 90 L by someone else; Verge about 600 L (about 30 L short). In all "
        "about 2390 L: about 2300 L ours and about 90 L by someone else, which doesn't count towards the limit or the "
        "budget.")
    metered = _two(outside_by_flow=frozenset())
    assert render(report.last_night(settings, metered)) == (
        "Lawn 1700 L (40 L short), and 90 L by someone else; Verge about 600 L (about 30 L short). In all about 2390 "
        "L: about 2300 L ours and 90 L by someone else, which doesn't count towards the limit or the budget.")
    theirs = _two(by_flow=frozenset())
    assert render(report.in_all(theirs)) == (
        "In all about 2390 L: 2300 L ours and about 90 L by someone else, which doesn't count towards the limit or the "
        "budget.")
    assert render(report.last_night(settings, _two(estimated=False, by_flow=frozenset(), outside_by_flow=frozenset()))
                  ).count("about") == 0


def test_a_night_kept_without_whose_figures_are_estimates_marks_them_all():
    """One from 2026.12.6 has one flag for the night: "about" too often is true, none would not be."""
    kept = codec.dump(_two())
    for k in ("by_flow", "outside_by_flow"):
        del kept[k]
    s = codec.load(Summary, kept, strict=False)
    assert all(by_estimate(s, z, ours=o, theirs=t) for z in (None, "lawn", "verge")
               for o, t in ((True, False), (False, True), (True, True)))
    assert codec.load(Summary, codec.dump(_two())) == _two()


def test_last_night_names_the_tanks_fallback_first(settings):
    """Before the zones: Home Assistant keeps only the first 255 characters of a state."""
    said = report.last_night(settings, _summary(tank_fallback=True, dry_run=True))
    assert render(said).startswith("Dry run. Tank in fallback mode: its fill rate counted it, not its sensor. "
                                   "Lawn 1725 L")
    assert render(said, ES).startswith("Simulacro. Tanque en modo de respaldo: lo contó su caudal de llenado, no su "
                                       "sensor. Lawn 1725 L")


def test_restart_notice_only_in_live():
    assert render(report.after_restart(Mode.LIVE)).startswith("Sprink-O-Matic restarted in Live mode")
    assert report.after_restart(Mode.DRY_RUN) is None and report.after_restart(Mode.OFF) is None


def test_join_and_fallback():
    assert render(Join(("a", "b"), "and"), ES) == "a y b"
    assert render(Message("why.paused"), {}) == "paused"            # a key missing in a table falls back to English


@pytest.mark.parametrize("name", sorted(p.name for p in (PACKAGE / "messages").glob("*.json")))
def test_translations_match_the_english_table(name):
    table = json.loads((PACKAGE / "messages" / name).read_text())
    assert set(table) == set(EN), f"{name}: a key missing is said in English, one English doesn't have never"
    for key, text in table.items():
        assert placeholders(text) == placeholders(EN[key]), f"{name}: {key}"


def test_every_message_key_used_exists():
    src = "".join(p.read_text() for p in PACKAGE.rglob("*.py"))
    import re
    used = set(re.findall(r'Message\("([a-z_.0-9]+)"', src))
    assert used <= set(EN), used - set(EN)
