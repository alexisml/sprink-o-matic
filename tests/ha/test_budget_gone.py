"""The month's money gone (F-230): the event at a window's start, through the blueprint's bus; and the long
dry spell's suggestion (F-066), a repair the owner can ignore."""
import dataclasses
import datetime as dt

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.sprink_o_matic.const import DOMAIN, FORCE_PAGE_URL
from custom_components.sprink_o_matic.core.budget import ExtremeState

from .harness import World

EVENING = dt.datetime(2027, 1, 20, 23, 0)    # installed late: the first night is the 21st, from 00:05
NIGHT_OVER = dt.time(7, 30)


def gone_events(world: World) -> list[dict]:
    return [e for e in world.events if e["type"] == "budget_gone"]


async def test_budget_gone_goes_on_the_bus_with_force_fulls_page(hass: HomeAssistant, world: World, options):
    options["settings"]["budget"] |= {"summer": 1, "winter": 1}      # a month's money that pays nothing
    await world.install(options, at=EVENING)
    await world.until(NIGHT_OVER)
    (e,) = gone_events(world)
    assert e["mode"] == "dry_run" and e["url"] == FORCE_PAGE_URL and e["sent"] == 1
    assert e["days_left"] == 11 and set(e["zones"]) == {"lawn", "verge"}
    assert e["text"].startswith("This month's irrigation budget is used up, with ")
    assert e["text"] in world.log                        # the logbook says it too
    attrs = world.attrs("sensor.sprink_o_matic_summary")
    assert attrs["budget_gone_at"].startswith("2027-01-21T00:05")
    await world.until(NIGHT_OVER)                       # the next night too
    assert len(gone_events(world)) == 1                 # the second only after money was added


async def test_no_budget_gone_with_the_setting_off(hass: HomeAssistant, world: World, options):
    options["settings"]["budget"] |= {"summer": 1, "winter": 1, "notify_gone": False}
    await world.install(options, at=EVENING)
    await world.until(NIGHT_OVER)
    assert gone_events(world) == []
    assert world.attrs("sensor.sprink_o_matic_summary")["budget_gone_at"] is None


def suggestions(hass: HomeAssistant) -> dict[str, dict]:
    return {i.issue_id: i.translation_placeholders for (d, _), i in ir.async_get(hass).issues.items()
            if d == DOMAIN and i.translation_key == "extreme_suggest"}


async def test_removing_the_installation_clears_its_suggestion(hass: HomeAssistant, world: World, options):
    await world.install(options, at=EVENING)
    world.rt.state = dataclasses.replace(world.rt.state, extreme=ExtremeState(True, 0, dt.date(2027, 1, 18)))
    world.rt.check_repairs()
    assert suggestions(hass)
    await hass.config_entries.async_remove(world.entry.entry_id)
    await hass.async_block_till_done()
    assert suggestions(hass) == {}
