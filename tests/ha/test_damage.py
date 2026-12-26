"""Setup, Configure and the panel never raise on anything stored, and name what they can't use (F-226, F-236).

Every kind of wrong thing at every place of the settings and the inputs (`tests/damage.py`), through all that reads
them: the setup, the panel's view and its settings pages, the diagnostics, and each of Configure's pages, opened as
Home Assistant sends it, sent back as shown, and saved; and what is let in has a night: planned, begun and stepped. The
date is set, in the hottest month, the coldest and the last: some values are read in one of them only.
`core/test_damage.py` tries them all on the readers; here a run takes one in `STEP`, others at each place, and
`EVERY_DAMAGE=1` all of them (15 minutes on 6 processes)."""
import copy
import datetime as dt
import os

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.data_entry_flow import FlowManagerIndexView
from homeassistant.helpers.json import json_bytes
from pytest_homeassistant.common import MockConfigEntry

from custom_components.sprink_o_matic import diagnostics, settings_edit
from custom_components.sprink_o_matic.const import DOMAIN, ENTRY_MINOR_VERSION
from custom_components.sprink_o_matic.core import fields as F
from custom_components.sprink_o_matic.core import messages
from custom_components.sprink_o_matic.core.force import Force, Kind, When
from custom_components.sprink_o_matic.core.messages import render
from custom_components.sprink_o_matic.core.model import Mode
from custom_components.sprink_o_matic.settings_edit import Draft
from tests.damage import Damage, input_places, kinds, places, several, whole

from .conftest import ENTITIES, GENERIC
from .harness import fire
from .test_forms import GROUP_STEPS, shown
from .test_panel import _users

STEP = 1 if os.environ.get("EVERY_DAMAGE") else 12
MONTHS = (1, 6, 12)
WHOLE_CODES = {"no_zones"}           # about the settings as a whole: its reason names what is missing
LATER = {"later": 5}                 # an input nobody knows: beside every wrong thing, it changes nothing
WHOLE = whole({"settings": GENERIC, "entities": ENTITIES | LATER | {
    "zones": {z: inputs | LATER for z, inputs in ENTITIES["zones"].items()}}})
PLACES = [p for p in [*places(WHOLE), *input_places(WHOLE)] if p[:3] != ("settings", "zones", 1)]     # as the first's

pytestmark = pytest.mark.timeout(300)


async def _sets_up(hass: HomeAssistant, d: Damage, entry, caplog) -> bool:
    """It runs, with nothing gone wrong, or stops and names what is wrong."""
    caplog.clear()
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    if entry.state is ConfigEntryState.LOADED:
        assert not [r.getMessage() for r in caplog.records if r.exc_info], d.said
        return True
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"{entry.entry_id}_setup_failed")
    assert entry.state is ConfigEntryState.SETUP_ERROR and issue, (d.said, entry.reason)
    if len(d.at) > 1 and isinstance(d.at[-1], str):
        why = issue.translation_placeholders["why"]
        across = {"run_min": "block_max_min", "dose_max_mm": "dose_min_mm", "dry_pct": "soaked_pct"}.get(
            d.at[-1], d.at[-1])                                              # named by the other, when two disagree
        assert d.at[-1] in why or across in why or "copied zone" in d.said and "used twice: lawn" in why, (d.said, why)
    return False


async def _has_a_night(hass: HomeAssistant, d: Damage, entry, freezer, caplog) -> None:
    """The next night and one forced now are planned, and that one begins and takes its steps."""
    rt = entry.runtime_data
    rt.set(mode=Mode.DRY_RUN)
    await rt.async_force_plans({when.value: (Force(Kind.FULL), when) for when in When})
    await rt.async_force(Kind.FULL, When.NOW)
    for _ in range(3):
        freezer.tick(dt.timedelta(minutes=1))
        await fire(hass, background=False)
    assert rt.state.night.night and rt.state.failed is None, (d.said, rt.state.failed)
    assert not [r.getMessage() for r in caplog.records if r.exc_info], d.said


