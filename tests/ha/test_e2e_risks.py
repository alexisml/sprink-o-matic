"""End to end: the behaviours with the most at stake (the D audit's riskiest gaps), through the integration
in Home Assistant's test instance: valves that disobey, the soak, the controller's limit, the tank never
marked full, the window's end from Home Assistant's sunrise, a real run's booking and the money it shows,
and the logbook in Spanish. Each test changes only what it is about (tests/ha/harness.py)."""
import dataclasses
import datetime as dt
import re

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic.core import night as night_mod

from .harness import World
from .test_forms import shown
from .test_warnings import ours

AT = dt.datetime(2027, 1, 20, 23, 0)          # installed: the first night is the 21st, from 00:05
NIGHT_OVER = dt.time(7, 30)


def last_night(world: World) -> dict:
    return world.attrs("sensor.sprink_o_matic_last_night")


def number(hass: HomeAssistant, entity: str) -> float:
    return float(hass.states.get(entity).state)


# ---- valves that disobey (Live, with a stand-in for the valve driver) ------------------------------------

async def test_live_a_night_opens_waters_and_closes_through_the_valves(hass: HomeAssistant, world: World,
                                                                         options):
    """The control for the two below: valves that obey. Each pass opens its valve, the controller's timer
    closes it, and the run is booked as real water."""
    await world.install(options, at=AT)
    await world.go_live()
    await world.until(dt.time(2, 0))
    opened = [z for kind, z, _ in world.driven if kind == "Open"]
    assert opened[:1] == ["lawn"] and not world.rt.state.night.stopped
    assert number(hass, "sensor.sprink_o_matic_zone_water_lawn") > 0                 # booked from the valve


