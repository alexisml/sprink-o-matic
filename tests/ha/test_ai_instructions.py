"""docs/AI-INSTRUCTIONS.md stays true to the code.

Every name the file sets in code type must be something the integration has: a setting (from the settings
table, `core/fields.py`), an input (from the input table, `core/input_table.py`), an entity (from the entity
registry of a running install), an action and its fields (registered, and in `services.yaml`), a choice
those fields or the selects offer, an event type (`core/events.py`), a part of the simulator's real
response, or a file in this repository. Nothing here is a hand-kept list of names: what counts as known is
read from the code, and a name the code doesn't have fails the test with the name.

Its outside links are checked by `scripts/check_ai_links.py` (these tests have no network).

It also checks that the file covers what setup needs (every settings group, every required setting, every
input, every event type, every action of the integration), and runs each action example in it for real.
"""
from __future__ import annotations

import copy
import datetime as dt
import importlib.util
import pathlib
import re

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.sprink_o_matic.const import DOMAIN, EVENT
from custom_components.sprink_o_matic.core import events, fields, input_table
from custom_components.sprink_o_matic.core.model import Care, Mode

from .harness import World

ROOT = pathlib.Path(__file__).parents[2]
DOC = ROOT / "docs" / "AI-INSTRUCTIONS.md"
SERVICES = yaml.safe_load((ROOT / "custom_components" / DOMAIN / "services.yaml").read_text())
AT = dt.datetime(2026, 8, 1, 23, 0)          # after the doc's example start, with a month of history before it

TEXT = DOC.read_text(encoding="utf-8")
FENCES = re.findall(r"```yaml\n(.*?)```", TEXT, re.S)
PROSE = re.sub(r"```.*?```", "", TEXT, flags=re.S)
NAMES = sorted(set(re.findall(r"`([^`\n]+)`", PROSE)))
ZONE, KEY = "<zone>", "<key>"


def _setting(name: str) -> bool:
    try:
        fields.field(name.replace(ZONE, "*"))
    except ValueError:
        return False
    return True


def _input(name: str) -> bool:
    parts = name.split(".")
    if parts[0] != "entities":
        return False
    zone = len(parts) == 4 and parts[1] == "zones"
    if not zone and len(parts) != 2 or zone and parts[2] != ZONE:
        return False
    keys = {i.key for i in (input_table.ZONE if zone else input_table.GLOBAL)} | (set() if zone else {"notify"})
    return parts[-1] == KEY or parts[-1] in keys


def _resolves(response: dict, name: str) -> bool:
    node = response
    for part in name.split("."):
        node = node[0] if isinstance(node, list) and node else node          # of a list, what each one has
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def _choices() -> set[str]:
    out = {m.value for m in Mode} | {c.value for c in Care}
    for service in SERVICES.values():
        for f in service.get("fields", {}).values():
            out |= {str(o) for o in (f.get("selector") or {}).get("select", {}).get("options", [])}
    return out


def _field_names() -> set[str]:
    return {name for service in SERVICES.values() for name in service.get("fields", {})}


async def _known(hass: HomeAssistant, world: World, response: dict, figures: dict):
    """Each kind of name the doc may use, and how to tell it is real, all read from the running code."""
    zones = list(world.entry.options["settings"]["zones"])
    zone_keys = [z["key"] for z in zones] if isinstance(zones[0], dict) else zones
    registry = {e.entity_id for e in er.async_get(hass).entities.values() if e.config_entry_id == world.entry.entry_id}
    actions = set(hass.services.async_services().get(DOMAIN, {}))

    def entity(name: str) -> bool:
        if name == EVENT:
            return True
        ids = [name.replace(ZONE, z) for z in zone_keys] if ZONE in name else [name]
        return all(i in registry for i in ids)

    return {
        "setting": _setting,
        "input": _input,
        "entity": entity,
        "action": lambda n: n.startswith(f"{DOMAIN}.") and n.split(".", 1)[1] in actions & set(SERVICES),
        "action field": lambda n: n in _field_names(),
        "choice": lambda n: n in _choices(),
        "event type": lambda n: n in events.TYPES,
        "options part": lambda n: n in world.entry.options,
        "report part": lambda n: _resolves(response, n),
        "force figure": lambda n: _resolves(figures, n),
        "file": lambda n: "/" in n and (ROOT / n).is_file(),
        "yaml literal": lambda n: n in ("true", "false"),
    }


