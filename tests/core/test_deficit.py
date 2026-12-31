"""A zone's deficit in words (D-94): how short of water it is or how much it has to spare, never a bare negative."""
import dataclasses
import json

import pytest
from sprink_o_matic.core import codec, gone, messages
from sprink_o_matic.core.messages import Message, Past, deficit, figure, marked, mm, render
from sprink_o_matic.core.planner import Verdict, Why

from tests.test_words import _table

SPOKEN = [  # the deficit, in English and in Spanish: of tonight, then of a night that is over
    (5.0, "5 of 8 mm", "5 de 8 mm", "5 de 8 mm"), (6.25, "6.2 of 8 mm", "6.2 de 8 mm", "6.2 de 8 mm"),
    (0.0, "0 of 8 mm", "0 de 8 mm", "0 de 8 mm"), (-0.04, "0 of 8 mm", "0 de 8 mm", "0 de 8 mm"),
    (-0.4, "0.4 mm to spare", "sobran 0.4 mm", "sobraban 0.4 mm"),
    (-1.0, "1 mm to spare", "sobra 1 mm", "sobraba 1 mm"), (-3.0, "3 mm to spare", "sobran 3 mm", "sobraban 3 mm"),
]


@pytest.mark.parametrize(("v", "en", "es", "then"), SPOKEN)
def test_a_deficit_is_what_it_is_short_of_or_what_it_has_to_spare(v, en, es, then):
    said, table = deficit(v, due=mm(8)), _table("es")
    assert (render(said), render(said, table), render(Past(said), table)) == (en, es, then)


def test_its_figure_is_written_as_the_users_profile_says():
    assert render(deficit(-2.5, due=mm(8)), write=marked) == "⟦n:2.5⟧ mm to spare"
    assert render(deficit(2.5, due=mm(8)), write=marked) == "⟦n:2.5⟧ of ⟦n:8⟧ mm"
    assert render(deficit(figure(-3.4), "deficit.alone")) == "3 mm to spare"            # as rounded where it is said


REASONS = [(Why.NOT_DUE, {"due_mm": 8.0}, "not needed", "no hace falta"),
           (Why.UNDER_MINIMUM, {"threshold": 8.0}, "under the minimum dose", "por debajo de la dosis mínima"),
           (Why.SPACED_OUT, {"threshold": 8.0}, "spaced out", "se espacia")]


@pytest.mark.parametrize(("why", "against", "en", "es"), REASONS)
def test_a_reason_says_it_and_is_stored_as_before(why, against, en, es):
    """The figures are what is stored, as up to 2026.12.9: that release reads it, and what it stored is said right."""
    text = Verdict("lawn", why, deficit=-3.0, **against).text
    assert render(text) == f"{en} (3 mm to spare)" and render(text, _table("es")) == f"{es} (sobran 3 mm)"
    assert set(text.params) == {"deficit", {"not_due": "due", "under_minimum": "minimum"}.get(why, "threshold")}
    stored = json.loads(json.dumps(codec.dump(text)))
    assert stored["params"]["deficit"] == "-3" and render(codec.load(Message, stored)) == render(text)
    assert render(Message(text.key, stored["params"])) == render(text)                  # and from before the figures
    assert render(Verdict("lawn", why, deficit=5.0, **against).text) == f"{en} (5 of 8 mm)"


def test_the_notice_of_the_months_money_says_it():
    g = dataclasses.replace(gone.Gone(), zones=(gone.ZoneEnd("lawn", -3.0, 8.0, 12.0),
                                                gone.ZoneEnd("verge", 2.0, 7.0, -1.5)))
    says = render(gone.message(g, {"lawn": "Lawn", "verge": "Verge"}))
    assert "Lawn: 3 mm to spare now, 12 mm by the month's end without water" in says
    assert "Verge: 2 of 7 mm now, 1.5 mm to spare by the month's end without water" in says


@pytest.mark.parametrize("lang", ["en", "es", "es-419"])
def test_no_text_says_that_the_rest_drained_or_that_the_soil_is_full(lang):
    said = " ".join(v for k, v in _table(lang).items() if k.startswith("deficit."))
    assert not [w for w in ("drain", "full", "drena", "escurr", "lleno", "máximo") if w in said]
    assert messages.EN["deficit.over"] == "{mm} mm to spare"
