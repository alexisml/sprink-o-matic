import datetime as dt
import json
import pathlib

import pytest
from sprink_o_matic.core import budget, messages, planner, report
from sprink_o_matic.core.budget import MonthUse
from sprink_o_matic.core.messages import EN, Join, Message, placeholders, render
from sprink_o_matic.core.model import Care, Mode
from sprink_o_matic.core.night import Summary
from sprink_o_matic.core.water import Flow, Source

PACKAGE = pathlib.Path(__file__).resolve().parents[2] / "custom_components" / "sprink_o_matic"
ES = json.loads((PACKAGE / "messages" / "es.json").read_text())
FLOWS = {"lawn": Flow(25, Source.ZONE_METER), "verge": Flow(25, Source.ZONE_METER)}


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


def test_budget_block(settings):
    money = budget.money(settings, dt.date(2026, 12, 10), MonthUse({"lawn": 1500}), [], care=Care.NORMAL)
    t = planner.Tonight(dt.date(2026, 12, 10), {"lawn": 9.0, "verge": 2.0}, money, flows=FLOWS)
    v, _, _ = planner.decide(settings, t, {})
    lines = [render(m) for m in report.budget(settings, money, v, Care.NORMAL)]
    assert lines[0].startswith("Budget for December: $ ") and lines[0].endswith("of $ 3 000 (estimated)")
    assert lines[1].startswith("Lawn: enough for ") and "No change." in lines[1]
    assert lines[-1].startswith("Care: Normal. Last 12 months: ")
    es = [render(m, ES) for m in report.budget(settings, money, v, Care.RELAXED)]
    assert es[0].startswith("Presupuesto de diciembre: $ ") and es[-1].startswith("Cuidado: Suave. ")


def test_restart_notice_only_in_live():
    assert render(report.after_restart(Mode.LIVE)).startswith("Sprink-O-Matic restarted in Live mode")
    assert report.after_restart(Mode.DRY_RUN) is None and report.after_restart(Mode.OFF) is None


def test_join_and_fallback():
    assert render(Join(("a", "b"), "and"), ES) == "a y b"
    assert render(Message("why.paused"), {}) == "paused"            # a key missing in a table falls back to English


@pytest.mark.parametrize("name", sorted(p.name for p in (PACKAGE / "messages").glob("*.json")))
def test_translations_match_the_english_table(name):
    table = json.loads((PACKAGE / "messages" / name).read_text())
    assert set(table) <= set(EN), f"{name}: keys English doesn't have"
    for key, text in table.items():
        assert placeholders(text) == placeholders(EN[key]), f"{name}: {key}"


def test_every_message_key_used_exists():
    src = "".join(p.read_text() for p in (PACKAGE / "core").glob("*.py"))
    import re
    used = set(re.findall(r'Message\("([a-z_.0-9]+)"', src))
    assert used <= set(EN), used - set(EN)
