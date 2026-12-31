"""The words in a language: the message tables (`messages/<lang>.json`) and, for the panel, the names and
errors the translations already have, under their own path. One table for `core/messages.render`.

A language comes from Home Assistant or from a panel's user. It only ever picks among the files that are
there: it is never made into a path."""
from __future__ import annotations

import json
import pathlib
from collections.abc import Mapping

import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN
from .core import messages

FOLDER = pathlib.Path(__file__).parent / "messages"
TRANSLATED = pathlib.Path(__file__).parent / "translations"
NAMED = ("entity", "exceptions", "selector")     # the parts of the translations the panel says
EDITED = ("options", "selector")                  # and, with these, its settings view: Configure's own words
_TABLES = f"{DOMAIN}_message_tables"


# a language as a websocket command may name it
LANGUAGE = vol.All(str, vol.Match(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$"))


def _read() -> tuple[dict[str, dict[str, str]], frozenset[str]]:
    return ({p.stem: json.loads(p.read_text(encoding="utf-8")) for p in FOLDER.glob("*.json")},
            frozenset(p.stem for p in TRANSLATED.glob("*.json")))


async def _files(hass: HomeAssistant) -> tuple[dict[str, dict[str, str]], frozenset[str]]:
    if (got := hass.data.get(_TABLES)) is None:
        got = hass.data[_TABLES] = await hass.async_add_executor_job(_read)
    return got


async def async_messages(hass: HomeAssistant, language: str) -> dict[str, str]:
    """The sentences in `language`: es-419 -> es-419.json, else es.json; English otherwise."""
    return messages.choose((await _files(hass))[0], language)


async def async_table(hass: HomeAssistant, language: str, parts: tuple[str, ...] = NAMED) -> dict[str, str]:
    """The sentences, with the names and errors of the translations under their path
    ('entity.select.mode.state.live', 'exceptions.force_off.message')."""
    has = (await _files(hass))[1]
    lang = next((x for x in (language, language.split("-")[0]) if x in has), "en")
    out = dict(await async_messages(hass, language))
    for part in parts:
        got = await async_get_translations(hass, lang, part, {DOMAIN})
        out |= {k.removeprefix(f"component.{DOMAIN}."): v for k, v in got.items()}
    return out


def error(err: HomeAssistantError, table: Mapping[str, str]) -> str:
    """An error of ours for the panel, in the table's language and its figures marked; any other as it says itself."""
    text = table.get(f"exceptions.{err.translation_key}.message") if err.translation_domain == DOMAIN else None
    figures = {k: messages.marked(v) for k, v in (err.translation_placeholders or {}).items()}
    return text.format(**figures) if text else str(err)
