"""Soil probes in Home Assistant (F-221): the probes' readings, the dryness used, its sensor and the trust."""
import dataclasses
import datetime as dt
import json

import pytest
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, MockUser

from custom_components.sprink_o_matic import history, panel
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import dryness as D
from custom_components.sprink_o_matic.core import limit, messages
from custom_components.sprink_o_matic.core import line as L
from custom_components.sprink_o_matic.core import state as S
from custom_components.sprink_o_matic.probes import kind as probe_kind

from .harness import START as NOW
from .harness import World
from .test_force import force

PROBE = "sensor.probe_lawn"
KEY = f"lawn/{PROBE}"                 # what its memory goes by
DEFICIT = "sensor.sprink_o_matic_zone_deficit_lawn"


BATTERY = "binary_sensor.probe_lawn_battery"


def probe_device(hass: HomeAssistant) -> None:
    """The probe on a device with a battery sensor."""
    other = MockConfigEntry(domain="test")
    other.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=other.entry_id, identifiers={("test", "p")})
    ents = er.async_get(hass)
    ents.async_get_or_create("sensor", "test", "moisture", device_id=device.id, suggested_object_id="probe_lawn")
    ents.async_get_or_create("binary_sensor", "test", "battery", device_id=device.id,
                             suggested_object_id="probe_lawn_battery",
                             original_device_class=BinarySensorDeviceClass.BATTERY)


def with_probe(world: World, options, trust: float, reading: float = 40.0):
    """A probe in Lawn, its points typed (soaked 40 %, due at 22 %), reading `reading` every minute."""
    options["settings"]["probes"] = {"trust": trust}
    options["settings"]["zones"][0] |= {"soaked_pct": 40, "dry_pct": 22}
    options["entities"]["zones"]["lawn"]["probes"] = [PROBE]
    world.sensors[PROBE] = reading
    world.units[PROBE] = "%"


async def test_a_default_install_has_no_probe_entity_and_the_balance_alone(hass: HomeAssistant, world: World,
                                                                          options):
    await world.install(options)
    await world.minutes(1)
    attrs = world.attrs(DEFICIT)
    assert "probe_mm" not in attrs and "probes" not in attrs
    assert float(hass.states.get(DEFICIT).state) == round(world.rt.state.deficits["lawn"], 2)
    assert world.rt.state.probe_watch == {} and world.rt.state.probe_now == {}


async def test_at_full_trust_a_soaked_probe_holds_the_zone(hass: HomeAssistant, world: World, options):
    """After 30 dry days the balance says Lawn is due; its probe says soaked (40 %, 0 mm): at trust 100 the
    probe decides, Lawn waits and Verge waters. The sensor shows the dryness used, both values beside it."""
    with_probe(world, options, trust=100)
    await world.install(options)
    await world.until(dt.time(1, 0))
    n = world.rt.state.night
    assert n.verdicts["lawn"] == "not_due" and n.verdicts["verge"] == "water"
    model = world.rt.state.deficits["lawn"]
    assert model >= 9
    assert float(hass.states.get(DEFICIT).state) == 0.0
    attrs = world.attrs(DEFICIT)
    assert attrs["model_mm"] == round(model, 1) and attrs["probe_mm"] == 0.0
    assert attrs["trust"] == 100 and attrs["trust_used"] == 100
    assert attrs["probes"] == [{"entity": PROBE, "reading": 40.0, "age_min": attrs["probes"][0]["age_min"],
                                "mm": 0.0, "soaked": 40, "dry": 22, "status": "used", "kind": "moisture"}]
    step = next(s for s in n.trace.zones["lawn"] if s.check == "dryness")
    assert step.inputs["used_mm"] == 0.0 and step.inputs["model_mm"] == model


async def test_the_old_trust_number_goes_and_what_it_stored_stays(hass: HomeAssistant, world: World, options):
    """D-69: up to 2026.12.4 a number entity wrote the trust too. An update leaves none behind."""
    with_probe(world, options, trust=35)
    entry = await world.install(options)
    ents = er.async_get(hass)
    old = ents.async_get_or_create("number", DOMAIN, f"{entry.entry_id}_probe_trust", config_entry=entry,
                                   suggested_object_id="sprink_o_matic_probe_trust").entity_id
    others = {e.entity_id for e in er.async_entries_for_config_entry(ents, entry.entry_id)} - {old}
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert {e.entity_id for e in er.async_entries_for_config_entry(ents, entry.entry_id)} == others
    assert world.rt.settings.probes.trust == 35 and entry.options["settings"]["probes"] == {"trust": 35}


