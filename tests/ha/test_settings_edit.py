"""The draft of an entry's settings and inputs (F-226, D-45): what it takes, what it refuses and where, what it
stores. The forms over it are in test_forms.py."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic import panel_settings, settings_edit
from custom_components.sprink_o_matic.core import fields as F
from custom_components.sprink_o_matic.core import guard
from custom_components.sprink_o_matic.core import night as night_mod
from custom_components.sprink_o_matic.settings_edit import Draft

from .conftest import ENTITIES
from .test_forms import _setup, shown

GLOBAL = {k: v for k, v in ENTITIES.items() if k != "zones"}
TANK = {"supply_type": "tank", "tank_capacity_l": 800}


def typed(draft: Draft, group: str, zone: str | None = None, **values) -> dict:
    """The group as its page shows it, with `values` typed over."""
    return {f.key: F.shown(draft.settings, f, zone) for f in draft.fields(group)} | values


def refused(problems) -> list[tuple[str, str]]:
    return [(p.path, p.code) for p in problems]


@pytest.fixture
async def draft(hass: HomeAssistant, options) -> Draft:
    return Draft.of(hass, await _setup(hass, options))


async def test_opened_and_stored_untouched_it_changes_nothing(draft: Draft):
    assert not draft.problems()
    assert draft.options() == draft.entry.options


async def test_a_change_is_on_a_copy_until_it_is_taken(draft: Draft):
    change = draft.change("waits", typed(draft, "waits", waits_gust_kmh=30))
    assert not change.problems and draft.settings["waits"]["gust_kmh"] == 25
    draft.take(change)
    assert draft.options()["settings"]["waits"]["gust_kmh"] == 30
    assert draft.entry.options["settings"]["waits"].get("gust_kmh") != 30           # stored by whoever saves


async def test_each_refused_value_is_named_by_its_path(draft: Draft):
    change = draft.change("waits", typed(draft, "waits", waits_gust_kmh=-1, waits_rest_nights=99))
    assert refused(change.problems) == [("waits.gust_kmh", "out_of_range"), ("waits.rest_nights", "out_of_range")]
    change = draft.change("zones", typed(draft, "zones", "lawn", dose_min_mm=12, dose_max_mm=10), "lawn")
    assert refused(change.problems) == [("zones.lawn.dose_min_mm", "dose_order")]


async def test_a_change_answers_only_for_what_it_adds(draft: Draft):
    """A stored value refused since locks no other group; it is named with the whole."""
    draft.settings["budget"]["reading_day"] = 31
    change = draft.change("waits", typed(draft, "waits", waits_gust_kmh=30))
    assert not change.problems
    draft.take(change)
    assert refused(draft.problems()) == [("budget.reading_day", "out_of_range")]


async def test_a_new_entry_answers_group_by_group_then_whole(hass: HomeAssistant, options):
    draft = Draft(hass, {}, {})
    change = draft.change("waits", {})
    assert draft.new and not change.problems                        # the tariff and the zones aren't asked yet
    draft.take(change)
    assert ("zones", "no_zones") in refused(draft.problems())


async def test_zones_are_added_moved_and_removed_with_their_inputs(hass: HomeAssistant, draft: Draft):
    new = {**typed(draft, "zones", "lawn"), "name": "Pots", "valve": 3}
    change = draft.change("zones", new)
    assert not change.problems and change.zone == "zone_1"
    draft.take(change)
    assert not draft.set_zone_inputs("zone_1", {"valve": "switch.valve_3"})
    draft.move_up("zone_1")
    assert [z["key"] for z in draft.zones] == ["lawn", "zone_1", "verge"]
    draft.move_up("lawn")                                           # the first stays the first
    assert [z["key"] for z in draft.zones] == ["lawn", "zone_1", "verge"]
    assert draft.remove_zone("zone_1") == []
    got = draft.options()
    assert got["entities"] == ENTITIES and got["zones_numbered"] == 1            # its number isn't given again


async def test_a_zone_refused_is_not_half_added(draft: Draft):
    change = draft.change("zones", {"name": "lawn"})
    assert change.problems and [z["key"] for z in draft.zones] == ["lawn", "verge"]
    change = draft.change("zones", {**typed(draft, "zones", "lawn"), "name": "Lawn!", "valve": 3})
    assert refused(change.problems) == [("zones.zone_1.name", "duplicate_name")]        # the same entity ids


async def test_a_zone_tonight_needs_stays(draft: Draft, monkeypatch):
    monkeypatch.setattr(Draft, "tonight", lambda self: {"lawn"})
    assert refused(draft.remove_zone("lawn")) == [("zones.lawn", "zone_in_tonight")]
    pasted = {**draft.settings, "zones": [z for z in draft.zones if z["key"] != "lawn"]}
    assert [p.code for p in draft.paste(pasted)] == ["zone_in_tonight"]
    assert draft.zones[0]["key"] == "lawn"


@pytest.mark.parametrize(("change", "where"), [
    ({"notify_action": "light.turn_on"}, ("entities.notify_action", "not_a_notify_action")),
    ({"notify_action": "notify.gone"}, ("entities.notify_action", "unknown_action")),
    ({"notify_data": "loud"}, ("entities.notify_data", "notify_data")),
    ({"rain_daily": None}, ("", "no_rain_source")),
    ({"forecast": "weather.daily"}, ("entities.forecast", "no_hourly_forecast")),
])
async def test_each_refused_input_is_named_by_its_path(hass: HomeAssistant, draft: Draft, change, where):
    hass.states.async_set("weather.daily", "sunny", {"supported_features": 1})
    assert refused(draft.set_inputs({**GLOBAL, **change})) == [where]


@pytest.mark.parametrize(("inputs", "unit", "where"), [
    ({"probes": ["sensor.p"]}, "L", ("entities.zones.lawn.probes", "probe_unit")),
    ({"run_time": "number.p"}, "h", ("entities.zones.lawn.run_time", "run_time_unit")),
])
async def test_a_zones_input_in_a_unit_it_cant_read_is_refused(hass: HomeAssistant, draft: Draft, inputs, unit, where):
    for e in ("sensor.p", "number.p"):
        hass.states.async_set(e, "1", {"unit_of_measurement": unit})
    assert refused(draft.set_zone_inputs("lawn", {"valve": "switch.valve_1", **inputs})) == [where]
    assert draft.entities["zones"] == ENTITIES["zones"]                                 # not taken


@pytest.mark.parametrize(("change", "code"), [
    ({"temperature": None}, "required"), ({"temperature": "light.lamp"}, "bad_value"),
    ({"temperature": ["sensor.t"]}, "bad_value"), ({"temperature": "warm"}, "bad_value"),
    ({"pause_while_on": "switch.gate"}, "bad_value"), ({"temp": "sensor.t"}, "unknown"),
    ({"temperature": "sensor."}, "bad_value"), ({"temperature": "sensor.Outside temp"}, "bad_value"),
])
async def test_an_input_the_table_doesnt_take_is_refused_without_a_form(draft: Draft, change, code):
    assert refused(draft.set_inputs({**GLOBAL, **change})) == [(f"entities.{next(iter(change))}", code)]


@pytest.mark.parametrize(("zone", "inputs", "where"), [
    ("lawn", {}, ("entities.zones.lawn.valve", "required")),
    ("lawn", {"valve": "light.lamp"}, ("entities.zones.lawn.valve", "bad_value")),
    ("lawn", {"valve": "switch.valve_1", "tap": "switch.x"}, ("entities.zones.lawn.tap", "unknown")),
    ("gone", {"valve": "switch.valve_1"}, ("zones.gone", "unknown_zone")),
])
async def test_a_zones_input_the_table_doesnt_take_is_refused_without_a_form(draft: Draft, zone, inputs, where):
    assert refused(draft.set_zone_inputs(zone, inputs)) == [where]
    assert draft.entities["zones"] == ENTITIES["zones"]                                 # not taken


async def test_an_empty_input_is_left_out_by_either_way_of_saving(draft: Draft):
    """The forms give every input of a step at once, the panel only those typed."""
    assert not draft.set_inputs({**GLOBAL, "pressure": None, "pause_while_on": [], "rain_rate": ""})
    assert not draft.set_zone_inputs("lawn", {"valve": "switch.valve_1", "probes": [], "soil": None})
    whole = draft.options()["entities"]
    assert not {"pressure", "pause_while_on", "rain_rate"} & set(whole)
    assert whole["zones"]["lawn"] == {"valve": "switch.valve_1"}
    typed_ = Draft.of(draft.hass, draft.entry)
    assert not typed_.change_inputs({"rain_rate": None, "pressure": "", "pause_while_on": []})
    assert not typed_.change_inputs({k: None for k in ENTITIES["zones"]["lawn"] if k != "valve"}, "lawn")
    assert typed_.options()["entities"] == whole


async def test_the_coverage_accepted_is_of_what_is_stored(hass: HomeAssistant, options, monkeypatch):
    """The update step stores the run maximum while Configure is open: a coverage accepted is with that one."""
    monkeypatch.setattr(settings_edit, "block_max_pending", lambda *_: True)
    options["settings"].pop("waits", None)
    entry, accepted = await _setup(hass, options), []
    hass.config_entries.async_update_entry(entry, options=options)                      # as before its first start
    draft = Draft.of(hass, entry)
    assert draft.options()["settings"]["waits"] == {}                                   # still the step's to write
    stored = F.copy(dict(entry.options))
    stored["settings"].setdefault("waits", {})["block_max_min"] = 5
    hass.config_entries.async_update_entry(entry, options=stored)
    monkeypatch.setattr(entry.runtime_data, "accept_coverage", accepted.append)
    draft.tell_runtime(coverage_accepted=True)
    assert [s.waits.block_max_min for s in accepted] == [5] == [draft.options()["settings"]["waits"]["block_max_min"]]


START, END = {"at": "00:05:00"}, {"sun": "sunrise"}                       # what an edge starts from by default


@pytest.mark.parametrize("offset", [0, 30])
@pytest.mark.parametrize(("edge", "stored", "typed_", "gets"), [
    ("start", {"at": "22:00:00"}, {"at": None}, START), ("start", {"sun": "sunset"}, {"sun": None}, START),
    ("end", {"at": "06:00:00"}, {"at": None}, END), ("end", {"sun": "sunset"}, {"sun": None}, END),
    ("start", {"at": "22:00:00"}, {"at": None, "sun": "sunset"}, {"sun": "sunset"}),
    ("start", {"sun": "sunset"}, {"at": "22:00:00", "sun": None}, {"at": "22:00:00"}),
    ("end", {"at": "06:00:00"}, {"at": None, "sun": "sunrise"}, {"sun": "sunrise"}),
    ("end", {"sun": "sunrise"}, {"at": "06:00:00", "sun": None}, {"at": "06:00:00"})], ids=str)
async def test_a_window_edge_left_without_a_time_or_a_sun_event_gets_its_default_one(
        hass: HomeAssistant, options, edge, stored, typed_, gets, offset):
    """In Configure and on the panel's page, which send the offset they show, 0 too; and an edge given one has it."""
    options["settings"]["window"] = {edge: stored | {"offset_min": offset}}
    entry = await _setup(hass, options)
    typed_ = {f"window_{edge}_{k}": v for k, v in typed_.items()}
    draft = Draft.of(hass, entry)
    change = draft.change("window", typed(draft, "window", **typed_))
    panel = Draft.of(hass, entry)
    assert not change.problems and not panel_settings.edit(panel, "window", None, typed_).problems
    assert change.settings["window"][edge] == gets | {"offset_min": offset} == panel.settings["window"][edge]
    flow = hass.config_entries.options
    r = await flow.async_configure((await flow.async_init(entry.entry_id))["flow_id"], {"next_step_id": "window"})
    form = {k: v for k, v in (shown(r) | typed_).items() if v is not None}
    assert (await flow.async_configure(r["flow_id"], form))["type"] is FlowResultType.MENU


