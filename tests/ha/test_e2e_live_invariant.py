"""Live over random nights with random faults (the gate's invariants). Seeded, so a failure replays.

The faults: the controller unreachable for a while (shorter and longer than the night's 15-minute wait),
Home Assistant restarting with a valve running, the entry reloaded, disabled or deleted mid-pass, the mode
changed away from Live mid-pass and back, calls refused, valve reports late (within the open timeout and
beyond it), a valve that won't close for a while, one that reads off for a moment while it
waters, and the owner watering by hand. The faults that need a
pass running wait for one.

The test keeps its own record of which valves are ours, from our service calls and the valves' reports
only, not from the integration's state: a valve is ours from our switch-on until, once seen on, it
has stayed off for a minute with no pass of ours on it; one never seen on is ours until its pass could have
ended (open timeout + the pass + the close grace). Then, whatever happens:
- never two valves of ours on at once;
- a valve of ours on with no pass of ours running is switched off within 3 minutes (also while the entry is
  disabled or deleted), unless the alert says it is left on;
- at the end no valve of ours is on;
- and the opposite: a valve that isn't ours (never opened by us, already seen closed, or opened by hand) is
  never switched off by us while it is on;
- no run is booked as someone else's unless the owner's hand was on that valve (D-66).
The controller's own run limit is set high, so it can't close a valve for us."""
import datetime as dt
import random

import pytest
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.const import EVENT_CALL_SERVICE, EVENT_STATE_CHANGED
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic.core import night as night_mod

from .harness import World
from .test_e2e_live import AT

ZONES = {"lawn": "switch.valve_1", "verge": "switch.valve_2"}
VALVES = tuple(ZONES.values())
MODE = "select.sprink_o_matic_mode"
MIDPASS = ("unreachable_long", "restart", "disable", "remove", "mode", "stuck", "hand_midpass", "flicker")
ANYTIME = ("unreachable", "reload", "refuse", "late", "late_long", "hand", "mode_away", "late_stuck")
# each seed's first faults: one of the guard's cases, in turn (the rest of a seed is random)
THEMES = (("unreachable_long",), ("late_long", "hand"), ("refuse", "hand"), ("disable",), ("remove",),
          ("mode",), ("restart",), ("stuck",), ("hand_midpass",), ("late_stuck", "mode_away"), ("late_stuck",),
          ("flicker", "disable"), ("flicker", "mode"), ("flicker", "restart"))
SEEDS = 42
SLACK = dt.timedelta(seconds=30)
LENGTHS = {"unreachable": (1, 14), "unreachable_long": (16, 30), "restart": (1, 8), "disable": (2, 10),
           "mode": (1, 10), "stuck": (3, 8), "refuse": (1, 4), "late": (5, 15), "late_long": (10, 20),
           "hand": (5, 20), "hand_midpass": (3, 10), "reload": (0, 1), "remove": (0, 1), "mode_away": (15, 25),
           "late_stuck": (10, 20), "flicker": (0, 1)}


def plan(seed: int) -> tuple[dict, list[tuple[int, str, int]]]:
    """A run-time number per zone or not, and the faults (minute after 00:00, fault, minutes). A seed starts
    with its theme: a late or refused Open, then the owner's watering well past that pass (from minute 60),
    or a fault that waits for a pass of ours with 3 minutes or more to go; then 0–2 random faults."""
    r = random.Random(seed)
    timed = {z: r.random() < 0.5 for z in ZONES}
    theme = THEMES[seed % len(THEMES)]
    first = {"hand": (60, 90), "mode_away": (6, 7)}           # mode_away: just after the first Open (00:05:30)
    faults = [(r.randrange(*first.get(f, (3, 6))), f) for f in theme]
    faults += [(r.randrange(12, 60), r.choice(ANYTIME + MIDPASS)) for _ in range(r.randrange(0, 3))]
    return timed, sorted((at, f, r.randrange(*LENGTHS[f]) if LENGTHS[f][1] > 1 else 0) for at, f in faults)


