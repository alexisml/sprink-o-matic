"""Figures in messages: plain text for whoever has no settings of their own, and marked for the panel, which writes them
as its user's profile says (D-90)."""
import copy
import datetime as dt
import json
import pickle

import pytest
from sprink_o_matic.core import codec, view
from sprink_o_matic.core.messages import Join, Message, clock, date, figure, marked, mm, moment, money, percent, render

AT = dt.datetime(2026, 1, 13, 0, 24, 59)
CASES = [
    (figure(1234.4), "1234", "⟦n:1234⟧"), (figure(12.5, "g"), "12.5", "⟦n:12.5⟧"),
    (figure(0.5, ".2f"), "0.50", "⟦n:0.50⟧"),
    (mm(9.02), "9", "⟦n:9⟧"), (mm(9.06), "9.1", "⟦n:9.1⟧"), (percent(45), "45%", "⟦p:45⟧"),
    (money(1240.4), "$ 1 240", "⟦m:1240.40⟧"), (money(1234567), "$ 1 234 567", "⟦m:1234567.00⟧"),
    (money(-5), "$ -5", "⟦m:-5.00⟧"),
    (money(None), "$ ?", "⟦m:⟧"),
    (clock(AT), "00:24", "⟦t:00:24⟧"), (clock(AT.time()), "00:24", "⟦t:00:24⟧"),
    (date(AT.date()), "2026-01-13", "⟦d:2026-01-13⟧"), (moment(AT), "2026-01-13 00:24", "⟦w:2026-01-13T00:24⟧"),
]


@pytest.mark.parametrize(("said", "plain", "for_panel"), CASES, ids=lambda x: str(x))
def test_a_figure_is_its_plain_text_and_marked_for_the_panel(said, plain, for_panel):
    assert said == plain and str(said) == plain and f"{said}" == plain
    assert marked(copy.deepcopy(said)) == marked(pickle.loads(pickle.dumps(said))) == for_panel
    assert render(said) == plain and render(said, write=marked) == for_panel
    msg = Message("verdict", {"zone": "Lawn", "x": said})
    table = {"verdict": "{zone}: {x}."}
    assert render(msg, table) == f"Lawn: {plain}." and render(msg, table, write=marked) == f"Lawn: {for_panel}."
    assert render(Join((said, "b"), "comma"), write=marked).startswith(for_panel)


def test_a_bare_number_in_a_message_is_a_figure_and_a_name_is_not():
    table = {"verdict": "{a} {b} {c}"}
    msg = Message("verdict", {"a": 1500, "b": 2.5, "c": "Bed 12"})
    assert render(msg, table) == "1500 2.5 Bed 12"
    assert render(msg, table, write=marked) == "⟦n:1500⟧ ⟦n:2.5⟧ Bed 12"
    assert marked(True) == "True"


def test_the_panels_answers_have_their_figures_marked_and_their_data_as_it_is():
    got = view.render({"spent": money(1240), "litres": 1500, "says": [Message("verdict", {"a": figure(3)})],
                       "none": None, "name": "Lawn"}, {"verdict": "{a} L"})
    assert got == {"spent": "⟦m:1240.00⟧", "litres": 1500, "says": ["⟦n:3⟧ L"], "none": None, "name": "Lawn"}


@pytest.mark.parametrize("said", [c[0] for c in CASES], ids=str)
def test_a_stored_message_keeps_its_figures_and_an_older_release_reads_its_text(said):
    msg = Message("verdict", {"zone": "Lawn", "a": said, "n": 3})
    stored = json.loads(json.dumps(codec.dump(msg)))
    assert stored["$message"] == "verdict" and stored["params"] == {"zone": "Lawn", "a": str(said), "n": 3}
    back = codec.load(Message, stored)
    assert back == msg and render(back, {"verdict": "{a}"}, write=marked) == marked(said)
    assert codec.dump(back) == stored


def test_a_message_stored_before_has_plain_texts_and_one_without_figures_none():
    assert codec.dump(Message("verdict", {"zone": "Lawn"})) == {"$message": "verdict", "params": {"zone": "Lawn"}}
    old = codec.load(Message, {"$message": "verdict", "params": {"a": "1500"}})
    assert render(old, {"verdict": "{a} L"}, write=marked) == "1500 L"
