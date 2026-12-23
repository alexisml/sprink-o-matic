"""Force irrigate with soil probes (F-221, F-233): the figures for a press, on the sensors and from the action,
against what that press then waters, when a probe's value moves between two hourly steps."""
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import force as force_mod

from .harness import World
from .test_force import DAY, SENSOR, figures, force, forced_night
from .test_probes import BATTERY, PROBE, probe_device, with_probe

NOW = "force_full_now"


async def _installed(hass: HomeAssistant, world: World, options, mode: str = "dry_run") -> float:
    """Lawn on its probe alone, at 38 % (near soaked); the last hourly step 20 minutes ago. The sensor's litres."""
    probe_device(hass)
    with_probe(world, options, trust=100, reading=38.0)
    world.sensors[BATTERY] = "off"
    await world.install(options, at=DAY)
    if mode == "live":
        await world.go_live()
    await world.until(dt.time(14, 30))
    return litres(hass)


def litres(hass: HomeAssistant, key: str = NOW) -> float:
    return float(hass.states.get(SENSOR(key)).state)


def drier(world: World) -> None:
    world.sensors[PROBE] = 30.0


def battery_low(world: World) -> None:
    """Lawn's dryness is the balance alone again."""
    world.sensors[BATTERY] = "on"


CHANGES = [drier, battery_low]


@pytest.mark.parametrize("mode", ["dry_run", "live"])
@pytest.mark.parametrize("change", CHANGES)
async def test_the_figures_are_what_the_press_waters_after_a_probe_moved(hass: HomeAssistant, world: World, options,
                                                                          change, mode):
    """Asked at once, before any step of ours: the action reads the probe as the press does."""
    options["settings"]["supply"] = {"type": "unlimited"}      # Live starts its runs a little later: another tank
    before = await _installed(hass, world, options, mode)
    change(world)
    world.report()
    await hass.async_block_till_done()
    state = world.rt.state
    told = await figures(hass, world, "now", full=True)
    assert told["litres"] > before + 300 and world.rt.state is state                 # nothing stored
    await force(hass, world, "now", full=True)
    s = await forced_night(world)
    for z in ("lawn", "verge"):
        assert s.delivered_l[z] == pytest.approx(told["zones"][z]["litres"], abs=2)


@pytest.mark.parametrize("change", CHANGES)
async def test_the_sensors_follow_a_probe_within_a_minute(hass: HomeAssistant, world: World, options, change):
    """No hourly step in between; all four, and the press waters what they say."""
    before = await _installed(hass, world, options)
    hour = world.rt.state.last_hour
    change(world)
    await world.minutes(2)                         # the report, then the minute that sees it
    assert world.rt.state.last_hour == hour and litres(hass) > before + 300
    for kind, when, key in force_mod.BUTTONS:
        told = await figures(hass, world, when.value, full=kind is force_mod.Kind.FULL)
        assert litres(hass, key) == told["litres"], key
    said = litres(hass)
    await force(hass, world, "now", full=True)
    assert sum((await forced_night(world)).delivered_l.values()) == pytest.approx(said, abs=3)


async def test_the_sensors_follow_a_probe_s_value_as_its_readings_age(hass: HomeAssistant, world: World, options):
    """The value is the last hour's median: it moves on with no new report."""
    await _installed(hass, world, options)
    world.sensors[PROBE] = 38.5
    await world.minutes(2)
    drier(world)
    await world.minutes(2)
    half = litres(hass)                            # 38.5 and 30 in the hour: between the two
    await world.until(dt.time(15, 35))             # 38.5 an hour old, 30 not reported again
    assert litres(hass) > half + 300
    told = await figures(hass, world, "now", full=True)
    assert litres(hass) == told["litres"]


async def test_the_sensors_rest_while_nothing_moves(hass: HomeAssistant, world: World, options, monkeypatch):
    await _installed(hass, world, options)
    asked = []
    plans = world.rt.async_force_plans
    monkeypatch.setattr(world.rt, "async_force_plans", lambda a: asked.append(a) or plans(a))
    await world.minutes(20)                        # between two hourly steps
    assert not asked


async def test_the_sensors_follow_the_trust_at_once(hass: HomeAssistant, world: World, options):
    before = await _installed(hass, world, options)
    settings = {**world.entry.options["settings"], "probes": {"trust": 0}}
    hass.config_entries.async_update_entry(world.entry, options={**world.entry.options, "settings": settings})
    await hass.config_entries.async_reload(world.entry.entry_id)                           # as a save does
    await hass.async_block_till_done()
    assert litres(hass) > before + 300             # the balance alone: 30 dry days


async def test_the_sensors_follow_a_watering_by_hand(hass: HomeAssistant, world: World, options):
    """Booked between two hourly steps; no probes here."""
    await world.install(options, at=DAY)
    await world.until(dt.time(14, 20))
    before, hour = litres(hass), world.rt.state.last_hour
    await world.water("switch.valve_1", 10)
    await world.minutes(3)
    assert world.rt.state.last_hour == hour and litres(hass) < before
    assert litres(hass) == (await figures(hass, world, "now", full=True))["litres"]


@pytest.mark.parametrize("amount", ["inf", "nan", force_mod.AMOUNT_MAX_MM + 1, 0, -1])
@pytest.mark.parametrize("action", ["force", "force_figures"])
async def test_an_amount_out_of_range_is_refused(hass: HomeAssistant, world: World, options, action, amount):
    import voluptuous as vol
    await world.install(options, at=DAY)
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, action, {
            "config_entry_id": world.entry.entry_id, "when": "now", "full": True, "amount_mm": amount}, blocking=True,
            return_response=action == "force_figures")