@pytest.mark.parametrize("seed", range(SEEDS))
async def test_random_live_nights_with_faults_keep_every_invariant(hass: HomeAssistant, world: World, options,
                                                                    seed):
    timed, faults = plan(seed)
    for zone, n in (("lawn", 1), ("verge", 2)):
        if timed[zone]:
            options["entities"]["zones"][zone]["run_time"] = f"number.run_time_{n}"
    await world.install(options, at=AT)
    for n in (1, 2):
        world.set(f"number.run_time_{n}", "15")
    world.set("number.limit", "240")        # the controller's own limit: not the one closing valves here
    await world.go_live()

    # ---- the test's own record of what is ours, and the opposite invariant -----------------------------
    mine: dict[str, dict] = {}              # valve -> {"seen": bool, "until": datetime}
    hand: set[str] = set()                  # valves the owner opened
    theirs: list[tuple[str, dt.datetime, dt.datetime | None]] = []     # ... each time: zone, from, to
    not_ours_closed: list[tuple[str, str]] = []
    offs: dict[str, list[dt.datetime]] = {v: [] for v in VALVES}     # our switch-offs, by valve
    both: list[str] = []
    gone = {"removed": False}

    def expire(now: dt.datetime) -> None:
        for v in [v for v, m in mine.items() if (not m["seen"] and now > m["until"]) or (
                m.get("off") and now - m["off"] >= night_mod.CLOSED_FOR and not tended(v))]:
            del mine[v]

    def tended(v: str) -> bool:
        n = world.rt.state.night if loaded() else None
        return n is not None and n.watering is not None and ZONES[n.watering.zone] == v

    @callback
    def calls(event) -> None:
        d = event.data
        if d["domain"] != "switch" or d["service"] not in ("turn_on", "turn_off"):
            return
        ids = d.get("service_data", {}).get("entity_id")
        now = dt_util.utcnow()
        expire(now)
        for v in [ids] if isinstance(ids, str) else list(ids or ()):
            if d["service"] == "turn_on":
                minutes = 60                         # until its pass_started (just after) says how long
                if v not in mine or not mine[v]["seen"]:
                    st = hass.states.get(v)          # the fake controller may have reported it on already
                    mine[v] = {"seen": st is not None and st.state == "on", "asked": now, "until": bound(now, minutes)}
                opened_ever.add(v)
            else:
                offs.setdefault(v, []).append(now)
                st = hass.states.get(v)
                # on, or the last report this test has seen said on (the fake controller may have obeyed
                # already, before this test's own state listener has heard of it)
                was_on = (st is not None and st.state == "on") or (v in last and last[v][1] == "on")
                if v not in mine and was_on:
                    not_ours_closed.append((now.isoformat(), v))

    @callback
    def states(event) -> None:
        v, new, old = event.data["entity_id"], event.data["new_state"], event.data["old_state"]
        if v not in VALVES or new is None:
            return
        last[v] = (old.state if old else None, new.state, dt_util.utcnow())
        if new.state == "on" and (old is None or old.state != "on"):
            on_since[v] = dt_util.utcnow()
        expire(dt_util.utcnow())
        if new.state == "on" and v in mine:
            mine[v] |= {"seen": True, "off": None}
        elif new.state == "off":
            if mine.get(v, {}).get("seen"):
                mine[v]["off"] = mine[v].get("off") or dt_util.utcnow()
            hand.discard(v)
        elif v in mine:
            mine[v]["off"] = None           # unread: nothing says it stayed off
        if sum(hass.states.get(x).state == "on" for x in mine if hass.states.get(x)) > 1:
            both.append(dt_util.utcnow().isoformat())

    opened_ever: set[str] = set()
    last: dict[str, tuple] = {}             # valve -> (old, new, when) of its last report
    on_since: dict[str, dt.datetime] = {}

    def bound(asked: dt.datetime, minutes: float) -> dt.datetime:
        return asked + night_mod.OPEN_TIMEOUT + dt.timedelta(minutes=minutes) + night_mod.CLOSE_GRACE + SLACK

    @callback
    def announced(event) -> None:
        """The pass_started of a switch-on just sent (the actuator runs first): its real length."""
        v = ZONES.get(event.data.get("zone"))
        if event.data.get("type") == "pass_started" and v in mine and not event.data.get("dry_run"):
            mine[v]["until"] = bound(mine[v]["asked"], event.data["minutes"])

    hass.bus.async_listen("sprink_o_matic_event", announced)
    hass.bus.async_listen(EVENT_CALL_SERVICE, calls)
    hass.bus.async_listen(EVENT_STATE_CHANGED, states)
    await world.until(dt.time(0, 0))

    # ---- the faults -------------------------------------------------------------------------------------------
    hidden: dict[str, str] = {}             # unreachable: what each valve really is meanwhile
    stash: dict[str, dt.datetime] = {}
    r = random.Random(seed * 7919)

    def loaded() -> bool:
        return not gone["removed"] and world.entry.state is ConfigEntryState.LOADED

    def pass_running() -> bool:
        """A pass of ours with 3 minutes or more to go."""
        n = world.rt.state.night if loaded() else None
        return n is not None and n.watering is not None and n.watering.seen_open and not n.dry_run \
            and n.watering.ends - dt_util.utcnow() >= dt.timedelta(minutes=3)

    async def start(fault: str, length: int) -> bool:
        if gone["removed"] or (not loaded() and fault in ("restart", "reload", "mode", "disable", "remove")):
            return False
        if fault in ("unreachable", "unreachable_long"):
            world.disobeys = {z: ("open", "close") for z in ZONES}
            for v in VALVES:
                hidden[v] = hass.states.get(v).state
                world.set(v, "unavailable")
            stash.update(world._timers)
            world._timers.clear()
            world.set("binary_sensor.online", "off")
        elif fault == "restart":
            await world.restart(down_min=length)
        elif fault == "reload":
            await hass.config_entries.async_reload(world.entry.entry_id)
        elif fault == "disable":
            await hass.config_entries.async_set_disabled_by(world.entry.entry_id, ConfigEntryDisabler.USER)
        elif fault == "remove":
            gone["removed"] = True
            await hass.config_entries.async_remove(world.entry.entry_id)
        elif fault in ("mode", "mode_away"):
            await world.select(MODE, r.choice(["dry_run", "off"]))
        elif fault == "refuse":
            world.refuse = length
        elif fault == "late":
            world.late = {"lawn": dt.timedelta(seconds=40), "verge": dt.timedelta(seconds=70)}
        elif fault in ("late_long", "late_stuck"):  # past the open timeout: the night gives up, then it opens
            world.late = {z: night_mod.OPEN_TIMEOUT + dt.timedelta(minutes=r.randrange(1, 4)) for z in ZONES}
            if fault == "late_stuck":               # and then it won't close
                world.disobeys = {z: ("close",) for z in ZONES}
        elif fault == "stuck":
            zone = world.rt.state.night.watering.zone
            world.disobeys = {zone: ("close",)}
            world._timers.pop(ZONES[zone], None)
        elif fault in ("hand", "hand_midpass"):         # the owner waters a valve that isn't ours (D-53)
            free = [v for v in VALVES if v not in mine and hass.states.get(v).state == "off"]
            if not free:
                return False
            v = r.choice([v for v in free if v in opened_ever] or free)     # one we opened before, if any
            hand.add(v)
            theirs.append((next(z for z in ZONES if ZONES[z] == v), dt_util.utcnow(), None))
            world.set(v, "on")
        elif fault == "flicker":                        # its report alone: the water runs on, and its timer too
            v = ZONES[world.rt.state.night.watering.zone]
            world.set(v, "off")
            await hass.async_block_till_done()
            world.freezer.tick(dt.timedelta(seconds=r.choice([1, 5, 20, 40])))
            world.set(v, "on")
        await hass.async_block_till_done()
        return True

    async def end(fault: str) -> None:
        if fault in ("unreachable", "unreachable_long"):
            world.disobeys = {}
            now = dt_util.utcnow()
            for v in VALVES:                 # the controller's own timer ran on meanwhile
                over = v in stash and stash[v] <= now
                world.set(v, "off" if over else hidden.get(v, "off"))
                if v in stash and not over:
                    world._timers[v] = stash[v]
            stash.clear()
            world.set("binary_sensor.online", "on")
        elif fault == "disable" and not gone["removed"]:
            await hass.config_entries.async_set_disabled_by(world.entry.entry_id, None)
        elif fault in ("mode", "mode_away") and loaded():
            await world.select(MODE, "live")
        elif fault in ("late", "late_long", "late_stuck"):
            world.late = {}
            if fault == "late_stuck":
                world.disobeys = {}
        elif fault == "stuck":
            world.disobeys = {}
        elif fault in ("hand", "hand_midpass"):
            for v in list(hand):
                world.set(v, "off")
            theirs[:] = [(z, a, b or dt_util.utcnow()) for z, a, b in theirs]
        await hass.async_block_till_done()

    # ---- each minute ------------------------------------------------------------------------------------------
    loose: dict[str, int] = {}              # valve -> minutes it has been ours, on, with no pass of ours
    since: dict[str, dt.datetime] = {}

    def left_on_told(v: str) -> bool:
        """The alert says a valve is left on, after we tried to switch this one off."""
        alert = hass.states.get("binary_sensor.sprink_o_matic_alert")
        n = world.rt.state.night if loaded() else None
        alerted = n is not None and alert is not None and alert.state == "on" and (
            "still on after 2 minutes" in (alert.attributes.get("text") or "") or n.stopped == "valve_did_not_close")
        return alerted and any(t >= on_since.get(v, dt_util.utcnow()) for t in offs[v])   # since it went on
    silent: list[tuple[int, str]] = []

    def check(minute: int) -> None:
        expire(dt_util.utcnow())
        if not loaded() and not gone["removed"] and world.entry.disabled_by is None:
            loose.clear()                   # Home Assistant restarting: only the controller can act
            return
        n = world.rt.state.night if loaded() else None
        for zone, v in ZONES.items():
            running = n is not None and n.watering is not None and n.watering.zone == zone and not n.dry_run \
                and n.phase is not night_mod.Phase.DONE
            if v in mine and hass.states.get(v).state == "on" and not running:
                loose[v] = loose.get(v, 0) + 1
                since.setdefault(v, dt_util.utcnow() - dt.timedelta(minutes=1))
                if loose[v] > 3 and not left_on_told(v):      # left on only after we tried to close it
                    silent.append((minute, zone))
            else:
                loose.pop(v, None)
                since.pop(v, None)

    trace: list[tuple[int, str, int]] = []   # the faults as applied, for the failure message
    pending = list(faults)
    ending: list[tuple[int, str]] = []
    for minute in range(0, 7 * 60):
        for item in list(pending):
            at, fault, length = item
            if at > minute or any(f == fault for _, f in ending):
                continue
            if fault in MIDPASS and not pass_running():
                if minute >= 150:
                    pending.remove(item)    # no pass of ours came: dropped
                continue                    # waits for a pass of ours
            pending.remove(item)
            if await start(fault, length):
                ending.append((minute + length, fault))
                trace.append((minute, fault, length))
        for item in [e for e in ending if e[0] <= minute]:
            ending.remove(item)
            await end(item[1])
        await world.minutes(1)
        check(minute)
    for _, fault in ending:
        await end(fault)
    await world.minutes(10)                 # the night's and the guard's retries are over
    check(7 * 60 + 10)

    on = [v for v in mine if hass.states.get(v).state == "on" and not left_on_told(v)]
    assert (on, both, silent, not_ours_closed) == ([], [], [], []), (seed, timed, trace)
    assert any(k == "Open" for k, _, _ in world.driven), (seed, faults)       # the night did water
    if loaded():
        free = [r for r in world.rt.state.runs if r.outside and not any(
            z == r.zone and a < r.end + SLACK and r.when < b + SLACK for z, a, b in theirs)]
        assert free == [], (seed, trace)                                      # ours, booked as theirs
