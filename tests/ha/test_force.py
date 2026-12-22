"""End to end, force irrigate (F-233, D-55, D-56): the four buttons, their four sensors, the actions, through
the integration in Home Assistant's test instance and the fake controller (tests/ha/harness.py). Made-up
numbers throughout."""
import dataclasses
import datetime as dt

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import force as force_mod
from custom_components.sprink_o_matic.core import night as night_mod
from custom_components.sprink_o_matic.core.model import Mode
from custom_components.sprink_o_matic.core.planner import ZoneMemory

from .harness import World

DAY = dt.datetime(2027, 1, 20, 12, 0)        # installed at noon: night 20 (from 00:05) is over, 21 is to come
EVENING = dt.datetime(2027, 1, 20, 23, 0)    # installed late: the first night is the 21st, from 00:05
NIGHT_OVER = dt.time(7, 30)
BUTTON = "button.sprink_o_matic_{}".format
SENSOR = "sensor.sprink_o_matic_{}".format


def last_night(world: World) -> dict:
    return world.attrs("sensor.sprink_o_matic_last_night")


async def force(hass: HomeAssistant, world: World, when: str, *, full: bool = False, amount: float | None = None):
    data = {"config_entry_id": world.entry.entry_id, "when": when, "full": full}
    if amount is not None:
        data["amount_mm"] = amount
    await hass.services.async_call(DOMAIN, "force", data, blocking=True)
    await hass.async_block_till_done()


async def forced_night(world: World, hours: int = 6) -> night_mod.Summary:
    """Until the forced night under way is done; its summary."""
    for _ in range(hours * 60):
        if world.rt.state.night.phase is night_mod.Phase.DONE:
            break
        await world.minutes(1)
    assert world.rt.state.night.phase is night_mod.Phase.DONE
    return world.rt.state.nights[-1]


def dry(world: World, **deficits) -> None:
    """The zones' dryness, set (the station's weather builds it slowly)."""
    st = world.rt.state
    world.rt.state = dataclasses.replace(st, deficits={**st.deficits, **deficits})


# ---- the sensors and the buttons ----------------------------------------------------------------------

async def test_each_button_has_a_sensor_with_its_figures(hass: HomeAssistant, world: World, options):
    await world.install(options, at=DAY)
    for kind, when, key in force_mod.BUTTONS:
        assert hass.states.get(BUTTON(key)).state != "unavailable"
        s, a = hass.states.get(SENSOR(key)), world.attrs(SENSOR(key))
        assert float(s.state) > 0 and s.attributes["unit_of_measurement"] == "L"
        assert (a["kind"], a["when"], a["refused"]) == (kind.value, when.value, None)
        assert set(a["zones"]) == {"lawn", "verge"} and a["minutes"] > 0 and a["cost"] > 0
        assert a["budget_cost"] + a["extra_cost"] == pytest.approx(a["cost"], abs=0.02)
        assert sum(z["litres"] for z in a["zones"].values()) == pytest.approx(float(s.state), abs=2)
    now, tonight = world.attrs(SENSOR("force_now")), world.attrs(SENSOR("force_tonight"))
    assert now["night"] == "2027-01-20" and now["start"].startswith("2027-01-20T12:00")
    assert tonight["night"] == "2027-01-21" and tonight["start"].startswith("2027-01-21T00:05")


async def test_force_full_figures_water_what_force_leaves_under_the_minimum(hass: HomeAssistant, world: World,
                                                                            options):
    await world.install(options, at=DAY)
    dry(world, lawn=3.0, verge=12.0)
    await world.rt.async_refresh_force()
    plain, full = world.attrs(SENSOR("force_now"))["zones"], world.attrs(SENSOR("force_full_now"))["zones"]
    assert plain["lawn"]["litres"] == 0 and plain["lawn"]["why"] == "under_minimum"
    assert full["lawn"]["why"] == "water" and full["lawn"]["mm"] == pytest.approx(3.0, abs=0.2)
    assert plain["verge"]["mm"] == full["verge"]["mm"] == pytest.approx(10.0, abs=0.2)     # the maximum dose