async def test_no_trust_in_the_probes_is_the_balance_alone(hass: HomeAssistant, world: World, options):
    with_probe(world, options, trust=0)
    await world.install(options)
    await world.minutes(1)
    assert float(hass.states.get(DEFICIT).state) == round(world.rt.state.deficits["lawn"], 2)
    assert world.attrs(DEFICIT)["trust_used"] == 0


async def test_the_hour_s_readings_are_the_probe_s_value(hass: HomeAssistant, world: World, options):
    """The median of the hour's readings: one odd reading in the hour doesn't move it."""
    with_probe(world, options, trust=100, reading=31.0)
    await world.install(options)
    world.sensors[PROBE] = lambda t: 20.0 if t.minute == 30 else 31.0
    await world.minutes(59)
    r = world.rt.probes.readings(world.rt.state.last_hour + dt.timedelta(hours=2))["lawn"][0]
    assert D.value(r) == 31.0 and 20.0 in [v for _, v in r.samples]


async def test_a_low_battery_on_the_probe_s_device_sets_it_aside(hass: HomeAssistant, world: World, options):
    probe_device(hass)
    with_probe(world, options, trust=100)
    world.sensors[BATTERY] = "off"
    await world.install(options)
    await world.minutes(1)
    assert world.attrs(DEFICIT)["probes"][0]["status"] == "used"
    world.sensors[BATTERY] = "on"
    await world.minutes(61)
    attrs = world.attrs(DEFICIT)
    assert attrs["probes"][0]["status"] == "battery" and attrs["trust_used"] == 0
    assert float(hass.states.get(DEFICIT).state) == round(world.rt.state.deficits["lawn"], 2)


async def test_a_probe_in_another_unit_is_never_counted(hass: HomeAssistant, world: World, options):
    """P2: only a percentage (or the moisture device class) is a soil moisture; a kPa sensor reads nothing."""
    with_probe(world, options, trust=100, reading=30.0)
    world.units[PROBE] = "kPa"
    await world.install(options)
    await world.minutes(2)
    attrs = world.attrs(DEFICIT)
    assert attrs["probes"][0]["status"] == "no_reading" and attrs["trust_used"] == 0
    assert float(hass.states.get(DEFICIT).state) == round(world.rt.state.deficits["lawn"], 2)


async def test_an_unavailable_probe_stops_counting_at_once(hass: HomeAssistant, world: World, options):
    """An unavailable or unknown probe is no reading from that moment, not after the hour's samples age."""
    with_probe(world, options, trust=100)
    await world.install(options)
    await world.minutes(5)
    assert world.attrs(DEFICIT)["probes"][0]["status"] == "used"
    world.sensors[PROBE] = None                                       # unavailable
    await world.minutes(2)                                            # the sensor follows at once, not hourly
    assert "lawn" not in world.rt.state.probe_now
    attrs = world.attrs(DEFICIT)
    assert attrs["probes"][0]["status"] == "no_reading" and attrs["trust_used"] == 0


async def test_removing_a_zone_s_probes_brings_back_the_balance(hass: HomeAssistant, world: World, options):
    """P1: the probes taken off the zone and the entry reloaded: the zone's dryness is the balance again, its
    probe state gone, and no probe alert stays."""
    with_probe(world, options, trust=100, reading=22.0)              # dry: due
    entry = await world.install(options)
    await world.minutes(61)
    assert world.rt.state.probe_now.get("lawn") is not None
    new = {**entry.options, "entities": {**entry.options["entities"], "zones": {
        **entry.options["entities"]["zones"], "lawn": {
            k: v for k, v in entry.options["entities"]["zones"]["lawn"].items() if k != "probes"}}}}
    hass.config_entries.async_update_entry(entry, options=new)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await world.minutes(1)
    st = world.entry.runtime_data.state
    assert st.probe_now == {} and st.probe_watch == {} and st.probe_memory == {}
    assert float(hass.states.get(DEFICIT).state) == round(st.deficits["lawn"], 2)


