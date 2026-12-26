"""The settings view's commands (F-232 stage 4): administrators only, each page from the tables, refused by field,
the plan before saving, and what a save asks first."""
import copy
import datetime as dt
import json
import os
import pathlib
import re

import pytest
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic import panel_settings
from custom_components.sprink_o_matic.core import fields as F
from custom_components.sprink_o_matic.core import input_table, messages
from custom_components.sprink_o_matic.core.force import Kind, When
from custom_components.sprink_o_matic.settings_edit import Draft

from .conftest import ENTITIES
from .harness import World
from .test_panel import Client, _users
from .test_probes import with_probe

GUST = {"waits_gust_kmh": 30}


@pytest.fixture
async def admin(hass: HomeAssistant, world: World, options) -> Client:
    await world.install(options)
    return (await _users(hass))[0]


async def _ask(client: Client, command: str, **msg) -> dict:
    got = await client.ask(client.conn.hass, type=f"sprink_o_matic/settings/{command}", **msg)
    return got["result"] if got["success"] else got["error"]


async def _page(client: Client, page: str, zone: str | None = None, **msg) -> dict:
    return (await _ask(client, "get", page=page, zone=zone, **msg))["page"]


async def _save(client: Client, page: str, values: dict | None = None, zone: str | None = None, **msg) -> dict:
    seen = {} if page == "zones" and zone is None else {"seen": (await _page(client, page, zone))["seen"]}
    return await _ask(client, "save", page=page, zone=zone, values=values or {}, **(seen | msg))


async def _accept(client: Client, page: str, values: dict | None = None, zone: str | None = None, **msg) -> dict:
    """Saved, saying yes to its question if it has one."""
    got = await _save(client, page, values, zone, **msg)
    return await _save(client, page, values, zone, confirm=got["confirm"], **msg) if got["status"] == "ask" else got


def _values(page: dict) -> dict:
    return {f["key"]: f["value"] for f in page["fields"]}


async def test_soil_and_sprinkler_types_only_change_what_the_waits_page_suggests(admin: Client, world: World):
    """F-235: set on the site's and a zone's page; the waits page then says each zone's figure, in the language."""
    assert len((await _page(admin, "waits"))["says"]) == 6                                 # the whole table
    plan = (await _ask(admin, "preview", page="site", values={"site_soil": "clay"}))["plans"]
    assert plan["now"] == plan["changed"]
    assert (await _save(admin, "site", {"site_soil": "clay"}))["status"] == "saved"
    assert (await _accept(admin, "zones", {"soil": "sand", "sprinkler": "rotor"}, "lawn"))["status"] == "saved"
    assert (await _page(admin, "waits"))["says"][1:] == [
        "Lawn (sand): about 60 min with rotors.", "Verge (clay): about 6–8 min with spray heads, 13 min with rotors."]
    assert "arena" in (await _page(admin, "waits", language="es"))["says"][1]
    s = world.entry.runtime_data.settings
    assert (s.site.soil, s.zone("lawn").sprinkler, s.zone("verge").soil) == ("clay", "rotor", None)


# ---- who, and what is shown -----------------------------------------------------------------------

async def test_every_command_is_for_administrators_only(hass: HomeAssistant, world: World, options):
    """Q-104: reading included. Hiding the view is only looks; this is the gate."""
    await world.install(options)
    _, user = await _users(hass)
    before = copy.deepcopy(dict(world.entry.options))
    for command in ("get", "check", "preview", "save"):
        msg = {} if command == "get" else {"page": "waits", "values": GUST}
        assert (await _ask(user, command, **msg))["code"] == "unauthorized", command
    assert world.entry.options == before and len(panel_settings.COMMANDS) == 4


async def test_every_setting_and_input_is_on_one_page(admin: Client):
    got = await _ask(admin, "get")
    assert got["page"] is None and got["zones"] == [{"key": "lawn", "name": "Lawn"}, {"key": "verge", "name": "Verge"}]
    keys = [f["key"] for p in got["pages"] for f in (
        await _page(admin, p["page"], "lawn" if p["page"] == "zones" else None))["fields"]]
    assert len(keys) == len(set(keys))
    assert set(keys) == {f.key for f in F.FIELDS if f.path != "zones.*.key"} | {
        f"entities.{i.key}" for i in (*input_table.GLOBAL, *input_table.ZONE)} | {
        "entities.notify_action", "entities.notify_data"}


@pytest.mark.parametrize("language", ["en", "es", "es-419"])
async def test_every_word_of_every_page_is_translated(admin: Client, language):
    for page in F.PAGES:
        got = await _page(admin, page, "lawn" if page == "zones" else None, language=language)
        said = [got["title"], got["about"], *(got["more"] or {"says": "-"}).values(),
                *(f[k] for f in got["fields"] for k in ("label", "help")),
                *(c["label"] for f in got["fields"] for c in f.get("choices") or ())]
        assert all(said) and not [w for w in said if w.startswith(("options.", "selector.", "settings."))], page
        assert len(got["about"]) <= 200 and (got["more"] is not None) == F.PAGES[page].more, page