async def test_in_off_the_buttons_are_unavailable_and_the_action_refuses(hass: HomeAssistant, world: World,
                                                                         options):
    await world.install(options, at=DAY, mode="off")
    for *_, key in force_mod.BUTTONS:
        assert hass.states.get(BUTTON(key)).state == "unavailable"
        assert world.attrs(SENSOR(key))["refused"] == "off"
    with pytest.raises(ServiceValidationError, match="Off"):
        await force(hass, world, "now")
    assert world.rt.state.night.night is None or world.rt.state.night.phase is not night_mod.Phase.WAITING


# ---- now -------------------------------------------------------------------------------------------------

async def test_now_in_dry_run_is_a_night_on_paper_that_opens_nothing(hass: HomeAssistant, world: World, options):
    await world.install(options, at=DAY)
    figure = float(hass.states.get(SENSOR("force_now")).state)
    await world.press(BUTTON("force_now"))
    assert world.rt.state.night.force == "force" and world.rt.state.night.night == dt.date(2027, 1, 20)
    assert any("a forced watering begins now" in line for line in world.log)
    s = await forced_night(world)
    assert s.force == "force" and s.dry_run and s.stopped is None
    assert sum(s.delivered_l.values()) == pytest.approx(figure, abs=2)          # the sensor said so
    assert any(line.startswith("would open") or "would open" in line for line in world.log)
    assert not [c for c in world.calls if c[0] in ("switch", "number")] and not world.driven
    assert world.rt.state.runs and all(r.source == "dry_run" and r.extra_l == 0 for r in world.rt.state.runs)
    assert float(hass.states.get(SENSOR("extra_cost")).state) == 0


async def test_now_waters_through_a_rest_night_rain_and_wind(hass: HomeAssistant, world: World, options):
    """Watered last night (the zones rest), rain forecast, windy and raining by the gauge: a normal night
    would hold; a forced one waters."""
    options["entities"] |= {"rain_rate": "sensor.rain_rate"}
    world.forecast_mm = 2.0
    world.sensors["sensor.wind"] = 40.0
    world.sensors["sensor.gust"] = 60.0
    world.sensors["sensor.rain_rate"] = 4.0
    world.units["sensor.rain_rate"] = "mm/h"
    await world.install(options, at=DAY)
    world.rt.state = dataclasses.replace(world.rt.state, memory={
        z: ZoneMemory(last_watered=dt.date(2027, 1, 19)) for z in ("lawn", "verge")})
    await world.press(BUTTON("force_now"))
    s = await forced_night(world)
    assert s.verdicts == {"lawn": "water", "verge": "water"} and s.passes
    assert "wind" not in s.waits_min and "rain" not in s.waits_min


async def test_now_below_the_minimum_force_waters_nothing_force_full_waters_it(hass: HomeAssistant, world: World,
                                                                                options):
    await world.install(options, at=DAY)
    dry(world, lawn=3.0, verge=0.0)
    await world.press(BUTTON("force_now"))
    s = await forced_night(world, 1)
    assert s.verdicts == {"lawn": "under_minimum", "verge": "under_minimum"} and not s.passes
    await world.press(BUTTON("force_full_now"))
    s = await forced_night(world)
    assert s.verdicts["lawn"] == "water" and s.delivered_l["lawn"] == pytest.approx(3.0 * 300, rel=0.1)


async def test_an_amount_waters_that_much_capped_at_the_maximum_dose(hass: HomeAssistant, world: World, options):
    await world.install(options, at=DAY)
    dry(world, lawn=0.0, verge=0.0)
    await force(hass, world, "now", full=True, amount=4.0)
    s = await forced_night(world)
    assert s.delivered_l["lawn"] == pytest.approx(4.0 * 300, rel=0.1)
    with pytest.raises(ServiceValidationError, match="Force full only"):
        await force(hass, world, "now", amount=4.0)
    await force(hass, world, "now", full=True, amount=40.0)          # the night already had 4 of its 10 mm
    s = await forced_night(world)
    assert s.delivered_l["lawn"] == pytest.approx(6.0 * 300, rel=0.1)


async def figures(hass: HomeAssistant, world: World, when: str, **data) -> dict:
    return await hass.services.async_call(DOMAIN, "force_figures", {
        "config_entry_id": world.entry.entry_id, "when": when, **data}, blocking=True, return_response=True)


