"""The runtime: reads inputs, calls the core, keeps the state, tells the
entities. It holds no rules of its own (those are in core/). Valves move
only through actuator.py and messages leave only through notifier.py; each
holds its own gate (a valve opens only in Live). A dry-run night runs in
real time and writes every decision to the logbook.
"""
from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import logging
import time
from collections.abc import Callable, Coroutine, Sequence
from typing import Any, NamedTuple

from homeassistant.const import (
    EVENT_HOMEASSISTANT_STARTED,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CoreState, Event, EventStateChangedData, HassJob, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_time,
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_change,
    async_track_utc_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import actuator, const, history, notifier, sun, words
from . import probes as probes_mod
from .core import (
    alerts,
    budget,
    clock,
    fields,
    input_table,
    limit,
    messages,
    rain,
    report,
    sim,
    stored,
    uneven,
    water,
)
from .core import coverage as coverage_mod
from .core import dryness as dryness_mod
from .core import events as events_mod
from .core import failed as failed_mod
from .core import force as force_mod
from .core import guard as guard_mod
from .core import meter as meter_mod
from .core import need as need_mod
from .core import night as night_mod
from .core import recap as recap_mod
from .core import state as S
from .core import tank as tank_mod
from .core import warn as warn_mod
from .core.messages import Join, Message
from .core.model import (
    BLOCK_MAX_MOST_MIN,
    Mode,
    Settings,
    Site,
    Spread,
    block_max_pending,
    block_max_to_store,
)
from .inputs import Inputs, named
from .settings_edit import home_site

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1
SAVE_DELAY_S = 10
STOP_WAIT_S = 10             # an unload waits this long for a call to a valve under way, then drops it
LAST_RUN_WAIT_S = 5          # the controller's 'last run minutes' updates just after the valve closes
BLOCK_MAX_WAIT_S = 15 * 60   # how long an updated install waits for the controller's limit to report
NEED_WAIT_S = 2 * 60         # budget versus need (F-228): worked out this long after a start or a settings change
NEED_AT = dt.time(12)        # ... and once a day at midday, besides after each night
NEED_DEADLINE_S = 10 * 60    # a run past this is given up until the next
NEED_YIELD_S = 0.0001       # a pause each simulated hour: the thread lets go of Python's one lock, or each thing
                            # the event loop does meanwhile waits for it (a 10 ms timer came 17 ms late, now 2)
NEED_LIMITS_S = 3 * 60       # no replay to rank the limits after this long: ranked without (core/need.py)



class Runtime:
    def __init__(self, hass: HomeAssistant, entry_id: str, options: dict, version: str | None = None,
                 unusable: Sequence[fields.Problem] = ()) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self._block_max_pending = False        # an updated install waiting for the controller's limit
        self.version = version                 # manifest.json's, shown on the device
        self.unusable = list(unusable)         # the stored settings that can't be used: `options` last could (D-93)
        self.settings = Settings.from_dict(fields.resolve(options["settings"], self.home()))  # F-222
        self.entities: dict[str, Any] = options["entities"]
        self.tz = dt_util.get_time_zone(hass.config.time_zone)
        self.store: Store = Store(hass, STORE_VERSION, f"{const.DOMAIN}.{entry_id}")
        self.state: S.State | None = None
        self.table: dict[str, str] = messages.EN
        self.signal = f"{const.SIGNAL_UPDATE}_{entry_id}"
        self._unsub: list[Callable[[], None]] = []
        self._daily: dict[str, Callable[[], None]] = {}       # the next of each daily step
        self._issues: set[str] = set()          # the repair issues raised now (F-224)
        self._input_issues: dict[str, input_table.Issue] = {}       # ... those about an input
        self._told: object = None               # what `lacks` and `rain_now` said when the panel was last told
        self.plan_failed = False                # the last try to make the plan failed: the panel says so (D-73)
        self._on_started: Callable[[], None] | None = None
        self.zoned: set[str] = set()            # what the unique ids of the entities per zone begin with (entity.py)
        self._waits_since: dt.datetime | None = None    # what a night reads may still be loading (D-91); see _settle
        self._cold = False                      # ... as Home Assistant itself was starting, not only this entry
        self._behind = False                    # the recorder hasn't compiled the last hours yet
        self.sun = sun.table(hass)              # Home Assistant's sunrise and sunset (F-220)
        self._beginning: dt.date | None = None  # a night being begun (its outlook awaited)
        self._open_unsub: Callable[[], None] | None = None  # the timer at the next window's start (F-220)
        self._open_at: dt.datetime | None = None
        self._valves_unsub: Callable[[], None] | None = None     # the valves' listener: the last to go (async_stop)
        self._gap_unsub: Callable[[], None] | None = None   # the wake at a zone gap's end (F-204)
        self._guard_unsub: Callable[[], None] | None = None  # the next close of a valve of ours (core/guard.py)
        self._lock = asyncio.Lock()
        self.inputs = Inputs(hass, self.settings, self.entities)
        self.probes = probes_mod.ProbeReader(hass, self.entities)          # soil probes (F-221)
        self.dryness: dict[str, dryness_mod.Dryness] = {}                  # each zone's, for its sensor
        self.ahead: tuple[limit.Ahead, dt.date | None] = (limit.Ahead(), None)     # as last read, and its first day
        self._meters: meter_mod.Meters = {}     # the water meters' counters as last read (F-214); see _keep_meters
        self._spans: meter_mod.Spans = {}       # the valves' runs under way, or not booked yet, as they saw them
        self._unbooked: dict[tuple[str, dt.datetime], Unbooked] = {}    # by zone and when it opened (F-213)
        self._alert: Message | None = None      # the alert last announced (D-51)
        self._tank_fallback = False             # the tank's fallback mode is in the logbook, its end isn't (F-071)
        self._logged: set[tuple[str, str]] = set()      # what failed, and its cause: logged once (F-236)
        self._row = ("", 0)                     # what failed last, a start or a step, and how often in a row
        self._recap_failed = False              # the month's summary failed at its moment, and that is logged
        self._recap_odd: set[str] = set()       # ... and what it has no name for, logged since it last went
        self._sent: set = set()                 # (night, alert key) the safety message was sent for (D-52)
        self.force_plans: dict[str, S.Plan] = {}   # F-233: what each force button would water, by its key
        self._force_dryness: dict[str, float] | None = None      # the dryness those were reckoned from
        self._force_done: asyncio.Future | None = None   # a refresh of the figures under way: done when it ends
        self._force_again = False               # ... and another was asked for meanwhile
        self.need: need_mod.Need | None = None  # budget versus need (F-228), as last worked out
        self._need_running = self._need_again = False
        self._tasks: set[asyncio.Task] = set()  # refreshes under way: cancelled when the entry unloads
        self._driving: set[asyncio.Task] = set()        # calls to a valve under way
        self._stopped = False                   # unloading: nothing new starts (async_stop)
        self.closed = False                    # ... and the state is saved: nothing changes it any more
        self._active: dict[str, warn_mod.Warn] = {}      # the dismissable warnings raised now, by issue id (D-62)

    # ---- life cycle ---------------------------------------------------------------------

    async def async_start(self) -> None:
        self.table = await words.async_messages(self.hass, self.hass.config.language)
        if names := input_table.unknown(self.entities):
            _LOGGER.warning("unknown input names, never read (misspelt, or from a newer release): %s", ", ".join(names))
        if lost := self.settings.tariff.lost:
            _LOGGER.warning("a price of the tariff is lost (%s): type it again in Configure → Tariff (it shows ?). "
                            "Until then the money pays for no water that needs it", ", ".join(lost))
        saved = await self.store.async_load()
        now = self._now()
        fresh = S.new_day(S.new(self.settings, now, fill_sensor=bool(meter_mod.fill_inputs(
            self.settings, self.entities))), self.settings, now.date())
        self.state = self._usable(*stored.load(saved, fresh)) if saved is not None else fresh
        self.state = S.with_names(S.without_removed_zones(self.state, self.settings), self.settings)
        self.state = dataclasses.replace(self.state, ours=guard_mod.loaded(self.state.ours, dt_util.utcnow()))
        if self.state.mode not in const.AVAILABLE_MODES:
            _LOGGER.warning("mode %s is not in this build; back to off", self.state.mode)
            self.state = dataclasses.replace(self.state, mode=Mode.OFF)
        self._alert = self.alert_message()             # an alert already on isn't announced again
        self._tank_fallback = S.in_fallback(self.state, self.settings)
        self._watch_block_max()
        self._store_night_max()
        self.state = S.without_unused_probes(self.state, self.probes.zones)    # probes taken off (P1)
        if self.probes.all:
            now = dt_util.utcnow()
            for e in self.probes.all:                    # what each probe says now stands for the hour
                if (st := self.hass.states.get(e)) is not None:
                    self.probes.sample(st, st.last_reported or now)
            self._unsub.append(async_track_state_change_event(self.hass, self.probes.all, self._probe_changed))
        self.state = S.without_unused_meters(self.state, self.settings, self.entities)
        self._meters = meter_mod.resumed(self.state.meters)
        self._watched(self._read_meters)
        self.state = dataclasses.replace(self.state, meters=self._meters)
        if ids := [e for pair in meter_mod.entities_of(self.entities).values() for e in pair if e]:
            self._unsub.append(async_track_state_change_event(self.hass, ids, self._meter_reported))
        self._behind = self._cold = self.hass.state is not CoreState.running
        if self._cold or self.inputs.silent():
            self._waits_since = dt_util.utcnow()
        if not self.unusable:                                # what to go on with if they ever can't be used (D-93)
            kept = self.hass.config_entries.async_get_entry(self.entry_id).options
            self.state = dataclasses.replace(self.state, options={k: kept[k] for k in ("settings", "entities")})
        await self.async_hourly()
        await self._figures()
        self._unsub += [
            self.hass.bus.async_listen(ir.EVENT_REPAIRS_ISSUE_REGISTRY_UPDATED, self._repair_changed),
            self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._entity_renamed),
            async_track_time_change(self.hass, self._hourly, minute=clock.HOURLY_AT_MINUTE, second=0),
            async_track_time_change(self.hass, self._minute, second=clock.MINUTE_AT_SECOND),
            async_track_utc_time_change(self.hass, self._on_the_hour, minute=0, second=0),      # as the balance's hours
        ]
        self._every_day("new_day", clock.NEW_DAY_AT, self._new_day)
        self._every_day("need", NEED_AT, self._need_due)
        self._unsub.append(async_call_later(self.hass, NEED_WAIT_S, self._need_due))     # a settings change reloads
        valves = [z["valve"] for z in self.entities.get("zones", {}).values() if z.get("valve")]
        if valves:
            self._valves_unsub = async_track_state_change_event(self.hass, valves, self._valve_changed)
        self._watched(self._guard)                           # a valve of ours left on while it was down
        self._arm_gap()                                      # a gap under way when it stopped
        self._arm_window(dt_util.utcnow())
        if self._cold:                                       # other integrations' entities load first
            self._on_started = self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, self._started)
        else:
            self.check_repairs()

    def _usable(self, state: S.State, lost: tuple[str, ...]) -> S.State:
        """D-93: the state as kept, with the mode Off while a part of it, or of the stored settings, that watering rests
        on can't be used."""
        if lost:
            _LOGGER.error("a part of what was saved can't be read and starts over: %s", ", ".join(lost))
        state = stored.after(state, lost)
        if fields.bears_on_watering(self.unusable):
            return state if state.mode is Mode.OFF else dataclasses.replace(state, mode=Mode.OFF, held=state.mode)
        return state if state.held is None else dataclasses.replace(state, mode=state.held, held=None)

    async def _refresh(self) -> None:
        """The balance, the plan and the force buttons' figures, as things are now."""
        await self._balance()
        await self._figures()

    async def _balance(self) -> None:
        """The hours due, once started: a read that fails, as when the recorder closes, is told and stops nothing."""
        try:
            await self.async_hourly()
        except Exception as err:                             # noqa: BLE001 - retried next hour
            self._log_once("hourly balance failed; it catches up next hour", err)

    async def _figures(self) -> None:
        await self.async_refresh_plan()
        await self.async_refresh_force()

    def _spawn(self, coro: Coroutine[Any, Any, None]) -> None:
        """A refresh in the background, owned by this entry: async_stop cancels it, and none starts after."""
        if self._stopped:
            coro.close()
            return
        task = self.hass.async_create_background_task(coro, f"{const.DOMAIN} {coro.__qualname__}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _drive(self, action: night_mod.Open | night_mod.Close) -> None:
        task = self.hass.async_create_task(actuator.async_do(self, action))
        if not task.done():
            self._driving.add(task)
            task.add_done_callback(self._driving.discard)

    async def async_stop(self) -> None:
        """The entry unloads. First nothing new starts: every timer is cancelled, `apply_night` refuses, and what
        is awaited elsewhere (a forecast) finds `_stopped` when it returns. Then a call to a valve and an hour being
        read may end; a run that ends meanwhile is still seen, as the next runtime isn't up yet. Last, with nothing
        more to wait for, the runs not booked yet are booked and the state is saved: from then on `update` and the
        actuator refuse too, as the next runtime may already run on that state."""
        self._stopped = True
        if self._gap_unsub:
            self._gap_unsub()
            self._gap_unsub = None
        if self._guard_unsub:
            self._guard_unsub()
            self._guard_unsub = None
        if self._open_unsub:
            self._open_unsub()
            self._open_unsub = self._open_at = None
        for unsub in [*self._unsub, *self._daily.values()]:
            unsub()
        self._unsub.clear()
        self._daily.clear()
        if self._on_started:
            self._on_started()
            self._on_started = None
        tasks = list(self._tasks)
        self._tasks.clear()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)  # ended before the entry is gone
        for issue_id in self._issues:                   # raised again at the next start; the dismissed are kept (D-62)
            ir.async_delete_issue(self.hass, const.DOMAIN, issue_id)
        self._issues.clear()
        if self._driving:
            _, late = await asyncio.wait(self._driving, timeout=STOP_WAIT_S)
            for task in late:
                task.cancel()
        async with self._lock:                               # let a running hour finish
            if self._valves_unsub:
                self._valves_unsub()
                self._valves_unsub = None
            for run in list(self._unbooked.values()):
                run.cancel()
                run.book()
            self.closed = True
            if self.state is None:                           # never started
                return
            self._watched(self._read_meters)
            self.state = dataclasses.replace(self.state, meters=self._meters)
            await self.store.async_save(stored.dump(self.state))

    # ---- changing the state -----------------------------------------------------------------

    def _now(self) -> dt.datetime:
        """Now, for what is kept and counted from (`clock.local`)."""
        return clock.local(dt_util.now(self.tz), self.tz)

    def update(self, new: S.State, *, now: bool = False, actions: list | None = None) -> None:
        """Keep a new state, save it (at once after a booking or a choice), tell the entities, and announce
        what changed (D-51): the night's events (`actions`: the step's, for the night's summary), the alert."""
        if self.closed or new == self.state:
            return
        old, self.state = self.state, new
        names = {z.key: z.name for z in self.settings.zones}
        evs = [] if old.night is new.night else events_mod.night(old.night, new.night, actions or [], names)
        for e in (gone := events_mod.gone(old.gone, new.gone, names, const.FORCE_PAGE_URL)):
            self.log(e.message)                            # the month's money gone (F-230): the logbook too
        evs += gone
        if now:
            self.hass.async_create_task(self.store.async_save(stored.dump(new)))
        else:
            self.store.async_delay_save(lambda: stored.dump(self.state), SAVE_DELAY_S)
        async_dispatcher_send(self.hass, self.signal)
        self._announce(evs)
        self._announce_alert()

    def _announce_alert(self) -> None:
        """The alert's change since last announced (D-51), counted for the month's summary (F-234)."""
        if not (evs := self._alert_events()):
            return
        self._announce(evs)
        self._count(recap_mod.alert(self.state.recap, evs))

    def _count(self, new: recap_mod.Tallies) -> None:
        if new != self.state.recap:
            self.update(dataclasses.replace(self.state, recap=new))

    def _update_or_tell(self, new: S.State, shown: bool, *, now: bool = False) -> None:
        """`update`, for a step whose result is not all in the state: with `shown` (what the entities show of it
        moved) they are told even when the state is the same, as it is for a probe still learning."""
        if new != self.state:
            self.update(new, now=now)
        elif shown:
            async_dispatcher_send(self.hass, self.signal)

    def _alert_events(self) -> list[events_mod.Event]:
        """The alert's change since last announced, as events (D-51)."""
        if (alert := self.alert_message()) == self._alert:
            return []
        evs, self._alert = events_mod.alert(self._alert, alert), alert
        return evs

    def set(self, **changes) -> None:
        """A choice from an entity (mode, care, a pause or skip switch); the plan follows it. Leaving Live with
        a night under way cuts it first, while still in Live, so our valve is closed (L1, F-054). Choosing the mode
        says that what couldn't be read of the state has been seen (D-93), and that none is to come back by itself."""
        if "mode" in changes:
            if fields.bears_on_watering(self.unusable) and changes["mode"] is not Mode.OFF:
                raise ServiceValidationError(translation_domain=const.DOMAIN, translation_key="mode_held")
            changes |= {"lost": (), "held": None}
        n = self.state.night
        if self.state.mode is Mode.LIVE and changes.get("mode", Mode.LIVE) is not Mode.LIVE \
                and n.night is not None and not n.dry_run and n.phase not in (night_mod.Phase.IDLE,
                                                                               night_mod.Phase.DONE):
            night, actions = night_mod.cut(n, self._now(), night_mod.Stop.MODE_CHANGED)
            self.apply_night(night, actions)
        dropped = force_mod.dropped(self.state, changes["mode"]) if "mode" in changes else None
        if dropped is not None:                 # a 'tonight' is for the mode it was pressed in (F-233, D-56)
            changes["forced"] = None
        if changed_mode := changes.get("mode", self.state.mode) is not self.state.mode:
            changes["dry_from"] = S.dry_from(self.state, changes["mode"], dt_util.now(self.tz))
        self.update(dataclasses.replace(self.state, **changes), now=True)
        if dropped is not None:
            self._force_cancelled(dropped, "mode_changed", Message("force.dropped_mode",
                                                                     {"night": messages.date(dropped.night)}))
        if "mode" in changes and self._on_started is None:     # once Home Assistant has started
            self.check_repairs()
        self._spawn(self.async_refresh_plan())
        self._spawn(self.async_refresh_force())
        if changed_mode or "care" in changes or "paused" in changes:    # what counts or will be watered (F-228)
            self._spawn(self.async_refresh_need())

    def apply_night(self, night: night_mod.NightState, actions: list[night_mod.Action],
                    state: S.State | None = None) -> None:
        """A new night state and its actions. A dry run's Open is only its log
        line; a real one goes to the actuator, which refuses unless in Live."""
        if self._stopped:
            return
        new = S.apply_night(state or self.state, self.settings, night, actions, "dry_run")
        for a in actions:                                    # a valve we open is ours until it has closed (L2)
            if isinstance(a, night_mod.Open) and not a.dry_run:
                new = dataclasses.replace(new, ours=guard_mod.opened(
                    new.ours, a.zone, a.valve, dt_util.utcnow(), minutes=a.minutes, window_end=night.window_end,
                    entity=self.entities.get("zones", {}).get(a.zone, {}).get("valve", ""),
                    limit_min=self._run_limit()))
            elif isinstance(a, night_mod.Close) and night.stopped == night_mod.Stop.VALVE_DID_NOT_CLOSE \
                    and a.zone in new.ours:                  # the night already asked for 2 minutes (D-54)
                new = dataclasses.replace(new, ours=guard_mod.given_up(new.ours, a.zone))
        try:
            for a in actions:
                if isinstance(a, night_mod.Log):
                    self.log(a.message)
                elif isinstance(a, night_mod.Finished):
                    self.log(report.last_night(self.settings, a.summary, S.zone_names(new, self.settings)))
            self.update(new, now=True, actions=actions)
        except Exception:                                    # a valve closes whatever else fails (F-236)
            for a in actions:
                if isinstance(a, night_mod.Close):
                    self._drive(a)
            raise
        for a in actions:                                    # kept first: the valve may answer within the call
            if isinstance(a, (night_mod.Open, night_mod.Close)) and not getattr(a, "dry_run", False):
                self._drive(a)
        self._arm_gap()
        for a in actions:
            if isinstance(a, night_mod.Finished):               # the month's summary counts the nights stopped (F-234)
                self._count(recap_mod.night(self.state.recap, a.summary.night, a.summary.stopped,
                                            self.settings.budget.reading_day))
        if any(isinstance(a, night_mod.Finished) for a in actions):      # a night done: the figures move on
            self._spawn(self.async_refresh_force())
            self._spawn(self.async_refresh_need())

    def _run_limit(self) -> float:
        """The longest the controller lets a run last, in minutes: its limit when it reads (one past the most a
        block may take is no help), and never under our own run maximum."""
        read = self.inputs.number("device_limit") or 0.0
        return max(min(read, BLOCK_MAX_MOST_MIN), self.settings.waits.block_max_min)

    @callback
    def _guard_due(self, _now: dt.datetime) -> None:
        self._watched(self._guard)

    def _guard(self) -> None:
        """The valves we opened (core/guard.py): one on with no pass of ours running is switched off, with
        the night's retries, then left with an alert. In any mode: closing a valve of ours is never refused."""
        if self._guard_unsub:
            self._guard_unsub()
            self._guard_unsub = None
        if self._stopped or not (self.state.ours or self.state.late):
            return
        now = dt_util.utcnow()
        read = self._ours_read()
        read |= {v: st.state for v in self.state.late if (st := self.hass.states.get(v)) is not None}
        n = self.state.night
        tending = n.watering.zone if n.watering and not n.dry_run and n.phase is not night_mod.Phase.DONE else None
        on = frozenset(v for v, s in read.items() if s == STATE_ON)
        off = frozenset(v for v, s in read.items() if s == STATE_OFF)
        before = self.state.ours
        ours, closes = guard_mod.step(before, open_valves=on, closed_valves=off, night_zone=tending, now=now)
        zones = self.entities.get("zones", {})
        late = guard_mod.outstanding(self.state.late, before, ours, open_valves=on, closed_valves=off, now=now,
                                     gone=frozenset(v for v in self.state.late if self.hass.states.get(v) is None))
        for v, x in late.items():
            if not x.seen_on or (was := self.state.late.get(v)) is not None and was.seen_on:
                continue                                 # not on yet, or said already
            zone = next((z for z, ent in zones.items() if ent.get("valve") == v), None)
            self.log(Message("night.late_open", {
                "zone": S.zone_name(self.state, self.settings, zone) if zone else v,
                "minutes": messages.figure((now - x.opened).total_seconds() / 60)}))
        said = []
        for c in closes:
            o = before[c.zone]
            if o.closing_since is None and (why := guard_mod.why_closed(o)) not in o.told:      # the first of its asks
                ours[c.zone] = dataclasses.replace(ours[c.zone], told=(*o.told, why))
                until = o.until.astimezone(self.tz) if o.until else None
                msg = Message(f"event.valve_switched_off.{why}", {
                    "zone": S.zone_name(self.state, self.settings, c.zone),
                    "until": messages.clock(until) if until else ""})
                self.log(msg)                               # never silent: the logbook, and the event
                said.append(events_mod.Event("valve_switched_off", {
                    "zone": c.zone, "valve": ours[c.zone].entity or self.entities.get("zones", {}).get(
                        c.zone, {}).get("valve"), "why": "left_on" if o.seen_on else why,
                    "until": o.until.isoformat() if o.until else None},
                    msg))
        if (ours, late) != (self.state.ours, self.state.late):
            self.update(dataclasses.replace(self.state, ours=ours, late=late), now=True)
        if (at := guard_mod.wake_at(ours, tending)) is not None:
            self._guard_unsub = async_track_point_in_time(self.hass, self._guard_due, max(at, now))
        self._announce(said)
        for c in closes:                                 # last: the valve may answer within the call, and come here.
            self._drive(c)                               # An error before it closes them too (`_watch`)

    def _ours_read(self) -> dict[str | int, str]:
        """What each valve of ours reads, by the entity we opened."""
        zones, read = self.entities.get("zones", {}), {}
        for zone, o in self.state.ours.items():
            ent = o.entity or zones.get(zone, {}).get("valve")
            if ent and (st := self.hass.states.get(ent)) is not None:
                read[guard_mod.key(o)] = st.state
        return read

    def _watch(self, *steps: Callable[[], None]) -> Exception | None:
        """The watch on our valves and the count of their water, which no water of ours runs without (F-236): an error
        in either closes our valves at once. The first error, or None."""
        first = None
        for step in steps:
            try:
                step()
            except Exception as err:                    # noqa: BLE001 - returned, for whoever asked to tell it
                first = first or err
        if first is not None:
            self._close_unwatched()
        return first

    def _watched(self, *steps: Callable[[], None]) -> bool:
        """`_watch` outside the minute's step, which tries again and tells it: here the log has the error."""
        if (err := self._watch(*steps)) is not None:
            self._log_once("the watch on our valves or their meters failed; it is tried again every minute", err)
        return err is None

    def _close_unwatched(self) -> None:
        """Our valves close, and a pass of the night's under way is being closed: the night goes on after it. Its timer
        asks again, as for any close, though every step fails."""
        if self._stopped:
            return                                      # they are the next runtime's
        now = dt_util.utcnow()
        off = frozenset(v for v, s in self._ours_read().items() if s == STATE_OFF)
        closes = guard_mod.unwatched(self.state.ours, closed_valves=off, now=now)
        n = self.state.night
        try:
            if n.watering and any(c.zone == n.watering.zone for c in closes):
                self.update(dataclasses.replace(self.state, night=night_mod.closing(n, clock.local(now, self.tz))),
                            now=True)
                self._arm_gap()
        except Exception as err:                        # noqa: BLE001 - the valve closes whatever else fails
            self._log_once("a pass being closed couldn't be kept", err)
        for c in closes:
            self._drive(c)

    @callback
    def _entity_renamed(self, event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        """A valve of ours given another entity id is still ours (core/guard.py)."""
        if old := event.data.get("old_entity_id"):
            ours, late = guard_mod.renamed(self.state.ours, self.state.late, old, event.data["entity_id"])
            self.update(dataclasses.replace(self.state, ours=ours, late=late), now=True)

    def _announce(self, evs: list[events_mod.Event]) -> None:
        """Each event on the bus, in Home Assistant's language too, with the mode it happened in (a night's
        events: the night's own); the safety message for those that send one (D-52), through the notifier,
        decided while the gate is open: only in Live."""
        live = actuator.is_open(self)
        for e in evs:
            self.hass.bus.async_fire(const.EVENT, {"type": e.type, "mode": self.state.mode.value, **e.data,
                                                   "text": self.text(e.message) if e.message else None})
            if live and (msg := events_mod.safety(e, self._sent, events_mod.safety_day(dt_util.now(self.tz)))):
                self.hass.async_create_task(notifier.async_send(self, msg, live=True))

    def _arm_gap(self) -> None:
        """Wake at the end of a zone gap, between the minute's ticks (the gap is in seconds)."""
        if self._gap_unsub:
            self._gap_unsub()
            self._gap_unsub = None
        if (at := night_mod.wake_at(self.state.night)) is not None and at > dt_util.utcnow():
            self._gap_unsub = async_track_point_in_time(self.hass, self._gap_end, at)

    @callback
    def _gap_end(self, now: dt.datetime) -> None:
        """A zone gap ends: the next zone of the block opens, unless something makes the night wait (then
        the minute's step ends the block). Or a pass of ours ends, or its close is asked again (`night.wake`)."""
        self._gap_unsub = None
        try:
            if err := self._watch(self._guard, self._read_meters):
                raise err                               # no valve opens without them
            state = self.state
            snap = self._snapshot(state, now)
            night, actions = night_mod.wake(state.night, snap, self.settings, state.mode,
                                            water.flows(self.settings, state.learned))
            if night is not state.night:
                self.apply_night(night, actions, state)
        except Exception as err:                        # noqa: BLE001 - the minute's step tries again
            self._night_failed(err, now, step=False)

    def log(self, msg: Any) -> None:
        """The night's own words: HA's log in English, the logbook in HA's language."""
        _LOGGER.info("%s", messages.render(msg, messages.EN))
        self.hass.bus.async_fire("logbook_entry", {"name": const.NAME, "message": self.text(msg),
                                                   "domain": const.DOMAIN})

    @callback
    def _started(self, _event: Event) -> None:
        self._on_started = None
        if self.state.mode is Mode.LIVE:       # a real start in Live (not a reload): notify actions exist now (L4)
            said = None if self.state.failed else Message("restart.live")       # no night promised while they fail
            if said:
                self.log(said)
            self._announce([events_mod.Event("live_restart", {}, said)])
        self._waits_since = dt_util.utcnow()            # from here: how long the start itself takes isn't theirs
        self.check_repairs()
        self._spawn(self._catch_up())

    async def _catch_up(self) -> None:
        await history.caught_up(self.hass)
        self._behind = False
        await self._balance()
        self._settle(dt_util.utcnow())

    def _settle(self, now: dt.datetime) -> None:
        """After a start (D-91): the wait for what a night reads is over once all of it has a value and the recorder
        has the last hours, at the latest START_GRACE_MIN after Home Assistant has started. Then what was made
        without them is made again. Only a night that begins waits and, when Home Assistant itself started, the
        balance's hours and the repairs about an input. Never a force, a night under way, the tank or our valves."""
        if self._waits_since is None or self._on_started is not None:
            return
        late = now - self._waits_since >= dt.timedelta(minutes=night_mod.START_GRACE_MIN)
        if not late and (self._behind or self.inputs.silent()):
            return
        self._waits_since = None                        # first, so that nothing after it can make a night wait on
        if late and (names := self.inputs.silent()):
            self.log(Message("restart.without", {"min": messages.figure(night_mod.START_GRACE_MIN),
                                                 "names": Join(names, "comma")}))
        self.check_repairs()
        self._spawn(self._refresh())

    @callback
    def check_repairs(self) -> None:
        """Raise a repair for each input whose entity is gone or keeps no statistics; clear the ones fixed.
        The rule is the core's (input_table.issues); this only reads what Home Assistant knows."""
        if self._stopped:
            return
        reg = er.async_get(self.hass)
        present = {e for _, _, e in input_table.chosen(self.entities)
                   if self.hass.states.get(e) is not None or reg.async_get(e) is not None}
        stats = {e for e in present if (st := self.hass.states.get(e)) and st.attributes.get("state_class")}
        now = {}
        no_hourly = {e for e in present if (st := self.hass.states.get(e)) and e.startswith("weather.")
                     and not rain.offers_hourly(st.attributes.get("supported_features"))}
        stateless = {e for e in present if self.hass.states.get(e) is None}
        disabled = {e for e in stateless if (r := reg.async_get(e)) is not None and r.disabled_by is not None}
        loading = self._waits_since is not None and self._cold               # one not loaded yet isn't gone
        for issue in () if loading else input_table.issues(self.entities, present, stats, no_hourly,
                                                           stateless=stateless, disabled=disabled):
            now[f"{self.entry_id}_{issue.kind}_{issue.entity}"] = issue
        if self.state is not None and self.state.mode is Mode.LIVE:     # only Home Assistant closes it (C-90)
            for z in self.settings.zones:
                ent = self.entities.get("zones", {}).get(z.key, {})
                if ent.get("valve") and not ent.get("run_time"):
                    now[f"{self.entry_id}_no_run_time_{ent['valve']}"] = input_table.Issue(
                        "no_run_time", z.name, ent["valve"])
        own = self._own_issues()
        for issue_id in self._issues - now.keys() - own.keys():
            ir.async_delete_issue(self.hass, const.DOMAIN, issue_id)
        names = named(self.hass, {i.entity for i in now.values()})
        for issue_id, issue in now.items():
            ir.async_create_issue(self.hass, const.DOMAIN, issue_id, is_fixable=False,
                                  severity=ir.IssueSeverity.WARNING, translation_key=issue.kind,
                                  translation_placeholders={"entity": names.get(issue.entity, issue.entity),
                                                            "input": issue.key})
        for issue_id, w in own.items():
            ir.async_create_issue(self.hass, const.DOMAIN, issue_id, is_fixable=False,
                                  severity=ir.IssueSeverity.ERROR if w.error else ir.IssueSeverity.WARNING,
                                  translation_key=w.repair,
                                  translation_placeholders={k: self.text(v) for k, v in w.params.items()
                                                            if k != "estimated"})
        self._issues, self._input_issues = set(now) | set(own), now

    def lacks(self) -> tuple[tuple[input_table.Lack, ...], bool]:
        """What the panel's banner says of the inputs (core/fine.py): those that can't be read now and the repairs about
        one, but the repairs the person chose to ignore; and whether Home Assistant has just started."""
        reg, now = ir.async_get(self.hass), dt_util.utcnow()
        ignored = frozenset(i.entity for issue_id, i in self._input_issues.items()
                            if (got := reg.async_get_issue(const.DOMAIN, issue_id)) and got.dismissed_version)
        return (self.inputs.lacks(now, tuple(self._input_issues.values()), ignored),
                self._waits_since is not None or self.inputs.starting(now))

    def rain_now(self) -> rain.Now:
        """What fell since the last hour the balance counted, for the panel (D-95)."""
        return self.inputs.rain_now(self.state, dt_util.utcnow())

    def holding(self) -> list[warn_mod.Warn]:
        """The dismissable warnings that hold now (D-62): the absolute maximum's warnings and its error (D-58),
        the dry-spell suggestion (F-066), the month's money gone (F-230), the settings' coverage (D-61), a
        zone's flow that changed or meter that went silent (D-63), a lost price (F-061), a tank whose
        sensor failed (F-227) or is ignored (F-071), what keeps the need out of reach (F-228) and the zones' split
        (F-067); first of all, a night that failed (F-236). Never changes a setting itself."""
        out = []
        if self.unusable:
            held = fields.bears_on_watering(self.unusable)
            out.append(warn_mod.Warn(stored.held(self.state) if held else "settings_passed", {
                "why": fields.refusal(self.unusable)}, error=held, stays=True, page=fields.page_of(self.unusable[0])))
        if lost := self.state.lost:
            stays = stored.holds(lost)
            out.append(warn_mod.Warn("state_lost" if stays else warn_mod.RESTARTED, {"parts": stored.parts(lost)},
                                     error=stays, stays=stays))
        if (f := self.state.failed) is not None and self.state.mode is not Mode.OFF:
            out.append(warn_mod.Warn(f.kind, {"night": messages.date(f.night), "why": f.why}, error=True, stays=True))
        self._part("the warnings", lambda: out.extend(self._others()))
        return out

    def _others(self) -> list[warn_mod.Warn]:
        """The warnings worked out from the settings' figures."""
        out = []
        flows = {k: u.lpm for k, f in water.flows(self.settings, self.state.learned).items() if (u := water.usable(f))}
        window_min = self.shown_window().minutes or None
        for w in limit.warnings(self.settings, window_min, flows):
            out.append(warn_mod.Warn(f"night_max_{w.kind}", {
                "max_l": messages.figure(w.max_l), "than_l": messages.figure(w.than_l)}))
        lim = self.state.night.limit
        if lim.get("reached_max") and self.state.night.night is not None and self.state.mode is not Mode.OFF:
            out.append(warn_mod.Warn(warn_mod.REACHED, {"max_l": messages.figure(lim.get('absolute_l') or 0),
                                                        "night": messages.date(self.state.night.night)},
                                     night=self.state.night.night, error=True))
        ex = self.state.extreme
        if ex.on and ex.since is not None and self.settings.zones:
            z = next((z for z in self.settings.zones if z.watch_extreme), self.settings.zones[0])
            out.append(warn_mod.Warn("extreme_suggest", {
                "zone": z.name, "mm": messages.figure(self.settings.extreme.mm, "g"), "since": messages.date(ex.since)},
                zone=z.key))
        g = self.state.gone
        if g.now and g.month == self.state.month_start:
            out.append(warn_mod.Warn("budget_gone", {
                "spent": messages.exact(g.now_spent), "estimated": messages.about(g.now_estimated, g.now_spent),
                "cap": messages.exact(g.now_cap)}))
        if lost := self.settings.tariff.lost:
            out.append(warn_mod.Warn(warn_mod.PRICE_LOST, {"prices": ", ".join(lost)}))
        settled = c.causes if (c := sun.coverage(self.hass, self.settings)) is not None else ()
        if settled:
            out.append(coverage_mod.warn(c))
        out += water.warnings(self.settings, self.state.learned, {
            z.key for z in self.settings.zones if meter_mod.covers(self.state.meters, z.key)})
        if "supply_flow" in meter_mod.fill_inputs(self.settings, self.entities) \
                and self.state.tank.refused >= tank_mod.REFUSED_MAX:
            out.append(warn_mod.Warn("refill_small", {"nights": f"{self.state.tank.refused}"}))
        out += [warn_mod.Warn(kind, says, stays=kind.startswith("tank_ignored"))
                for kind, says in alerts.tank_warnings(self.state, self.settings, self.tz)]
        out += need_mod.warnings(self.need, settled) if self.state.mode is not Mode.OFF else []
        return out + uneven.advice(self.settings, self.state.nights)

    def _own_issues(self) -> dict[str, warn_mod.Warn]:
        """The warnings to raise as repairs: those that hold and aren't dismissed. A dismissed one only brings
        its list entry up to date (D-62). The coverage warning accepted in a form goes straight to the list; its
        entry leaves it again as coverage.follow says."""
        if self.state is None:
            return {}
        now = dt_util.now(self.tz)
        holding = self.holding()
        dismissed = self.state.dismissed
        if (d := dismissed.get(warn_mod.COVERAGE)) is not None:
            kept = coverage_mod.follow(sun.coverage(self.hass, self.settings), d)
            dismissed = {**dismissed, d.warn.key: kept} if kept else warn_mod.restore(dismissed, d.warn.key)
        dismissed = warn_mod.same_silence(warn_mod.still_lost(dismissed, holding), holding,
                                          silent=self.state.tank.silence.since is not None)
        got = warn_mod.sort(holding, dismissed, now)
        active = {f"{self.entry_id}_{w.key}": w for w in got.active}
        changed, self._active = active != self._active, active
        if got.dismissed != self.state.dismissed:
            self.update(dataclasses.replace(self.state, dismissed=got.dismissed))
        elif changed:
            async_dispatcher_send(self.hass, self.signal)            # the panel's warnings follow at once
        return self._active

    def active_warnings(self) -> tuple[warn_mod.Warn, ...]:
        """The dismissable warnings raised now, not dismissed (D-62): the panel's main page shows them."""
        return tuple(self._active.values())

    def accept_coverage(self, settings: Settings) -> None:
        """A form saved past the coverage warning of `settings` (D-62): onto the dismissed list now, kept over
        the reload the save makes."""
        if (c := sun.coverage(self.hass, settings)) is not None and c.causes:
            self.update(dataclasses.replace(self.state, dismissed=warn_mod.dismiss(
                self.state.dismissed, coverage_mod.warn(c), dt_util.now(self.tz), c.pct)), now=True)

    @callback
    def _repair_changed(self, event: Event) -> None:
        """Home Assistant's Ignore on one of our warnings: it is dismissed, for good (D-62)."""
        if event.data.get("domain") != const.DOMAIN or (w := self._active.get(event.data.get("issue_id"))) is None:
            return
        issue = ir.async_get(self.hass).async_get_issue(const.DOMAIN, event.data["issue_id"])
        if issue is not None and issue.dismissed_version is not None:
            if w.stays:                                         # Home Assistant offers Ignore on every repair
                ir.async_ignore_issue(self.hass, const.DOMAIN, event.data["issue_id"], False)
            else:
                self.dismiss(w.key)

    @callback
    def dismiss(self, key: str) -> bool:
        """Dismiss the warning `key` that holds now (Ignore, or the panel): onto the list, for good."""
        w = next((w for w in self._active.values() if w.key == key), None)
        if w is None or w.stays or self._stopped:
            return False
        self.state = dataclasses.replace(self.state, lost=()) if w.kind == warn_mod.RESTARTED else \
            dataclasses.replace(self.state, dismissed=warn_mod.dismiss(self.state.dismissed, w, dt_util.now(self.tz)))
        self.check_repairs()                        # the warnings first, so the view that follows shows them
        self.hass.async_create_task(self.store.async_save(stored.dump(self.state)))
        async_dispatcher_send(self.hass, self.signal)
        return True

    @callback
    def restore(self, key: str) -> bool:
        """Take `key` off the dismissed list: it is a repair again while it holds."""
        if key not in self.state.dismissed or self._stopped:
            return False
        self.state = dataclasses.replace(self.state, dismissed=warn_mod.restore(self.state.dismissed, key))
        self.check_repairs()
        self.hass.async_create_task(self.store.async_save(stored.dump(self.state)))
        async_dispatcher_send(self.hass, self.signal)
        return True

    @callback
    def _store_night_max(self) -> None:
        """The absolute maximum per night is mandatory (D-58): an entry without one gets its default stored
        once, as a number, never recalculated. That is how a new entry gets it; no update case (D-59)."""
        if self.settings.night.max_l is not None:
            return
        entry = self.hass.config_entries.async_get_entry(self.entry_id)
        settings = dict(entry.options["settings"])
        value = self.settings.night_max_default()
        settings["night"] = {**(settings.get("night") or {}), "max_l": value}
        _LOGGER.info("absolute maximum per night set to its default, %g L", value)
        self.hass.config_entries.async_update_entry(entry, options={**entry.options, "settings": settings})
        self.settings = self.inputs.settings = Settings.from_dict(fields.resolve(settings, self.home()))

    # ---- timers -------------------------------------------------------------------------------

    async def _hourly(self, _now: dt.datetime) -> None:
        self._keep_meters()
        self.check_repairs()
        await self._refresh()

    async def async_hourly(self) -> None:
        """Every hour (and at start): apply the station's complete hours since the last one, then the soil
        probes' step (F-221: it learns only when hours were applied, from their rain)."""
        async with self._lock:
            if self.closed:
                return
            rows = await self._apply_hours()
            if not self._behind:
                await self._probes_past()
            self._probes_step(dt_util.utcnow(), rows)

    async def _probes_past(self) -> None:
        """A soil probe's first line, from what the recorder kept of it (D-98): once for each, and again when its zone's
        crop coefficient changes. Without a rain gauge there is no past: the forecast's own isn't kept."""
        if not (unread := S.unread(self.state, self.settings, self.probes.zones)):
            return
        rows, past = [], {}
        try:                                                # nothing here may keep the integration from starting
            start = S.probes_past_from(self.state, self._now())
            last = self.state.last_hour - dt.timedelta(hours=1)     # the last one is the step's own
            if rain.source(self.entities) is rain.Source.GAUGE and start <= last:
                rows = await self._hours(start - dt.timedelta(days=S.SPIN_UP_DAYS), last)
                past = await history.probes(self.hass, {e for ids in unread.values() for e in ids}, start, last)
            got = await self.hass.async_add_executor_job(
                S.probes_past, self.state, self.settings, unread, rows, past, start, self.tz)
        except Exception as err:                            # noqa: BLE001 - retried next hour
            self._log_once("the soil probes' past can't be read; tried again next hour", err)
            return
        self.update(dataclasses.replace(self.state, probe_memory=got.probe_memory, probe_watch=got.probe_watch))

    async def _apply_hours(self) -> list[S.Hour] | None:
        if self._behind:                                    # read now, they would be missing for good
            return None
        now = dt_util.utcnow()
        if rain.source(self.entities) is rain.Source.FORECAST:
            await self._record_forecast(clock.hour(now))
        if (due := S.hours_due(self.state.last_hour, now)) is None:
            return None
        older, (start, last) = due
        rows = [dataclasses.replace(r, rained=self.inputs.rained(r.start)) for r in await self._hours(start, last)]
        self.update(S.hours(self.state, self.settings, older + rows, self.tz))
        return older + rows

    @callback
    def _probe_changed(self, event: Event[EventStateChangedData]) -> None:
        if (st := event.data["new_state"]) is not None:
            self.probes.sample(st, st.last_reported)
        old = event.data["old_state"]
        if (st is None) != (old is None) or {getattr(st, "state", None), getattr(old, "state", None)} & {
                STATE_UNAVAILABLE, STATE_UNKNOWN}:     # a probe lost or back: its sensor follows at once
            self._probes_step(dt_util.utcnow())

    def _probes_step(self, now: dt.datetime, rows: list[S.Hour] | None = None) -> None:
        """The soil probes (F-221): hourly with the hours just applied (`rows`, None: none, nothing learned),
        and before tonight or the plan is decided (no rows: the value now)."""
        if not self.probes.zones:
            return
        new, learned, readings = self._probes_read(now, rows)
        for m in learned:
            self.log(m)
        shown, self.dryness = self.dryness, S.dryness(new, self.settings, readings, now)
        self._update_or_tell(new, self.dryness != shown, now=bool(learned))

    def _probes_read(self, now: dt.datetime, rows: list[S.Hour] | None = None, settings: Settings | None = None
                     ) -> tuple[S.State, list[Message], dict[str, list]]:
        """The state with the probes as they read now, by the settings in use or by `settings`; nothing is stored.
        The one read of them: a night, a press and the figures for a press take the same value from it (F-233)."""
        if not self.probes.zones:
            return self.state, [], {}
        readings = self.probes.readings(now)
        return *S.probes(self.state, settings or self.settings, readings, now,
                         rain=[(r.start, r.rain_mm) for r in rows or ()], learn=rows is not None,
                         names=named(self.hass, self.probes.all)), readings

    async def _record_forecast(self, this_hour: dt.datetime) -> None:
        """Rain from the forecast (F-223): keep its figure for this hour and the next, so one missed hour
        still has the figure from the hour before. The balance uses it once the hour is over."""
        rows = await self.inputs.forecast_rows()
        hours = (this_hour, this_hour + dt.timedelta(hours=1))
        read = {} if rows is None else {h: rain.forecast_hour(rows, h) for h in hours}
        self.update(S.record_forecast(self.state, read, attempt=this_hour))

    async def _hours(self, first: dt.datetime, last: dt.datetime) -> list[S.Hour]:
        """One row per hour from first to last (inclusive); missing values are None."""
        v = await history.values(self.hass, self.entities, first, last)
        return history.hour_rows(v, first, last, source=rain.source(self.entities),
                                 forecast_mm=lambda h: S.forecast_rain(self.state, h))

    @callback
    def _on_the_hour(self, now: dt.datetime) -> None:
        if not self._stopped:
            self._part("the rain on the hour", lambda: self.inputs.sample_hour(now))

    @callback
    def _minute(self, now: dt.datetime) -> None:
        """Every minute: the tank's assumed refill, and a step of tonight's night."""
        if self._stopped:
            return
        now = clock.local(now, self.tz)
        for what, step in (
                ("the wait after a start", lambda: self._settle(now)),
                ("the rain now", lambda: self.inputs.sample_rain(now)),     # all day: known at a night's start
                ("the weekly reminder", lambda: self._weekly(now)),
                ("the month's summary", lambda: self._recap(now)),
                ("the alert", self._tell_alert),        # what an input says, not the state (D-51, D-73)
                ("the force figures' dryness", self._follow_dryness)):
            self._part(what, step)
        try:
            self._night_minute(now)
        except Exception as err:                        # noqa: BLE001 - told, and tried again every minute
            self._night_failed(err, now)

    def _part(self, what: str, step: Callable[[], object]) -> None:
        """A part of a step the others don't need: an error in it is logged, and they go on (F-236)."""
        try:
            step()
        except Exception as err:                        # noqa: BLE001 - one part must not stop the watering
            self._log_once(f"{what} failed; it is tried again", err)

    def _log_once(self, text: str, err: Exception) -> None:
        """An error that comes back at every try: its first one in the log, the rest only for debugging."""
        key = text, failed_mod.cause(err)
        _LOGGER.log(logging.DEBUG if key in self._logged else logging.ERROR, text, exc_info=err)
        self._logged.add(key)

    def _tell_alert(self) -> None:
        alert, was = self._alert, self._told
        self._announce_alert()
        self._told = self.lacks(), self.rain_now()
        self._update_or_tell(self.state, self._alert != alert or self._told != was)

    def _night_minute(self, now: dt.datetime) -> None:
        """The minute's step of the watch on our valves, their water's count, the tank and the night."""
        if err := self._watch(self._guard, self._read_meters):
            raise err                                   # no night goes on without them
        running = bool(self._spans) or any(self.inputs.on("valve", z.key) for z in self.settings.zones)
        before = self.state.tank
        state = S.tank_minute(self.state, self.settings, now, **self.inputs.tank(now), running=running)
        if before.ignored and not state.tank.ignored and state.tank.source is tank_mod.Source.LEVEL:
            self.log(Message("tank.ignored_over"))
        if any(told(state, self.settings) != told(self.state, self.settings)
               for told in (S.tank_failure, S.tank_ignored)):
            self.update(state)
            self.check_repairs()                        # its repair and the panel's line, with the alert
            state = self.state
        self._log_fallback(before, state, now)
        if self._beginning is None and (due := S.night_due(state, self.settings, now, self.tz, self.sun)):
            self.update(state)                          # a start missed (a restart inside the window): late
            self._start_night(due, now)
            return
        self._arm_window(now, state)
        n = state.night
        if n.night is None or n.phase in (night_mod.Phase.IDLE, night_mod.Phase.DONE):
            self.update(state)
            return
        snap = self._snapshot(state, now)
        if failed_mod.broke(state.failed, n.night) and n.window_end is not None and now >= n.window_end:
            step = night_mod.cut(n, clock.local(now, self.tz), night_mod.Stop.FAILED)     # its time ran out on an error
        else:
            step = night_mod.step(n, snap, self.settings, state.mode, water.flows(self.settings, state.learned))
        self.apply_night(*step, state)
        self._night_works()

    # ---- a night that fails (F-236) -------------------------------------------------------------

    def _night_failed(self, err: Exception, now: dt.datetime, *, step: bool = True) -> None:
        """An error in the minute's step, or in the night's timer between two: which night it stops. A pass that is over
        closes now, though the step that closes it failed. Else one step that fails is let pass: a valve of ours open
        stays open until the next minute's, watched and counted as `_watch` passed (else it has just closed it). At
        the second in a row the night can't go on: with a pass under way it ends, the valve closed; else its steps are
        tried until its window ends, so that the next night can begin. With no night under way it is the one due now,
        if any, that doesn't start. `step`: as in `_fails`."""
        n = self.state.night
        if n.watering and (at := night_mod.wake_at(n)) is not None and now >= at:
            self._close_unwatched()
        if night_mod.under_way(n):
            late = n.window_end is None or now >= n.window_end
            if self._fails(failed_mod.GO_ON, err, step) or late:
                self._told_failed(failed_mod.GO_ON, n.night, err)
                if n.watering or late:
                    self._end_failed(self.state.night, now)
            return
        try:
            due = S.night_due(self.state, self.settings, now, self.tz, self.sun)
            night = due and due.night
        except Exception:                               # noqa: BLE001 - no window can be worked out: no night starts
            night = now.astimezone(self.tz).date()
        if night is None:
            self._log_once("the minute's step failed; it is tried again", err)
        elif self._fails(failed_mod.START, err, step):
            self._told_failed(failed_mod.START, night, err)

    def _fails(self, kind: str, err: Exception, step: bool) -> bool:
        """A start or a step failed: logged, once for a cause. Whether it is the second in a row, which is told: one
        that works a minute later stops nothing. Only the minute's own steps count (`step`): the timers of a window's
        start and of a gap's or a pass's end come between two of them, with the next one seconds away."""
        self._log_once("the night didn't start; it is tried again every minute of its window"
                       if kind == failed_mod.START else "a step of the night failed; it is tried again", err)
        if not step:
            return False
        self._row = (kind, self._row[1] + 1 if self._row[0] == kind else 1)
        return self._row[1] > 1

    def _end_failed(self, n: night_mod.NightState, now: dt.datetime) -> None:
        try:
            self.apply_night(*night_mod.cut(n, clock.local(now, self.tz), night_mod.Stop.FAILED))
        except Exception as err:                        # noqa: BLE001 - the valve closes whatever else fails
            self._log_once("a night that failed couldn't be summed up", err)
            try:
                self.update(dataclasses.replace(self.state, night=dataclasses.replace(
                    n, phase=night_mod.Phase.DONE, stopped=night_mod.Stop.FAILED, watering=None,
                    ended=now)), now=True)
            except Exception as more:                   # noqa: BLE001 - it is kept: only the telling failed
                self._log_once("the end of a night that failed couldn't be told", more)
            self._close_unwatched()

    def _told_failed(self, kind: str, night: dt.date, err: Exception) -> None:
        """An error in telling it doesn't keep the valve from closing, nor the night from ending."""
        self._part("telling that a night failed", lambda: self._tell_failed(kind, night, err))

    def _tell_failed(self, kind: str, night: dt.date, err: Exception) -> None:
        """The Alert, the repair and the panel say it, once per cause. In Off no watering is owed: only the log."""
        if self.state.mode is Mode.OFF:
            return
        f = failed_mod.failure(kind, night, err)
        if not failed_mod.same(was := self.state.failed, f):
            self.update(dataclasses.replace(self.state, failed=f), now=True)
            self.check_repairs()
        elif night != (was.last or was.night) or not was.stuck:
            self.update(dataclasses.replace(self.state, failed=failed_mod.again(was, night)), now=True)

    def _night_works(self) -> None:
        """A night took a step: what stopped the nights may be over (`failed.over`), or this one goes on again."""
        self._row = ("", 0)
        if (f := self.state.failed) is None:
            return
        if failed_mod.over(f, self.state.night):
            self.update(dataclasses.replace(self.state, failed=None), now=True)
            self.check_repairs()
        elif f.stuck and night_mod.under_way(self.state.night):
            self.update(dataclasses.replace(self.state, failed=failed_mod.went_on(f)), now=True)

    @callback
    def tank_full(self) -> None:
        """The Tank full button (F-070). A level sensor it contradicts is ignored from now on, and that is told."""
        now, was = self._now(), self.state.tank.ignored
        read = self.inputs.tank(now)
        self.update(S.tank_full(self.state, self.settings, now, level=read["level"], fill_set=read["fill_set"]),
                    now=True)
        if self.state.tank.ignored and not was:
            self._tank_fallback = False
            self.log(Message("tank.ignored", {"read": messages.figure(self.state.tank.ignored.read_l)}))
        if self._on_started is None:                    # else the check waits for Home Assistant to start
            self.check_repairs()

    def night_goes_on(self, settings: Settings) -> bool:
        """Whether the night under way would go on with these settings: not when their window isn't open now."""
        return S.replanned_end(self.state, self.settings, settings, dt_util.now(self.tz), self.tz, self.sun) is not None

    @callback
    def replan_night(self, settings: Settings) -> None:
        """The settings saved now decide the rest of a night under way too (D-68)."""
        new = S.replan(self.state, self.settings, settings, dt_util.now(self.tz), self.tz, self.sun)
        if new is not self.state:
            self.log(Message("night.replanned"))
            self.update(new, now=True)

    def heed_tank_sensor(self) -> None:
        """The tank's settings were saved: a level sensor that was ignored is used again, if it is still set."""
        if self.state.tank.ignored:
            self.log(Message("tank.ignored_saved"))
            self.update(dataclasses.replace(self.state, tank=tank_mod.heed(self.state.tank)), now=True)
            self.check_repairs()

    def _log_fallback(self, before: tank_mod.Tank, state: S.State, now: dt.datetime) -> None:
        """The tank's fallback mode in the logbook: when it starts, and when a sensor counts the tank again, with
        what it says and the count until then (`before`). Off neither ends it nor starts it."""
        if not self._tank_fallback and S.in_fallback(state, self.settings):
            self._tank_fallback = True
            self.log(alerts.tank(state, self.settings, self.tz))
        elif self._tank_fallback and state.tank.silence.since is None:
            self._tank_fallback = False
            was, is_now = (messages.figure(tank_mod.level_l(t, now, self.settings.tank)) for t in (before, state.tank))
            self.log(Message("tank.fallback_over", {"now": is_now, "was": was,
                                                    "estimated": messages.about(True, float(was))}))

    def _snapshot(self, state: S.State, now: dt.datetime) -> night_mod.Snapshot:
        """What the night looks at now. A run is booked LAST_RUN_WAIT_S after its valve closes: until then the tank
        is read without it, and one that isn't the night's own pass keeps the night waiting (F-213)."""
        snap = self.inputs.snapshot(clock.local(now, self.tz), S.night_water(state, self.settings, now))
        flows = water.flows(self.settings, state.learned)
        drawn = sum(water.litres(m, flows.get(z)) or 0.0 for z, m in (
            (z, run.minutes) for (z, _), run in self._unbooked.items()))
        read = self._ours_read().items()
        gone = guard_mod.orphans(state.ours, {z.key for z in self.settings.zones}, now=now,
                                 open_valves=frozenset(v for v, s in read if s == STATE_ON),
                                 closed_valves=frozenset(v for v, s in read if s == STATE_OFF))
        return dataclasses.replace(snap, tank_available_l=max(snap.tank_available_l - drawn, 0.0),
                                   open_valves=snap.open_valves | gone,
                                   unbooked=any(not run.tonights for run in self._unbooked.values()))

    @callback
    def _weekly(self, now: dt.datetime) -> None:
        """The weekly reminder (D-62): at the day and time set, when a warning isn't dismissed, one notification
        to the notify action points to the panel. Started at the first minute, so nothing goes out at once."""
        if self._on_started is not None:
            return                                      # Home Assistant still starting: the warnings aren't known yet
        now = now.astimezone(self.tz)
        if self.state.weekly_last is None:
            self.update(dataclasses.replace(self.state, weekly_last=now))
            return
        n = self.settings.notices
        if not warn_mod.due(now, n.weekly_day, n.weekly_at, self.state.weekly_last):
            return
        self.update(dataclasses.replace(self.state, weekly_last=now), now=True)       # this week's slot: used
        if self._active:
            self._spawn(notifier.async_remind(self, len(self._active)))

    @callback
    def _recap(self, now: dt.datetime) -> None:
        """The month's summary (F-234): the counts turn with the billing month, and at its moment the event goes
        on the bus, then to the logbook. The moment is used up whatever the setting, as soon as the event is out: one
        that fails before is logged once and tried again every minute. Neither failure stops the minute."""
        if self._on_started is not None:
            return                                      # Home Assistant still starting: nobody listens yet
        now, day = now.astimezone(self.tz), self.settings.budget.reading_day
        t = recap_mod.money_gone(recap_mod.turn(self.state.recap, now.date(), day), self.state.gone, now)
        self._count(t)
        if (which := recap_mod.due(t, now, day)) is None:
            return
        e = None
        if recap_mod.wanted(which, self.settings.notices.summary, t, day):
            try:
                if e := self._recap_event(which, t, now):
                    self._announce([e])
            except Exception:
                if not self._recap_failed:
                    _LOGGER.exception("the month's summary failed; it is tried again every minute")
                self._recap_failed = True
                return
        self._recap_failed = False
        self._recap_odd.clear()
        self.update(dataclasses.replace(self.state, recap=recap_mod.used(t, which)), now=True)
        if e:
            try:
                self.log(e.message)
            except Exception:
                _LOGGER.exception("the month's summary went out, but not to the logbook")

    def _recap_event(self, which: str, t: recap_mod.Tallies, now: dt.datetime) -> events_mod.Event | None:
        """The summary; None in Off with nothing to say."""
        st = self.state
        r = recap_mod.build(self.settings, which, t, now.date(), runs=st.runs, closed=st.closed,
                            metered_m3=S.metered_m3(st), care=st.care)
        if r.empty and st.mode is Mode.OFF:
            return None
        if odd := [k for k in recap_mod.unnamed(r.tally) if k not in self._recap_odd]:
            self._recap_odd.update(odd)
            _LOGGER.warning("the month's summary has no name for: %s", ", ".join(odd))
        return recap_mod.event(r, S.zone_names(st, self.settings))

    def _every_day(self, key: str, at: dt.time, action: Callable) -> None:
        """`action` once a day at `at` by the wall clock, at core/clock.py's instant: a time the clock skips
        comes at the first minute that exists, a repeated one once (HA's time triggers skip the first and
        fire twice for the second)."""
        job = HassJob(action)

        @callback
        def fire(when: dt.datetime) -> None:
            if key not in self._daily:                       # stopped meanwhile
                return
            self._daily[key] = async_track_point_in_utc_time(self.hass, fire, clock.next_at(when, at, self.tz))
            self.hass.async_run_hass_job(job, when)

        self._daily[key] = async_track_point_in_utc_time(self.hass, fire, clock.next_at(dt_util.utcnow(), at, self.tz))

    @callback
    def _new_day(self, now: dt.datetime) -> None:
        self._watched(self._read_meters)
        self._keep_meters()
        self.update(S.new_day(self.state, self.settings, now.astimezone(self.tz).date()), now=True)
        self._meters = self.state.meters               # the billing month may have turned
        self.check_repairs()                           # 'extreme' turned on or off today (F-066)

    def _arm_window(self, now: dt.datetime, state: S.State | None = None) -> None:
        """A timer at the next window's start when it comes within the minute (F-220): the night begins at
        its instant, as 2026.12.0's 00:05 did, and its first step comes at the next minute's step."""
        w = S.next_night(now, self.settings, self.tz, self.sun, state or self.state)
        if w.start is None or not now < w.start <= now + dt.timedelta(seconds=61) or w.start == self._open_at:
            return
        if self._open_unsub:
            self._open_unsub()
        self._open_at = w.start
        self._open_unsub = async_track_point_in_utc_time(self.hass, self._window_opens, w.start)

    @callback
    def _window_opens(self, now: dt.datetime) -> None:
        self._open_unsub = self._open_at = None
        try:
            if self._beginning is None and (due := S.night_due(self.state, self.settings, now, self.tz, self.sun)):
                self._start_night(due, now, step=False)
        except Exception as err:                        # noqa: BLE001 - the minute's step tries again
            self._night_failed(err, now, step=False)

    def _start_night(self, due: night_mod.NightWindow, now: dt.datetime, *, step: bool = True) -> None:
        if due.taken:
            self.log(Message("night.taken", {"why": Message("panel.day.taken")}))
            self.update(S.take(self.state, due.night), now=True)
            self._spawn(self.async_refresh_plan())
            return
        if self._waits_since is not None and due.end is not None and now + dt.timedelta(minutes=1) < due.end:
            return                                      # the minute's step begins it once it is settled (_settle)
        self._beginning = due.night
        self.hass.async_create_task(self._begin(due, clock.local(now, self.tz), step=step), eager_start=False)

    async def _begin(self, due: night_mod.NightWindow, now: dt.datetime, *, step: bool = True) -> None:
        """The night begins (F-220: at its window's start, or at the first minute step inside the window
        after a restart): tonight's verdicts, in the logbook. In Off they are shown and nothing is owed."""
        outlook = S.Outlook()
        try:
            self._probes_step(dt_util.utcnow())
            outlook = await self.async_outlook(due.start or now, now)
            if self._stopped:                   # unloaded meanwhile: the next runtime begins it
                return
            self._open_night(due, outlook)
        except Exception as err:                       # noqa: BLE001 - told, and tried again every minute
            last = due.end is not None and now + dt.timedelta(minutes=1) >= due.end     # no other try comes
            if self._fails(failed_mod.START, err, step) or last:
                self._told_failed(failed_mod.START, due.night, err)
            return
        finally:
            self._beginning = None
        self._row = ("", 0)
        self.check_repairs()                           # the absolute maximum reached tonight (D-58)

    def _open_night(self, due: night_mod.NightWindow, outlook: S.Outlook) -> None:
        new = S.begin_night(self.state, self.settings, due.night, due.end, outlook, window=due, tz=self.tz)
        for z in self.settings.zones:
            if z.key in new.night.reasons:
                self.log(messages.Message("verdict", {"zone": z.name, "why": new.night.reasons[z.key]}))
        self.update(new, now=True)

    def cut(self) -> None:
        """Cut: nothing more is owed tonight. Inside the window with the night not begun yet, as while it waits for the
        sensors (D-91), it begins to be cut, so that it doesn't open a valve minutes after."""
        now = self._now()
        due = S.night_due(self.state, self.settings, now, self.tz, self.sun)
        if due is not None and not due.taken:
            self._open_night(due, S.Outlook())
        self.apply_night(*night_mod.cut(self.state.night, now))

    def home(self) -> Site:
        """Home Assistant's own location: each site value left out of the settings (F-222)."""
        return home_site(self.hass)

    def window(self, night: dt.date) -> night_mod.NightWindow:
        return night_mod.window(night, self.settings.window, self.tz, self.sun)

    def shown_window(self, now: dt.datetime | None = None) -> night_mod.NightWindow:
        """The window of the night under way, else of the next night (F-220's sensors)."""
        n = self.state.night
        if n.night is not None and n.phase not in (night_mod.Phase.IDLE, night_mod.Phase.DONE):
            return self.window(n.night)
        return S.next_night(now or dt_util.now(self.tz), self.settings, self.tz, self.sun, self.state)

    async def async_refresh_plan(self) -> None:
        """The next night as it looks now, on the summary until it begins. Not
        while a night is under way: that night's own state is what shows."""
        if self._stopped or self.state.night.phase not in (night_mod.Phase.IDLE, night_mod.Phase.DONE):
            return
        try:
            now = self._now()
            window = S.next_night(now, self.settings, self.tz, self.sun, self.state)
            self._probes_step(dt_util.utcnow())
            outlook = await self.async_outlook(window.start or now, now)
            plan = S.plan(self.state, self.settings, now, window, outlook, tz=self.tz)
        except Exception as err:                             # noqa: BLE001 - a missing plan must not stop the rest
            self._log_once("tonight's plan failed; it is tried again next hour", err)
            self.plan_failed = True
            async_dispatcher_send(self.hass, self.signal)
            return
        if self._stopped:                       # the entry unloaded while the forecast was read
            return
        self.plan_failed = False
        self.update(dataclasses.replace(self.state, plan=plan))

    async def async_refresh_force(self) -> None:
        """The four force buttons' figures (F-233): what each would water if pressed now, "now" from now and
        "tonight" at the next night's window, by the same plan a night makes. Kept current with the plan."""
        if self._stopped:
            return
        if self._force_done is not None:        # one at a time; the one running goes again, and this waits for it
            self._force_again = True
            await asyncio.shield(self._force_done)
            return
        self._force_done = self.hass.loop.create_future()
        try:
            while True:
                self._force_again = False
                try:
                    self._force_dryness = self._dryness_now()
                    plans = await self.async_force_plans(force_mod.asked(self.state))
                except Exception as err:                     # noqa: BLE001 - the figures must not stop the rest
                    self._log_once("the force figures failed; they are tried again next hour", err)
                else:
                    if self._stopped:           # the entry unloaded meanwhile: its entities are gone
                        return
                    self.force_plans = plans
                    async_dispatcher_send(self.hass, self.signal)
                if not self._force_again or self._stopped:
                    return
        finally:
            self._force_done.set_result(None)
            self._force_done = None

    @callback
    def _need_due(self, _now: dt.datetime) -> None:
        self._spawn(self.async_refresh_need())

    async def async_refresh_need(self) -> None:
        """Budget versus need (F-228), worked out in an executor thread: after a night, a while after a start
        (a settings change reloads), after a change of mode or care or a pause, and at midday. Not while a night is
        under way: its end asks again. One at a time; one asked for meanwhile runs after it."""
        if self._need_running:
            self._need_again = True
            return
        self._need_running = True
        try:
            while not self._stopped:
                self._need_again = False
                if self.state.night.phase not in (night_mod.Phase.IDLE, night_mod.Phase.DONE):
                    return
                try:
                    ask = await self._need_ask()
                    until = (began := time.monotonic()) + NEED_DEADLINE_S

                    def stop() -> bool:
                        time.sleep(NEED_YIELD_S)                # in the thread; 0 would starve the loop
                        return self._stopped or time.monotonic() > until
                    got = await self.hass.async_add_executor_job(
                        need_mod.work_out, ask, stop,
                        lambda: time.monotonic() < began + NEED_LIMITS_S)
                except sim.Stopped:
                    if not self._stopped:
                        _LOGGER.warning("budget versus need took over %d s and was given up; it is tried again after "
                                        "the next night", NEED_DEADLINE_S)
                    return
                except Exception as err:                     # noqa: BLE001 - the figures must not stop the rest
                    self._log_once("budget versus need failed; it is tried again after the next night", err)
                    return
                if self._stopped:
                    return
                self._need_found(got)
                if not self._need_again:
                    return
        finally:
            self._need_running = False

    def _need_found(self, got: need_mod.Need) -> None:
        self.need = got
        if got.projected is not None:                           # the month's summary gives the last one (F-234)
            self._count(self.state.recap.change(got.month, pct=got.projected.pct, paper=got.paper))
        said = need_mod.statement(self.settings, got)
        if said is not None and self.state.need_said != got.month and self.state.mode is not Mode.OFF:   # once a month
            self.update(dataclasses.replace(self.state, need_said=got.month), now=True)
            why = need_mod.hint(self.settings, got)
            self.log(Message("need.said", {"statement": said, "hint": why}) if why else said)
        if self._on_started is None:
            self.check_repairs()
        async_dispatcher_send(self.hass, self.signal)

    async def _need_ask(self) -> need_mod.Ask:
        """All a run reads, gathered here: the recorder's hours since the month's record, the forecast, the sun."""
        now, state = dt_util.now(self.tz), self.state
        day = self.settings.budget.reading_day
        hours, minute = None, None
        if rain.source(self.entities) is rain.Source.GAUGE:      # only a gauge keeps the past rain (C-9)
            first = need_mod.first_hour(state, now, day)
            last = clock.hour(now) - dt.timedelta(hours=1)
            rows = await self._hours(first, last) if first <= last else []
            gusts, winds = await history.extremes(self.hass, self.entities, first, last) if rows else ({}, {})
            hours, minute = tuple(rows), sim.minutes_from_hours(rows, gusts, winds)
        opened = need_mod.opened(state, now.date(), day)
        table = sun.days(self.hass, opened.day - dt.timedelta(days=4), now.date() + dt.timedelta(days=35))
        table |= {d: sun.day(self.hass, d) for n in need_mod.nights_read(self.settings, now.date())
                  for d in (n - dt.timedelta(days=1), n, n + dt.timedelta(days=1), n + dt.timedelta(days=2))}
        return need_mod.Ask(
            self.settings, state, now, self.tz, lambda d: table.get(d, night_mod.Sun()), hours=hours,
            **({"minute": minute} if minute else {}), forecast=tuple(await self.inputs.forecast_rows() or ()),
            raining_set=bool(self.entities.get("raining")))

    def _dryness_now(self) -> dict[str, float]:
        """Each zone's dryness as a press now would use it, the probes read now."""
        return S.used_all(self._probes_read(dt_util.utcnow())[0], self.settings)

    @callback
    def _follow_dryness(self) -> None:
        """Every minute: the force figures are worked out again if the dryness they were reckoned from moved.
        Compared, not listened for: a probe's value is its last hour's median, so it also moves as readings
        age, its battery goes low or it falls silent, and the balance moves at a watering by hand."""
        if self._force_dryness is None:
            return
        if _moved(self._force_dryness, self._dryness_now()):
            self._spawn(self.async_refresh_force())

    async def async_force_plans(self, asked: dict[str, tuple[force_mod.Force, force_mod.When]]
                                ) -> dict[str, S.Plan]:
        """What each force asked for would water, if pressed now; nothing is pressed, and nothing stored. The
        probes are read as the press itself reads them."""
        now = self._now()
        windows = {when: S.now_window(self.state, self.settings, now, self.tz, self.sun)
                   if when is force_mod.When.NOW else S.next_night(now, self.settings, self.tz, self.sun, self.state)
                   for when in {w for _, w in asked.values()}}
        outlooks = {k: await self.async_outlook(w.start or now, now) for k, w in windows.items()}
        state = self._probes_read(dt_util.utcnow())[0]
        return {key: S.plan(state, self.settings, now, windows[when], outlooks[when], tz=self.tz, force=force)
                for key, (force, when) in asked.items()}

    async def async_preview(self, settings: Settings) -> tuple[S.Plan, S.Plan]:
        """The next night not begun as it looks now, and with `settings` saved instead (F-232): a save drops the
        'tonight' mark. By the planner that decides the night; nothing is stored."""
        now, read_at = dt_util.now(self.tz), dt_util.utcnow()

        async def plan(state: S.State, by: Settings) -> S.Plan:
            window = S.next_night(now, by, self.tz, self.sun, state)
            return S.plan(state, by, now, window, await self.async_outlook(window.start or now, now, by), tz=self.tz)
        changed = S.without_removed_zones(self._probes_read(read_at, settings=settings)[0], settings)
        return await plan(self._probes_read(read_at)[0], self.settings), await plan(force_mod.cancel(changed), settings)

    def force_refused(self, when: force_mod.When) -> str | None:
        """Why a press is refused now, or None; a night being begun counts as under way."""
        return force_mod.refused(self.state, when) or (
            "night_under_way" if when is force_mod.When.NOW and self._beginning is not None else None)

    async def async_force_figures(self, kind: force_mod.Kind, when: force_mod.When,
                                  amount_mm: float | None = None) -> dict:
        """What `async_force` with the same arguments would water and cost, pressed now. Nothing is pressed."""
        plan = (await self.async_force_plans({"it": (_force(kind, amount_mm), when)}))["it"]
        return {"kind": kind.value, "when": when.value, "amount_mm": amount_mm,
                "refused": self.force_refused(when)} | report.force_rows(self.settings, plan)

    async def async_force(self, kind: force_mod.Kind, when: force_mod.When, amount_mm: float | None = None) -> None:
        """A force press (F-233), from a button or the action. Refused in Off, and 'now' while a night is under
        way (or being begun). 'Now' begins a forced night at once: its first step comes at the next minute's.
        'Tonight' marks the next night not begun; a later press replaces it."""
        force = _force(kind, amount_mm)
        if why := self.force_refused(when):
            raise ServiceValidationError(translation_domain=const.DOMAIN, translation_key=f"force_{why}")
        now = self._now()
        said = force_mod.label(force)
        if when is force_mod.When.TONIGHT:
            w = S.next_night(now, self.settings, self.tz, self.sun, self.state)
            self.update(force_mod.press_tonight(self.state, force, w.night), now=True)
            self.log(Message("force.pressed_tonight", {"force": said, "night": messages.date(w.night)}))
        else:
            w = S.now_window(self.state, self.settings, now, self.tz, self.sun)
            self._probes_step(dt_util.utcnow())
            outlook = await self.async_outlook(now, now)
            if self._stopped:                                # unloaded meanwhile: said, not silently dropped
                raise ServiceValidationError(translation_domain=const.DOMAIN, translation_key="sim_no_entry",
                                             translation_placeholders={"entry": self.entry_id})
            if why := self.force_refused(when):             # the regular night may have begun meanwhile
                raise ServiceValidationError(translation_domain=const.DOMAIN, translation_key=f"force_{why}")
            new = S.begin_forced(self.state, self.settings, w, outlook, force, tz=self.tz)
            self.log(Message("force.pressed_now", {"force": said}))
            for z in self.settings.zones:
                if z.key in new.night.reasons:
                    self.log(messages.Message("verdict", {"zone": z.name, "why": new.night.reasons[z.key]}))
            self.update(new, now=True)
        await self.async_refresh_plan()
        await self.async_refresh_force()

    async def async_cancel_force(self) -> None:
        """'Tonight' cancelled, before its night begins (a forced night under way is cut like any night)."""
        if self.drop_force("cancelled", Message("force.cancelled")):
            await self.async_refresh_plan()
            await self.async_refresh_force()

    def drop_force(self, why: str, said: Message) -> bool:
        """The 'tonight' mark goes, if there is one: stored at once, and told."""
        if (f := self.state.forced) is None:
            return False
        self.update(force_mod.cancel(self.state), now=True)
        self._force_cancelled(f, why, said)
        return True

    def _force_cancelled(self, f: force_mod.Force, why: str, msg: Message) -> None:
        """A 'tonight' mark gone before its night: never silent, the logbook and the event."""
        self.log(msg)
        self._announce([events_mod.Event("force_cancelled", {
            "night": f.night.isoformat() if f.night else None, "kind": f.kind.value, "amount_mm": f.amount_mm,
            "reason": why} | ({"mode": f.mode.value} if f.mode else {}), msg)])   # the mode it was for

    async def async_outlook(self, start: dt.datetime, now: dt.datetime, settings: Settings | None = None) -> S.Outlook:
        """The forecast's 48 h from the night's `start`, and the soil as it is `now` (its age counts
        from now, not from a night that hasn't begun), for the settings in use or for `settings`."""
        trial, settings = settings is not None, settings or self.settings
        soil = {z.key: self.inputs.number("soil", z.key, now=now) for z in settings.zones}
        src = rain.source(self.entities)
        ahead = await self.inputs.rain_ahead(start)
        failed = self.inputs.forecast_failed
        night = start.astimezone(dt_util.get_default_time_zone()).date()
        days = await self.inputs.daily_forecast() if settings.budget.spread is Spread.EXPECTED else []
        evap = limit.make_ahead(night, settings.site.latitude, days, self.inputs.et0_days(),
                                S.station_record(self.state, night))
        if not trial:
            self.ahead = evap, night
        return S.Outlook(forecast_rain_mm=ahead, soil=soil, rain_source=src, forecast_failed=failed, ahead=evap,
                         rain_record_short=src is rain.Source.FORECAST and S.forecast_record_short(self.state, now))

    # ---- valve runs -----------------------------------------------------------------------------

    @callback
    def _valve_changed(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        before = self.state                             # before the guard lets go of one it sees closed
        self._watched(self._guard)                      # a valve of ours reading on or off
        zone = next(k for k, z in self.entities["zones"].items() if z.get("valve") == event.data["entity_id"])
        if new is not None and new.state == STATE_ON and (old is None or old.state != STATE_ON):
            if self._watched(self._read_meters):        # else its opening isn't known, and it is booked unmeasured
                self._spans = meter_mod.opened(self._spans, zone, new.last_changed, self._meters)
        if old is None or old.state != STATE_ON or new is not None and new.state == STATE_ON:
            return
        opened = old.last_changed
        if new is None:                                 # its entity is gone: nothing says when the run ended
            self._spans.pop((zone, opened), None)
            return
        self._spans = meter_mod.closed(self._spans, zone, opened)
        elapsed = (new.last_changed - old.last_changed).total_seconds() / 60
        end = clock.local(new.last_changed, self.tz)
        # ours: a valve we opened (core/guard.py), even once its night has let go of the pass (stopped, cut, the
        # valve opened late). Anything else is someone else's, and not ours to pay for (D-66)
        ours = guard_mod.is_ours(before.ours, before.late, event.data["entity_id"], zone)
        # the pass the night is tending counts itself; any other run is told to the night as it is booked
        w = None if before.night.dry_run else before.night.watering
        tonights = ours and w is not None and guard_mod.is_ours(
            {z: o for z, o in before.ours.items() if z == w.zone}, {}, event.data["entity_id"], zone)

        @callback
        def book(_now=None) -> None:
            self._unbooked.pop((zone, opened), None)
            read = self._watched(self._read_meters)     # a run is booked whether they read or not
            span = self._spans.pop((zone, opened), None)
            minutes = night_mod.run_minutes(self.inputs.number("last_run_minutes", zone), elapsed)
            if minutes <= 0:
                return
            by = meter_mod.measures(self.settings, self._meters, zone)
            measured = None if by is None or not read else meter_mod.used(span, self._meters, by)
            start = end - dt.timedelta(minutes=minutes)
            night = S.booked_to(before, opened, start, self.settings, self.tz, self.sun) if ours \
                else S.watering_night(start, self.settings, self.tz, self.sun)
            self._keep_meters()
            if tonights:
                self.update(S.book(self.state, self.settings, zone, end, minutes, "auto", night=night,
                                   measured=measured), now=True)
            else:
                state, said = (S.book_late if ours else S.book_outside)(
                    self.state, self.settings, zone, end, minutes, night=night, measured=measured)
                for a in said:
                    self.log(a.message)
                self.update(state, now=True)
            if measured is not None:                    # its flow changed, or its meter is silent (D-63)
                self.check_repairs()

        self._unbooked[zone, opened] = Unbooked(tonights, elapsed, book, async_call_later(
            self.hass, LAST_RUN_WAIT_S, book))

    @callback
    def _meter_reported(self, _event: Event[EventStateChangedData]) -> None:
        self._watched(self._read_meters)

    def _read_meters(self) -> None:
        """The water meters as they read now (F-214): as each reports, every minute, and as a valve moves."""
        self._meters = meter_mod.read_all(self._meters, dt_util.utcnow(), self.inputs.meters())

    def _keep_meters(self) -> None:
        """The counters into the state: hourly and at each booking, day and stop. They move whenever the house
        draws water, and the state is written whole each time it changes."""
        if self._meters != self.state.meters:
            self.update(dataclasses.replace(self.state, meters=self._meters))

    # ---- what the entities show -------------------------------------------------------------------

    def money(self) -> budget.Money:
        return S.money(self.state, self.settings, dt_util.now(self.tz).date())

    def text(self, msg: Any) -> str:
        return messages.render(msg, self.table)

    def alert(self) -> str | None:
        """The one alert, by priority (core/alerts.py), in HA's language, or None."""
        return self.text(msg) if (msg := self.alert_message()) else None

    def alert_message(self) -> Message | None:
        """The one alert, by priority (core/alerts.py), as a message."""
        friendly = named(self.hass, {e for _, _, e in input_table.chosen(self.entities)})
        return alerts.current(self.state, self.settings, self.inputs.number("device_limit"), self._block_max_pending,
                              alerts.names(self.entities, friendly), self.tz,
                              fields.refusal(self.unusable) if fields.bears_on_watering(self.unusable) else None)

    # ---- an install made before the run maximum (D-42, Q-95) ------------------------------------

    def _watch_block_max(self) -> None:
        """Give an install made before the run maximum its value once: the controller's limit less a
        minute when it can be read. At start-up the controller's entities often aren't there yet, so
        wait for its limit to report, up to BLOCK_MAX_WAIT_S; then the default. Meanwhile the limit can't
        give a valid maximum (it would have settled at once), so a night uses the default, and the alert
        about the controller's limit stays off."""
        self._block_max_pending = not self._settle_block_max(final=not self.entities.get("device_limit"))
        if not self._block_max_pending:
            return
        self._unsub += [
            async_track_state_change_event(self.hass, [self.entities["device_limit"]], self._block_max_reported),
            async_call_later(self.hass, BLOCK_MAX_WAIT_S, self._block_max_waited),
        ]

    @callback
    def _block_max_reported(self, _event: Event[EventStateChangedData]) -> None:
        self._settle_block_max()

    @callback
    def _block_max_waited(self, _now: dt.datetime) -> None:
        self._settle_block_max(final=True)

    @callback
    def _settle_block_max(self, final: bool = False) -> bool:
        entry = self.hass.config_entries.async_get_entry(self.entry_id)
        if entry.minor_version >= const.ENTRY_MINOR_VERSION or self.unusable:
            return True
        settings = dict(entry.options["settings"])
        waits = dict(settings.get("waits") or {})
        if block_max_pending(entry.minor_version, const.ENTRY_MINOR_VERSION, waits):   # else the owner set it
            limit = self.inputs.number("device_limit")
            if (value := block_max_to_store(limit, self.settings.waits.run_min, final)) is None:
                return False
            waits["block_max_min"] = value
            _LOGGER.info("run maximum set to %g min (controller limit %s)", waits["block_max_min"], limit)
        settings["waits"] = waits
        self.hass.config_entries.async_update_entry(entry, options={**entry.options, "settings": settings},
                                                    minor_version=const.ENTRY_MINOR_VERSION)
        self.settings = self.inputs.settings = Settings.from_dict(fields.resolve(settings, self.home()))
        self._block_max_pending = False
        self._spawn(self.async_refresh_plan())
        return True


class Unbooked(NamedTuple):
    """A run whose valve has closed, booked LAST_RUN_WAIT_S later, or as the entry unloads."""

    tonights: bool                      # the pass of the night under way, which counts it itself
    minutes: float                      # as the valve reported it
    book: Callable[[], None]
    cancel: Callable[[], None]


def _force(kind: force_mod.Kind, amount_mm: float | None) -> force_mod.Force:
    """What is asked for; an amount without Force full, or not above 0, is refused in words."""
    try:
        return force_mod.Force(kind, amount_mm)
    except ValueError as err:
        raise ServiceValidationError(translation_domain=const.DOMAIN, translation_key="force_amount") from err


DRYNESS_STEP_MM = 0.1     # the force figures are worked out again once a zone's dryness moved this much


def _moved(was: dict[str, float], now: dict[str, float]) -> bool:
    """Whether the dryness moved enough to work the force figures out again: a probe's median wanders by
    hundredths as its readings age, which would ask for the forecast every minute. The tolerance keeps a move
    of exactly a tenth (0.7 to 0.8 is 0.0999...) a move. A refresh that fails keeps the dryness it was asked
    for, so a failing forecast is not asked again every minute: the next hour's refresh tries again."""
    return was.keys() != now.keys() or any(abs(now[z] - was[z]) >= DRYNESS_STEP_MM - 1e-9 for z in now)