async def test_the_list_says_what_each_page_is_for(admin: Client):
    got = await _ask(admin, "get")
    assert [(p["page"], p["about"]) for p in got["pages"]] == [
        (p, messages.EN[f"settings.about.{p}"]) for p in F.PAGES]


def test_every_page_of_the_settings_has_its_line_and_its_place_in_the_manual():
    """docs/UX.md, 3: a page without its line, or whose link leads nowhere, can't be added."""
    assert tuple(F.PAGES) == (*F.GROUPS, F.INPUTS)
    assert {k.removeprefix("settings.about.") for k in messages.EN if k.startswith("settings.about.")} == set(F.PAGES)
    assert {k.removeprefix("settings.more.") for k in messages.EN if k.startswith("settings.more.")} == {
        p for p, x in F.PAGES.items() if x.more}
    manual = (pathlib.Path(__file__).parents[2] / "docs" / "manual" / "setup.md").read_text()
    heads = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", manual, re.M)}
    assert {x.manual for x in F.PAGES.values()} <= heads


def test_only_what_needs_it_explains_its_options():
    """An option's line is one of a setting there is, and all of the setting's options have one, or none."""
    said = {k.removeprefix("settings.option.") for k in messages.EN if k.startswith("settings.option.")}
    of = {f.key: f.choices for f in F.FIELDS if any(k.startswith(f"{f.key}.") for k in said)}
    assert said == {f"{key}.{c}" for key, choices in of.items() for c in choices}


async def test_a_page_shows_the_value_the_default_and_what_was_changed(admin: Client, world: World):
    waits = {f["key"]: f for f in (await _page(admin, "waits"))["fields"]}
    assert (waits["waits_gust_kmh"]["value"], waits["waits_gust_kmh"]["changed"]) == (25, False)
    assert (await _save(admin, "waits", GUST))["status"] == "saved"
    waits = {f["key"]: f for f in (await _page(admin, "waits"))["fields"]}
    assert [waits["waits_gust_kmh"][k] for k in ("value", "default", "changed")] == [30, 25, True]
    del world.entry.options["settings"]["site"]                                 # Home Assistant's own location
    site = {f["key"]: f for f in (await _page(admin, "site"))["fields"]}["site_latitude"]
    assert site["value"] is None and site["default"] is None                     # said in words, not as a number
    assert "year" in (await _page(admin, "window"))["says"][0]


# ---- check and preview -----------------------------------------------------------------------------

@pytest.mark.parametrize(("page", "zone", "values", "key", "says"), [
    ("waits", None, {"waits_gust_kmh": 999}, "waits_gust_kmh", "out of range (from 0 to 200 km/h)"),
    ("zones", "lawn", {"dose_min_mm": 12, "dose_max_mm": 10}, "dose_min_mm", "the smallest dose is above the largest"),
    ("zones", "lawn", {"entities.valve": None}, "entities.valve", "required"),
    ("zones", "lawn", {"entities.valve": "light.lamp"}, "entities.valve", "an entity of one of these kinds: switch"),
    ("zones", "lawn", {"entities.probes": "sensor.p"}, "entities.probes", "a list of entities"),
    ("zones", None, {"name": "Pots", "valve": 3, "area_m2": 4}, "entities.valve", "required"),
    ("tank", None, {"tank_fill_lpm": None}, "supply_type", "A tank needs a level sensor"),
    ("tank", None, {"entities.supply_flow": "sensor.f"}, "supply_meter", "With a tank, a supply meter needs its place"),
    ("inputs", None, {"entities.notify_action": "notify.gone"}, "entities.notify_action", "No such action"),
    ("inputs", None, {"entities.rain_daily": None, "entities.forecast": None}, None, "Set a rain sensor"),
])
async def test_a_refusal_is_by_the_pages_own_field(admin: Client, world: World, page, zone, values, key, says):
    world.entry.options["settings"]["supply"] = {"type": "tank"}
    (problem,) = (await _ask(admin, "check", page=page, zone=zone, values=values))["problems"]
    assert problem["key"] == key and problem["says"].startswith(says)
    before = copy.deepcopy(dict(world.entry.options))
    assert (await _save(admin, page, values, zone))["status"] == "refused" and world.entry.options == before


async def test_a_refusal_about_a_zone_elsewhere_names_it(admin: Client, world: World):
    world.entry.options["settings"]["zones"][1]["estimate_lpm"] = None
    got = await _ask(admin, "check", page="tank", values={"entities.supply_flow": "sensor.f", "supply_meter": "pump"})
    (problem,) = got["problems"]
    assert problem["key"] is None and problem["says"].startswith("Verge: A zone with a water meter")