async def test_the_zone_form_refuses_a_probe_neither_a_percentage_nor_a_depth(hass: HomeAssistant, options):
    from homeassistant import config_entries

    from .conftest import ENTITIES
    hass.states.async_set("sensor.tension", "30", {"unit_of_measurement": "kPa"})
    hass.states.async_set("sensor.moisture", "30", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.balance", "4", {"unit_of_measurement": "mm"})
    hass.states.async_set("sensor.rain_24h", "20", {"unit_of_measurement": "mm", "device_class": "precipitation"})
    hass.states.async_set("sensor.rain_week", "20", {"unit_of_measurement": "mm", "state_class": "total_increasing"})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "settings"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"settings": options["settings"]})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {k: v for k, v in ENTITIES.items()
                                                                       if k != "zones"})
    assert r["step_id"] == "zone"
    lawn = ENTITIES["zones"]["lawn"]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], lawn | {"probes": ["sensor.tension"]})
    assert r["step_id"] == "zone" and r["errors"] == {"probes": "probe_unit"}
    for total in ("sensor.rain_24h", "sensor.rain_week"):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], lawn | {"probes": [total]})
        assert r["step_id"] == "zone" and r["errors"] == {"probes": "probe_rain"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], lawn | {
        "probes": ["sensor.moisture", "sensor.balance"]})
    assert r["step_id"] == "zone" and r["errors"] == {}


# ---- another integration's water balance as a probe (Q-37) -----------------------------------------------

def with_balance(world: World, options, reading: float, unit: str = "mm", **zone):
    """Lawn on another integration's water balance alone, no points typed."""
    options["settings"]["probes"] = {"trust": 100}
    options["settings"]["zones"][0] |= zone
    options["entities"]["zones"]["lawn"]["probes"] = [PROBE]
    world.sensors[PROBE] = reading
    world.units[PROBE] = unit


@pytest.mark.parametrize("reading, unit, zone, mm", [
    (3.0, "mm", {}, 3.0), (-3.0, "mm", {}, 0.0), (-0.3, "cm", {"balance_negative_dry": True}, 3.0),
    (0.1, "in", {}, 2.5), (5000.0, "mm", {}, 25.0)])
async def test_a_water_balance_is_the_zone_s_dryness_with_nothing_to_learn(hass: HomeAssistant, world: World,
                                                                           options, reading, unit, zone, mm):
    with_balance(world, options, reading, unit, **zone)
    await world.install(options)
    await world.minutes(2)
    attrs = world.attrs(DEFICIT)
    p = attrs["probes"][0]
    assert (p["status"], p["kind"], p["mm"], p["soaked"]) == ("used", "balance", mm, None)
    assert attrs["probe_mm"] == mm and attrs["trust_used"] == 100


async def test_a_water_balance_decides_the_night_and_never_past_the_maximum_dose(hass: HomeAssistant, world: World,
                                                                                 options):
    """An absurd reading is held to the zone's range, so the night waters the maximum dose at most."""
    with_balance(world, options, 5000.0)
    await world.install(options)
    await world.until(dt.time(5, 0))
    n, zone = world.rt.state.night, world.rt.settings.zone("lawn")
    assert n.verdicts["lawn"] == "water"
    assert 0 < sum(r.litres for r in world.rt.state.runs if r.zone == "lawn") <= zone.dose_max_mm * zone.area_m2 + 1


async def test_a_balance_whose_unit_is_changed_is_read_in_the_new_unit_at_once(hass: HomeAssistant, world: World,
                                                                               options):
    """10 mm becomes 0.39 in: the hour's readings taken in mm must not be read as inches."""
    with_balance(world, options, 10.0)
    await world.install(options)
    await world.minutes(30)
    world.sensors[PROBE], world.units[PROBE] = 0.3937, "in"
    await world.minutes(2)
    r = world.rt.probes.readings(dt_util.utcnow())["lawn"][0]
    assert D.value(r) == pytest.approx(10.0, abs=0.01) and max(v for _, v in r.samples) < 10.1


# ---- missing rain figures (Q-90) ---------------------------------------------------------------------------

def without_rain(world: World) -> None:
    world.hourly["sensor.rain_today"] = None


