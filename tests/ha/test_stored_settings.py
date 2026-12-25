"""What is stored and can't be used can be put right in Configure (F-226), which opens on anything (`test_damage.py`).

Settings edited by hand, a damaged backup, or a newer release's after going back: the repair for them sends the
person to Configure, so it is the one page that must not depend on them."""
import copy

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry

from custom_components.sprink_o_matic import panel_settings
from custom_components.sprink_o_matic.const import DOMAIN, ENTRY_MINOR_VERSION
from custom_components.sprink_o_matic.core import fields as F
from custom_components.sprink_o_matic.core import input_table
from custom_components.sprink_o_matic.core.messages import render
from custom_components.sprink_o_matic.core.view import render as render_all
from custom_components.sprink_o_matic.settings_edit import Draft, unusable
from tests.core.test_fields import ABSURD, NUMBERS, SECTIONS, STORED, _with_number

from .conftest import ENTITIES
from .test_forms import _go, _save, shown

# as JSON has them, which is how Home Assistant keeps them
VALUES = STORED | {"no number": "nan", "past every number": 1e308}


def _entry(hass: HomeAssistant, options, *path, value, **kw) -> MockConfigEntry:
    """An entry whose stored options have this value at this place."""
    node = options
    for name in path[:-1]:
        node = node[name] if isinstance(node, list) else node.setdefault(name, {})
    node[path[-1]] = value
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options, **kw)
    entry.add_to_hass(hass)
    return entry


def _still_wrong(draft: Draft) -> list[F.Problem]:
    """What Save refuses, and what the page still tells to put right: a name nobody knows has nothing to be typed."""
    return draft.problems() + [p for p in draft.left_out if p.code != "unknown"]


def _put_right(hass: HomeAssistant, entry, good: dict) -> Draft:
    """Every part typed again with good values, as a person would in the forms."""
    draft = Draft.of(hass, entry)
    for group in F.GROUPS:
        if group != "zones":
            _type(draft, group, good)
    odd = [z["key"] for z in draft.zones if F.check_value(F.field("zones.*.key"), z["key"])]
    there = [z["key"] for z in draft.zones if z["key"] not in odd]
    for key in odd:                                         # a key isn't edited: its zone goes, and is added anew
        assert not draft.remove_zone(key)
    for z in good["zones"]:
        change = _type(draft, "zones", good, z["key"], there.pop(0) if there else None)
        assert not draft.set_zone_inputs(change.zone, ENTITIES["zones"][z["key"]])
    assert not draft.set_inputs({k: v for k, v in ENTITIES.items() if k != "zones"})
    return draft


def _type(draft: Draft, group: str, good: dict, like: str | None = None, zone: str | None = None):
    typed = {f.key: F.format_value(f, F.shown(good, f, like)) for f in draft.fields(group)}
    if group == "site":
        typed = {f.key: F.get(good, f.path) for f in draft.fields(group)}
    change = draft.change(group, typed, zone)
    assert not change.problems, (group, change.problems)
    draft.take(change)
    return change


@pytest.mark.parametrize("f", F.FIELDS, ids=lambda f: f.path)
async def test_any_value_stored_at_any_setting_can_be_put_right(hass: HomeAssistant, options, f):
    good = copy.deepcopy(options["settings"])
    path = ("settings", *(("zones", 0, f.name) if f.per_zone else f.path.split(".")))
    for said, value in VALUES.items():
        entry = _entry(hass, copy.deepcopy(options), *path, value=value)
        draft = Draft.of(hass, entry)
        for group in F.GROUPS:
            for zone in [z["key"] for z in draft.zones] if group == "zones" else [None]:
                for x in draft.fields(group):
                    F.format_value(x, F.shown(draft.settings, x, zone))
        render(draft.says(draft.problems()))
        draft = _put_right(hass, entry, good)
        assert not _still_wrong(draft), said
        assert F.Settings.from_dict(F.resolve(draft.options()["settings"], F.Site(0, 0)))