async def test_what_was_wrong_before_on_another_page_locks_nothing(admin: Client, world: World):
    """A notify action gone and a stored value refused since: the other pages save; their own page names them."""
    world.entry.options["entities"]["notify"] = {"action": "notify.gone"}
    world.entry.options["settings"]["zones"][1]["estimate_lpm"] = 0.005
    assert (await _save(admin, "inputs", {"entities.pressure": "sensor.p"}))["status"] == "saved"
    assert world.entry.options["entities"]["pressure"] == "sensor.p"
    again = await _ask(admin, "check", page="inputs", values={"entities.notify_action": "notify.gone"})
    assert [p["key"] for p in again["problems"]] == ["entities.notify_action"]


async def test_a_tank_already_without_a_count_locks_no_other_page(admin: Client, world: World):
    world.entry.options["settings"]["supply"] = {"type": "tank"}
    del world.entry.options["settings"]["tank"]["fill_lpm"]
    assert (await _save(admin, "waits", GUST))["status"] == "saved"


async def test_a_field_of_another_page_or_none_is_refused(admin: Client):
    for page, values in (("tank", GUST), ("waits", {"nothing": 1})):
        assert (await _ask(admin, "check", page=page, values=values))["code"] == "invalid_format"
    assert (await _ask(admin, "check", page="zones", zone="gone", values={}))["code"] == "not_found"
    assert (await _ask(admin, "check", page="waits", zone="lawn", values={}))["code"] == "not_found"


async def test_the_preview_is_the_plan_the_saved_settings_give(admin: Client, world: World):
    """Both plans by the planner; nothing is stored, and once saved the plan is the one shown."""
    before, state = copy.deepcopy(dict(world.entry.options)), world.rt.state
    values = {"dose_max_mm": 6}
    plans = (await _ask(admin, "preview", page="zones", zone="lawn", values=values))["plans"]
    assert world.entry.options == before and world.rt.state == state
    now, then = ({z["key"]: z["litres"] for z in plans[k]["zones"]} for k in ("now", "changed"))
    assert now["lawn"] == round(world.rt.state.plan.summary.delivered_l["lawn"]) > then["lawn"] > 0
    assert (await _save(admin, "zones", values, "lawn"))["status"] == "saved"
    await world.rt.async_refresh_plan()
    assert round(world.rt.state.plan.summary.delivered_l["lawn"]) == then["lawn"]


async def _next_litres(world: World) -> dict:
    await world.rt.async_refresh_plan()
    return {z: round(v) for z, v in world.rt.state.plan.summary.delivered_l.items() if v}


async def _previewed(client: Client, world: World, page: str, values: dict, zone: str | None = None) -> None:
    """The plan shown for the change is another, and the one the saved settings then give."""
    before = await _next_litres(world)
    plans = (await _ask(client, "preview", page=page, zone=zone, values=values))["plans"]
    now, then = ({z["key"]: z["litres"] for z in plans[k]["zones"] if z["litres"]} for k in ("now", "changed"))
    assert (await _accept(client, page, values, zone))["status"] == "saved"
    assert now == before != then == await _next_litres(world)


async def test_the_preview_reads_the_forecast_the_new_settings_use(hass: HomeAssistant, world: World, options):
    """Only the `expected` spread asks for the daily forecast: here a wet week, so fewer nights share the money."""
    async def forecast(call):
        days = [dt_util.now(world.tz) + dt.timedelta(days=i) for i in range(7)] if call.data["type"] == "daily" else []
        rows = [{"datetime": d.isoformat(), "temperature": 12, "templow": 10, "precipitation": 9} for d in days]
        return {"weather.home": {"forecast": rows}}
    options["settings"] |= {"supply": {"type": "unlimited"}}
    options["settings"]["budget"] |= {"summer": 500, "winter": 500, "spread": "calendar"}
    options["settings"]["night"]["catch_up_factor"] = 1                          # an even part, no more
    await world.install(options)
    hass.services.async_register("weather", "get_forecasts", forecast, supports_response=SupportsResponse.ONLY)
    await _previewed((await _users(hass))[0], world, "budget", {"budget_spread": "expected"})


async def test_the_preview_reads_the_probes_by_the_new_settings(hass: HomeAssistant, world: World, options):
    with_probe(world, options, trust=100, reading=20)
    options["settings"] |= {"supply": {"type": "unlimited"}}
    await world.install(options)
    await world.minutes(2)
    await _previewed((await _users(hass))[0], world, "zones", {"soaked_pct": 60}, "lawn")


async def test_the_preview_says_when_it_cant_tell(admin: Client, world: World):
    world.hass.states.async_set("sensor.probe", "30", {"unit_of_measurement": "%"})
    got = await _ask(admin, "preview", page="zones", zone="lawn", values={"entities.probes": ["sensor.probe"]})
    assert got["plans"] is None and got["note"].startswith("The plan can't be worked out") and not got["problems"]
    got = await _ask(admin, "preview", page="tank", values={"entities.tank_level": "sensor.level"})
    assert got["plans"] is None and got["note"] and not got["problems"]                        # a count, not a sensor
    got = await _ask(admin, "preview", page="waits", values=GUST)
    assert got["plans"] and got["note"] is None