async def test_without_rain_figures_the_zone_with_a_probe_waters_and_the_other_waits(hass: HomeAssistant,
                                                                                     world: World, options):
    with_probe(world, options, trust=80, reading=20.0)                # dry: 10 mm
    without_rain(world)
    await world.install(options)
    await world.until(dt.time(1, 0))
    n = world.rt.state.night
    assert world.attrs(DEFICIT)["rain_known"] is False
    assert n.verdicts["lawn"] == "water" and n.verdicts["verge"] == "rain_unknown"
    gate = next(s for s in n.trace.zones["lawn"] if s.check == "rain_known")
    assert "the soil probes alone say 10 of 9, due" in gate.text
    says = hass.states.get("binary_sensor.sprink_o_matic_alert").attributes["text"]
    assert "no automatic watering tonight in Verge" in says and "by their soil probes" in says


async def test_a_soaked_probe_holds_its_zone_without_rain_figures_even_forced(hass: HomeAssistant, world: World,
                                                                              options):
    """At a low trust the balance would have made it due; the soil decides, for the night and for a press."""
    with_probe(world, options, trust=10, reading=40.0)
    without_rain(world)
    await world.install(options)
    await force(hass, world, "tonight", full=True)
    await world.until(dt.time(5, 0))
    assert set(world.rt.state.night.verdicts.values()) == {"rain_unknown"} and not world.rt.state.runs


@pytest.mark.parametrize("mm, why", [(20.0, "water"), (3.0, "rain_unknown")])
async def test_a_water_balance_carries_its_zone_when_it_says_due(hass: HomeAssistant, world: World, options, mm, why):
    with_balance(world, options, mm)
    without_rain(world)
    await world.install(options)
    await world.until(dt.time(5, 0))
    assert world.rt.state.night.verdicts == {"lawn": why, "verge": "rain_unknown"}
    zone, runs = world.rt.settings.zone("lawn"), world.rt.state.runs
    assert bool(runs) is (why == "water") and sum(r.litres for r in runs) <= zone.dose_max_mm * zone.area_m2 + 1


async def test_a_probe_lost_before_the_night_carries_nothing(hass: HomeAssistant, world: World, options):
    with_probe(world, options, trust=80, reading=20.0)
    without_rain(world)
    await world.install(options)
    await world.minutes(5)
    world.sensors[PROBE] = None
    await world.until(dt.time(1, 0))
    assert set(world.rt.state.night.verdicts.values()) == {"rain_unknown"}


async def test_raining_now_still_waits_in_a_zone_its_probe_carries(hass: HomeAssistant, world: World, options):
    """The probe lets the zone through the night's decision; the wait while it rains is untouched."""
    with_probe(world, options, trust=100, reading=20.0)
    without_rain(world)
    options["entities"] |= {"raining": "binary_sensor.raining"}
    world.sensors |= {"binary_sensor.raining": "on", "sensor.rain_today": None}
    await world.install(options)
    await world.until(dt.time(1, 0))
    assert world.rt.state.night.verdicts["lawn"] == "water"
    assert not [r for r in world.rt.state.runs if r.zone == "lawn"]


@pytest.mark.parametrize("attributes, of", [
    ({"unit_of_measurement": "%"}, D.Kind.MOISTURE), ({"unit_of_measurement": "mm"}, D.Kind.BALANCE),
    ({"unit_of_measurement": "mm", "state_class": "measurement"}, D.Kind.BALANCE),
    ({"unit_of_measurement": "mm", "device_class": "precipitation"}, None),
    ({"unit_of_measurement": "in", "state_class": "total_increasing"}, None), ({"unit_of_measurement": "m"}, None)])
def test_a_rain_total_is_no_probe(attributes, of):
    assert probe_kind(attributes) is of


@pytest.mark.parametrize("at_set_up", ["unavailable", "unknown", None])
@pytest.mark.parametrize(("points", "shown"), [({}, "used"), ({"soaked_pct": None, "dry_pct": None}, "learning")])
async def test_a_probe_back_after_a_restart_is_shown_at_once(hass: HomeAssistant, world: World, options, points,
                                                             shown, at_set_up):
    """The probe's integration loads after ours: its value, the same as before, comes after our set-up and
    doesn't change again. A probe still learning changes nothing in the saved state, and is shown all the same."""
    with_probe(world, options, trust=100, reading=31.0)
    options["settings"]["zones"][0] |= points
    await world.install(options)
    await world.minutes(2)
    said = lambda: (lambda p: (p["status"], p["reading"], p["age_min"]))(world.attrs(DEFICIT)["probes"][0])  # noqa: E731
    assert said() == (shown, 31.0, 0.0)
    await world.restart(late={PROBE: at_set_up})
    assert said() == ("no_reading", None, None)
    hass.states.async_set(PROBE, "31.0", {"unit_of_measurement": "%"})
    await hass.async_block_till_done()
    assert said() == (shown, 31.0, 0.0)


