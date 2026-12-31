"""The simulator page's command (F-217, D-80): what the page can try, for administrators only."""
import copy
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from custom_components.sprink_o_matic import history, simulate
from custom_components.sprink_o_matic.core import fields as F
from custom_components.sprink_o_matic.core import messages
from custom_components.sprink_o_matic.core.force import Kind, When
from custom_components.sprink_o_matic.core.model import Care
from tests.conftest import plain

from ..recorded import recorded
from .harness import World
from .test_panel import Client, _users
from .test_simulate import _held_read, act

AT = dt.datetime(2027, 4, 10, 12, 0)
TODAY = AT.date()


@pytest.fixture
async def admin(hass: HomeAssistant, world: World, options) -> Client:
    await world.install(options, at=AT)
    return (await _users(hass))[0]


async def _info(client: Client, **msg) -> dict:
    got = await client.ask(client.conn.hass, type="sprink_o_matic/simulator", **msg)
    return got["result"] if got["success"] else got["error"]


async def _set(hass: HomeAssistant, world: World, change) -> None:
    """The stored settings changed, as a save does."""
    options = copy.deepcopy(dict(world.entry.options))
    change(options)
    hass.config_entries.async_update_entry(world.entry, options=options)
    await hass.async_block_till_done()


async def test_it_is_for_administrators_only_and_needs_a_loaded_installation(hass: HomeAssistant, world: World,
                                                                             options):
    await world.install(options, at=AT)
    admin, user = await _users(hass)
    assert (await _info(user))["code"] == "unauthorized"
    assert (await _info(admin))["entry_id"] == world.entry.entry_id
    await hass.config_entries.async_unload(world.entry.entry_id)
    assert (await _info(admin))["code"] == "not_loaded"


async def test_the_page_can_try_the_care_the_budgets_the_rest_and_each_zones_deficit(admin: Client, world: World):
    """Each by the path a run takes (the care by its name), with today's value, its limits and what it does."""
    got = await _info(admin)
    s = world.rt.settings
    assert {f["path"]: f["value"] for f in got["fields"]} == {
        "care": "normal", "budget.summer": s.budget.summer, "budget.winter": s.budget.winter,
        "waits.rest_nights": s.waits.rest_nights,
        "zones.lawn.due_mm": s.zone("lawn").due_mm, "zones.verge.due_mm": s.zone("verge").due_mm}
    assert [f["zone"] for f in got["fields"]] == [None, None, None, None, "Lawn", "Verge"]
    assert all(f["label"] and f["help"] for f in got["fields"]) and got["year"] == s.budget.year
    assert got["money"] == {f"budget.{k}": messages.money(getattr(s.budget, k)) for k in ("summer", "winter", "year")}
    care, *numbers = got["fields"]
    assert [f["unit"] for f in numbers] == ["", "", "", "mm", "mm"]            # "nights" is English, and in the name
    assert all(None not in (f["low"], f["high"]) and not f["above_low"] for f in numbers)      # what the page checks by
    assert care["kind"] == "choice"
    assert [(c["value"], c["label"]) for c in care["choices"]] == [
        ("strict", "Conservative"), ("normal", "Balanced"), ("relaxed", "Flexible"), ("no_brakes", "No reserve"),
        ("yolo", "No limit")]
    assert len({c["says"] for c in care["choices"]}) == 5
    assert "Equilibrado" in [c["label"] for c in (await _info(admin, language="es"))["fields"][0]["choices"]]
    world.rt.set(care=Care.YOLO)
    assert (await _info(admin))["fields"][0]["value"] == "yolo"


async def test_what_it_offers_can_be_run_as_it_is(hass: HomeAssistant, admin: Client, world: World):
    settings = {f["path"]: f["value"] for f in (await _info(admin))["fields"]}
    report = await act(hass, world, days=1, care=settings.pop("care"), settings=settings)
    assert report["settings_changed"] == []