async def test_the_figures_for_an_amount_are_what_the_press_then_waters(hass: HomeAssistant, world: World, options):
    """With no zone short, the button's sensor says nothing: an amount still waters, and its figures say it."""
    await world.install(options, at=DAY)
    dry(world, lawn=0.0, verge=0.0)
    await world.rt.async_refresh_force()
    assert float(hass.states.get(SENSOR("force_full_now")).state) == 0
    before, seen, log = world.rt.state, hass.states.get(SENSOR("force_full_now")), len(world.log)
    told = await figures(hass, world, "now", full=True, amount_mm=5)
    assert told["litres"] == pytest.approx(5 * (300 + 200), rel=0.1) and told["cost"] > 0
    assert (told["kind"], told["when"], told["amount_mm"], told["refused"]) == ("full", "now", 5, None)
    assert world.rt.state is before and hass.states.get(SENSOR("force_full_now")) is seen     # nothing pressed
    assert len(world.log) == log and not world.driven
    await force(hass, world, "now", full=True, amount=5)
    s = await forced_night(world)
    for z in ("lawn", "verge"):
        assert s.delivered_l[z] == pytest.approx(told["zones"][z]["litres"], abs=1)
    capped = await figures(hass, world, "now", full=True, amount_mm=40)           # 5 of the night's 10 mm are left
    assert [z["mm"] for z in capped["zones"].values()] == [pytest.approx(5.0, abs=0.3)] * 2


async def test_the_figures_without_an_amount_are_the_sensors(hass: HomeAssistant, world: World, options):
    await world.install(options, at=DAY)
    await world.rt.async_refresh_force()
    for kind, when, key in force_mod.BUTTONS:
        told = await figures(hass, world, when.value, full=kind is force_mod.Kind.FULL)
        assert told["litres"] == float(hass.states.get(SENSOR(key)).state) and told["amount_mm"] is None
        a = world.attrs(SENSOR(key))
        shared = (set(a) & set(told)) - {"amount_mm"}                       # only the tonight sensors carry it
        assert {"minutes", "cost", "budget_cost", "extra_cost", "zones", "night", "start", "refused"} <= shared
        assert {k: told[k] for k in shared} == {k: a[k] for k in shared}


async def test_the_figures_take_what_the_press_takes_and_say_when_it_is_refused(hass: HomeAssistant, world: World,
                                                                                options):
    await world.install(options, at=DAY)
    with pytest.raises(ServiceValidationError, match="Force full only"):
        await figures(hass, world, "now", amount_mm=4)
    with pytest.raises(vol.Invalid):
        await figures(hass, world, "now", full=True, amount_mm=0)
    await force(hass, world, "now", full=True)
    assert (await figures(hass, world, "now", full=True, amount_mm=4))["refused"] == "night_under_way"
    assert (await figures(hass, world, "tonight", full=True, amount_mm=4))["refused"] is None
    await world.select("select.sprink_o_matic_mode", "off")
    assert (await figures(hass, world, "tonight", full=True, amount_mm=4))["refused"] == "off"


async def test_tonight_set_with_an_amount_shows_that_amounts_figures(hass: HomeAssistant, world: World, options):
    await world.install(options, at=EVENING)
    dry(world, lawn=0.0, verge=0.0)
    told = await figures(hass, world, "tonight", full=True, amount_mm=5)
    await force(hass, world, "tonight", full=True, amount=5)
    s, a = hass.states.get(SENSOR("force_full_tonight")), world.attrs(SENSOR("force_full_tonight"))
    assert a["pressed"] is True and a["amount_mm"] == 5
    assert float(s.state) == told["litres"] > 2000 and a["cost"] == told["cost"] > 0 and a["zones"] == told["zones"]
    for other in ("force_now", "force_tonight", "force_full_now"):              # the other buttons': their own press
        assert float(hass.states.get(SENSOR(other)).state) == 0, other
    plain = await figures(hass, world, "tonight", full=True)                     # a new press would replace it
    assert plain["litres"] == 0
    await hass.services.async_call(DOMAIN, "cancel_force", {"config_entry_id": world.entry.entry_id}, blocking=True)
    await hass.async_block_till_done()
    assert float(hass.states.get(SENSOR("force_full_tonight")).state) == 0
    await force(hass, world, "tonight", full=True, amount=5)
    await world.until(NIGHT_OVER)
    assert world.rt.state.nights[-1].delivered_l["lawn"] == pytest.approx(told["zones"]["lawn"]["litres"], rel=0.05)