async def test_live_a_valve_that_never_opens_stops_the_night_and_is_closed(hass: HomeAssistant, world: World,
                                                                             options):
    """F-051: the lawn's valve ignores Open. Two minutes after asking, the night stops, says why, and asks
    the valve to close in case it opens late; nothing else is opened."""
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("open",)})
    await world.until(dt.time(0, 5))
    await world.minutes(1)
    asked = world.rt.state.night.watering
    assert asked and asked.zone == "lawn"
    await world.minutes(night_mod.OPEN_TIMEOUT // dt.timedelta(minutes=1) + 1)
    n = world.rt.state.night
    assert n.phase is night_mod.Phase.DONE and n.stopped == "valve_did_not_open"
    assert [(k, z) for k, z, _ in world.driven] == [("Open", "lawn"), ("Close", "lawn")]
    await world.until(NIGHT_OVER)
    assert [(k, z) for k, z, _ in world.driven] == [("Open", "lawn"), ("Close", "lawn")]
    assert last_night(world)["stopped"] == "valve_did_not_open"
    assert any("the valve didn't open" in line for line in world.log)              # in the logbook; the alert below
    assert number(hass, "sensor.sprink_o_matic_zone_water_lawn") == 0


async def test_live_a_valve_that_never_opens_raises_the_alert(hass: HomeAssistant, world: World, options):
    """F-051, C-14: a valve that never opens is a broken installation, not a quiet night: the alert entity
    says the night stopped and why, as it does for a valve stuck open or a controller that can't be reached."""
    await world.install(options, at=AT)
    await world.go_live({"lawn": ("open",)})
    await world.until(dt.time(0, 5))
    await world.minutes(night_mod.OPEN_TIMEOUT // dt.timedelta(minutes=1) + 2)
    assert world.rt.state.night.stopped == "valve_did_not_open"
    alert = hass.states.get("binary_sensor.sprink_o_matic_alert")
    assert alert.state == "on" and "the valve didn't open" in alert.attributes["text"]


async def test_live_a_valve_that_stays_open_is_asked_again_then_the_night_stops(hass: HomeAssistant,
                                                                                world: World, options):
    """D-54 (F-052, Q-66): the lawn's valve has a run-time number and ignores its timer and Close. Two
    minutes past the pass's end it is switched off, then again every 30 seconds for 2 minutes; still open,
    the night stops ("the valve did not report closed"), raises the alert, and opens nothing more."""
    options["entities"]["zones"]["lawn"]["run_time"] = "number.run_time_1"
    await world.install(options, at=AT)
    world.set("number.run_time_1", "15")
    await world.go_live({"lawn": ("close",)})
    await world.until(dt.time(0, 5))
    await world.minutes(1)
    w = world.rt.state.night.watering
    assert w and w.zone == "lawn" and hass.states.get("switch.valve_1").state == "on"
    assert world.run_time["number.run_time_1"] == w.minutes                         # set before it opened
    overdue = w.ends + night_mod.CLOSE_GRACE
    await world.until(overdue.astimezone(world.tz) + dt.timedelta(minutes=4))
    closes = [t for k, z, t in world.driven if k == "Close" and z == "lawn"]
    assert len(closes) == 5 and min(closes) >= overdue - dt.timedelta(seconds=1)
    assert [b - a for a, b in zip(closes, closes[1:])] == [night_mod.CLOSE_RETRY] * 3 + [
        closes[-1] - closes[-2]] and closes[-1] - closes[0] <= night_mod.CLOSE_RETRY_FOR + dt.timedelta(seconds=1)
    assert world.rt.state.night.stopped == "valve_did_not_close"
    assert [k for k, _, _ in world.driven].count("Open") == 1                       # nothing else opened
    alert = hass.states.get("binary_sensor.sprink_o_matic_alert")
    assert alert.state == "on" and "the valve did not report closed" in alert.attributes["text"]


# ---- the soak, the controller's limit, the tank ----------------------------------------------------------

def gaps_min(passes) -> list[tuple[float, float]]:
    """(the pass's minutes, the minutes from its end to the next pass's start), pass by pass."""
    ps = sorted(passes, key=lambda p: p.start)
    return [(a.minutes, (b.start - a.start).total_seconds() / 60 - a.minutes) for a, b in zip(ps, ps[1:], strict=False)]


async def test_every_pass_is_followed_by_the_soak(hass: HomeAssistant, world: World, options):
    """F-033: a 30-minute minimum and 3 x the pass: after each 14-minute pass the next waits 42 minutes;
    the soak's minutes show on last night, and the summary says the setting."""
    options["settings"]["waits"] |= {"soak_min": 30, "soak_factor": 3}
    await world.install(options, at=AT)
    await world.until(NIGHT_OVER)
    night = world.rt.state.nights[-1]
    gaps = gaps_min(night.passes)
    assert len(gaps) >= 3 and all(gap >= max(30, 3 * ran) - 0.5 for ran, gap in gaps)
    assert any(gap >= 42 - 0.5 for _, gap in gaps)                                   # the factor, after 14 min
    assert last_night(world)["waits_min"]["soak"] > 0
    assert world.attrs("sensor.sprink_o_matic_summary")["soak_min"] == 30


async def test_a_controller_limit_below_our_maximum_warns_and_bounds_nothing(hass: HomeAssistant, world: World,
                                                                              options):
    """F-030 (D-42): the controller reports 8 minutes, under our 14-minute run maximum. The passes keep
    our maximum, and the alert entity says the controller would cut them short."""
    await world.install(options, at=AT, limit="8")
    alert = hass.states.get("binary_sensor.sprink_o_matic_alert")
    assert alert.state == "on" and "8" in alert.attributes["text"]
    await world.until(NIGHT_OVER)
    assert max(p.minutes for p in world.rt.state.nights[-1].passes) == 14


async def test_a_controller_that_never_reports_its_limit_holds_nothing(hass: HomeAssistant, world: World,
                                                                        options):
    """F-040 (D-42): no limit is ever read. The night waters both zones in our own passes, and no alert."""
    await world.install(options, at=AT, limit=None)
    await world.until(NIGHT_OVER)
    a = last_night(world)
    assert (a["zones"]["lawn"]["why"], a["zones"]["verge"]["why"], a["stopped"]) == ("water", "water", None)
    assert max(p.minutes for p in world.rt.state.nights[-1].passes) == 14
    assert hass.states.get("binary_sensor.sprink_o_matic_alert").state == "off"


async def test_a_new_install_with_a_refill_rate_starts_full(hass: HomeAssistant, world: World, options):
    """F-071: Tank full never pressed, a float refill set and no supply meter: the tank starts full."""
    await world.install(options, at=AT, tank_full=False)
    capacity = options["settings"]["tank"]["capacity_l"]
    assert capacity - 10 <= number(hass, "sensor.sprink_o_matic_tank") <= capacity
    assert world.attrs("sensor.sprink_o_matic_tank")["assumed_refill"] is True


@pytest.mark.parametrize("mode", ["live", "dry_run"])
async def test_a_tank_with_a_rate_and_no_float_band_refills_as_it_waters(hass: HomeAssistant, world: World, options,
                                                                         mode):
    """F-071: an empty band is 0. The tank holds 1000 L over its reserve; the night draws more, for the tank starts
    to refill at its rate as soon as a run is booked, and it stays between empty and full, on paper too. In a dry
    run the real one isn't touched."""
    options["settings"]["tank"] |= {"capacity_l": 2000, "reserve_l": 1000, "house_lph": 0, "float_band_l": None,
                                    "fill_lpm": 40}
    await world.install(options, at=AT, tank_full=False)
    if mode == "live":
        await world.go_live()
    levels = []

    def look():
        st = world.rt.state
        levels.append((st.dry_tank if mode == "dry_run" and st.dry_tank else st.tank).estimate_l)
    await world.until(NIGHT_OVER, each=look)
    night = world.rt.state.nights[-1]
    assert night.dry_run is (mode == "dry_run") and sum(night.delivered_l.values()) > 1200
    assert min(levels) < 1700 and all(0 <= x <= 2000 for x in levels) and levels[-1] == 2000
    assert 40 in {round(b - a, 1) for a, b in zip(levels, levels[1:], strict=False)}            # L a minute
    assert mode == "live" or world.rt.state.tank.estimate_l == 2000


async def test_a_tank_never_seen_full_without_a_refill_is_empty_and_waters_nothing(hass: HomeAssistant,
                                                                                   world: World, options):
    """F-070, F-071: no refill rate, Tank full never pressed: the tank counts as empty, so the night
    opens nothing, and pressing Tank full gives it water."""
    options["settings"]["tank"] |= {"float_band_l": None, "fill_lpm": None}
    await world.install(options, at=AT, tank_full=False)
    assert number(hass, "sensor.sprink_o_matic_tank") == 0
    assert world.attrs("sensor.sprink_o_matic_tank")["assumed_refill"] is False
    await world.until(NIGHT_OVER)
    assert not world.rt.state.nights[-1].passes
    await world.press("button.sprink_o_matic_tank_full")
    assert number(hass, "sensor.sprink_o_matic_tank") > 0


def low_tank(world: World, options, sensor: str, litres: int = 300, **tank) -> str:
    """A tank of 2000 L with a reserve of 1000 counted by `sensor`, `litres` in it. Returns the sensor's entity."""
    options["settings"]["tank"] |= {"capacity_l": 2000, "reserve_l": 1000, "house_lph": 0} | tank
    options["entities"][sensor] = entity = f"sensor.{sensor}"
    world.sensors[entity] = litres if sensor == "tank_level" else 0
    return entity


@pytest.mark.parametrize(("sensor", "silent", "rate"), [("tank_level", False, None), ("tank_level", True, None),
                                                        ("tank_level", True, 40), ("tank_fill", True, None)])
async def test_live_opens_nothing_from_a_tank_under_its_reserve(hass: HomeAssistant, world: World, options, sensor,
                                                                silent, rate):
    """F-227: a dry run's rule for its own copy never reaches Live, and a sensor that went silent, no fill rate set
    or its level last seen low (F-071), leaves the count where it was: not a valve opens. The evening's plan says so
    too, and the night's words speak of no refill. Unavailable, the held count is a repair, the panel's line and the
    alert."""
    entity = low_tank(world, options, sensor, fill_lpm=rate, float_band_l=None)
    await world.install(options, at=AT, tank_full=False)
    await world.go_live()
    await world.minutes(2)
    world.rt.state = dataclasses.replace(world.rt.state, tank=dataclasses.replace(world.rt.state.tank, estimate_l=300))
    if silent:
        world.sensors[entity] = "unavailable"
    await world.until(NIGHT_OVER)
    assert "Open" not in [k for k, _, _ in world.driven] and number(hass, "sensor.sprink_o_matic_tank") == 300
    assert world.rt.state.nights and not world.rt.state.dry_tank
    said = hass.states.get("sensor.sprink_o_matic_last_night").state
    assert "not enough water in the tank" in said and "refill" not in said
    await world.until(dt.time(20, 30))
    assert sum(world.rt.state.plan.summary.delivered_l.values()) == 0
    kind, says = ("tank_held_low", "press Tank full") if rate else ("tank_held", "down to the reserve")
    assert ours(hass, "tank_assumed") == {} and bool(ours(hass, kind)) is silent
    assert (kind in [w.kind for w in world.rt.active_warnings()]) is silent
    assert (says in (world.attrs("binary_sensor.sprink_o_matic_alert").get("text") or "")) is silent


async def test_a_refill_assumed_past_a_silent_sensor_is_told(hass: HomeAssistant, world: World, options):
    """F-227: with a float band the count goes on without its sensor, so a repair, the panel's line and the alert say
    that the pump can run dry, until the sensor counts again."""
    entity = low_tank(world, options, "tank_level", 1700, fill_lpm=40, float_band_l=250)
    await world.install(options, at=AT, tank_full=False)
    await world.go_live()
    await world.minutes(2)
    world.sensors[entity] = "unavailable"
    await world.minutes(10)
    assert ours(hass, "tank_assumed") == {}                                          # a restart's gap is no news
    await world.minutes(7)
    since = world.rt.state.tank.silence.told.astimezone(world.tz)
    assert ours(hass, "tank_assumed") == {f"{world.entry.entry_id}_tank_assumed": {"since": f"{since:%Y-%m-%d %H:%M}"}}
    assert "tank_assumed" in [w.kind for w in world.rt.active_warnings()]
    alert = "binary_sensor.sprink_o_matic_alert"
    assert hass.states.get(alert).state == "on" and "the pump can run dry" in world.attrs(alert)["text"]
    world.sensors[entity] = 500
    await world.minutes(2)
    assert ours(hass, "tank_assumed") == {} and "pump" not in (world.attrs(alert).get("text") or "")


@pytest.mark.parametrize("back_l", [None, 700])
async def test_a_tank_whose_sensor_failed_waters_by_its_fill_rate_and_says_so(hass: HomeAssistant, world: World,
                                                                              options, back_l):
    """F-071: Live, no float band: the level goes unavailable at 1700 L, the fill rate counts on from there and the
    night waters. The logbook, the alert, the night's summary and the month's count name the fallback. The sensor back
    amid the night counts at once: 700 L is under the reserve, so no other run opens, and the logbook says both."""
    entity = low_tank(world, options, "tank_level", 1700, fill_lpm=40, float_band_l=None)
    await world.install(options, at=AT, tank_full=False)
    await world.go_live()
    await world.minutes(2)
    world.sensors[entity] = "unavailable"
    await world.until(dt.time(0, 40))
    began = [x for x in world.log if "fallback mode" in x]
    assert len(began) == 1 and "its fill rate counts it" in began[0]
    assert "fallback mode" in world.attrs("binary_sensor.sprink_o_matic_alert")["text"]
    assert world.rt.state.recap.now.alerts == {"alert.tank_assumed": 1}
    opened = [k for k, _, _ in world.driven].count("Open")
    assert opened
    if back_l:
        by_rate = number(hass, "sensor.sprink_o_matic_tank")
        world.sensors[entity] = back_l
        await world.minutes(2)
        assert number(hass, "sensor.sprink_o_matic_tank") == back_l and ours(hass, "tank_assumed") == {}
    await world.until(NIGHT_OVER)
    after = [k for k, _, _ in world.driven].count("Open")
    assert after == opened if back_l else after > opened
    assert last_night(world)["tank_fallback"] is True
    assert "fallback mode" in hass.states.get("sensor.sprink_o_matic_last_night").state
    over = [x for x in world.log if "sensor counts it again" in x]
    assert len(over) == bool(back_l)
    if back_l:
        said, was = (float(x) for x in re.findall(r"(\d+) L", over[0]))
        assert said == 700 and by_rate <= was <= by_rate + 40                              # a minute's refill at most


async def test_a_dismissed_tank_sensor_warns_again_when_it_fails_again(hass: HomeAssistant, world: World, options):
    """F-227: dismissed, it stays quiet while that failure lasts, in Off and back too; the sensor back and gone again
    is a new one."""
    entity = low_tank(world, options, "tank_level", 1700, fill_lpm=40, float_band_l=250)
    await world.install(options, at=AT, tank_full=False)
    world.sensors[entity] = "unavailable"
    await world.minutes(17)
    (issue,) = ours(hass, "tank_assumed")
    ir.async_ignore_issue(hass, "sprink_o_matic", issue, True)
    await world.minutes(2)
    for mode in ("off", "dry_run"):
        await world.select("select.sprink_o_matic_mode", mode)
        await world.minutes(2)
        assert world.rt.active_warnings() == () and "tank_assumed" in world.rt.state.dismissed
    await hass.config_entries.async_reload(world.entry.entry_id)
    await world.minutes(2)
    assert sum("fallback mode: no sensor" in x for x in world.log) == 1        # not again, after Off or a restart
    world.sensors[entity] = 1650
    await world.minutes(2)
    assert "tank_assumed" not in world.rt.state.dismissed
    world.sensors[entity] = "unavailable"
    await world.minutes(17)
    assert [w.kind for w in world.rt.active_warnings()] == ["tank_assumed"] and ours(hass, "tank_assumed")
    assert sum("fallback mode: no sensor" in x for x in world.log) == 2


async def test_tank_full_against_a_low_reading_ignores_the_sensor_until_the_tanks_settings_are_saved(
        hass: HomeAssistant, world: World, options):
    """F-071, the owner's word: from the press the fill rate counts the tank. A warning that can't be dismissed, the
    alert, the logbook and the night's summary say so, over a restart, until the tank's form is saved."""
    low_tank(world, options, "tank_level", 700, fill_lpm=40, float_band_l=250)
    await world.install(options, at=dt.datetime(2027, 1, 20, 23, 40), tank_full=False)
    await world.go_live()
    await world.minutes(2)
    press = "button.sprink_o_matic_tank_full"
    await world.press(press)
    assert number(hass, "sensor.sprink_o_matic_tank") == 2000 and sum("read 700 L" in x for x in world.log) == 1
    (issue,) = ours(hass, "tank_ignored")
    ir.async_ignore_issue(hass, "sprink_o_matic", issue, True)
    await hass.async_block_till_done()
    assert ours(hass, "tank_ignored") and ir.async_get(hass).async_get_issue(
        "sprink_o_matic", issue).dismissed_version is None
    assert not world.rt.dismiss("tank_ignored") and world.rt.state.dismissed == {}
    await world.until(dt.time(0, 20))
    attrs = world.attrs("sensor.sprink_o_matic_tank")
    assert attrs["source"] == "rate" and attrs["calculated"] and attrs["sensor_ignored_since"]
    assert "ignored" in world.attrs("binary_sensor.sprink_o_matic_alert")["text"]
    assert "Open" in [k for k, _, _ in world.driven] and world.rt.state.night.tank_ignored
    assert world.rt.state.recap.now.alerts == {"alert.tank_ignored": 1}
    await world.restart()
    assert world.rt.state.tank.ignored and [w.kind for w in world.rt.active_warnings() if w.stays] == ["tank_ignored"]

    async def saved(step, **change):
        r = await hass.config_entries.options.async_init(world.entry.entry_id)
        for data in ({"next_step_id": step}, None, {"next_step_id": "save"}):
            r = await hass.config_entries.options.async_configure(r["flow_id"], data or shown(r) | change)
        if r["type"] == "menu":                                       # it waters: asked first (D-68)
            r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "store"})
        assert r["type"] == "create_entry", r.get("errors")
        await hass.async_block_till_done()
        await world.minutes(1)
        return world.rt.state.tank.ignored is None
    assert not await saved("window") and not await saved("inputs") and await saved("tank")
    assert number(hass, "sensor.sprink_o_matic_tank") == 700 and ours(hass, "tank_ignored") == {}
    assert sum("no longer ignored" in x for x in world.log) == 1
    await world.press(press)
    world.sensors["sensor.another"] = 700
    await world.minutes(1)
    assert ours(hass, "tank_ignored") and await saved("inputs", tank_level="sensor.another")      # another sensor set