async def test_a_window_no_night_of_the_year_can_use_is_refused_in_its_group_and_in_the_yaml(draft: Draft):
    over = {"start": {"at": "20:00"}, "end": {"sun": "sunset", "offset_min": 180}}          # into the next night
    values = {"window_start_at": "20:00", "window_start_sun": None, "window_start_offset_min": 0,
              "window_start_earliest": None, "window_end_at": None, "window_end_sun": "sunset",
              "window_end_offset_min": 180, "window_end_latest": None}
    change = draft.change("window", typed(draft, "window", **values))
    assert refused(change.problems) == [("window.end.at", "window_into_next_night")]
    assert refused(draft.paste({**draft.settings, "window": over})) == [("window.end.at", "window_into_next_night")]


async def test_a_site_never_set_and_a_stray_zones_inputs_arent_stored(hass: HomeAssistant, options):
    del options["settings"]["site"]
    draft = Draft.of(hass, await _setup(hass, options))
    draft.entities["zones"]["gone"] = {"valve": "switch.valve_9"}
    draft.drop_stray_inputs()
    stored = draft.options()
    assert "site" not in stored["settings"] and set(stored["entities"]["zones"]) == {"lawn", "verge"}


async def test_two_zones_may_trade_valves_but_not_share_one(draft: Draft):
    """In Configure a zone at a time, so it is the whole that must be right."""
    assert not draft.set_zone_inputs("lawn", {"valve": "switch.valve_2"})
    assert refused(draft.problems()) == [("entities.zones.lawn.valve", "valve_shared"),
                                         ("entities.zones.verge.valve", "valve_shared")]
    assert not draft.set_zone_inputs("verge", {"valve": "switch.valve_1"}) and not draft.problems()