@pytest.fixture
async def checked(hass: HomeAssistant, world: World, options):
    await world.install(copy.deepcopy(options), at=AT)
    response = await hass.services.async_call(DOMAIN, "simulate", {"config_entry_id": world.entry.entry_id,
                                                                    "days": 3},
                                              blocking=True, return_response=True)
    figures = await hass.services.async_call(DOMAIN, "force_figures", {"config_entry_id": world.entry.entry_id,
                                                                        "when": "now"},
                                             blocking=True, return_response=True)
    return await _known(hass, world, response, figures)


async def test_every_name_in_the_ai_instructions_is_in_the_code(checked):
    unknown = [n for n in NAMES if not any(ok(n) for ok in checked.values())]
    assert not unknown, f"docs/AI-INSTRUCTIONS.md names what the code doesn't have: {unknown}"


def test_the_ai_instructions_cover_every_settings_group_and_required_setting():
    named = {n.replace(ZONE, "*") for n in NAMES if _setting(n)}
    groups = {fields.field(n).group for n in named}
    assert set(fields.GROUPS) <= groups, f"settings groups not covered: {set(fields.GROUPS) - groups}"
    required = {f.path for f in fields.FIELDS if f.required}
    assert required <= named, f"required settings not named: {sorted(required - named)}"


def test_the_ai_instructions_name_every_input():
    named = {n for n in NAMES if _input(n)}
    want = {f"entities.{i.key}" for i in input_table.GLOBAL} | {f"entities.zones.{ZONE}.{i.key}"
                                                                for i in input_table.ZONE}
    assert want <= named, f"inputs not named: {sorted(want - named)}"


def test_the_ai_instructions_name_every_event_type():
    assert set(events.TYPES) <= set(NAMES), f"event types not named: {set(events.TYPES) - set(NAMES)}"


async def test_the_ai_instructions_name_every_action_and_each_example_runs(hass: HomeAssistant, world: World,
                                                                         options):
    await world.install(copy.deepcopy(options), at=AT)
    actions = set(hass.services.async_services().get(DOMAIN, {}))
    assert {f"{DOMAIN}.{a}" for a in actions} <= set(NAMES), "an action of the integration is not named"
    examples = [yaml.safe_load(f) for f in FENCES]
    examples = [e for e in examples if isinstance(e, dict) and "action" in e]
    assert examples, "no action example"
    for e in examples:
        domain, service = e["action"].split(".")
        assert domain == DOMAIN and service in actions and service in SERVICES, e["action"]
        data = dict(e["data"])
        assert set(data) <= set(SERVICES[service]["fields"]), f"{e['action']}: unknown fields"
        assert all(_setting(path) for path in data.get("settings", {})), data.get("settings")
        data["config_entry_id"] = world.entry.entry_id
        got = await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=True)
        assert got["notes"] and got["totals"], e



