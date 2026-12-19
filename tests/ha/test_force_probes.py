"""Force irrigate with soil probes (F-221, F-233): the figures for a press, on the sensors and from the action,
against what that press then waters, when a probe's value moves between two hourly steps."""
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import force as force_mod

from .harness import World
from .test_force import DAY, SENSOR, figures, force, forced_night
from .test_probes import BATTERY, PROBE, TRUST, probe_device, with_probe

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
    await hass.services.async_call("number", "set_value", {"entity_id": TRUST, "value": 0}, blocking=True)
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