async def test_the_preview_of_a_new_zone_and_of_a_refused_change(admin: Client):
    values = {"name": "Pots", "valve": 3, "area_m2": 4, "entities.valve": "switch.valve_3"}
    got = await _ask(admin, "preview", page="zones", values=values)
    assert [z["name"] for z in got["plans"]["changed"]["zones"]] == ["Lawn", "Verge", "Pots"]
    assert (await _ask(admin, "preview", page="waits", values={"waits_gust_kmh": -1}))["plans"] is None


# ---- save ------------------------------------------------------------------------------------------

async def test_a_save_is_stored_as_configure_stores_it_and_used_at_once(admin: Client, hass, world: World):
    got = await _save(admin, "waits", {**GUST, "entities.pause_while_on": ["switch.pump"]})
    assert (got["status"], got["changed"], got["asks"]) == ("saved", True, [])
    assert world.entry.options["settings"]["waits"]["gust_kmh"] == 30
    assert world.entry.options["entities"] == ENTITIES | {k: v for k, v in world.entry.options["entities"].items()
                                                          if k not in ENTITIES} | {"pause_while_on": ["switch.pump"]}
    assert world.rt.settings.waits.gust_kmh == 30                                   # reloaded
    assert not Draft.of(hass, world.entry).problems()
    assert (await _save(admin, "waits", {"waits_gust_kmh": None}))["changed"]       # emptied: the default, not stored
    assert "gust_kmh" not in world.entry.options["settings"].get("waits", {})


async def test_a_save_that_changes_nothing_stores_the_short_form_as_configure_does(hass: HomeAssistant, world: World,
                                                                                   options):
    """The stored settings may have a default written out (an older release's, or a file's): both drop it, and the
    panel doesn't reload for it."""
    options["settings"]["supply"] = {"type": "tank"}
    options["settings"]["waits"] = {**options["settings"].get("waits", {}), "gust_kmh": 25}
    await world.install(options)
    admin, rt, start = (await _users(hass))[0], world.rt, copy.deepcopy(dict(world.entry.options))
    got = await _save(admin, "budget", {"notices_summary": None})
    assert (got["status"], got["changed"]) == ("saved", False) and world.rt is rt
    by_panel = copy.deepcopy(dict(world.entry.options))
    assert "gust_kmh" not in by_panel["settings"]["waits"]
    hass.config_entries.async_update_entry(world.entry, options=start)
    r = await hass.config_entries.options.async_init(world.entry.entry_id)
    await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "save"})
    await hass.async_block_till_done()
    assert json.dumps(dict(world.entry.options), sort_keys=True) == json.dumps(by_panel, sort_keys=True)


async def test_a_page_changed_elsewhere_meanwhile_is_not_overwritten(admin: Client, world: World):
    seen = (await _page(admin, "waits"))["seen"]
    assert (await _save(admin, "tank", {"tank_reserve_l": 123}))["status"] == "saved"       # another page: no matter
    assert (await _ask(admin, "save", page="waits", values=GUST, seen=seen))["status"] == "saved"
    got = await _ask(admin, "save", page="waits", values={"waits_gust_kmh": 40}, seen=seen)
    assert got == {"status": "stale"} and world.rt.settings.waits.gust_kmh == 30
    assert world.rt.settings.tank.reserve_l == 123
    assert (await _ask(admin, "save", page="waits", values=GUST))["code"] == "invalid_format"           # no `seen`


async def test_zones_added_moved_and_removed(admin: Client, world: World):
    new = {"name": "Pots", "valve": 3, "area_m2": 4, "entities.valve": "switch.valve_3"}
    got = await _save(admin, "zones", new)
    assert (got["status"], got["zone"]) == ("saved", "zone_1")
    assert world.entry.options["entities"]["zones"]["zone_1"] == {"valve": "switch.valve_3"}
    assert (await _save(admin, "zones", zone="zone_1", action="up"))["status"] == "saved"
    assert [z.key for z in world.rt.settings.zones] == ["lawn", "zone_1", "verge"]
    asked = await _save(admin, "zones", zone="zone_1", action="remove")
    assert asked["status"] == "ask" and asked["asks"] == [
        "Remove Pots? Its settings and entities go, and what is known of its deficit. Its past runs stay in the books."]
    assert (await _save(admin, "zones", zone="zone_1", action="remove", confirm=asked["confirm"]))["status"] == "saved"
    assert [z.key for z in world.rt.settings.zones] == ["lawn", "verge"]
    assert "zone_1" not in world.entry.options["entities"]["zones"]
    for wrong in ({"page": "waits"}, {"page": "zones"}):
        assert (await _ask(admin, "save", action="remove", seen="", **wrong))["code"] == "invalid_format"


