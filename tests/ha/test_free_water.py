"""Water that costs nothing, or that the budget could never use up (F-061): the money sets no limit, and every
other one still does. Whatever the tariff, a night begins, waters and ends, and no infinity or NaN gets out."""
import dataclasses
import datetime as dt
import json
import random
import time

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.sprink_o_matic import simulate
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import codec, state
from custom_components.sprink_o_matic.core.fields import FLOW_LOADS_LPM
from tests.core.test_fields import _random_settings

from .harness import World
from .test_panel import _users

AT = dt.datetime(2027, 1, 20, 23, 0)          # installed: the first night is the 21st, from 00:05
NIGHT_OVER = dt.time(2, 30)
LEFT = "sensor.sprink_o_matic_budget_left"


def blocks(*rows, **more) -> dict:
    return {"tariff": {"fixed": 100, "flat": [], "blocks": [list(r) for r in rows]} | more}


NO_MONEY = {"budget": {"summer": 0, "winter": 0, "year": 0}}
UNLIMITED = {                                 # and the spread it is tried under
    "all of it free, with no budget": (blocks(("inf", 0)) | NO_MONEY, "expected"),
    "the last block free, billed whole": (blocks((15, 10), ("inf", 0), whole_block_from=15), "calendar"),
    "a budget beyond any use": ({"budget": {"summer": 1e12, "winter": 1e12, "year": 1e12}}, "pacing"),
}
ODD = {                                       # and the litres the night gives
    "the first block free, with no budget": (blocks((30, 0), ("inf", 50)) | NO_MONEY, 5000),
    "the only price lost": (blocks(("inf", None)), 0),
    "only a later price lost": (blocks((15, 10), ("inf", None)), 5000),
}


def given(options: dict, changes: dict) -> dict:
    """At 50 L/min and without soaks the night takes two hours, not the whole window."""
    s = options["settings"]
    s["tariff"] = changes.get("tariff", s["tariff"])
    s["budget"] |= changes.get("budget", {})
    s["supply"] = {"type": "unlimited"}
    s["waits"] |= {"soak_min": 0, "block_max_min": 10}
    for z in s["zones"]:
        z["estimate_lpm"] = 50
    return options


def strict(x) -> str:
    """As JSON; infinity and NaN raise."""
    return json.dumps(x, allow_nan=False, default=str)


async def a_night(hass: HomeAssistant, world: World, options: dict, caplog, over: dt.time = NIGHT_OVER
                  ) -> float:
    """A Live night from its begin to its end, and the litres it gave. Everything that leaves is plain JSON."""
    await world.install(options, at=AT)
    await world.go_live()
    await world.until(over)
    rt = world.rt
    assert rt.state.nights and rt.state.nights[-1].night == dt.date(2027, 1, 21)
    ours = [s for s in hass.states.async_all() if "sprink_o_matic" in s.entity_id]
    assert LEFT in {s.entity_id for s in ours}
    for s in ours:
        assert s.state not in ("inf", "nan", "unavailable"), s.entity_id
        strict(dict(s.attributes))
    saved = codec.dump(rt.state)
    strict(saved)
    assert codec.load(state.State, json.loads(strict(saved)), strict=False) == rt.state
    strict(world.events)
    user, _ = await _users(hass)
    for command in ("subscribe", "debug", "ledger"):
        assert (await user.ask(hass, type=f"sprink_o_matic/{command}"))["success"], command
    strict(user.got)
    report = await simulate.async_simulate(hass, world.entry.entry_id, {"days": 2})
    strict(codec.dump(report))
    assert not [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]
    return sum(r.litres for r in rt.state.runs)


@pytest.mark.parametrize("name", UNLIMITED)
async def test_a_night_whose_water_the_money_never_limits(hass: HomeAssistant, world: World, options, caplog, name):
    changes, spread = UNLIMITED[name]
    options["settings"]["budget"]["spread"] = spread
    assert await a_night(hass, world, given(options, changes), caplog) == 5000              # both maximum doses
    left = world.attrs(LEFT)
    assert left["litres"] is None and left["unlimited"] is True and left["yolo"] is False
    assert left["night_limit_l"] is None and left["night_room_by"] == "absolute_max"
    assert left["night_limit_off"] == ("pacing" if spread == "pacing" else "unlimited")
    assert not world.rt.state.gone.now
    await world.select("select.sprink_o_matic_budget_care", "yolo")
    assert world.attrs("sensor.sprink_o_matic_month_cost")["cap"] is None