async def _panel_answers(hass: HomeAssistant, d: Damage, entry, admin) -> None:
    await diagnostics.async_get_config_entry_diagnostics(hass, entry)
    zone = next(iter(z["key"] for z in Draft.of(hass, entry).zones), None)
    asks = [{"type": "subscribe"}] + [
        {"type": f"settings/{ask}", "page": page} | ({"zone": zone} if page == "zones" and zone else {}) | typed
        for page in F.PAGES for ask, typed in (("get", {}), ("check", {"values": {}}), ("preview", {"values": {}}))]
    for ask in asks:
        got = await admin.ask(hass, **ask | {"type": f"{DOMAIN}/{ask['type']}"})
        assert got["success"], (d.said, ask, got)


async def _configure_answers(hass: HomeAssistant, d: Damage, entry) -> None:
    flow = hass.config_entries.options

    async def step(r, typed) -> dict:
        r = await flow.async_configure(r["flow_id"], typed)
        json_bytes(FlowManagerIndexView(flow)._prepare_result_json(r))        # as the browser gets it
        return r

    for page in (*GROUP_STEPS, "zones", "inputs", "settings"):
        r = await step(await flow.async_init(entry.entry_id), {"next_step_id": page})
        if page == "zones" and "zone" in shown(r):
            r = await step(r, {"zone": shown(r)["zone"], "action": "edit"})
        try:
            await step(r, shown(r))
        except InvalidData as err:                                           # the page itself marks the field
            assert err.schema_errors, d.said
        flow.async_abort(r["flow_id"])
    before = Draft.of(hass, entry)
    r = await step(await flow.async_init(entry.entry_id), {"next_step_id": "save"})
    if r["type"] is not FlowResultType.CREATE_ENTRY:
        _is_named(before, r["description_placeholders"]["error"], d)
        return flow.async_abort(r["flow_id"])
    await hass.async_block_till_done()
    after = Draft.of(hass, entry)
    assert entry.state is ConfigEntryState.LOADED and not after.left_out, (d.said, entry.reason)
    if F.get(before.settings, "night.max_l") is None:                         # the setup works one out and keeps it
        after.settings["night"]["max_l"] = None
    assert (after.settings, after.entities) == (before.settings, before.entities), d.said


def _is_named(draft: Draft, error: str, d: Damage) -> None:
    """Save's refusal says where each fault is, by a setting's, an input's or a zone's name, and what is wrong there."""
    problems = draft.problems()
    assert problems and error, d.said
    for p in problems:
        assert p.why is not None or p.code != "bad_value", (d.said, p)                # "not a valid value" says nothing
        assert settings_edit._label(p) or settings_edit.zone_of(p) or p.code in WHOLE_CODES, (d.said, p)
    assert render(messages.Message("problem.bad_value")) not in error, (d.said, error)


async def _holds(hass: HomeAssistant, d: Damage, admin, freezer, caplog) -> None:
    """It is set up and has a night in each month; the panel and Configure are asked in one of them, in turn."""
    asked = MONTHS[len(d.said) % len(MONTHS)]
    for month in MONTHS:
        freezer.move_to(dt.datetime(2027, month, 5, 12, tzinfo=dt.UTC))
        entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=copy.deepcopy(d.options),
                                minor_version=ENTRY_MINOR_VERSION)
        entry.add_to_hass(hass)
        if await _sets_up(hass, d, entry, caplog):
            if month == asked:
                await _panel_answers(hass, d, entry, admin)
            await _has_a_night(hass, d, entry, freezer, caplog)
        if month == asked:
            await _configure_answers(hass, d, entry)
        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.parametrize("place", PLACES, ids=lambda p: ".".join(map(str, p)))
async def test_one_wrong_thing_anywhere(hass: HomeAssistant, place, freezer, caplog):
    admin, _ = await _users(hass)
    for d in list(kinds(WHOLE, place))[PLACES.index(place) % STEP::STEP]:
        await _holds(hass, d, admin, freezer, caplog)


@pytest.mark.parametrize("seed", range(36 // STEP))
async def test_several_wrong_things_at_once(hass: HomeAssistant, seed, freezer, caplog):
    admin, _ = await _users(hass)
    for d in several(WHOLE, seed, 40):
        await _holds(hass, d, admin, freezer, caplog)