SHAPES = {"settings": ("settings",), "inputs": ("entities",), "the zones": ("settings", "zones"),
          "the zones' inputs": ("entities", "zones"), "a zone's inputs": ("entities", "zones", "lawn"),
          "the message": ("entities", "notify"), "the highest zone number": ("zones_numbered",),
          **{s: ("settings", s) for s in SECTIONS}, "an edge": ("settings", "window", "start"),
          **{f"input {i.key}": ("entities", i.key) for i in input_table.GLOBAL},
          **{f"zone input {i.key}": ("entities", "zones", "lawn", i.key) for i in input_table.ZONE}}


@pytest.mark.parametrize("path", SHAPES.values(), ids=SHAPES)
async def test_any_shape_can_be_put_right(hass: HomeAssistant, options, path):
    good = copy.deepcopy(options["settings"])
    for value in VALUES.values():
        entry = _entry(hass, copy.deepcopy(options), *path, value=value)
        draft = _put_right(hass, entry, good)
        assert not _still_wrong(draft), value


WRONG = [(("settings", "later"), {"a": 1}, "later: no such setting", None),
         (("settings", "waits", "later"), 3, "waits.later: no such setting", None),
         (("settings", "waits", "gust_kmh"), "strong", "Gust limit: a number (stored: strong)", None),
         (("settings", "budget"), None, "budget: a mapping of its settings (stored: None)", "budget"),
         (("settings", "zones", 0, "area_m2"), "inf", "Lawn: Area: a number (stored: inf)", "zones"),
         (("settings", "budget", "summer"), [1], "Most for a summer month: a number (stored: [1])", "budget"),
         (("settings", "zones", 0, "area_m2"), "big", "Lawn: Area: a number (stored: big)", "zones")]


@pytest.mark.parametrize(("path", "value", "says", "part"), WRONG,
                         ids=[f"{'.'.join(map(str, w[0][1:]))} {w[1]}" for w in WRONG])
async def test_what_stops_the_setup_is_named_put_right_and_saved(hass: HomeAssistant, options, path, value, says, part):
    """From the repair to a garden that waters again, all in Configure. `part`: the one Save asks for."""
    good = copy.deepcopy(options["settings"])
    entry = _entry(hass, options, *path, value=value)
    kept = copy.deepcopy(dict(entry.options))
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    issue = f"{entry.entry_id}_setup_failed"
    assert entry.state is ConfigEntryState.SETUP_ERROR and ir.async_get(hass).async_get_issue(DOMAIN, issue)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert says in r["description_placeholders"]["left_out"]
    if part:
        r = await _go(hass, r, {"next_step_id": "save"})
        assert r["errors"] == {"base": "invalid_settings"} and entry.options == kept     # nothing stored half right
        r = await _go(hass, r, {})
        r = await _go(hass, r, {"next_step_id": part})
        zone = "lawn" if part == "zones" else None
        if zone:
            r = await _go(hass, r, {"zone": zone, "action": "edit"})
        typed = {f.key: v for f in F.in_group(part) if f.required and f.kind != "key"
                 and (v := F.format_value(f, F.get(good, f.path, zone))) is not None}
        r = await _go(hass, r, shown(r) | typed)
        if zone:
            r = await _go(hass, r, shown(r))
        assert r["description_placeholders"]["left_out"] == ""
    assert entry.options == kept
    await _save(hass, r)
    assert entry.state is ConfigEntryState.LOADED and not ir.async_get(hass).async_get_issue(DOMAIN, issue)
    assert F.minimal(good)["zones"][0]["area_m2"] == entry.options["settings"]["zones"][0]["area_m2"]
    assert "later" not in entry.options["settings"]


@pytest.mark.parametrize("f", NUMBERS, ids=lambda f: f.path)
async def test_every_page_opens_on_a_number_nothing_has_and_save_names_it(hass: HomeAssistant, options, f):
    """Configure's pages and the panel's, which may show it, and what each says of the settings as a whole."""
    path = ("settings", *(("zones", 0, f.name) if f.per_zone else f.path.split(".")))
    where = f.path.replace("*", "lawn")
    for value in ABSURD.values():
        for raw in _with_number(f, value):
            entry = _entry(hass, copy.deepcopy(options), *path, value=raw, minor_version=ENTRY_MINOR_VERSION)
            draft = Draft.of(hass, entry)
            assert where in [p.path for p in draft.left_out + draft.problems()], raw
            for page in F.PAGES:
                for zone in ("lawn", None) if page == "zones" else (None,):
                    render_all(panel_settings.page_of(draft, page, zone), None)
                got = panel_settings.edit(Draft.of(hass, entry), page, "lawn" if page == "zones" else None, {})
                render_all(got.result(), None)
            typed = panel_settings.edit(Draft.of(hass, entry), f.group, "lawn" if f.per_zone else None, {f.key: raw})
            assert [p.path for p in typed.problems] == [where], raw