@pytest.mark.parametrize("name", ODD)
async def test_a_night_on_an_odd_tariff(hass: HomeAssistant, world: World, options, caplog, name):
    changes, litres = ODD[name]
    assert await a_night(hass, world, given(options, changes), caplog) == litres
    assert world.rt.state.gone.now == (litres == 0)


@pytest.mark.parametrize("budget", [0, 3000])
async def test_a_lost_price_makes_no_water_free(hass: HomeAssistant, world: World, options, caplog, budget):
    """The house is in the flat step whose price is lost, and the bill past it is lower than any stand-in for it.
    Nothing is watered, no figure is made up, and the owner is told until the price is typed again."""
    changes = {"tariff": {"fixed": 100, "flat": [[5, None], [10, 100]], "blocks": [[15, 10], ["inf", 70]]},
               "budget": {"summer": budget, "winter": budget, "year": budget * 6, "expected_house_m3": 3}}
    assert await a_night(hass, world, given(options, changes), caplog) == 0
    assert float(hass.states.get("sensor.sprink_o_matic_month_cost").state) == 0            # nothing irrigated yet
    assert world.attrs(LEFT)["litres"] == 0
    assert world.rt.state.gone.now and "price_lost" in {w.kind for w in world.rt.active_warnings()}
    assert (DOMAIN, f"{world.entry.entry_id}_price_lost") in ir.async_get(hass).issues
    assert "a price of the tariff is lost" in caplog.text
    await world.select("select.sprink_o_matic_budget_care", "yolo")                # YOLO asks no money
    await world.press("button.sprink_o_matic_force_full_now")
    await world.until(dt.time(4, 30))
    for cost in ("sensor.sprink_o_matic_month_cost", "sensor.sprink_o_matic_year_cost"):
        assert hass.states.get(cost).state == "unknown"
        strict(world.attrs(cost))


async def test_a_dismissed_lost_price_warns_again_when_another_is_lost(hass: HomeAssistant, world: World, options):
    options["settings"]["tariff"]["blocks"] = [[15, 10], ["inf", None]]
    await world.install(options, at=AT)
    issue = (DOMAIN, f"{world.entry.entry_id}_price_lost")
    rt = world.rt
    assert ir.async_get(hass).issues[issue].translation_placeholders == {"prices": "blocks inf"}
    ir.async_ignore_issue(hass, *issue, True)
    await hass.async_block_till_done()
    rt.check_repairs()
    assert "price_lost" not in {w.kind for w in rt.active_warnings()}
    tariff = rt.settings.tariff
    rt.settings = dataclasses.replace(rt.settings, tariff=dataclasses.replace(tariff, flat=((5, None),)))
    rt.check_repairs()
    assert "price_lost" in {w.kind for w in rt.active_warnings()}


@pytest.mark.parametrize("max_l", [3000, 3010])
async def test_a_flow_far_too_small_beside_a_normal_one(hass: HomeAssistant, world: World, options, caplog, max_l):
    """The night is split between the two, before it, after each run and in the force figures: none may freeze
    Home Assistant. The free water's night still stops at its maximum."""
    given(options, blocks(("inf", 0)))["settings"]["night"] = {"max_l": max_l}
    options["settings"]["zones"][1]["estimate_lpm"] = FLOW_LOADS_LPM
    began = time.process_time()
    assert 2500 < await a_night(hass, world, options, caplog) <= max_l
    assert time.process_time() - began < 30


@pytest.mark.parametrize("seed", range(2))
async def test_a_night_on_any_settings_the_form_takes(hass: HomeAssistant, world: World, options, caplog, seed):
    """Arbitrary valid numbers in every field, in the usual window: whatever they are, the night is whole."""
    settings = _random_settings(random.Random(seed))
    options["settings"] = {k: v for k, v in settings.items() if k != "window"}
    await a_night(hass, world, options, caplog, over=dt.time(7, 30))