async def test_now_while_a_night_is_under_way_is_refused_and_pressing_twice_is_too(hass: HomeAssistant,
                                                                                    world: World, options):
    await world.install(options, at=EVENING)
    await world.until(dt.time(0, 20))
    assert world.rt.state.night.phase is not night_mod.Phase.DONE
    assert world.attrs(SENSOR("force_now"))["refused"] == "night_under_way"
    with pytest.raises(ServiceValidationError, match="night is under way"):
        await world.press(BUTTON("force_now"))
    await world.until(NIGHT_OVER)
    await world.press(BUTTON("force_full_now"))                        # once it is done: allowed
    with pytest.raises(ServiceValidationError, match="night is under way"):
        await world.press(BUTTON("force_full_now"))                    # but not twice while it runs


async def test_now_is_refused_while_the_regular_night_is_being_begun(hass: HomeAssistant, world: World, options):
    """The regular night's start awaits the forecast; a 'now' in that moment is refused, before its own forecast
    lookup and again after it (the regular night may have begun while it waited)."""
    await world.install(options, at=DAY)
    before, outlook, asked = world.rt.state.night, world.rt.async_outlook, []

    async def counted(start, now):
        asked.append(now)
        return await outlook(start, now)

    world.rt.async_outlook = counted
    world.rt._beginning = dt.date(2027, 1, 21)                         # the regular night being begun
    with pytest.raises(ServiceValidationError, match="night is under way"):
        await world.press(BUTTON("force_now"))
    assert asked == []                                                 # refused at once: no forecast asked
    world.rt._beginning = None

    async def meanwhile(start, now):                                   # it begins while 'now' waits
        world.rt._beginning = dt.date(2027, 1, 21)
        return await outlook(start, now)

    world.rt.async_outlook = meanwhile
    with pytest.raises(ServiceValidationError, match="night is under way"):
        await world.press(BUTTON("force_now"))
    assert world.rt.state.night == before                              # no forced night begun
    world.rt._beginning, world.rt.async_outlook = None, outlook
    await world.press(BUTTON("force_now"))                             # and with nothing racing: it begins
    assert world.rt.state.night.force == "force"


async def test_now_after_tonight_s_night_waters_only_up_to_the_night_s_maximum(hass: HomeAssistant, world: World,
                                                                              options):
    """The night already watered (on paper) its maximum dose: a press the same night adds nothing."""
    options["settings"]["supply"] = {"type": "unlimited"}                    # no run cut by the tank
    await world.install(options, at=EVENING)
    await world.until(NIGHT_OVER)
    assert last_night(world)["zones"]["lawn"]["why"] == "water"
    await world.press(BUTTON("force_full_now"))
    s = await forced_night(world, 1)
    assert s.verdicts == {"lawn": "night_max", "verge": "night_max"} and not s.passes


async def test_now_with_the_tank_short_waits_for_it(hass: HomeAssistant, world: World, options):
    options["settings"]["tank"] |= {"float_band_l": None, "fill_lpm": None}
    await world.install(options, at=DAY, tank_full=False)
    await world.press(BUTTON("force_now"))
    await world.minutes(3)
    assert world.rt.state.night.reason == "tank" and not world.rt.state.night.passes


async def test_now_with_another_valve_on_waits_for_it(hass: HomeAssistant, world: World, options):
    await world.install(options, at=DAY)
    world.set("switch.valve_2", "on")                                  # someone watering by hand
    await world.press(BUTTON("force_now"))
    await world.minutes(3)
    assert world.rt.state.night.reason == "busy" and not world.rt.state.night.passes
    world.set("switch.valve_2", "off")
    await world.minutes(2)
    assert world.rt.state.night.watering is not None


# ---- tonight ------------------------------------------------------------------------------------------------

async def test_tonight_forces_the_next_night_through_rain_in_the_forecast(hass: HomeAssistant, world: World,
                                                                          options):
    world.forecast_mm = 2.0
    await world.install(options, at=EVENING)
    await world.press(BUTTON("force_tonight"))
    assert world.rt.state.forced == force_mod.Force(force_mod.Kind.FORCE, night=dt.date(2027, 1, 21), mode=Mode.DRY_RUN)
    assert world.attrs(SENSOR("force_tonight"))["pressed"] is True
    assert hass.states.get("sensor.sprink_o_matic_summary").state.startswith("Forced.")
    await world.until(NIGHT_OVER)
    a = last_night(world)
    assert (a["zones"]["lawn"]["why"], a["zones"]["verge"]["why"]) == ("water", "water")
    assert world.rt.state.forced is None                               # spent
    await world.until(NIGHT_OVER)                                      # the next night is a normal one again
    assert last_night(world)["zones"]["lawn"]["why"] == "rain_forecast"