async def test_a_valve_shared_since_before_the_rule_locks_nothing(hass: HomeAssistant, options):
    """Stored by an older version: only a sharing the change adds is refused, in Configure as in the panel."""
    options["entities"]["zones"]["verge"]["valve"] = "switch.valve_1"
    draft = Draft.of(hass, await _setup(hass, options))
    draft.take(draft.change("zones", typed(draft, "zones", "lawn", name="Front"), "lawn"))
    assert not draft.problems() and not draft.change_inputs({"probes": None}, "verge")
    draft.take(draft.change("zones", {**typed(draft, "zones", "lawn"), "name": "Pots", "valve": 3}))
    assert not draft.set_zone_inputs("zone_1", {"valve": "switch.valve_1"})
    assert ("entities.zones.zone_1.valve", "valve_shared") in refused(draft.problems())


async def test_a_new_entrys_zone_cant_take_anothers_valve(hass: HomeAssistant, options):
    draft = Draft(hass, options["settings"], {"zones": {"lawn": {"valve": "switch.valve_1"}}})
    assert refused(draft.set_zone_inputs("verge", {"valve": "switch.valve_1"})) == [
        ("entities.zones.verge.valve", "valve_shared")]


async def test_a_pass_that_began_while_configure_was_open_keeps_its_valve(draft: Draft, monkeypatch):
    assert not draft.set_zone_inputs("lawn", {"valve": "switch.valve_9"})
    rt = draft.entry.runtime_data
    night = night_mod.NightState(night=dt.date(2026, 12, 10), phase=night_mod.Phase.WATERING, owed_l={"lawn": 100.0},
                                 watering=night_mod.Watering("lawn", 1, dt.datetime(2026, 12, 10, tzinfo=dt.UTC),
                                                              5, 25))
    monkeypatch.setattr(rt, "state", dataclasses.replace(rt.state, night=night))
    assert refused(draft.problems()) == [("entities.zones.lawn.valve", "valve_running")]
    draft.settings["zones"] = [z for z in draft.zones if z["key"] != "lawn"]
    assert [p.code for p in draft.problems()] == ["zone_in_tonight"]