async def test_it_says_of_a_start_inside_a_month_what_the_report_says(hass: HomeAssistant, admin: Client, world: World):
    report = await act(hass, world, days=1)
    assert "start_mid_month" in report["note_keys"] and (await _info(admin))["mid_month"] in report["notes"]


async def test_a_zone_with_rest_nights_of_its_own_is_named(hass: HomeAssistant, admin: Client, world: World):
    assert (await _info(admin))["own_rest"] == []
    await _set(hass, world, lambda o: o["settings"]["zones"][1].update(rest_nights=0))
    assert (await _info(admin))["own_rest"] == ["Verge"]


async def test_the_months_and_days_that_can_be_chosen(admin: Client, world: World):
    got = await _info(admin)
    assert got["days_max"] == 31 and got["rain_gauge"] is True and got["manual"].endswith("docs/manual/simulator.md")
    assert got["last_day"] == str(TODAY - dt.timedelta(days=1))
    assert got["first_day"] == str(TODAY - dt.timedelta(days=400))
    day = world.rt.settings.budget.reading_day
    assert len(got["months"]) == 14 and all(dt.date.fromisoformat(m["start"]).day == day for m in got["months"])
    assert [m["ready"] for m in got["months"][:4]] == [False, True, True, False]


async def test_a_young_history_opens_only_the_days_it_reaches(admin: Client, world: World):
    since = dt.datetime(2027, 2, 1, 5, tzinfo=world.tz)
    world.hourly["sensor.rain_today"] = lambda h: 0.0 if h >= since else None
    got = await _info(admin)
    assert got["first_day"] == "2027-03-04" and not any(m["enough"] for m in got["months"][1:])


async def test_with_no_history_there_is_no_first_day(admin: Client, world: World):
    world.hourly["sensor.rain_today"] = None
    got = await _info(admin)
    assert got["first_day"] is None and got["rain_gauge"] is True and len(got["months"]) == 3


async def test_with_no_gauge_it_says_so_and_reads_nothing(hass: HomeAssistant, admin: Client, world: World):
    def forecast_only(o):
        o["entities"].pop("rain_daily")
        o["entities"]["forecast"] = "weather.home"
    await _set(hass, world, forecast_only)
    with patch.object(history, "values") as read:
        got = await _info(admin)
    assert got["rain_gauge"] is False and got["first_day"] is None and not read.called


async def test_it_reads_the_rain_alone_and_changes_nothing(hass: HomeAssistant, admin: Client, world: World,
                                                           hass_storage):
    kept, changed = str(hass_storage), []
    hass.bus.async_listen("state_changed", callback(lambda e: changed.append(e.data["entity_id"])))
    with patch.object(history, "statistics_during_period", side_effect=world.statistics) as read:
        await _info(admin)
    (_, start, _, ids, period, *_), = (c.args for c in read.call_args_list)
    assert ids == {"sensor.rain_today"} and period == "hour"
    assert start.astimezone(world.tz).date() == TODAY - dt.timedelta(days=431)
    assert changed == [] and str(hass_storage) == kept


# ---- the code of the settings a result was made with ----------------------------------------------------

async def test_a_result_has_the_code_of_todays_settings_until_one_changes(hass: HomeAssistant, admin: Client,
                                                                          world: World):
    code = (await _info(admin))["made_with"]
    assert (await act(hass, world, days=1))["made_with"] == code
    assert (await act(hass, world, days=1, settings={"budget.summer": 1}, care="yolo"))["made_with"] == code
    await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    assert (await _info(admin))["made_with"] == code
    await _set(hass, world, lambda o: o["settings"]["budget"].update(summer=4321))
    changed = (await _info(admin))["made_with"]
    assert changed != code
    world.rt.set(care=Care.YOLO)
    assert (await _info(admin))["made_with"] not in (code, changed)


def test_the_code_doesnt_depend_on_the_order_of_the_settings():
    a, b = {"budget": {"summer": 1, "winter": 2}, "zones": []}, {"zones": [], "budget": {"winter": 2, "summer": 1}}
    assert simulate.made_with(a, Care.NORMAL) == simulate.made_with(b, Care.NORMAL)