async def test_tonight_pressed_twice_holds_the_latest_and_can_be_cancelled(hass: HomeAssistant, world: World,
                                                                            options):
    world.forecast_mm = 2.0
    await world.install(options, at=EVENING)
    await world.press(BUTTON("force_tonight"))
    await world.press(BUTTON("force_full_tonight"))
    assert world.rt.state.forced.kind is force_mod.Kind.FULL
    assert world.attrs(SENSOR("force_tonight"))["pressed"] is False
    assert world.attrs(SENSOR("force_full_tonight"))["pressed"] is True
    await hass.services.async_call(DOMAIN, "cancel_force", {"config_entry_id": world.entry.entry_id}, blocking=True)
    assert world.rt.state.forced is None and "Force for tonight cancelled" in world.log
    await world.until(NIGHT_OVER)
    assert last_night(world)["zones"]["lawn"]["why"] == "rain_forecast"


async def test_tonight_pressed_after_the_window_is_for_the_next_night(hass: HomeAssistant, world: World, options):
    world.forecast_mm = 2.0
    await world.install(options, at=EVENING)
    await world.until(NIGHT_OVER)
    await world.press(BUTTON("force_tonight"))
    assert world.rt.state.forced.night == dt.date(2027, 1, 22)
    await world.until(NIGHT_OVER)
    assert last_night(world)["night"] == "2027-01-22" and last_night(world)["zones"]["lawn"]["why"] == "water"


async def test_tonight_survives_a_restart_before_the_window(hass: HomeAssistant, world: World, options):
    world.forecast_mm = 2.0
    await world.install(options, at=EVENING)
    await force(hass, world, "tonight", full=True, amount=3.0)
    await world.restart(down_min=5)
    assert world.rt.state.forced == force_mod.Force(force_mod.Kind.FULL, 3.0, dt.date(2027, 1, 21), Mode.DRY_RUN)
    await world.until(NIGHT_OVER)
    s = world.rt.state.nights[-1]
    assert s.force == "full" and s.delivered_l["lawn"] == pytest.approx(3.0 * 300, rel=0.1)


# ---- a 'tonight' holds only in the mode it was pressed in (F1) ---------------------------------------------

async def test_tonight_pressed_in_dry_run_never_waters_when_switched_to_live(hass: HomeAssistant, world: World,
                                                                            options):
    """A press in Dry run is a simulation (D-56). Switched to Live before the window, the mark is dropped,
    said in the logbook and as an event, and the night is a normal Live night: here rain is forecast, so no
    valve opens and nothing is booked as extra."""
    options["settings"]["budget"] |= {"summer": 1, "winter": 1, "year": 1}
    world.forecast_mm = 2.0
    await world.install(options, at=EVENING)
    await world.press(BUTTON("force_full_tonight"))
    assert world.rt.state.forced.mode is Mode.DRY_RUN
    await world.go_live()
    assert world.rt.state.forced is None
    assert any(m.startswith("Force for the night of 2027-01-21 dropped: the mode changed") for m in world.log)
    gone = [e for e in world.events if e["type"] == "force_cancelled"]
    assert gone == [{"type": "force_cancelled", "mode": "dry_run", "night": "2027-01-21", "kind": "full",
                     "amount_mm": None, "reason": "mode_changed", "text": gone[0]["text"]}]
    assert world.attrs(SENSOR("force_full_tonight"))["pressed"] is False
    await world.until(NIGHT_OVER)
    a = last_night(world)
    assert a["night"] == "2027-01-21" and a["zones"]["lawn"]["why"] == "rain_forecast"
    assert world.rt.state.nights[-1].force == "" and not world.rt.state.nights[-1].dry_run
    assert not [d for d in world.driven if d[0] == "Open"]
    assert not [r for r in world.rt.state.runs if r.real]
    assert float(hass.states.get(SENSOR("extra_cost")).state) == 0


