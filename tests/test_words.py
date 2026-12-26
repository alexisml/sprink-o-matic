"""One word for one thing, and one mark for an estimate, in every text and language (D-74)."""
import re

import pytest

from custom_components.sprink_o_matic.core import messages
from custom_components.sprink_o_matic.core.messages import Message, about, render

from .test_page_names import LANGUAGES, _texts

# Words that gave way to another: a pass and its rest, a zone's importance, the deficit. A block is the tariff's.
GONE = {"en": r"weights?|soaks?(?! in\b)|catch-up|dryness", "es": r"tandas?|pesos?|remojo|recuperación|sequedad"}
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