def test_the_amount_s_limit_is_the_largest_maximum_dose_and_the_form_s():
    import pathlib

    import yaml

    from custom_components.sprink_o_matic import force as actions
    from custom_components.sprink_o_matic.core import fields
    assert fields.field("zones.*.dose_max_mm").high == force_mod.AMOUNT_MAX_MM
    doc = yaml.safe_load((pathlib.Path(actions.__file__).parent / "services.yaml").read_text())
    for action in ("force", "force_figures"):
        assert doc[action]["fields"]["amount_mm"]["selector"]["number"]["max"] == force_mod.AMOUNT_MAX_MM


async def test_the_sensors_rest_while_a_probe_only_wanders(hass: HomeAssistant, world: World, options, monkeypatch):
    """A median moving by hundredths asks for no new figures (and no forecast); a tenth of a mm does."""
    await _installed(hass, world, options)
    base = world.rt._dryness_now()
    wander = {"by": 0.05}
    monkeypatch.setattr(world.rt, "_dryness_now", lambda: {z: v + wander["by"] for z, v in base.items()})
    asked = []
    plans = world.rt.async_force_plans
    monkeypatch.setattr(world.rt, "async_force_plans", lambda a: asked.append(a) or plans(a))
    await world.minutes(5)
    assert not asked
    wander["by"] = 0.1                             # exactly a tenth: a move, whatever float makes of it
    await world.minutes(2)
    assert len(asked) == 1


async def test_a_dryness_that_cannot_be_read_does_not_stop_the_minute(hass: HomeAssistant, world: World, options,
                                                                      monkeypatch, caplog):
    """The figures must not stop the rest: the minute still takes its tank step (and the night's)."""
    from custom_components.sprink_o_matic import runtime

    await _installed(hass, world, options)

    def broken():
        raise RuntimeError("a probe edge case")
    monkeypatch.setattr(world.rt, "_dryness_now", broken)
    steps = []
    tank_minute = runtime.S.tank_minute
    monkeypatch.setattr(runtime.S, "tank_minute", lambda *a, **k: steps.append(a) or tank_minute(*a, **k))
    await world.minutes(3)
    assert len(steps) >= 3
    had = world.rt.force_plans
    await world.rt.async_refresh_force()               # the refresh logs it and keeps the figures it had
    assert world.rt.force_plans is had and "the force figures failed" in caplog.text


async def test_refreshes_asked_together_run_one_at_a_time_and_end_on_the_latest(hass: HomeAssistant, world: World,
                                                                               options, monkeypatch):
    import asyncio

    await _installed(hass, world, options)
    gate, running, calls = asyncio.Event(), [], []
    plans = world.rt.async_force_plans

    async def slow(a):
        running.append(1)
        assert len(running) == 1, "two refreshes at once"
        calls.append(world.rt._force_dryness)
        await gate.wait()
        running.pop()
        return await plans(a)
    monkeypatch.setattr(world.rt, "async_force_plans", slow)
    first = hass.async_create_task(world.rt.async_refresh_force())
    await asyncio.sleep(0)
    drier(world)
    world.report()
    others = [hass.async_create_task(world.rt.async_refresh_force()) for _ in range(3)]
    await asyncio.sleep(0)
    assert not any(t.done() for t in [first, *others])   # the later ones wait for the one running
    gate.set()
    await asyncio.gather(first, *others)
    assert len(calls) == 2                                # the one running, then once more for all three
    assert calls[0] != calls[1]                           # the probe's move was seen
    assert calls[1] == world.rt._dryness_now()            # the figures end on the dryness now


async def test_a_refresh_under_way_ends_with_the_entry_and_none_starts_after(hass: HomeAssistant, world: World,
                                                                              options, monkeypatch):
    import asyncio

    await _installed(hass, world, options)
    rt, gate, started = world.rt, asyncio.Event(), asyncio.Event()

    async def stuck(_asked):
        started.set()
        await gate.wait()                                  # never set: only the unload ends it
    monkeypatch.setattr(rt, "async_force_plans", stuck)
    rt._spawn(rt.async_refresh_force())
    await started.wait()
    (task,) = rt._tasks
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    await asyncio.sleep(0)
    assert task.cancelled() and not rt._tasks and rt._force_done is None
    rt._spawn(rt.async_refresh_force())                    # a late listener after the unload: nothing runs
    assert not rt._tasks


async def test_a_refresh_awaited_directly_writes_nothing_after_the_unload(hass: HomeAssistant, world: World, options,
                                                                          monkeypatch):
    import asyncio

    await _installed(hass, world, options)
    rt, gate, started = world.rt, asyncio.Event(), asyncio.Event()
    plans, before = rt.async_force_plans, rt.force_plans

    async def slow(asked):
        started.set()
        await gate.wait()
        return await plans(asked)
    monkeypatch.setattr(rt, "async_force_plans", slow)
    direct = hass.async_create_task(rt.async_refresh_force())     # as the hourly step and the actions call it
    await started.wait()
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    gate.set()
    await direct
    assert rt.force_plans is before and rt._force_done is None
    await rt.async_refresh_force()                                 # and none starts after
    await rt.async_refresh_plan()
