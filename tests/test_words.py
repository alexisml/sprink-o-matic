"""One word for one thing, and one mark for an estimate, in every text and language (D-74)."""
import dataclasses
import datetime as dt
import re

import pytest

from custom_components.sprink_o_matic.core import home, messages, report
from custom_components.sprink_o_matic.core import state as S
from custom_components.sprink_o_matic.core.messages import EN, Message, Past, about, placeholders, render
from custom_components.sprink_o_matic.core.model import Care, Settings
from custom_components.sprink_o_matic.core.night import Stop, Summary, Wait
from custom_components.sprink_o_matic.core.planner import Why

from .conftest import GENERIC
from .test_page_names import LANGUAGES, _texts

# Words that gave way to another: a pass and its rest, a zone's importance, the deficit. A block is the tariff's.
GONE = {"en": r"weights?|soaks?(?! in\b)|catch-up|dryness", "es": r"tandas?|pesos?|remojo|recuperación|sequedad"}
# The budget care's levels had other names (D-76). "Normal" was one, and is still a word: it is refused as a level only,
# and so are the last two, in the capitals of a name: "keeps less" is what a level does.
OLD_LEVELS = {"en": r"strict(?:ly)?|relaxed|no brakes|yolo|(?-i:Save less|Save nothing)",
              "es": r"estricto|suave|sin freno|yolo|(?-i:Guardar menos|No guardar)"}
LEVELS = {"en": ["Conservative", "Balanced", "Flexible", "No reserve", "No limit"],
          "es": ["Conservador", "Equilibrado", "Flexible", "Sin reserva", "Sin límite"]}
BLOCK = {"en": r"blocks?", "es": r"bloques?"}
# "Cerca del 70%" is Spanish's mark for a percent, and for nothing else.
OTHER_MARKS = r"~|≈|\((?:estimated|estimado|estimada)\)|\bcerca del?\b(?! %)"


def _with(lang: str, words: str) -> dict[str, str]:
    return {k: v for k, v in _texts(lang).items() if re.search(words, re.sub(r"{\w+}", "", v), re.I)}


@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_thing_has_one_word(lang):
    assert _with(lang, rf"\b(?:{GONE[lang[:2]]})\b") == {}
    assert [k for k in _with(lang, rf"\b(?:{BLOCK[lang[:2]]})\b") if not re.search("tariff|block|lost_price", k)] == []


@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_budget_care_has_one_name_everywhere(lang):
    said = _texts(lang)
    assert _with(lang, rf"\b(?:{OLD_LEVELS[lang[:2]]})\b") == {}
    for names in ("care.{}", "entity.select.budget_care.state.{}", "selector.care.options.{}"):
        assert [said[names.format(c)] for c in Care] == LEVELS[lang[:2]]
    cares = {k: v for k, v in said.items() if k.startswith("panel.care")}
    assert not [k for k, v in cares.items() if re.search(r"\bNormal\b(?! rain)", v)]
    named = dict(zip(Care, LEVELS[lang[:2]], strict=True))                       # those that name another level
    assert all(named[c] in cares["panel.care.calendar"] for c in (Care.STRICT, Care.NORMAL, Care.RELAXED))
    assert all(named[Care.NORMAL] in v for k, v in cares.items() if k.startswith("panel.care.relaxed."))


@pytest.mark.parametrize("lang", LANGUAGES)
def test_an_estimate_has_one_mark(lang):
    assert _with(lang, OTHER_MARKS) == {}


@pytest.mark.parametrize("estimated, figure, says", [
    (True, 12.0, "about 12"), (False, 12.0, "12"), (True, 0.4, "0"), (True, 0.0, "0")])
def test_the_mark_goes_before_an_estimate_and_not_on_a_zero(estimated, figure, says):
    assert f"{render(about(estimated, figure))}{figure:.0f}" == says


def test_an_unknown_figure_is_no_estimate():
    assert about(True, None) == ""


def test_a_message_kept_from_before_the_mark_still_reads():
    """The night's reasons are stored: one from before has the mark in the same place, or none at all."""
    assert render(Message("why.outside", {"why": "x", "litres": "5"})) == "x: 5 L by someone else since last night"
    assert render(Message("why.water", {"litres": "5", "mm": "1", "estimated": Message("estimated")})) \
        == "water about 5 L (1 mm)"
    assert messages.EN["estimated"] == "about "


# ---- a night that is over is told in the past ----------------------------------------------------------------

NIGHT = dt.date(2026, 1, 12)
# Said the same of tonight and of a night that is over: these have no verb, or one that is past already.
EITHER = {"why.too_small"}
A_STATE = {"en": r"\b(?:is|isn't|doesn't|not needed|tonight|today|last night)\b",
           "es": r"\b(?:está|hace|queda|(?<!hizo )(?<!hacían )falta|alcanza|espera(?! por)|sigue|descansa|"
                 r"riega|hoy|esta noche|anoche)\b"}


def _filled(key: str) -> Message:
    return Message(key, dict.fromkeys(placeholders(EN[key]), "1"))


def _table(lang: str) -> dict[str, str]:
    return {k: v for k, v in _texts(lang).items() if k in EN}


def _told(settings: Settings, table: dict, **night) -> list[str]:
    """All that is said of the finished night: the sensor, the page Last night and the day's mark."""
    s = dataclasses.replace(Summary(NIGHT, {}, {}, {}, {}, {}, None, False, False), **night)
    state = dataclasses.replace(S.new(settings, dt.datetime(2026, 1, 13, 12, tzinfo=dt.UTC)), nights=(s,))
    return [render(x, table) for x in (report.last_night(settings, s), report.did(s, "lawn"),
                                       home.days(state, "lawn", NIGHT)[-1]["says"])]


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("why", Why)
def test_a_finished_night_tells_every_reason_in_the_past(lang, why):
    table, reason = _table(lang), _filled(f"why.{why}")
    now, then = render(reason, table), render(Past(reason), table)
    assert (now == then) == (reason.key in EITHER)
    assert not re.search(A_STATE[lang[:2]], then), then
    outside = Message("why.outside", {"why": reason, "litres": "5"})                    # a reason within another
    assert render(Past(outside), table).startswith(then)
    if now != then:
        for kept in (reason, outside):                                          # as every release keeps them
            said = _told(Settings.from_dict(GENERIC), table, verdicts={"lawn": str(why)}, reasons={"lawn": kept})
            assert not [x for x in said if now in x.replace(then, "")], said
            assert why == Why.WATER or then in said[0] and then in said[1]


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("key", [*(f"stop.{x}" for x in Stop), *(f"wait.{x}" for x in Wait)])
def test_what_held_or_ended_a_finished_night_is_in_the_past(lang, key):
    """Those with the verb of a state; the others have a noun, or what happened once."""
    assert not re.search(A_STATE[lang[:2]], render(Past(_filled(key)), _table(lang)))


@pytest.mark.parametrize("lang", LANGUAGES)
def test_only_a_reason_has_two_tenses_and_none_shows_its_brackets(lang):
    """And what a reason says of the deficit. The page's own words go to the panel as they are written, so none of them
    may have two."""
    two = {k for k, v in _texts(lang).items() if messages.TENSES.search(v)}
    assert {k.split(".")[0] for k in two} == {"why", "stop"} | ({"wait", "deficit"} if lang[:2] == "es" else set())
    assert not [k for k, v in _table(lang).items() for past in (False, True)
                if re.search(r"[][|]", render(Past(_filled(k)) if past else _filled(k), {**_table(lang), k: v}))]