async def test_a_care_changed_during_a_run_leaves_its_result_with_the_old_code(hass: HomeAssistant, admin: Client,
                                                                              world: World, monkeypatch):
    code = (await _info(admin))["made_with"]
    reading, release = _held_read(monkeypatch)
    task = hass.async_create_task(simulate.async_simulate(hass, world.entry.entry_id, {"days": 1}))
    await reading.wait()
    world.rt.set(care=Care.YOLO)
    release.set()
    assert (await task).made_with == code


# ---- applying a trial ------------------------------------------------------------------------------------

TRIED = {"budget.summer": 1500, "budget.winter": 1400, "waits.rest_nights": 2, "zones.lawn.due_mm": 11,
         "zones.verge.due_mm": 12}


async def _apply(client: Client, settings: dict | None = None, **msg) -> dict:
    """As the page sends it: made beside today's settings, unless `made_with` says others."""
    if "made_with" not in msg:
        msg["made_with"] = (await _info(client))["made_with"]
    msg["settings"] = settings or {}
    got = await client.ask(client.conn.hass, type="sprink_o_matic/simulator/apply", **msg)
    return got["result"] if got["success"] else got["error"]


async def _applied(client: Client, settings: dict | None = None, **msg) -> dict:
    return await _apply(client, settings, confirm=(await _apply(client, settings, **msg))["confirm"], **msg)


def _now(world: World) -> dict:
    s = world.rt.settings
    return {"budget.summer": s.budget.summer, "budget.winter": s.budget.winter,
            "waits.rest_nights": s.waits.rest_nights, "zones.lawn.due_mm": s.zone("lawn").due_mm,
            "zones.verge.due_mm": s.zone("verge").due_mm}


@pytest.fixture
def reloads(hass: HomeAssistant):
    with patch.object(hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload) as reload:
        yield reload