@pytest.mark.parametrize(("ours", "reads", "held"), [
    ({"seen_on": True}, "on", True),                                    # closing late, or stuck
    ({"seen_on": True, "left_open": True}, "on", True),
    ({"seen_on": True}, "off", False), ({"seen_on": True}, "unavailable", False),        # a dead one can be replaced
    ({}, "off", True),                                                  # just asked open: its report is on its way
    ({"opened": -night_mod.OPEN_TIMEOUT}, "off", False),                # it never opened
    ({"entity": "switch.old", "seen_on": True}, "on", False),           # the valve it had before
])
async def test_a_valve_of_ours_still_open_keeps_its_zone(draft: Draft, monkeypatch, ours, reads, held):
    """With no pass under way (the night cut, or stopped for a valve that didn't close): our record of the valve goes
    by its zone, so with another valve, or no zone, its water isn't booked and nothing watches it any more."""
    rt, now = draft.entry.runtime_data, dt_util.utcnow()
    o = guard.Ours(1, now + ours.pop("opened", dt.timedelta()), entity=ours.pop("entity", "switch.valve_1"), **ours)
    monkeypatch.setattr(rt, "state", dataclasses.replace(rt.state, ours={"lawn": o}))
    draft.hass.states.async_set("switch.valve_1", reads)
    without = {**draft.settings, "zones": [z for z in draft.zones if z["key"] != "lawn"]}
    assert not draft.change_inputs({"probes": ["sensor.p"]}, "lawn") and not draft.problems()
    others = [Draft.of(draft.hass, draft.entry) for _ in range(2)]
    for got in (draft.change_inputs({"valve": "switch.valve_9"}, "lawn"), others[0].paste(without),
                others[1].remove_zone("lawn")):
        assert [p.code for p in got] == (["valve_running"] if held else [])
    draft.entities["zones"]["lawn"]["valve"] = "switch.valve_9"                # taken before it opened: refused at Save
    assert [p.code for p in draft.problems()] == (["valve_running"] if held else [])