async def test_a_sensor_that_was_only_late_to_say_full_counts_again_by_itself(hass: HomeAssistant, world: World,
                                                                              options):
    entity = low_tank(world, options, "tank_level", 700, fill_lpm=40, float_band_l=250)
    await world.install(options, at=AT, tank_full=False)
    await world.minutes(2)
    await world.press("button.sprink_o_matic_tank_full")
    assert ours(hass, "tank_ignored")
    world.sensors[entity] = 1990
    await world.minutes(2)
    assert ours(hass, "tank_ignored") == {} and number(hass, "sensor.sprink_o_matic_tank") == 1990
    assert sum("agrees that the tank is full" in x for x in world.log) == 1


async def test_a_tank_sensor_is_down_only_when_it_cannot_be_read(hass: HomeAssistant, world: World, options):
    """F-227: silent past its age limit it counts nothing, and isn't down; unavailable, no number or a unit that isn't
    one, it is; with two set, both must be."""
    level = low_tank(world, options, "tank_level", fill_lpm=40, float_band_l=250)
    fill = low_tank(world, options, "tank_fill", fill_lpm=40, float_band_l=250)
    await world.install(options, at=AT, tank_full=False)

    def read(ago_h=0):
        got = world.rt.inputs.tank(dt_util.now(world.tz) + dt.timedelta(hours=ago_h))
        assert got["fill_at"] == (hass.states.get(fill).last_reported if got["fill"] is not None else None)
        return got["level"] is not None, got["fill"] is not None, got["down"]
    assert read() == (True, True, False) and read(7) == (False, False, False)
    world.set(level, "unavailable")
    assert read() == (False, True, False) and read(7) == (False, False, False)
    world.set(fill, "no number")
    assert read() == (False, False, True)
    hass.states.async_set(level, "300", {"unit_of_measurement": "kg"})
    assert read() == (False, False, True)
    world.set(level, "300")
    assert read() == (True, False, False)


