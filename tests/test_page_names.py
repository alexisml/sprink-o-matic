"""Every text that sends someone to a page of the settings calls it by its title.

The titles come from the pages themselves (core/fields.py, PAGES) and the translations, so a page that is renamed
fails here until every sentence that names it follows, in every language and in the manual.
"""
import json
import re

import pytest

from custom_components.sprink_o_matic.core import messages
from custom_components.sprink_o_matic.core.fields import INPUTS, PAGES

from .test_source_rules import CODE, ROOT, SOURCES

TABS = re.findall(r'"(\w+)"', re.search(r"const TABS = \[(.+?)\]", (ROOT / "frontend/src/panel.ts").read_text())[1])
LANGUAGES = ("en", "es", "es-419")
CONFIGURE = r"(?:Configure|Configurar)(?:\*\*)? → "
PANEL = r"(?:the panel's (?:\*\*)?Settings|En Ajustes) → "
JOINED = r"\**(?=[.,;:)…]| [(…]|$| (?:if|where|or|to|si|donde|o|del panel)\b)"      # what follows a page's name
# What a sentence names after these words, in capitals, is a page of the settings or something else with a name.
NAMING = r"(?:\b(?:in|under|the page|en|la página) |\()(?=[A-ZÁÉÍÓÚ])"
OTHERS = {"Home Assistant", "Sprink-O-Matic", "Configure", "Configurar", "Configuración → Dispositivos y servicios"}


def _flat(node, path: str = "") -> dict[str, str]:
    if isinstance(node, str):
        return {path: node}
    return {k: v for key, child in node.items() for k, v in _flat(child, f"{path}.{key}" if path else key).items()}


def _texts(lang: str) -> dict[str, str]:
    """Everything said in a language, by its key: Home Assistant's translations, and the message table."""
    table = messages.EN if lang == "en" else json.loads((CODE / "messages/es.json").read_text(encoding="utf-8"))
    return {**table, **_flat(json.loads((CODE / f"translations/{lang}.json").read_text(encoding="utf-8")))}


def _titles(said: dict[str, str]) -> tuple[set[str], set[str]]:
    """The pages' titles in Configure and in the panel, which has its own for the inputs' page."""
    configure = {p: said[f"options.step.{p}.title"] for p in PAGES}
    return set(configure.values()), {*configure.values(), said["settings.inputs"]} - {configure[INPUTS]}


def _one_of(names) -> str:
    return "(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + ")"


def _misnamed(texts: dict[str, str], where: str, names: set[str], after: str = JOINED) -> list[str]:
    return [f"{key}: …{text[m.start():m.end() + 40]}" for key, text in texts.items() for m in re.finditer(where, text)
            if not re.match(_one_of(names) + after, text[m.end():])]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_text_that_leads_to_a_page_uses_its_title(lang):
    said = _texts(lang)
    configure, panel = _titles(said)
    assert not _misnamed(said, CONFIGURE, configure) + _misnamed(said, PANEL, panel)
    assert sum(len(re.findall(CONFIGURE, t)) for t in said.values()) > 20       # the pattern still finds them
    assert sum(len(re.findall(PANEL, t)) for t in said.values()) >= 6


@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_name_in_a_sentence_is_a_page_or_something_else_that_has_it(lang):
    """'… the general limit, in Waits.': a page by its name alone. What isn't a page is a tab, a mode, a label or
    an entity, by its own name too."""
    said = _texts(lang)
    names = {v for k, v in said.items() if re.search(r"\.(title|name|(state|data|options|menu_options)\.\w+)$", k)
             or re.fullmatch(rf"panel\.page\.({'|'.join(TABS)})|settings\.inputs", k)}
    # "Water supply settings" is no page, though "Water supply" is a field
    assert not _misnamed(said, NAMING, names | OTHERS, r"(?![\w-]| settings)")


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_menu_of_configure_has_the_pages_titles(lang):
    said = _texts(lang)
    assert {p: said[f"options.step.init.menu_options.{p}"] for p in PAGES} == {
        p: said[f"options.step.{p}.title"] for p in PAGES}


def test_the_manual_and_the_log_use_the_titles_too():
    configure, panel = _titles(_texts("en"))
    pages = {str(p.relative_to(ROOT)): p.read_text(encoding="utf-8")
             for p in [*(ROOT / "docs/manual").glob("*.md"), ROOT / "README.md", ROOT / "docs/AI-INSTRUCTIONS.md"]}
    code = {p.name: re.sub(r"\"\s*\n\s*f?\"", "", p.read_text(encoding="utf-8")) for p in SOURCES}
    assert not _misnamed(pages | code, CONFIGURE, configure) + _misnamed(pages | code, PANEL, panel)


def test_the_manual_calls_the_panels_tabs_by_their_names():
    """"the panel's **Costs**": a tab, or a button or a list that the panel has. And its own page lists them all."""
    said = {k: v for k, v in _texts("en").items() if k.startswith("panel.page.")}
    tabs = [said[f"panel.page.{t}"] for t in TABS]
    others = {said[f"panel.page.{k}"] for k in ("dismiss", "dismissed", "tank_settings")}
    pages = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "docs/manual").glob("*.md")}
    assert not _misnamed(pages, r"\b[Pp]anel's \*\*", {*tabs, *others}, r"(?=\*\*| →)")
    listed = pages["panel.md"].split("## The tabs")[1].split("\n## ")[0]
    assert re.findall(r"^- \*\*([\w ]+)[:.,]", listed, re.M) == tabs
