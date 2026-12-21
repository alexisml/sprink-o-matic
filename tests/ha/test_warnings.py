"""The dismissable warnings (D-62): each a repair while it holds; dismissed (Home Assistant's Ignore, or the
panel) for good per kind and zone, its entry in the dismissed list kept up to date; Restore; the night that
reached the absolute maximum asks again each night; the month's money gone and the settings' coverage as
repairs; and the weekly reminder."""
import dataclasses
import datetime as dt

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core.budget import ExtremeState

from .harness import World
from .test_panel import _users, _view

EVENING = dt.datetime(2027, 1, 20, 23, 0)


def ours(hass: HomeAssistant, kind: str) -> dict[str, dict]:
    return {i.issue_id: i.translation_placeholders for (d, _), i in ir.async_get(hass).issues.items()
            if d == DOMAIN and i.translation_key == kind}


def spell(world: World, since: dt.date) -> None:
    world.rt.state = dataclasses.replace(world.rt.state, extreme=ExtremeState(True, 0, since))
    world.rt.check_repairs()


async def test_the_dry_spell_suggestion_is_one_repair_per_zone(hass: HomeAssistant, world: World, options):
    await world.install(options, at=EVENING)
    spell(world, dt.date(2027, 1, 18))
    (issue_id, placeholders), = ours(hass, "extreme_suggest").items()
    assert issue_id == f"{world.entry.entry_id}_extreme_suggest_lawn" and placeholders["since"] == "2027-01-18"
    world.rt.state = dataclasses.replace(world.rt.state, extreme=ExtremeState())
    world.rt.check_repairs()
    assert ours(hass, "extreme_suggest") == {}                   # the spell is over


async def test_ignore_dismisses_for_good_and_the_list_keeps_the_latest(hass: HomeAssistant, world: World, options):
    """Ignored, it leaves the repairs for the dismissed list; a new spell asks nothing, but its entry says the
    new spell; it holds over a reload; Restore makes it a repair again."""
    await world.install(options, at=EVENING)
    spell(world, dt.date(2027, 1, 18))
    (issue_id,) = ours(hass, "extreme_suggest")
    ir.async_ignore_issue(hass, DOMAIN, issue_id, True)
    await hass.async_block_till_done()
    assert ours(hass, "extreme_suggest") == {}
    d = world.rt.state.dismissed["extreme_suggest_lawn"]
    assert d.holds and d.warn.params["since"] == "2027-01-18"
    world.rt.state = dataclasses.replace(world.rt.state, extreme=ExtremeState())
    world.rt.check_repairs()
    assert not world.rt.state.dismissed["extreme_suggest_lawn"].holds          # kept, not holding now
    spell(world, dt.date(2027, 2, 2))                                        # a new spell
    assert ours(hass, "extreme_suggest") == {}
    assert world.rt.state.dismissed["extreme_suggest_lawn"].warn.params["since"] == "2027-02-02"
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    spell(world, dt.date(2027, 2, 2))
    assert ours(hass, "extreme_suggest") == {} and "extreme_suggest_lawn" in world.rt.state.dismissed
    assert world.rt.restore("extreme_suggest_lawn")
    assert set(ours(hass, "extreme_suggest")) == {issue_id}


async def test_the_panel_shows_dismisses_and_restores(hass: HomeAssistant, world: World, options):
    await world.install(options, at=EVENING)
    admin, user = await _users(hass)
    spell(world, dt.date(2027, 1, 18))
    v = await _view(hass, admin)
    assert [w["key"] for w in v["warnings"]] == ["extreme_suggest_lawn"] and v["dismissed"] == []
    assert [w["key"] for w in (await _view(hass, user))["warnings"]] == ["extreme_suggest_lawn"]
    assert not (await user.ask(hass, type="sprink_o_matic/dismiss", key="extreme_suggest_lawn"))["success"]
    assert (await admin.ask(hass, type="sprink_o_matic/dismiss", key="extreme_suggest_lawn"))["success"]
    v = await _view(hass, admin)
    assert v["warnings"] == [] and [d["key"] for d in v["dismissed"]] == ["extreme_suggest_lawn"]
    assert ours(hass, "extreme_suggest") == {}
    assert not (await admin.ask(hass, type="sprink_o_matic/dismiss", key="nothing"))["success"]
    assert (await admin.ask(hass, type="sprink_o_matic/restore", key="extreme_suggest_lawn"))["success"]
    assert [w["key"] for w in (await _view(hass, admin))["warnings"]] == ["extreme_suggest_lawn"]


async def test_the_night_that_reached_the_maximum_asks_again_each_night(hass: HomeAssistant, world: World,
                                                                       options):
    await world.install(options, at=EVENING)
    rt = world.rt

    def reached(night: dt.date) -> None:
        n = dataclasses.replace(rt.state.night, night=night, limit={"reached_max": True, "absolute_l": 900})
        rt.state = dataclasses.replace(rt.state, night=n)
        rt.check_repairs()
    reached(dt.date(2027, 1, 21))
    (issue_id,) = ours(hass, "night_max_reached")
    ir.async_ignore_issue(hass, DOMAIN, issue_id, True)
    await hass.async_block_till_done()
    assert ours(hass, "night_max_reached") == {}
    reached(dt.date(2027, 1, 22))
    assert list(ours(hass, "night_max_reached")) == [f"{world.entry.entry_id}_night_max_reached_2027-01-22"]