@pytest.mark.parametrize(("path", "value"), [
    (("budget", "et0_normal"), [5, 5, 5]), (("window", "start"), {"sun": "sunset", "offset_min": 1e8}),
    (("window", "end"), {"sun": "sunrise", "offset_min": -1e10}), (("window", "start"), {"sun": "dusk"}),
    (("zones", 0, "dose_max_mm"), 0)], ids=str)
async def test_what_used_to_load_and_break_a_night_stops_the_setup_by_name(hass: HomeAssistant, options, path, value):
    """They loaded; three months of evaporation did so but in January, when the setup stopped with nothing named."""
    entry = _entry(hass, options, "settings", *path, value=value)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    draft = Draft.of(hass, entry)
    for p in draft.left_out + draft.problems():
        assert f"{p.path}: " in entry.reason or p.code == "window_edge"       # left out, the edge lacks its event
    assert draft.left_out + draft.problems()


@pytest.mark.parametrize("value", [{"a": 1}, 5, ["x", 3], "sensor.later"], ids=str)
async def test_an_input_nobody_reads_stops_nothing(hass: HomeAssistant, options, value):
    for path in (("entities", "later"), ("entities", "zones", "lawn", "later")):
        entry = _entry(hass, copy.deepcopy(options), *path, value=value)
        assert unusable(entry.options) == [] and Draft.of(hass, entry).left_out == []
        assert await hass.config_entries.async_setup(entry.entry_id), path
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("where", [("later",), ("zones", "lawn", "later")], ids=str)
async def test_an_input_nobody_reads_never_keeps_the_rest_from_being_saved(hass: HomeAssistant, options, where):
    """Back from a newer release, which had a setting and an input more: Save takes the setting out and loads."""
    entry = _entry(hass, options, "entities", *where, value="sensor.later")
    options["settings"].setdefault("waits", {})["later"] = 3
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert "waits.later" in entry.reason and "zones.lawn" not in entry.reason
    await _save(hass, await hass.config_entries.options.async_init(entry.entry_id))
    assert entry.state is ConfigEntryState.LOADED and "later" not in entry.options["settings"].get("waits", {})


@pytest.mark.parametrize(("valve", "says"), [
    ("light.lamp", "an entity of one of these kinds: switch"),
    ("switch.Valve 1", "an entity's id: its kind, a dot and its name, in lower case"),
    ("switch.", "an entity's id: its kind, a dot and its name, in lower case")])
async def test_save_says_what_is_wrong_with_an_input(hass: HomeAssistant, options, valve, says):
    options["entities"]["zones"]["lawn"]["valve"] = valve
    draft = Draft.of(hass, _entry(hass, options, "entities", "temperature", value={"a": 1}))
    draft.entities["temperature"] = "sensor.t"
    assert render(draft.says(draft.problems()), await _words(hass)) == f"Lawn: Valve: {says}"


async def test_configure_says_nothing_more_when_all_can_be_used(hass: HomeAssistant, options):
    entry = _entry(hass, options, "zones_numbered", value=0)
    assert Draft.of(hass, entry).says_left_out() == []


async def test_a_zone_whose_valve_was_left_out_isnt_saved_without_one(hass: HomeAssistant, options):
    draft = Draft.of(hass, _entry(hass, options, "entities", "zones", "lawn", "valve", value={"a": 1}))
    assert "Valve" in render(draft.says_left_out()[0], await _words(hass))
    assert [(p.path, p.code) for p in draft.problems()] == [("entities.zones.lawn.valve", "required")]


async def _words(hass):
    from custom_components.sprink_o_matic.words import EDITED, async_table
    return await async_table(hass, "en", EDITED)