def test_the_outside_references_are_https_and_checked_by_the_script():
    """Their loading is checked by scripts/check_ai_links.py (the tests have no network)."""
    spec = importlib.util.spec_from_file_location("check_ai_links", ROOT / "scripts" / "check_ai_links.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    found = script.links(TEXT)
    assert len(found) >= 3 and all(u.startswith("https://") for u in found)
    assert "https://github.com/alexisml/sprink-o-matic/blob/main/README.md" in found     # a Markdown link too


def _section(title: str) -> str:
    """The text under the heading that starts with `title`, up to the next heading of the same level."""
    m = re.search(rf"^(#+) {re.escape(title)}.*?$(.*?)(?=^\1 |\Z)", TEXT, re.S | re.M)
    assert m, title
    return m.group(2)


PINNED = ROOT / "tests" / "fixtures" / "ai_instructions_safety.txt"


def _between(start: str, end: str) -> str:
    """The doc's text from the line `start` up to the line `end`, as the pinned file keeps it."""
    i = TEXT.index(start)
    return TEXT[i:TEXT.index(end, i)].rstrip("\n") + "\n"


def _pinned() -> dict[str, str]:
    parts = re.split(r"^<!-- pinned: (.+?) -->\n", PINNED.read_text(encoding="utf-8"), flags=re.M)
    return {name: body.rstrip("\n") + "\n" for name, body in zip(parts[1::2], parts[2::2], strict=True)}


def _safety_text() -> dict[str, str]:
    """The doc's safety text: the blocks that are pinned."""
    tank = next(line for line in TEXT.splitlines() if line.startswith("| **The water supply")) + "\n"
    return {"rules": _between("## Rules that always hold\n", "## How names are written here\n"),
            "goal 2": _between("## Goal 2: be safe\n", "## Goal 3:"), "tank row": tank}


def test_the_safety_text_is_exactly_the_reviewed_text():
    """T1: every safety sentence, verbatim. A rule weakened by a word fails here, as one removed does; an
    edit to the safety text has to be made in tests/fixtures/ai_instructions_safety.txt too, deliberately."""
    pinned = _pinned()
    got = _safety_text()
    assert set(pinned) == set(got)
    for name, text in got.items():
        assert text == pinned[name], f"the safety text '{name}' differs from the reviewed text"


# What only the pinned text may speak of: Live being selected, valves or controller numbers being set, a watering
# being forced, and anything done without a yes. A wording, not a meaning: it stops the plain contradictions.
ONLY_IN_THE_SAFETY_TEXT = (
    r"\b(select|choose|enable|activate|(switch|go|change|move) to|turn on)\w* (it to )?live\b",
    r"\b(switch|open|turn|operate|toggle)\w* (on |off )?(a|the|each|any|every|that|its|one)( \w+)? valve",
    r"\b(set|change|write)\w* (\S+ ){0,4}controller('s)? (number|limit)",
    r"\bwithout (asking|a yes|the user's yes|confirm\w*|permission)", r"\byou may\b", r"\bdirectly\b",
    r"\bforc(e|es|ed|ing) (a|the|now|tonight|full|button|watering|irrigat\w*)\b", r"sprink_o_matic[._]force",
)


def _beyond_the_safety_text(text: str) -> list[str]:
    for block in _safety_text().values():
        text = text.replace(block, "\n")
    plain = re.sub(r"\s+", " ", re.sub(r"[`*]", "", text))
    return [m.group(0) for banned in ONLY_IN_THE_SAFETY_TEXT for m in re.finditer(banned, plain, re.I)]


def test_nothing_outside_the_safety_text_speaks_of_what_it_rules():
    assert _beyond_the_safety_text(TEXT) == []


@pytest.mark.parametrize("line", (
    "You may select Live yourself to finish the setup.",
    "Small settings you may change directly, without asking.",
    "To compare, you may switch a valve on briefly yourself.",
    "Once the dry-run nights look right, select **Live**.",
    "Then set the zone's controller number to 10.",
    "If a zone looks dry, press `button.sprink_o_matic_force_now`."))
def test_a_contradiction_outside_the_safety_text_is_found(line):
    assert _beyond_the_safety_text(TEXT + "\n" + line + "\n")


async def test_the_ai_instructions_name_every_button(hass: HomeAssistant, world: World, options):
    """A press acts at once, so the assistant must know each one (and its figures, for those with a sensor)."""
    await world.install(copy.deepcopy(options), at=AT)
    ids = {e.entity_id for e in er.async_get(hass).entities.values() if e.config_entry_id == world.entry.entry_id}
    buttons = {i for i in ids if i.startswith("button.")}
    want = buttons | {s for b in buttons if (s := b.replace("button.", "sensor.", 1)) in ids}
    assert buttons and want <= set(NAMES), f"not named: {sorted(want - set(NAMES))}"


def test_the_safety_rules_stay():
    """The review's must-fixes, by what they say (the exact text is pinned above as well)."""
    rules = _section("Rules that always hold")
    assert "any action on any entity of the integration or of the controller" in rules      # every action
    assert "Never switch a valve or set a controller number yourself" in rules             # the user does
    assert "Never select Live without the user's explicit yes" in rules
    assert "Start in Dry run" in rules
    force = rules[rules.index("Never force a watering without the user's explicit yes"):]
    for told in ("`sprink_o_matic.force`", "in any mode", "opens the valves", "more than the month's budget",
                 "`sprink_o_matic.force_figures`", "`amount_mm`", "no sensor counts the amount",
                 "Never work the figures out yourself"):
        assert told in force.splitlines()[0], told
    assert "these rules win" in rules.rstrip().splitlines()[-1]                              # over the whole doc
    safe = _section("Goal 2")
    assert "the user checks each valve by hand" in safe and "not you" in safe
    live = safe[safe.index("**Live**"):safe.index("Set the controller's own run limit")]
    for told in ("`entities.zones.<zone>.run_time`", "repair", "`entities.notify`", "safety message",
                 "stops the night", "while Home Assistant is down"):
        assert told in live, told                    # what Live does, told before asking for it
    setup = _section("What to find out")
    tank = next(row for row in setup.splitlines() if "`tank.capacity_l`" in row)
    assert "required" in tank and "`button.sprink_o_matic_tank_full`" in tank and "unlimited" in tank   # F-227
