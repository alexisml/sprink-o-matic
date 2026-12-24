import datetime as dt
import json
import pathlib

import pytest
from sprink_o_matic.core import messages, report
from sprink_o_matic.core.messages import EN, Join, Message, placeholders, render
from sprink_o_matic.core.model import Mode
from sprink_o_matic.core.night import Summary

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
    assert render(msg) == "Lawn 1725 L (15 L short); Verge: not needed (6 of 10 mm). Waits: wind 25 min."
    assert render(msg, ES) == "Lawn 1725 L (faltaron 15 L); Verge: no hace falta (6 de 10 mm). Esperas: viento 25 min."


def test_last_night_dry_run_stopped_and_estimated(settings):
    s = _summary(verdicts={"lawn": "water", "verge": "paused"}, reasons={"verge": Message("why.paused")},
                 delivered_l={}, short_l={"lawn": 700.0}, waits_min={}, stopped="device_offline", dry_run=True)
    assert render(report.last_night(settings, s)) == \
        "Dry run. Lawn: didn't water; Verge: paused. Stopped: the controller is offline."
    s = _summary(estimated=True, waits_min={})
    assert render(report.last_night(settings, s)).startswith("Lawn 1725 L (15 L short) (estimated); ")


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