async def test_the_site_page_says_what_is_in_use(admin: Client, world: World):
    rest = "What is left empty here is Home Assistant's own location, where sunrise always comes from."
    assert (await _page(admin, "site"))["says"] == [f"In use: -30, -60, 10 m. {rest}"]
    got = await _ask(admin, "check", page="site", values={"site_latitude": None})
    assert got["says"] == [f"In use: {world.hass.config.latitude:g}, -60, 10 m. {rest}"]


async def test_a_month_left_out_of_twelve_is_refused_as_such(admin: Client):
    got = await _ask(admin, "check", page="budget", values={"budget_et0_normal": [1] * 6 + [None] * 2 + [2] * 4})
    assert [(p["key"], p["says"]) for p in got["problems"]] == [
        ("budget_et0_normal", "12 numbers, January to December")]


async def test_a_zone_tonight_needs_isnt_removed(admin: Client, world: World):
    await world.until(dt.time(0, 10))
    assert world.rt.state.night.watering
    zone = world.rt.state.night.watering.zone
    got = await _save(admin, "zones", zone=zone, action="remove")
    assert got["status"] == "refused" and got["problems"][0]["says"].startswith("Tonight's night still waters")


async def test_coverage_left_short_asks_once_and_saved_is_accepted(admin: Client, world: World):
    """F-227, D-62: as in Configure."""
    slow = {"tank_fill_lpm": 0.1, "supply_type": "tank"}
    got = await _save(admin, "tank", slow)
    assert got["status"] == "ask" and "hottest month" in got["asks"][0]
    assert world.rt.settings.tank.fill_lpm == 40
    assert (await _save(admin, "tank", slow, confirm=got["confirm"]))["status"] == "saved"
    assert world.rt.settings.tank.fill_lpm == 0.1 and "coverage_short" in world.rt.state.dismissed


async def test_a_site_far_from_home_assistants_asks(admin: Client, world: World):
    got = await _save(admin, "site", {"site_latitude": world.hass.config.latitude + 1})
    assert got["status"] == "ask" and "km from Home Assistant's location" in got["asks"][0]


async def test_a_force_waiting_is_named_and_cancelled_by_a_save(admin: Client, world: World):
    """The owner's (2026-12-23): a save that changes something says a force is set, and cancels it."""
    await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    seen = (await _page(admin, "waits"))["seen"]

    async def save(values, **msg):
        return await _ask(admin, "save", page="waits", values=values, seen=seen, **msg)
    assert (await save({"waits_gust_kmh": -1}))["status"] == "refused"
    same = await save({"waits_gust_kmh": 25})
    assert (same["status"], same["changed"]) == ("saved", False)                            # nothing changed
    assert world.rt.state.forced
    asked = await save(GUST)
    assert asked["status"] == "ask" and asked["asks"] == [
        "Force full, 4 mm is set for the night of 2026-12-17. Saving cancels it."]
    await world.rt.async_force(Kind.FORCE, When.TONIGHT)                       # another, between the two
    again = await save(GUST, confirm=asked["confirm"])
    assert again["status"] == "ask" and again["asks"][0].startswith("Force is set")
    assert world.rt.state.forced and world.rt.settings.waits.gust_kmh == 25
    world.events.clear()
    assert (await save(GUST, confirm=again["confirm"]))["status"] == "saved"
    assert world.rt.state.forced is None and world.rt.settings.waits.gust_kmh == 30
    (told,) = [e for e in world.events if e["type"] == "force_cancelled"]
    assert told["reason"] == "settings_changed" and told["night"] == "2026-12-17"
    assert any("the settings changed" in line for line in world.log)


@pytest.mark.parametrize(("page", "zone", "how"), [("waits", None, {"values": GUST}), ("budget", None, {}),
                                                   ("zones", "verge", {"action": "up"})])
async def test_a_save_asks_before_it_loses_what_it_cant_read(admin: Client, world: World, page, zone, how):
    """A value no page can show is left out (F-226): on that page or on another, never without a word."""
    options = F.copy(dict(world.entry.options))
    options["settings"].setdefault("budget", {})["margin"] = "lots"
    admin.conn.hass.config_entries.async_update_entry(world.entry, options=options)
    asked = await _save(admin, page, how.get("values"), zone, **{k: v for k, v in how.items() if k != "values"})
    assert asked["status"] == "ask" and "a number (stored: lots)" in asked["asks"][0] and asked["changed"]
    assert world.entry.options["settings"]["budget"]["margin"] == "lots"
    assert (await _accept(admin, page, how.get("values"), zone,
                          **{k: v for k, v in how.items() if k != "values"}))["status"] == "saved"
    assert "margin" not in world.entry.options["settings"]["budget"]


async def test_the_preview_drops_the_force_the_save_would(admin: Client, world: World):
    await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    got = await _ask(admin, "preview", page="waits", values=GUST)
    assert got["asks"] and world.rt.state.forced
    now, then = got["plans"]["now"], got["plans"]["changed"]
    assert {z["mm"] for z in now["zones"]} == {4.0} and {z["mm"] for z in then["zones"]} != {4.0}