async def test_the_settings_and_the_inputs_are_checked_together(draft: Draft):
    """A tank needs a way to be counted: its fill rate (a setting) or a sensor (an input)."""
    draft.take(draft.change("tank", typed(draft, "tank", **TANK, tank_fill_lpm=None)))
    assert refused(draft.problems()) == [("supply.type", "tank_needs_a_count")]
    assert refused(draft.set_inputs(GLOBAL)) == [("supply.type", "tank_needs_a_count")]
    assert not draft.set_inputs({**GLOBAL, "tank_level": "sensor.level"}) and not draft.problems()


async def test_the_runtime_heeds_the_tanks_sensor_only_when_the_tank_was_edited(draft: Draft, monkeypatch):
    heard = []
    monkeypatch.setattr(draft.entry.runtime_data, "heed_tank_sensor", lambda: heard.append(True))
    draft.take(draft.change("waits", typed(draft, "waits", waits_gust_kmh=30)))
    draft.tell_runtime(coverage_accepted=False)
    assert not heard
    draft.take(draft.change("tank", typed(draft, "tank")))                              # saved as it was: on purpose
    draft.tell_runtime(coverage_accepted=False)
    assert heard


@pytest.mark.parametrize("value", ["", None, [], [[1]], {"a": 1}, "x y", 10 ** 400], ids=repr)
async def test_no_malformed_value_pasted_is_a_crash(hass: HomeAssistant, options, value):
    """Every row of the settings, as an entry's and as a new one's: taken, or refused by its path."""
    stored = Draft.of(hass, await _setup(hass, options)).settings
    for f in F.FIELDS:
        for entry in (None, hass.config_entries.async_entries()[0]):
            draft = Draft(hass, {}, {}, entry=entry) if entry is None else Draft.of(hass, entry)
            data = F.copy(stored)
            F._places(data, f)[0][0][f.name] = value
            before = F.copy(draft.settings)
            if problems := draft.paste(data):
                assert draft.settings == before
                assert all(p.path.startswith(f.path.split(".")[0]) for p in problems), problems


async def test_pasted_text_a_field_would_take_is_stored_in_its_plain_form(draft: Draft):
    data = F.copy(draft.settings)
    data["zones"][0]["valve"], data["window"]["start"] = "3", "1:30"
    assert not draft.paste(data)
    assert draft.zones[0]["valve"] == 3 and draft.settings["window"]["start"] == {"at": "01:30:00"}