@pytest.mark.parametrize("counted_by", ["level", "fill flow", "rate and band"])
async def test_a_dry_run_goes_on_watering_whatever_counts_the_tank(hass: HomeAssistant, world: World, options,
                                                                   counted_by):
    """F-072, F-227: three nights. The real tank stays full, for nothing really waters; the copy a dry run draws
    on refills, or is left out, though its sensor sees none of it. Only the nights and the evening's plan go minute by
    minute."""
    options["settings"]["tank"] |= {"capacity_l": 2000, "reserve_l": 1000}
    if counted_by != "rate and band":
        options["settings"]["tank"] |= {"float_band_l": None, "fill_lpm": None}
        entity, value = {"level": ("tank_level", 2000), "fill flow": ("tank_fill", 0)}[counted_by]
        options["entities"][entity] = f"sensor.{entity}"
        world.sensors[f"sensor.{entity}"] = value
    await world.install(options, at=AT)
    for day in (21, 22, 23):
        await world.until(dt.time(4, 30))
        assert sum(world.rt.state.nights[-1].delivered_l.values()) > 1200 and len(world.rt.state.nights) == day - 20
        await world.jump(dt.datetime(2027, 1, day, 20, 25, tzinfo=world.tz))
        await world.minutes(5)
        assert sum(world.rt.state.plan.summary.delivered_l.values()) > 1200
        await world.jump(dt.datetime(2027, 1, day, 23, 55, tzinfo=world.tz))