async def test_saving_while_it_waters_asks_then_the_night_goes_on(admin: Client, world: World):
    await world.select("select.sprink_o_matic_mode", "live")
    await world.until(dt.time(0, 10))
    night = world.rt.state.night
    assert night.watering
    got = await _save(admin, "waits", GUST)
    assert got["status"] == "ask" and got["asks"][0].startswith("It is watering now")
    assert (await _save(admin, "waits", GUST, confirm=got["confirm"]))["status"] == "saved"
    after = world.rt.state.night
    assert (after.night, after.phase) == (night.night, night.phase) and world.rt.settings.waits.gust_kmh == 30
    await world.until(dt.time(8, 0))
    last = world.rt.state.nights[-1]
    assert last.night == night.night and not last.stopped and sum(last.delivered_l.values()) > 0


async def _through(client: Client, page: str, values: dict, zone: str | None = None) -> dict:
    """Saved past its question: what was asked."""
    asked = await _save(client, page, values, zone)
    assert asked["status"] == "ask", asked
    assert (await _save(client, page, values, zone, confirm=asked["confirm"]))["status"] == "saved"
    return asked


@pytest.mark.parametrize(("page", "zone", "values"), [
    ("window", None, {"window_end_at": "01:30:00", "window_end_sun": None, "window_end_offset_min": 0,
                      "window_end_latest": None}),
    ("budget", None, {"night_max_l": 600}),
    ("budget", None, {"budget_summer": 1, "budget_winter": 1, "budget_year": 1}),
    ("zones", "lawn", {"area_m2": 40}),
    ("zones", "lawn", {"dose_max_mm": 5}),
], ids=str)
async def test_a_change_while_it_waters_holds_for_the_rest_of_that_night(admin: Client, world: World, page, zone,
                                                                         values):
    """D-68, "asks first, then applies at once": what the night decided at its start too. No valve is left open, and
    a pass under way ends as planned."""
    await world.go_live()
    await world.until(dt.time(0, 10))
    n = world.rt.state.night
    assert n.watering.zone == "lawn" and n.watering.seen_open
    asked = await _through(admin, page, values, zone)
    assert asked["asks"][0].startswith("It is watering now")
    now = world.rt.state.night
    assert now.watering == n.watering and any("rest of the night" in line for line in world.log)
    end = dt_util.now(world.tz).replace(hour=1, minute=30, second=0)
    if page == "window":
        assert now.window_end == end
    else:
        assert sum(now.owed_l.values()) < sum(n.owed_l.values())
    planned = sum(now.owed_l.values())
    await world.until(dt.time(8, 0))
    last = world.rt.state.nights[-1]
    given = sum(last.delivered_l.values())
    assert last.night == n.night and given > 0 and all(
        world.hass.states.get(f"switch.valve_{i}").state == "off" for i in (1, 2))
    if page == "window":
        assert max(p.end for p in last.passes) <= end
    else:                                                   # what is left under a minimum pass (125 L) is dropped
        assert planned - 126 < given < planned + 1, (planned, given)


async def test_between_passes_it_is_not_said_to_be_watering(admin: Client, world: World):
    await world.go_live()
    await world.until(dt.time(0, 10))
    while world.rt.state.night.watering:
        await world.minutes(1)
    assert (await _save(admin, "waits", GUST))["asks"] == [
        "Tonight's watering isn't over. The change applies at once, for the rest of the night too."]


async def test_a_sensor_that_decides_the_night_is_said_to_count_from_the_next(admin: Client, world: World):
    await world.go_live()
    await world.until(dt.time(0, 10))
    world.hass.states.async_set("sensor.probe", "30", {"unit_of_measurement": "%"})
    assert "already decided" in (await _save(admin, "zones", {"entities.probes": ["sensor.probe"]}, "verge"))["asks"][1]
    assert len((await _save(admin, "inputs", {"entities.device_online": None}))["asks"]) == 1


async def test_the_valve_of_a_pass_under_way_isnt_changed(admin: Client, world: World):
    """The old one would be left open: the night watches a zone's valve by its zone."""
    await world.go_live()
    await world.until(dt.time(0, 10))
    zone = world.rt.state.night.watering.zone
    for e in ("switch.valve_8", "switch.valve_9"):
        world.hass.states.async_set(e, "off")
    got = await _save(admin, "zones", {"entities.valve": "switch.valve_9"}, zone)
    assert (got["status"], got["problems"][0]["key"]) == ("refused", "entities.valve")
    assert "is being watered" in got["problems"][0]["says"]
    await _through(admin, "zones", {"dose_max_mm": 9}, zone)                      # the rest of its page is free
    other = {"lawn": "verge", "verge": "lawn"}[zone]
    await _through(admin, "zones", {"entities.valve": "switch.valve_8"}, other)
    while world.rt.state.night.watering and world.rt.state.night.watering.zone == zone:
        await world.minutes(1)
    await _through(admin, "zones", {"entities.valve": "switch.valve_9"}, zone)
    await world.until(dt.time(8, 0))
    assert not world.rt.state.ours and not world.rt.state.nights[-1].stopped