async def test_the_money_gone_stands_as_a_repair_while_it_is(hass: HomeAssistant, world: World, options):
    """D-62: whatever the notices (budget.notify_gone off here), the repair stands while the money is gone."""
    options["settings"]["budget"] |= {"summer": 1, "winter": 1, "notify_gone": False}
    await world.install(options, at=EVENING)
    await world.until(dt.time(7, 30))
    world.rt.check_repairs()
    (placeholders,) = ours(hass, "budget_gone").values()
    assert set(placeholders) == {"spent", "cap"}
    world.rt.state = dataclasses.replace(world.rt.state, gone=dataclasses.replace(world.rt.state.gone, now=False))
    world.rt.check_repairs()
    assert ours(hass, "budget_gone") == {}


def _short(options) -> None:
    """A window of a quarter of an hour: an average hottest-month day doesn't fit."""
    options["settings"]["window"] = {"start": {"at": "00:05"}, "end": {"at": "00:20"}}


async def test_a_new_entry_short_of_coverage_has_it_dismissed_already(hass: HomeAssistant, world: World, options):
    """D-62: a new entry was warned at its inputs step, so creating it accepted the warning."""
    _short(options)
    await world.install(options, at=EVENING)
    world.rt.check_repairs()
    assert ours(hass, "coverage_short") == {}
    d = world.rt.state.dismissed["coverage_short"]
    assert d.holds and d.warn.params["window_pct"].endswith("%")
    assert world.rt.restore("coverage_short")
    assert ours(hass, "coverage_short")                         # restored: a repair while it holds


async def test_coverage_short_without_a_save_is_an_active_repair(hass: HomeAssistant, world: World, options):
    await world.install(options, at=EVENING)
    world.rt.check_repairs()                        # the first check: a new entry's settings are covered
    assert ours(hass, "coverage_short") == {} and "coverage_short" not in world.rt.state.dismissed
    w = world.rt.settings.window          # as if the normals or the sun had moved: no form saved
    world.rt.settings = dataclasses.replace(world.rt.settings, window=dataclasses.replace(
        w, start=dataclasses.replace(w.start, at=dt.time(0, 5), sun=None, earliest=None),
        end=dataclasses.replace(w.end, at=dt.time(0, 20), sun=None, latest=None, offset_min=0)))
    world.rt.check_repairs()
    assert ours(hass, "coverage_short") and "coverage_short" not in world.rt.state.dismissed


async def test_the_weekly_reminder_goes_once_a_week_while_a_warning_is_up(hass: HomeAssistant, world: World,
                                                                         options, sent):
    """D-62, writer's default Monday 09:00: one notification with the panel's link, not again that week;
    nothing while every warning is dismissed."""
    options["entities"]["notify"] = {"action": "notify.sprinklers_test"}
    await world.install(options, at=dt.datetime(2027, 1, 24, 23, 0))           # a Sunday
    spell(world, dt.date(2027, 1, 18))
    await world.until(dt.datetime(2027, 1, 25, 9, 5, tzinfo=world.rt.tz))
    reminders = [m for m in sent if "not dismissed" in m["message"]]
    assert len(reminders) == 1 and "/sprink-o-matic" in reminders[0]["message"]
    await world.until(dt.datetime(2027, 1, 25, 23, 0, tzinfo=world.rt.tz))
    assert len([m for m in sent if "not dismissed" in m["message"]]) == 1
    assert world.rt.dismiss("extreme_suggest_lawn")
    await world.until(dt.datetime(2027, 2, 1, 9, 5, tzinfo=world.rt.tz))
    assert len([m for m in sent if "not dismissed" in m["message"]]) == 1


async def test_a_warning_raised_after_a_quiet_slot_waits_for_the_next_week(hass: HomeAssistant, world: World,
                                                                          options, sent):
    """Monday 09:00 had nothing up: the slot is used; a warning raised on Tuesday waits for next Monday."""
    options["entities"]["notify"] = {"action": "notify.sprinklers_test"}
    await world.install(options, at=dt.datetime(2027, 1, 24, 23, 0))
    await world.until(dt.datetime(2027, 1, 26, 10, 0, tzinfo=world.rt.tz))
    spell(world, dt.date(2027, 1, 18))
    await world.until(dt.datetime(2027, 1, 27, 23, 0, tzinfo=world.rt.tz))
    assert not [m for m in sent if "not dismissed" in m["message"]]


async def test_an_open_page_follows_a_restore(hass: HomeAssistant, world: World, options):
    await world.install(options, at=EVENING)
    admin, _ = await _users(hass)
    spell(world, dt.date(2027, 1, 18))
    assert world.rt.dismiss("extreme_suggest_lawn")
    sub = (await admin.ask(hass, type="sprink_o_matic/subscribe"))["id"]
    assert admin.events(sub)[-1]["warnings"] == []
    assert (await admin.ask(hass, type="sprink_o_matic/restore", key="extreme_suggest_lawn"))["success"]
    await hass.async_block_till_done()
    assert [w["key"] for w in admin.events(sub)[-1]["warnings"]] == ["extreme_suggest_lawn"]