# ---- the window's end, from Home Assistant's sunrise -----------------------------------------------------

async def test_the_window_ends_before_home_assistants_sunrise(hass: HomeAssistant, world: World, options):
    """F-001: Home Assistant's location has the sun up at about 05:00, well before the latest end (07:00).
    With a 32-minute soak the night can't give what is owed: every pass ends 2 minutes before sunrise less
    15 minutes, the last one shortened to fit, and the night stops with water owed."""
    hass.config.latitude, hass.config.longitude = -30.0, -117.0         # southern summer, the same clock
    options["settings"]["tank"] |= {"capacity_l": 20000, "reserve_l": 0}
    options["settings"]["waits"] |= {"soak_min": 32}                    # a pass then starts near the end
    await world.install(options, at=AT)
    sunrise = get_astral_event_date(hass, "sunrise", dt.date(2027, 1, 21))
    end = sunrise - dt.timedelta(minutes=15)
    assert end.astimezone(world.tz).time() < dt.time(6, 0)
    await world.until(NIGHT_OVER)
    night = world.rt.state.nights[-1]
    last = max(night.passes, key=lambda p: p.start)
    assert last.start + dt.timedelta(minutes=last.minutes) <= end - dt.timedelta(minutes=2)
    assert last.minutes < 14                                                            # it was cut to fit
    assert night.stopped == "window_closed"