@pytest.mark.parametrize("change", [{"values": {"entities.valve": "switch.valve_9"}}, {"action": "remove"}], ids=str)
@pytest.mark.parametrize("closes", ["late", "never"])
async def test_a_valve_still_on_after_cut_keeps_its_zone(admin: Client, world: World, closes, change):
    """Cut asks it closed, and it reports it 100 s later, or not at all: until then its zone keeps it, so its water is
    booked and it is watched."""
    world.hass.states.async_set("switch.valve_9", "off")
    await world.go_live({"lawn": ("close",)} if closes == "never" else None)
    await world.until(dt.time(0, 10))
    w = world.rt.state.night.watering
    assert w.zone == "lawn" and w.seen_open
    if closes == "late":
        world.late = {"lawn": dt.timedelta(seconds=100)}
    await world.press("button.sprink_o_matic_cut")
    assert not world.rt.state.night.watering and world.hass.states.get("switch.valve_1").state == "on"
    got = await _save(admin, "zones", zone="lawn", **change)
    assert got["status"] == "refused" and "once it has closed" in got["problems"][0]["says"]
    assert "Cut" not in got["problems"][0]["says"]
    await _done(admin, "waits", GUST)                                              # the rest is free
    await world.minutes(5)
    got = await _accept(admin, "zones", zone="lawn", **change)
    if closes == "never":
        assert got["status"] == "refused" and world.rt.state.ours["lawn"].left_open
        return
    assert got["status"] == "saved" and not world.rt.state.ours
    (run,) = world.rt.state.runs
    assert run.minutes > 5


async def _done(client: Client, page: str, values: dict) -> None:
    assert (await _save(client, page, values))["status"] == "saved"


async def test_a_zone_added_tonight_is_said_to_wait_for_the_next_night(admin: Client, world: World):
    await world.go_live()
    await world.until(dt.time(0, 10))
    new = {"name": "Pots", "valve": 3, "area_m2": 4, "due_mm": 1, "entities.valve": "switch.valve_3"}
    world.hass.states.async_set("switch.valve_3", "off")
    asked = await _through(admin, "zones", new)
    assert asked["asks"][1:] == ["The new zone waters from the next night on, not tonight."]
    await world.until(dt.time(8, 0))
    assert "zone_1" not in world.rt.state.nights[-1].delivered_l


@pytest.mark.parametrize("watering", [True, False])
async def test_a_window_not_open_now_is_said_to_stop_tonight(admin: Client, world: World, watering):
    """The start moved to 01:00 and saved before it: tonight ends with the pass, and 01:00 begins no other."""
    await world.go_live()
    await world.until(dt.time(0, 10))
    while not watering and world.rt.state.night.watering:
        await world.minutes(1)
    n = world.rt.state.night
    asked = await _through(admin, "window", {"window_start_at": "01:00:00"})
    (says,) = asked["asks"]
    assert "stops" in says and "2026-12-17" in says and "rest of the night too" not in says
    assert ("this pass" in says) is watering
    assert says.startswith("It is watering now" if watering else "Tonight's watering isn't over")
    await world.until(dt.time(8, 0))
    last = world.rt.state.nights[-1]
    assert last.night == n.night and last.stopped == "window_closed" and len(last.passes) == 1
    given = last.delivered_l["lawn"]
    assert given < sum(n.owed_l.values()) and not world.rt.state.night.watering


async def test_a_window_still_open_is_said_to_apply_at_once(admin: Client, world: World):
    await world.go_live()
    await world.until(dt.time(0, 10))
    got = await _save(admin, "window", {"window_start_at": "00:00:00"})
    assert len(got["asks"]) == 1 and "rest of the night too" in got["asks"][0]


async def test_a_valve_belongs_to_one_zone(admin: Client, world: World):
    taken = {"entities.valve": "switch.valve_1"}
    got = await _save(admin, "zones", taken, "verge")
    assert got["status"] == "refused" and got["problems"] == [
        {"key": "entities.valve", "says": "the same valve as Lawn"}]
    new = {"name": "Pots", "valve": 3, "area_m2": 4, "estimate_lpm": 10, "due_mm": 5, **taken}
    assert (await _save(admin, "zones", new))["problems"][0]["key"] == "entities.valve"