async def test_only_an_administrator_applies_a_trial(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    admin, user = await _users(hass)
    code = (await _info(admin))["made_with"]
    assert (await _apply(user, TRIED, made_with=code))["code"] == "unauthorized"
    assert _now(world)["waits.rest_nights"] != 2


async def test_a_trial_is_asked_about_and_then_stored_at_once(admin: Client, world: World, reloads):
    """Nothing without its answer; then the care and every setting, with one reload."""
    was = _now(world)
    asked = await _apply(admin, TRIED, care="strict")
    assert asked["status"] == "ask" and asked["was"] == {"care": "normal"} | was and asked["as_run"]
    assert asked["money"]["budget.summer"] == messages.money(was["budget.summer"]) and asked["says"] == []
    assert _now(world) == was and world.rt.state.care is Care.NORMAL and not reloads.called
    assert (await _apply(admin, TRIED, care="strict", confirm="other"))["status"] == "ask" and _now(world) == was
    got = await _apply(admin, TRIED, care="strict", confirm=asked["confirm"])
    assert got["status"] == "saved" and got["was"] == asked["was"] and got["as_run"]
    assert _now(world) == TRIED and world.rt.state.care is Care.STRICT and reloads.call_count == 1


async def test_what_is_stored_is_what_the_settings_pages_store(hass: HomeAssistant, admin: Client, world: World):
    before = copy.deepcopy(dict(world.entry.options))
    await _applied(admin, TRIED)
    applied = copy.deepcopy(dict(world.entry.options))
    await _set(hass, world, lambda o: (o.clear(), o.update(copy.deepcopy(before))))
    for path, value in TRIED.items():
        f = F.field(path)
        where = {"page": f.group, **({"zone": path.split(".")[1]} if f.per_zone else {})}
        got = (await admin.ask(hass, type="sprink_o_matic/settings/get", **where))["result"]
        saved = await admin.ask(hass, type="sprink_o_matic/settings/save", **where, seen=got["page"]["seen"],
                                values={f.key: value})
        assert saved["result"]["status"] == "saved"
    assert dict(world.entry.options) == applied != before


async def test_only_the_care_reloads_nothing_and_leaves_a_force(admin: Client, world: World, reloads):
    await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    asked = await _apply(admin, care="relaxed")
    assert asked["status"] == "ask" and asked["says"] == [] and asked["was"] == {"care": "normal"}
    assert (await _apply(admin, care="relaxed", confirm=asked["confirm"]))["status"] == "saved"
    assert world.rt.state.care is Care.RELAXED and world.rt.state.forced and not reloads.called


async def test_no_limit_brings_its_warning(admin: Client, world: World):
    assert (await _apply(admin, care="yolo"))["says"] == [messages.EN["panel.care.yolo"]]
    world.rt.set(care=Care.YOLO)
    assert (await _apply(admin, {"waits.rest_nights": 2}, care="yolo"))["says"] == []           # it is already


async def test_a_force_waiting_is_named_and_cancelled(admin: Client, world: World):
    await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    asked = await _apply(admin, TRIED)
    assert len(asked["says"]) == 1 and "Saving cancels it." in asked["says"][0]
    await _apply(admin, TRIED, confirm=asked["confirm"])
    assert world.rt.state.forced is None


async def test_a_refusal_stores_nothing_the_care_neither(admin: Client, world: World, reloads):
    was = _now(world)
    got = await _apply(admin, TRIED | {"zones.verge.due_mm": 5000}, care="strict", confirm="any")
    assert got["status"] == "refused" and "Verge" in got["says"][0] and got["confirm"] is None
    assert _now(world) == was and world.rt.state.care is Care.NORMAL and not reloads.called


async def test_a_trial_of_a_zone_removed_since_is_refused_whole(admin: Client, world: World, reloads):
    was = _now(world)
    got = await _apply(admin, TRIED | {"zones.gone.due_mm": 20}, care="strict", confirm="any")
    assert got["status"] == "refused" and got["says"] == [messages.EN["settings.refused.zone_gone"]]
    assert got["confirm"] is None
    assert _now(world) == was and world.rt.state.care is Care.NORMAL and not reloads.called


async def test_a_reload_that_fails_leaves_the_whole_change_stored(hass: HomeAssistant, admin: Client, world: World):
    asked = await _apply(admin, TRIED, care="strict")
    with patch("custom_components.sprink_o_matic.async_setup_entry", side_effect=ConfigEntryNotReady("no")):
        got = await _apply(admin, TRIED, care="strict", confirm=asked["confirm"])
    assert got["status"] == "saved" and world.entry.state is ConfigEntryState.SETUP_RETRY
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    assert _now(world) == TRIED and world.rt.state.care is Care.STRICT


@pytest.mark.parametrize("path", ["waits.gust_kmh", "zones.gone.kc", "zones.lawn.kc", "care", "nothing"])
async def test_only_what_the_page_can_try_is_applied(admin: Client, world: World, path):
    was = dict(world.entry.options)
    assert (await _apply(admin, {path: 20, "waits.rest_nights": 2}))["code"] == "invalid_format"
    assert dict(world.entry.options) == was


async def test_it_asks_again_when_something_changed_since_the_question(hass: HomeAssistant, admin: Client,
                                                                       world: World):
    code = (await _info(admin))["made_with"]
    first = await _apply(admin, TRIED, made_with=code)
    await _set(hass, world, lambda o: o["settings"].setdefault("waits", {}).update(rest_nights=4))
    again = await _apply(admin, TRIED, made_with=code, confirm=first["confirm"])
    assert again["status"] == "ask" and again["was"]["waits.rest_nights"] == 4 and not again["as_run"]
    assert again["says"] == [messages.EN["settings.ask.since_run"]]
    assert world.entry.options["settings"]["waits"]["rest_nights"] == 4
    got = await _apply(admin, TRIED, made_with=code, confirm=again["confirm"])
    assert got["status"] == "saved" and not got["as_run"] and _now(world) == TRIED


@pytest.mark.parametrize("since", ["a value of now", "a value tried", "a warning"])
async def test_a_yes_is_only_for_what_was_asked(hass: HomeAssistant, admin: Client, world: World, since):
    tried = dict(TRIED)
    first = await _apply(admin, tried)
    if since == "a value of now":
        await _set(hass, world, lambda o: o["settings"].setdefault("waits", {}).update(rest_nights=4))
    elif since == "a value tried":
        tried["zones.lawn.due_mm"] = 13
    else:
        await world.rt.async_force(Kind.FULL, When.TONIGHT, 4)
    stored = copy.deepcopy(dict(world.entry.options))
    again = await _apply(admin, tried, confirm=first["confirm"])                      # made beside today's settings
    assert again["status"] == "ask" and again["as_run"] and dict(world.entry.options) == stored


async def test_what_storing_would_lose_is_asked(hass: HomeAssistant, admin: Client, world: World):
    """A value stored that can't be used, as a save asks (F-226); the care alone stores no settings."""
    await _set(hass, world, lambda o: o["settings"].setdefault("budget", {}).update(margin="lots"))
    assert (await _apply(admin, care="strict"))["says"] == []
    assert (await _applied(admin, care="strict"))["status"] == "saved"
    assert world.entry.options["settings"]["budget"]["margin"] == "lots"
    (says,) = (await _apply(admin, TRIED))["says"]
    assert "a number (stored: lots)" in says


async def test_tonights_night_is_decided_again_with_the_care_it_had(admin: Client, world: World):
    """A change of care doesn't touch the night under way, and a change of settings does."""
    seen = []
    with patch.object(type(world.rt), "replan_night", autospec=True,
                      side_effect=lambda rt, settings: seen.append((rt.state.care, settings.waits.rest_nights))):
        await _applied(admin, TRIED, care="strict")
    assert seen == [(Care.NORMAL, 2)] and world.rt.state.care is Care.STRICT


async def test_what_is_so_already_is_not_asked_nor_stored(admin: Client, world: World, reloads):
    was = _now(world)
    with patch.object(type(world.rt), "set") as chosen:
        got = await _apply(admin, was, care="normal")
    assert not chosen.called
    assert (got["status"], got["was"], got["confirm"]) == ("saved", {}, None) and not reloads.called
    assert (await _apply(admin, was | {"waits.rest_nights": 2}))["was"] == {
        "waits.rest_nights": was["waits.rest_nights"]}


# ---- what the frontend's tests draw with ----------------------------------------------------------------

@pytest.mark.parametrize("language", ["en", "es"])
async def test_the_recorded_answers_are_what_the_commands_give(hass: HomeAssistant, admin: Client, world: World,
                                                               language):
    """For the browser tests: what the page asks first, and a month run as it is and with changes."""
    admin.marked = True
    info = await _info(admin, language=language)
    month = next(m for m in info["months"] if m["ready"])
    ask = {"type": "sprink_o_matic/simulate", "entry_id": info["entry_id"], "start": month["start"],
           "days": month["days"], "language": language}
    tried = {"budget.summer": 1500, "budget.winter": 1500, "waits.rest_nights": 2, "zones.lawn.due_mm": 11}
    got = {"info": info, "today": (await admin.ask(hass, **ask))["result"],
           "tried": (await admin.ask(hass, **ask, settings=tried, care="strict"))["result"]}
    assert got["today"]["totals"] != got["tried"]["totals"]
    assert plain(got["tried"]["money"]) == {"cost": messages.money(got["tried"]["totals"]["cost"]),
                                            "real": messages.money(got["tried"]["real"]["cost"]),
                                            "budget.summer": "$ 1 500", "budget.winter": "$ 1 500"}
    assert set(got["today"]["money"]) == {"cost", "real"}
    recorded(f"simulator.{language}", got, fixed={"entry_id": "entry", "as_of": "2027-04-10T12:00:00-03:00"})