# ---- a real run's booking, and the money it shows ---------------------------------------------------------

async def test_a_run_of_theirs_lowers_the_deficit_and_the_tank_and_costs_nothing(hass: HomeAssistant,
                                                                                world: World, options):
    """F-024, F-060, F-096: someone waters the lawn 20 minutes at the controller (25 L/min) between the
    hourly balances. When the valve closes the run is booked: the deficit drops by 500 L over its area, the
    zone's water and the tank show it. It isn't ours to pay for (F-213): this month's and the 12 months' cost and
    the money left stay."""
    options["settings"]["tank"]["float_band_l"] = 1500   # the float stays shut: the tank shows the run alone
    await world.install(options, at=dt.datetime(2027, 1, 20, 22, 15))
    before = {e: number(hass, f"sensor.sprink_o_matic_{e}") for e in
              ("zone_deficit_lawn", "zone_water_lawn", "tank", "month_cost", "year_cost", "budget_left")}
    money = world.attrs("sensor.sprink_o_matic_month_cost")
    assert before["month_cost"] == before["year_cost"] == 0 and before["budget_left"] == round(money["cap"], 2)
    await world.water("switch.valve_1", 20, last_run="sensor.last_run_1")
    await world.minutes(1)
    after = {e: number(hass, f"sensor.sprink_o_matic_{e}") for e in before}
    area = options["settings"]["zones"][0]["area_m2"]
    assert after["zone_deficit_lawn"] == round(before["zone_deficit_lawn"] - 500 / area, 2)
    assert after["zone_water_lawn"] == before["zone_water_lawn"] + 500
    assert 500 <= before["tank"] - after["tank"] <= 500 + 10                           # and the house's draw
    assert {k: after[k] for k in ("month_cost", "year_cost", "budget_left")} == {
        k: before[k] for k in ("month_cost", "year_cost", "budget_left")}
    now = world.attrs("sensor.sprink_o_matic_month_cost")
    assert (now["irrigation_m3"], now["outside_m3"], now["house_m3"]) == (0, 0.5, money["house_m3"] + 0.5)


# ---- the logbook in Home Assistant's language -------------------------------------------------------------

async def test_the_nights_lines_are_in_spanish_when_home_assistant_is(hass: HomeAssistant, world: World,
                                                                      options):
    """F-093: Home Assistant in Spanish. Tonight's verdicts and its passes reach the logbook in Spanish;
    the trace stays English."""
    await world.install(options, at=AT, language="es")
    await world.until(dt.time(0, 30))
    assert any(line.startswith("Lawn: riega ") for line in world.log)
    assert any(line.startswith("abriría Lawn (zona 1) 14 min") for line in world.log)
    assert not any("would open" in line or ": water " in line for line in world.log)
    assert any(s.check == "pass" and "set by" in s.text for s in world.rt.state.night.trace.run)