@pytest.mark.parametrize(("page", "values"), [
    ("tariff", {"tariff_flat": 5}), ("tariff", {"tariff_blocks": [5]}), ("tariff", {"tariff_blocks": {"a": 1}}),
    ("waits", {"waits_rest_nights": float("inf")}), ("waits", {"waits_gust_kmh": [1]}),
    ("waits", {"waits_gust_kmh": {}}),
    ("window", {"window_start_at": [1]}), ("window", {"window_start_at": "99:99"}),
    ("budget", {"budget_et0_normal": 3}), ("budget", {"budget_et0_normal": [[1]] * 12}),
    ("budget", {"budget_summer_months": [float("inf")]}), ("budget", {"budget_summer_months": {"a": 1}}),
    ("zones", {"name": 5}), ("zones", {"entities.valve": {"a": 1}}), ("zones", {"entities.probes": "sensor.a"}),
    ("inputs", {"entities.forecast": 5}), ("inputs", {"entities.notify_action": 5}),
    ("inputs", {"entities.notify_data": [1]}),
], ids=str)
async def test_a_malformed_value_is_refused_by_its_field(admin: Client, world: World, page, values):
    before = copy.deepcopy(dict(world.entry.options))
    got = await _save(admin, page, values, "lawn" if page == "zones" else None)
    assert got.get("status") == "refused" and [p["key"] for p in got["problems"]] == list(values), got
    assert all(p["says"] for p in got["problems"]) and world.entry.options == before


async def test_a_zone_done_for_tonight_is_removed_while_the_other_waters(admin: Client, world: World):
    await world.go_live()
    await world.until(dt.time(0, 10))
    done = world.rt.state.night.watering.zone
    while world.rt.state.night.owed_l.get(done) or not world.rt.state.night.watering:
        await world.minutes(1)
    asked = await _save(admin, "zones", zone=done, action="remove")
    got = await _save(admin, "zones", zone=done, action="remove", confirm=asked["confirm"])
    assert got["status"] == "saved" and [z.key for z in world.rt.settings.zones] == ["verge"]
    await world.until(dt.time(8, 0))
    assert world.rt.state.nights[-1].delivered_l["verge"] > 0 and not world.rt.state.nights[-1].stopped


async def test_moving_and_removing_a_zone_ask_too(admin: Client, world: World):
    await world.rt.async_force(Kind.FORCE, When.TONIGHT)
    for action in ("up", "remove"):
        asked = await _save(admin, "zones", zone="verge", action=action)
        assert asked["status"] == "ask" and "Saving cancels it" in asked["asks"][-1]
    assert [z.key for z in world.rt.settings.zones] == ["lawn", "verge"] and world.rt.state.forced


async def test_a_dry_run_night_under_way_asks_nothing(admin: Client, world: World):
    await world.until(dt.time(0, 10))
    assert world.rt.state.night.watering and world.rt.state.night.dry_run
    assert (await _save(admin, "waits", GUST))["status"] == "saved"
    world.hass.states.async_set("switch.valve_9", "off")                              # nor holds a valve: none is open
    zone = world.rt.state.night.watering.zone
    assert (await _save(admin, "zones", {"entities.valve": "switch.valve_9"}, zone))["status"] == "saved"


async def test_no_entry_loaded_says_so(hass: HomeAssistant, admin: Client, world: World):
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    for command, msg in (("get", {}), ("save", {"page": "waits", "values": GUST, "seen": ""})):
        assert (await _ask(admin, command, **msg))["code"] == "not_loaded"


async def test_a_page_goes_out_as_json_of_a_modest_size(admin: Client):
    for page in F.PAGES:
        assert len(json.dumps(await _page(admin, page, "lawn" if page == "zones" else None))) < 30_000, page


# ---- what the frontend's tests draw with ------------------------------------------------------------

@pytest.mark.parametrize("language", ["en", "es"])
async def test_the_recorded_settings_are_what_the_commands_give(admin: Client, world: World, language):
    """The pages drawn and each kind of answer, for the browser tests: UPDATE_PANEL_FIXTURES=1 writes them again."""
    said = {"language": language}
    got = {"list": await _ask(admin, "get", **said),                      # `zones` is a new zone's page, `zone` one's
           **{p: await _ask(admin, "get", page=p, **said) for p in F.PAGES},
           "zone": await _ask(admin, "get", page="zones", zone="verge", **said),
           "remove": await _save(admin, "zones", zone="verge", action="remove", **said),
           "refused": await _save(admin, "tank", {"tank_capacity_l": None}, **said),
           "preview": await _ask(admin, "preview", page="tank", values={"tank_reserve_l": 1200}, **said)}
    got["no_plan"] = await _ask(admin, "preview", page="tank", values={"entities.tank_level": "sensor.other"}, **said)
    await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    got["ask"] = await _save(admin, "tank", {"tank_reserve_l": 1200, "tank_fill_lpm": 0.1}, **said)
    assert [got[k]["status"] for k in ("refused", "remove", "ask")] == ["refused", "ask", "ask"]
    assert len(got["ask"]["asks"]) == 3
    assert set(got["preview"]["plans"]) == {"now", "changed"}
    text = json.dumps(got, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    path = pathlib.Path(__file__).parents[1] / "fixtures" / "panel" / f"settings.{language}.json"
    if os.environ.get("UPDATE_PANEL_FIXTURES"):
        path.write_text(text)
    assert path.read_text() == text, "run with UPDATE_PANEL_FIXTURES=1 after a deliberate change"