async def test_the_night_after_such_a_restart_goes_by_the_probe(hass: HomeAssistant, world: World, options):
    """The night reads the probe itself, not what the sensor shows: with no rain figures, the zone its probe
    carries waters though the value never changed after the restart."""
    with_probe(world, options, trust=80, reading=20.0)                # dry: 10 mm
    without_rain(world)
    await world.install(options)
    await world.restart(late={PROBE: "unavailable"})
    hass.states.async_set(PROBE, "20.0", {"unit_of_measurement": "%"})
    await world.until(dt.time(1, 0))
    assert world.rt.state.night.verdicts == {"lawn": "water", "verge": "rain_unknown"}


@pytest.mark.parametrize("rain, verdict", [(True, "water"), (False, "rain_unknown")])
async def test_a_night_begun_before_the_probe_is_back_goes_without_it(hass: HomeAssistant, world: World, options,
                                                                      rain, verdict):
    """Restarted inside the window, the night begins at the first minute, by the balance alone: a dry balance
    waters though the probe would say soaked; with no rain figures either, the zone is held."""
    with_probe(world, options, trust=100, reading=40.0)               # soaked
    if not rain:
        without_rain(world)
    await world.install(options)
    await world.restart(late={PROBE: "unavailable"})
    await world.until(dt.time(1, 0))
    hass.states.async_set(PROBE, "40.0", {"unit_of_measurement": "%"})
    await world.minutes(5)
    assert world.rt.state.night.verdicts["lawn"] == verdict


async def test_the_panel_says_what_a_probe_waits_for_by_the_plans_own_forecast(hass: HomeAssistant, world: World,
                                                                               options):
    """A probe with nothing typed: the panel waits for the soil to drain, then counts its drying by the evaporation the
    plan reads for the days ahead. Settings only tried read their own, which don't stay."""
    with_probe(world, options, trust=80)
    for k in ("soaked_pct", "dry_pct"):
        del options["settings"]["zones"][0][k]
    options["entities"]["et0_forecast"] = "sensor.et0"
    world.sensors["sensor.et0"] = 4.0
    await world.install(options)
    rt = world.rt

    def waits():
        user = MockUser(is_owner=True).add_to_hass(hass)
        shown = panel.everyday(hass, rt, messages.EN, user)["zones"][0]["probes"]
        assert shown["until"] and shown["probes"][0]["status"] == "learning"
        return shown["waits"][0]
    assert waits()["stage"] == "draining" and "Hours left: ⟦n:24⟧." in waits()["says"]
    down = L.add(L.add(None, rt.state.last_hour, 1.0, 40.0, None), rt.state.last_hour, 2.0, 39.0, 1.0)
    rt.update(dataclasses.replace(rt.state, deficits=rt.state.deficits | {"lawn": 2.0},
                                  probe_memory={KEY: D.Memory(now=down)},
                                  probe_watch={"lawn": D.Watch(wet_at=dt_util.utcnow() - dt.timedelta(hours=30))}))
    await rt.async_refresh_plan()
    night = rt.shown_window().night
    assert rt.ahead == (limit.Ahead((4.0,), rt.ahead[0].rain_mm, "entity"), night)
    got = waits()
    assert got["stage"] == "drying" and "⟦n:1⟧ of ⟦n:2.2⟧ mm" in got["says"]
    assert "gets there about ⟦d:2026-12-" in got["says"]
    hass.states.async_set("sensor.et0", "9.0")
    kept = rt.ahead
    await rt.async_preview(rt.settings)
    assert rt.ahead == kept


# ---- a first line from the recorder's past (D-98) ----------------------------------------------------------

STORM = dt.datetime(2026, 12, 15, 0, 0)        # local: 30 mm in an hour, two days before the install's end