async def test_tonight_pressed_in_live_is_dropped_on_leaving_live(hass: HomeAssistant, world: World, options):
    world.forecast_mm = 2.0
    await world.install(options, at=EVENING)
    await world.go_live()
    await world.press(BUTTON("force_tonight"))
    assert world.rt.state.forced.mode is Mode.LIVE
    await world.select("select.sprink_o_matic_mode", "dry_run")
    assert world.rt.state.forced is None
    gone = [e for e in world.events if e["type"] == "force_cancelled"]
    assert len(gone) == 1 and gone[0]["mode"] == "live" and gone[0]["reason"] == "mode_changed"
    await world.until(NIGHT_OVER)
    assert world.rt.state.nights[-1].force == "" and last_night(world)["zones"]["lawn"]["why"] == "rain_forecast"


async def test_cancelling_tonight_is_an_event_too(hass: HomeAssistant, world: World, options):
    await world.install(options, at=EVENING)
    await force(hass, world, "tonight", full=True, amount=3.0)
    await hass.services.async_call(DOMAIN, "cancel_force", {"config_entry_id": world.entry.entry_id}, blocking=True)
    gone = [e for e in world.events if e["type"] == "force_cancelled"]
    assert len(gone) == 1 and gone[0]["reason"] == "cancelled" and gone[0]["amount_mm"] == 3.0
    assert gone[0]["text"] == "Force for tonight cancelled"


# ---- Live: the same valves, gate, guard and events; the money --------------------------------------------

async def test_live_now_past_the_budget_books_the_rest_as_extra(hass: HomeAssistant, world: World, options):
    options["settings"]["budget"] |= {"summer": 1, "winter": 1, "year": 1}
    await world.install(options, at=DAY)
    a = world.attrs(SENSOR("force_now"))
    assert a["extra_cost"] > 10 * a["budget_cost"]                    # the month's $1 pays a few litres only
    await world.go_live()
    await world.press(BUTTON("force_now"))
    s = await forced_night(world)
    assert s.force == "force" and not s.dry_run and s.passes
    opened = [d for d in world.driven if d[0] == "Open"]
    assert {z for _, z, _ in opened} == {"lawn", "verge"}
    real = [r for r in world.rt.state.runs if r.real]
    assert real and all(r.source == "auto" for r in real)
    assert sum(r.extra_l for r in real) > 0.9 * sum(r.litres for r in real)
    assert float(hass.states.get(SENSOR("extra_cost")).state) > 0
    assert world.attrs(SENSOR("extra_cost"))["litres"] == pytest.approx(sum(r.extra_l for r in real), abs=1)
    assert float(hass.states.get("sensor.sprink_o_matic_month_cost").state) <= 1    # the extra: never in it
    started = [e for e in world.events if e["type"] == "night_started"]
    assert started[-1]["force"] == "force" and started[-1]["mode"] == "live"
    types = [e["type"] for e in world.events]
    assert "night_started" in types and "pass_started" in types and "night_ended" in types
    assert not world.rt.state.ours                                     # every valve of ours seen closed


async def test_live_now_inside_the_budget_books_nothing_as_extra(hass: HomeAssistant, world: World, options):
    await world.install(options, at=DAY)
    await world.go_live()
    await world.press(BUTTON("force_now"))
    await forced_night(world)
    real = [r for r in world.rt.state.runs if r.real]
    assert real and all(r.extra_l == 0 for r in real)
    assert float(hass.states.get(SENSOR("extra_cost")).state) == 0
    assert float(hass.states.get("sensor.sprink_o_matic_month_cost").state) > 0
    lawn = world.rt.state.memory["lawn"].last_watered
    assert lawn == dt.date(2027, 1, 20)                                # a real watering: the next night rests


async def test_live_a_forced_night_is_cut_like_any_night(hass: HomeAssistant, world: World, options):
    await world.install(options, at=DAY)
    await world.go_live()
    await world.press(BUTTON("force_now"))
    for _ in range(10):
        await world.minutes(1)
        if (w := world.rt.state.night.watering) and w.seen_open:
            break
    await world.press(BUTTON("cut"))
    await world.minutes(1)
    assert world.rt.state.night.stopped == "cut"
    assert hass.states.get("switch.valve_1").state == hass.states.get("switch.valve_2").state == "off"