def untyped(world: World, options) -> None:
    """A probe in Lawn with nothing typed, that the recorder has known for months: 60 % after the storm, then a point
    less every hour."""
    with_probe(world, options, trust=80, reading=14.0)
    for k in ("soaked_pct", "dry_pct"):
        del options["settings"]["zones"][0][k]
    storm = STORM.replace(tzinfo=world.tz)
    world.hourly[PROBE] = lambda h: max(60.0 - (h - storm) / dt.timedelta(hours=1), 5.0) if h >= storm else 20.0
    world.hourly["sensor.rain_today"] = lambda h: 30.0 if storm <= h < storm + dt.timedelta(hours=1) else 0.0


async def updated(world: World):
    """As after the update: installed two months ago, with nothing learned the new way. Then an hour goes by."""
    rt = world.rt
    rt.update(dataclasses.replace(rt.state, installed=dt.date(2026, 10, 1), probe_memory={}))
    world.freezer.tick(dt.timedelta(hours=1))
    world.report()
    await rt.async_hourly()
    return rt


async def test_a_probe_s_first_line_comes_from_what_the_recorder_kept(hass: HomeAssistant, world: World, options,
                                                                      monkeypatch):
    untyped(world, options)
    await world.install(options)
    assert world.attrs(DEFICIT)["probes"][0]["status"] == "learning"        # a new install: no past to go by
    assert world.rt.state.probe_memory[KEY].past_kc is not None
    rt = await updated(world)
    shown = world.attrs(DEFICIT)["probes"][0]
    assert shown["status"] == "used" and shown["soaked"] > shown["dry"] and world.attrs(DEFICIT)["trust_used"] == 80
    assert any("Soil probe" in x and "calibrated" in x for x in world.log)
    monkeypatch.setattr(history, "probes", None)                            # read once: no more from here on
    world.freezer.tick(dt.timedelta(hours=1))
    world.report()
    await rt.async_hourly()
    assert world.attrs(DEFICIT)["probes"][0]["status"] == "used" and history.probes is None


@pytest.mark.parametrize("kept", [True, False])
async def test_learned_points_from_2026_12_11_load_and_the_probe_calibrates_anew(hass: HomeAssistant, world: World,
                                                                                options, hass_storage, kept):
    """The store as that release wrote it, a soaked point learned: nothing of it is called unreadable, and the point is
    gone. With the recorder's past (`kept`) the probe is calibrated as Home Assistant starts; without, it waits."""
    untyped(world, options)
    if not kept:
        del world.hourly[PROBE]
    await world.install(options)
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    await hass.async_block_till_done()
    data = hass_storage[f"{DOMAIN}.{world.entry.entry_id}"]["data"]
    data["installed"] = "2026-10-01"
    data["probe_memory"] = {PROBE: {"soaked": [52.0, 49.0], "dry": None, "steady": 14.0, "steady_since": None,
                                    "steady_mm": None}}
    data["probe_watch"]["lawn"] = {"wet_at": "2026-12-15T04:00:00+00:00", "soak_mm": -2.0, "drying": True,
                                   "soaking": None, "cut": None}
    del data["probe_sure"]
    assert await hass.config_entries.async_setup(world.entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    rt = world.entry.runtime_data
    shown = world.attrs(DEFICIT)["probes"][0]
    assert not rt.state.lost and shown["status"] == ("used" if kept else "learning")
    assert shown["soaked"] == (54.0 if kept else None)
    waits = panel.everyday(hass, rt, messages.EN, MockUser(is_owner=True).add_to_hass(hass))["zones"][0]["probes"]
    assert [w["stage"] for w in waits["waits"]] == ([] if kept else ["drying"])


async def test_a_probe_just_added_has_its_line_as_the_settings_are_saved(hass: HomeAssistant, world: World, options):
    """Inside the hour: it doesn't wait for the next one."""
    untyped(world, options)
    await world.install(options)
    rt = world.rt
    rt.update(dataclasses.replace(rt.state, installed=dt.date(2026, 10, 1), probe_memory={}))
    hours = rt.state.last_hour
    await rt.async_hourly()
    assert rt.state.last_hour == hours and world.attrs(DEFICIT)["probes"][0]["status"] == "used"


async def test_the_past_waits_for_a_recorder_that_fails_and_stops_nothing(hass: HomeAssistant, world: World, options,
                                                                          monkeypatch):
    untyped(world, options)
    await world.install(options)
    real = history.probes

    async def broken(*_a):
        raise OSError("closed")
    monkeypatch.setattr(history, "probes", broken)
    rt = await updated(world)
    assert rt.state.probe_memory[KEY].past_kc is None and world.attrs(DEFICIT)["probes"][0]["status"] == "learning"
    monkeypatch.setattr(history, "probes", real)
    world.freezer.tick(dt.timedelta(hours=1))
    world.report()
    await rt.async_hourly()
    assert world.attrs(DEFICIT)["probes"][0]["status"] == "used"


async def test_the_past_is_read_once_the_recorder_has_the_hours_up_to_now(hass: HomeAssistant, world: World, options,
                                                                          monkeypatch):
    """Before, those that Home Assistant was off for read as rain unknown, and the calibration would wait a week."""
    untyped(world, options)
    await world.install(options)
    world.rt.update(dataclasses.replace(world.rt.state, installed=dt.date(2026, 10, 1), probe_memory={}))
    real, asked = history.probes, []

    async def spy(*a):
        asked.append(world.compiled)
        return await real(*a)
    monkeypatch.setattr(history, "probes", spy)
    await world.restart(down_min=300, before_started=lambda: asked.append("starting"))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert asked == ["starting", None]
    assert world.rt.state.probe_watch["lawn"].unknown_at is None
    assert world.attrs(DEFICIT)["probes"][0]["status"] == "used"


@pytest.mark.parametrize("hours, kind, part", [(7, L.Kind.FIRST, True), (45, L.Kind.SETTLED, False)])
async def test_a_calibration_outlives_restarts_and_updates(hass: HomeAssistant, world: World, options, hass_storage,
                                                           monkeypatch, hours, kind, part):
    """A provisional line and a settled one: kept as they are, with the data they come from, when Home Assistant
    starts again with another version of the integration. Nothing of the past is read again,
    and the next dry hour adds to it."""
    untyped(world, options)
    del world.hourly[PROBE]
    await world.install(options)
    rt = world.rt
    down = None
    for i in range(hours):
        down = L.add(down, rt.state.last_hour, i * 0.5, 14.0 + hours - i, 1.0, True)
    rt.update(dataclasses.replace(
        rt.state, deficits=rt.state.deficits | {"lawn": hours * 0.5},
        probe_memory={KEY: dataclasses.replace(rt.state.probe_memory[KEY], now=down, told=(kind,))},
        probe_watch={"lawn": D.Watch(wet_at=dt_util.utcnow() - dt.timedelta(days=5))}))
    rt._probes_step(dt_util.utcnow())
    was, trust = rt.state, world.attrs(DEFICIT)["trust_used"]
    line = D.learned_line(was.probe_memory[KEY], rt.settings.zone("lawn"))
    assert line.kind is kind and (0 < trust < 80) is part
    monkeypatch.setattr(history, "probes", None)                    # any read of the past would fail, and be told
    ours = await async_get_integration(hass, DOMAIN)
    monkeypatch.setattr(ours, "manifest", ours.manifest | {"version": "2099.1.0"})
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    await hass.async_block_till_done()
    key = f"{DOMAIN}.{world.entry.entry_id}"
    hass_storage[key]["data"] = json.loads(json.dumps(hass_storage[key]["data"]))       # as read from the disk
    assert await hass.config_entries.async_setup(world.entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    rt = world.rt
    assert rt.state.probe_memory[KEY].downs == was.probe_memory[KEY].downs == ()
    assert rt.state.probe_memory[KEY] == was.probe_memory[KEY]
    assert D.learned_line(rt.state.probe_memory[KEY], rt.settings.zone("lawn")) == line
    assert rt.state.probe_sure == was.probe_sure and world.attrs(DEFICIT)["trust_used"] == trust
    assert not [x for x in world.log if "calibrated" in x]
    world.freezer.tick(dt.timedelta(hours=1))
    world.report()
    await rt.async_hourly()
    assert rt.state.probe_memory[KEY].now.n == down.n + 1


async def test_a_sum_over_the_past_that_fails_keeps_nothing_from_starting(hass: HomeAssistant, world: World, options,
                                                                          monkeypatch):
    untyped(world, options)
    await world.install(options)
    world.rt.update(dataclasses.replace(world.rt.state, installed=dt.date(2026, 10, 1), probe_memory={}))
    real = S.probes_past

    def broken(*_a):
        raise ZeroDivisionError
    monkeypatch.setattr(S, "probes_past", broken)
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    assert world.entry.state is ConfigEntryState.LOADED
    assert world.attrs(DEFICIT)["probes"][0]["status"] == "learning"
    monkeypatch.setattr(S, "probes_past", real)
    world.freezer.tick(dt.timedelta(hours=1))
    world.report()
    await world.rt.async_hourly()
    assert world.attrs(DEFICIT)["probes"][0]["status"] == "used"


@pytest.mark.parametrize("unknown", [lambda ago: ago > 20, lambda ago: 70 < ago < 70 + 5 / 24])
async def test_an_old_gap_in_the_rain_doesn_t_stop_a_probe_from_calibrating(hass: HomeAssistant, world: World, options,
                                                                            unknown):
    """A gauge with three weeks of statistics, and Home Assistant off for five hours some months ago; no soaking since
    and a dry run, so nothing but time puts it right. The probe has no statistics: it calibrates hour by hour."""
    untyped(world, options)
    del world.hourly[PROBE]
    storm = STORM.replace(tzinfo=world.tz)
    now = NOW.replace(tzinfo=world.tz)
    world.hourly["sensor.rain_today"] = lambda h: None if unknown((now - h) / dt.timedelta(days=1)) else (
        6.0 if h == storm else 0.0)
    await world.install(options)
    await updated(world)
    assert world.rt.state.probe_watch["lawn"].unknown_at is None
    world.rt.update(dataclasses.replace(world.rt.state, deficits=world.rt.state.deficits | {"lawn": 0.5}))
    for i in range(12):
        world.freezer.tick(dt.timedelta(hours=1))
        world.sensors[PROBE] = 60.0 - i
        world.report()
        await world.rt.async_hourly()
    assert world.rt.state.probe_memory[KEY].now.n == 12


async def test_a_probe_in_two_zones_is_read_once_for_each(hass: HomeAssistant, world: World, options, monkeypatch):
    """With a crop coefficient each: it isn't a change to read the past again for, hour after hour."""
    untyped(world, options)
    options["settings"]["zones"][1]["kc"] = 0.5
    options["entities"]["zones"]["verge"]["probes"] = [PROBE]
    await world.install(options)
    await updated(world)
    lawn, verge = (D.learned_line(m, world.rt.settings.zone(z)) for z in ("lawn", "verge")
                   for m in S.probe_memories(world.rt.state, z).values())
    assert lawn.counts and verge.counts and lawn.slope != verge.slope
    assert len([x for x in world.log if "calibrated" in x]) == 2
    monkeypatch.setattr(history, "probes", None)
    for _ in range(3):
        world.freezer.tick(dt.timedelta(hours=1))
        world.report()
        await world.rt.async_hourly()
    assert len([x for x in world.log if "calibrated" in x]) == 2


async def test_without_a_rain_gauge_there_is_no_past_to_learn_from(hass: HomeAssistant, world: World, options):
    """What the forecast said of hours long gone isn't kept: the balance can't be worked out again."""
    untyped(world, options)
    for k in ("rain_daily", "rain_rate"):
        options["entities"].pop(k, None)
    await world.install(options)
    rt = await updated(world)
    m = rt.state.probe_memory[KEY]
    assert m.past_kc is not None and m.downs == () and m.now is None


async def test_a_probe_without_statistics_learns_from_now_on(hass: HomeAssistant, world: World, options):
    untyped(world, options)
    del world.hourly[PROBE]
    await world.install(options)
    rt = await updated(world)
    assert rt.state.probe_memory[KEY].past_kc is not None and rt.state.probe_memory[KEY].downs == ()
    assert world.attrs(DEFICIT)["probes"][0]["status"] == "learning"


async def test_a_new_crop_coefficient_calibrates_the_probes_again(hass: HomeAssistant, world: World, options):
    untyped(world, options)
    await world.install(options)
    rt = await updated(world)
    kc = rt.settings.zone("lawn").kc
    was = D.learned_line(rt.state.probe_memory[KEY], rt.settings.zone("lawn"))
    rt.settings = rt.settings.with_zone("lawn", kc=kc * 1.25)
    world.freezer.tick(dt.timedelta(hours=1))
    world.report()
    await rt.async_hourly()
    now = D.learned_line(rt.state.probe_memory[KEY], rt.settings.zone("lawn"))
    assert rt.state.probe_memory[KEY].past_kc == kc * 1.25
    assert now.slope == pytest.approx(was.slope / 1.25, rel=0.05)
