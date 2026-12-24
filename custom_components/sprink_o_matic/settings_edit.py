"""Editing the settings and the inputs: what is accepted, and what is stored (F-226, D-45).

One implementation for every way in: a `Draft` is a copy of an entry's settings and inputs (or of a new entry's),
changed one part at a time (a group, a zone, its inputs), each part checked before it is taken. Configure
(`config_flow.py`) shows it as forms. The checks of a value alone and across settings are the core's
(`core/fields.py`); here are the ones that need Home Assistant (its sun, its states and its actions) or both
the settings and the inputs.

A `Problem`'s path is the setting's; an input's is `entities.<key>`, a zone's `entities.zones.<zone>.<key>`;
empty: about the whole.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from . import const, sun
from .core import codec, coverage, input_table, rain
from .core import fields as F
from .core import force as force_mod
from .core import meter as meter_mod
from .core import night as night_mod
from .core.messages import Join, Message, Name
from .core.model import Settings, Site, block_max_pending
from .probes import is_rain
from .probes import kind as probe_kind

_LOGGER = logging.getLogger(__name__)

NOTIFY = ("notify_action", "notify_data")   # the safety message's, given with the inputs (D-51)
NOTIFY_DOMAINS = ("notify", "script")       # the safety message goes to a notify action or a script (C-86)


def home_site(hass: HomeAssistant) -> Site:
    """Home Assistant's own location: the site's default (F-222)."""
    return Site(float(hass.config.latitude), float(hass.config.longitude), float(hass.config.elevation or 0))


def _input_problem(code: str, key: str = "", zone: str | None = None) -> F.Problem:
    """An input refused, or (no key) the inputs together: the code says it all."""
    return F.Problem(".".join(("entities", *(("zones", zone) if zone else ()), key)) if key else "", code)


def _zone_unit_problems(hass: HomeAssistant, key: str, typed: dict) -> list[F.Problem]:
    """A zone's inputs in a unit it can't read: a soil probe must report % (or be a moisture sensor), or be a water
    balance in mm, not a rain total. One not there yet is let through (it is checked each time it is read)."""
    for e in typed.get("probes") or ():
        if (st := hass.states.get(e)) is not None and probe_kind(st.attributes) is None:
            return [_input_problem("probe_rain" if is_rain(st.attributes) else "probe_unit", "probes", key)]
    if (e := typed.get("run_time")) and (st := hass.states.get(e)) is not None \
            and st.attributes.get("unit_of_measurement") not in const.RUN_TIME_UNITS:
        return [_input_problem("run_time_unit", "run_time", key)]              # C-80: minutes, or no unit
    return []


def _entity_problems(typed: dict[str, Any], zone: str | None = None) -> list[F.Problem]:
    """What the inputs' table refuses, of every input that isn't a zone's or of all of a zone's: a required one
    missing, an entity of a kind it doesn't take, one where it takes several (or the other way), an unknown key."""
    table = {i.key: i for i in (input_table.GLOBAL if zone is None else input_table.ZONE)}
    out = [_input_problem("bad_value", key, zone) for key in typed if key not in table and key not in NOTIFY]
    for key, spec in table.items():
        value = typed.get(key)
        if value in (None, "", []):
            out += [_input_problem("required", key, zone)] if spec.required else []
        elif not isinstance(value, list if spec.multiple else str) or not all(
                isinstance(e, str) and valid_entity_id(e) and e.partition(".")[0] in spec.domains
                for e in (value if spec.multiple else [value])):
            out.append(_input_problem("bad_value", key, zone))
    return out


def _given(typed: dict[str, Any]) -> dict[str, Any]:
    """The inputs that are set, as they are stored: an empty one is left out."""
    return {k: v for k, v in typed.items() if v not in (None, "", [])}


def _is_action(hass, action: str) -> bool:
    domain, _, service = action.partition(".")
    return bool(service) and hass.services.has_service(domain, service)


def window_year(hass: HomeAssistant, data: dict) -> night_mod.Year | None:
    """The window over the coming year at Home Assistant's location (F-220); None if the settings don't load."""
    try:
        settings = Settings.from_dict(F.resolve(data, home_site(hass)))
    except (KeyError, TypeError, ValueError):
        return None
    tz = dt_util.get_time_zone(hass.config.time_zone)
    return night_mod.year(settings.window, tz, sun.table(hass), dt_util.now(tz).date(),
                          settings.waits.run_min)


def window_problems(hass: HomeAssistant, data: dict) -> list[F.Problem]:
    """What the window form refuses over the year (F-220, Q-25): a window empty every night, or one that
    runs into the next night on any night."""
    y = window_year(hass, data)
    if y is None:
        return []
    out = []
    if y.empty == y.nights:
        out.append(F.Problem("window.end.at", "window_empty_all_year"))
    if y.into_next:
        out.append(F.Problem("window.end.at", "window_into_next_night"))
    return out


def coverage_short(hass: HomeAssistant, data: dict) -> coverage.Coverage | None:
    """F-227 (D-61): the coverage when the window or the tank can't deliver what the zones need on an average day
    of the hottest month; None when they can, or it can't be told (the settings don't load, no zone has a flow
    estimate, no window that night)."""
    try:
        settings = Settings.from_dict(F.resolve(data, home_site(hass)))
    except (KeyError, TypeError, ValueError):
        return None
    c = sun.coverage(hass, settings)
    return c if c is not None and c.causes else None


def coverage_warning(hass: HomeAssistant, data: dict) -> list[Message]:
    """Coverage that falls short in words; empty when it doesn't."""
    return coverage.says(c) if (c := coverage_short(hass, data)) is not None else []


def window_says(hass: HomeAssistant, data: dict) -> list[Message]:
    """On how many nights of the coming year the window is empty or too short; nothing if it can't be told."""
    y = window_year(hass, data)
    if y is None:
        return []
    out = [Message("settings.window.short", {"empty": y.empty, "short": y.short}) if y.empty or y.short
           else Message("settings.window.enough")]
    if y.long:                                   # start = end gives a whole day (C4): say so
        out.append(Message("settings.window.long", {"long": y.long}))
    return out


def _unloadable(hass: HomeAssistant, data: dict) -> list[F.Problem]:
    """The last guard before anything is stored: settings the model can't load though no check refuses them. That is a
    check missing in `F.read`, which the log tells."""
    try:
        Settings.from_dict(F.resolve(data, home_site(hass)))
    except (KeyError, TypeError, ValueError):
        _LOGGER.exception("These settings don't load, and no check says why")
        return [F.Problem("", "invalid_settings")]
    return []


def _same_ids(data: dict) -> list[F.Problem]:
    """Two zone names that make the same entity id part ("Back yard" and "back-yard"): refused like one name twice."""
    seen: set[str] = set()
    out = []
    for z in data.get("zones") or []:
        part = slugify(str(z.get("name") or ""))
        if part and part in seen:
            out.append(F.Problem(f"zones.{z.get('key')}.name", "duplicate_name", Message("problem.same_ids")))
        seen.add(part)
    return out


def tank_count_problems(settings: dict, entities: dict) -> list[F.Problem]:
    """F-227: a tank is counted by a level sensor, a fill flow sensor or a fixed fill rate, at least one. Asked
    where both the settings and the inputs are known: the inputs step, and Save."""
    if ((settings.get("supply") or {}).get("type") or "unlimited") != "tank":
        return []
    if (settings.get("tank") or {}).get("fill_lpm") or entities.get("tank_level") or entities.get("tank_fill") \
            or settings.get("supply_meter") == "mains" and entities.get("supply_flow"):
        return []
    return [F.Problem("supply.type", "tank_needs_a_count")]


def meter_place_problems(settings: dict, entities: dict) -> list[F.Problem]:
    """F-214: with a tank, a supply meter's place says whether it sees each zone's runs or the tank's refills.
    Asked where `tank_count_problems` is."""
    if ((settings.get("supply") or {}).get("type") or "unlimited") != "tank" or settings.get("supply_meter") \
            or not (entities.get("supply_total") or entities.get("supply_flow")):
        return []
    return [F.Problem("supply_meter", "meter_needs_a_place")]


def meter_estimate_problems(settings: dict, entities: dict) -> list[F.Problem]:
    """F-214: a zone with a meter, its own or the supply's, needs its estimate: what tells a wrong meter. Asked
    where `tank_count_problems` is, and with a zone's own inputs."""
    ids = meter_mod.entities_of(entities)
    return [F.Problem(f"zones.{z['key']}.estimate_lpm", "meter_needs_an_estimate")
            for z in settings.get("zones") or [] if meter_mod.covers(ids, z["key"]) and not z.get("estimate_lpm")]


def zone_of(p: F.Problem) -> str | None:
    """The key of the zone a problem is about."""
    parts = p.path.removeprefix("entities.").split(".")
    return parts[1] if parts[0] == "zones" and len(parts) > 1 else None


def _label(p: F.Problem) -> Name | None:
    """The setting or the input a problem is about, by its name in the forms; None when it is about more."""
    *above, key = p.path.split(".")
    if above[:1] == ["entities"]:
        return Name(f"options.step.{'zone' if zone_of(p) else 'inputs'}.data.{key}")
    try:
        f = F.field(p.path)
    except ValueError:
        return None
    return Name(f"options.step.{'zone_settings' if f.group == 'zones' else f.group}.data.{f.key}")


def _in_group(p: F.Problem, group: str) -> bool:
    try:
        return F.field(p.path).group == group
    except ValueError:
        return p.path.split(".")[0] == group


@dataclass(frozen=True)
class Change:
    """A group's values as typed, on a copy of the settings: taken (`Draft.take`) only without problems."""

    group: str
    settings: dict
    problems: list[F.Problem]
    zone: str | None = None              # the zone it is about; a new one's key too
    numbered: int = 0                    # F-225: the highest zone number given with it


class Draft:
    """An entry's settings and inputs while they are edited; `entry` None: a new one's. Nothing is stored."""

    def __init__(self, hass: HomeAssistant, settings: dict, entities: dict, *, numbered: int = 0,
                 entry: ConfigEntry | None = None, hidden: frozenset[str] = frozenset()) -> None:
        self.hass, self.entry = hass, entry
        self.settings, self.entities = settings, entities
        self.numbered = numbered                 # F-225: the highest zone number given (never given again)
        self.hidden = hidden                     # settings not to be written (the run maximum's update step)
        self.tank_saved = False                  # the tank's group was taken: a sensor kept on purpose (F-071)
        self._tank_stored = self._tank_part() if entry is not None else None
        self._opened = self._copy() if entry is not None else None              # what it was opened on

    @classmethod
    def of(cls, hass: HomeAssistant, entry: ConfigEntry) -> Draft:
        """Every setting, those the entry predates included (with their defaults), so each can be seen and set;
        the site only as set: an empty value is Home Assistant's own (F-222)."""
        stored = entry.options.get("settings", {})
        settings = codec.dump(Settings.from_dict(F.resolve(stored, home_site(hass))))
        site = {k: v for k, v in (stored.get("site") or {}).items() if v is not None}
        settings.pop("site")
        if site:
            settings["site"] = site
        # an install made before the run maximum whose update step hasn't settled it (runtime.py)
        pending = block_max_pending(entry.minor_version, const.ENTRY_MINOR_VERSION, stored.get("waits") or {})
        if pending:
            del settings["waits"]["block_max_min"]      # not the editor's to write: the update step's
        return cls(hass, settings, json.loads(json.dumps(entry.options.get("entities", {}))), entry=entry,
                   numbered=F.highest_zone(settings.get("zones") or [], entry.options.get("zones_numbered", 0)),
                   hidden=frozenset({"waits.block_max_min"} if pending else ()))

    @property
    def new(self) -> bool:
        """A new entry's: each group is checked for its own problems, the whole at the end."""
        return self.entry is None

    @property
    def zones(self) -> list[dict]:
        return self.settings.get("zones") or []

    # --- the settings, a group at a time ---

    def fields(self, group: str) -> tuple[F.Field, ...]:
        """What a group's page asks: not what is hidden, nor a zone's key (given by number, never shown)."""
        return tuple(f for f in F.in_group(group) if f.path not in self.hidden and f.path != "zones.*.key")

    def change(self, group: str, typed: dict[str, Any], zone: str | None = None) -> Change:
        """The group with the values typed, by field key; one left out is empty. `zones` with no `zone`: a new one.
        Refused only for what it adds, so a stored value refused since doesn't lock the others; a new entry's
        group for its own problems (the whole is checked at the end)."""
        specs = self.fields(group)
        data, numbered = F.copy(self.settings), self.numbered
        if group == "zones" and zone is None:
            zone, numbered = F.next_zone_key(data.get("zones") or [], numbered)
            data.setdefault("zones", []).append({"key": zone})
        for edge in F.EDGES:                         # a window edge is saved whole, as it is shown
            if any(F.edge_of(f.path) == edge for f in specs):
                F.replace_edge(data, edge)
        problems = [p for f in specs if (p := F.apply(data, f, typed.get(f.key), zone))]
        if not problems and self.new:
            problems = [p for p in F.check(data) if _in_group(p, group)]
        elif not problems:
            problems = F.new_problems(self.settings, data)
            if not problems and group == "window":
                had = {q.code for q in window_problems(self.hass, self.settings)}
                problems = [q for q in window_problems(self.hass, data) if q.code not in had]
        if not problems and group == "zones":
            had = {p.path for p in _same_ids(self.settings)}
            problems = [p for p in _same_ids(data) if p.path not in had]
        return Change(group, data, problems, zone, numbered)

    def site_far(self, change: Change) -> Message | None:
        """How far the site just set is from Home Assistant's, when that is worth a warning (F-222): not when it was
        as far already."""
        if change.group != "site":
            return None
        home = home_site(self.hass)
        far = F.site_far(change.settings, home)
        if not far or far == F.site_far(self.settings, home):
            return None
        return Message("settings.ask.site_far", {"km": f"{far:.0f}"})

    def coverage_short(self, change: Change) -> coverage.Coverage | None:
        """The coverage (F-227) a change of the tank or the window leaves short: not as it was already."""
        if change.group not in ("tank", "window") or self.new:
            return None
        if coverage_warning(self.hass, change.settings) == coverage_warning(self.hass, self.settings):
            return None
        return coverage_short(self.hass, change.settings)

    def take(self, change: Change) -> None:
        self.settings, self.numbered = change.settings, change.numbered
        self.tank_saved = self.tank_saved or change.group == "tank"

    def paste(self, pasted: Any) -> list[F.Problem]:
        """The whole settings, as YAML gives them: taken unless refused."""
        known = None if self.new else {z.get("key") for z in self.zones}
        pasted, numbered, refused = F.number_zones(pasted, known, self.numbered)
        zones = pasted.get("zones") if isinstance(pasted, dict) else None
        keys = {z.get("key") for z in (zones if isinstance(zones, list) else []) if isinstance(z, dict)
                and isinstance(z.get("key"), str)}
        if refused:                                             # F-225: a key isn't changed here either
            return refused
        if gone := self._gone_tonight(keys):
            return gone
        plain, problems = F.read(pasted)
        if problems := problems or _same_ids(plain) or _unloadable(self.hass, plain) or \
                window_problems(self.hass, plain):
            return problems
        self.settings, self.numbered = plain, numbered
        return []

    # --- the zones ---

    def tonight(self) -> set[str]:
        """The zones tonight's night still needs (owes, or runs a pass of): not to be removed until it ends."""
        rt = self._runtime()
        return night_mod.needs(rt.state.night) if rt is not None else set()

    def _gone_tonight(self, keys: set[str]) -> list[F.Problem]:
        """The zones left out of `keys` that tonight's night still needs, or whose valve is still open."""
        if gone := sorted(self.tonight() - keys):
            return [F.Problem(f"zones.{z}", "zone_in_tonight") for z in gone]
        ours = self._runtime().state.ours if self._runtime() is not None else {}
        return [F.Problem(f"zones.{z}", "valve_running") for z in sorted(set(ours) - keys) if self._held(z)]

    def move_up(self, key: str) -> None:
        zones = self.zones
        if i := [z["key"] for z in zones].index(key):
            zones[i - 1], zones[i] = zones[i], zones[i - 1]

    def remove_zone(self, key: str) -> list[F.Problem]:
        """With its inputs, unless refused."""
        if key in self.tonight():
            return [F.Problem(f"zones.{key}", "zone_in_tonight")]
        if self._held(key):
            return [F.Problem(f"zones.{key}", "valve_running")]
        data = {**self.settings, "zones": [z for z in self.zones if z["key"] != key]}
        if problems := F.check(data):
            return problems
        self.settings = data
        self.entities.get("zones", {}).pop(key, None)
        return []

    # --- the inputs ---

    def set_inputs(self, typed: dict[str, Any]) -> list[F.Problem]:
        """Every input that isn't a zone's, by key, with the safety message's `notify_action` and `notify_data`
        (D-51). Kept as typed, refused or not, to be shown again: `options` is only for a draft without problems."""
        self.entities = {**{k: v for k, v in _given(typed).items() if k not in NOTIFY},
                         "zones": self.entities.get("zones", {})}
        if action := typed.get("notify_action") or None:
            data = typed.get("notify_data")
            self.entities["notify"] = {"action": action} | ({"data": data} if data else {})
        return _entity_problems(typed) or list(self._input_problems(typed))[:1] or self._together()

    def _input_problems(self, typed: dict[str, Any]) -> Iterator[F.Problem]:
        action, data = typed.get("notify_action") or None, typed.get("notify_data") or None
        weather = self.hass.states.get(typed.get("forecast") or "")
        if action and not (isinstance(action, str) and action.partition(".")[0] in NOTIFY_DOMAINS):
            yield _input_problem("not_a_notify_action", "notify_action")
        elif action and not _is_action(self.hass, action):
            yield _input_problem("unknown_action", "notify_action")
        if data is not None and not isinstance(data, dict):
            yield _input_problem("notify_data", "notify_data")
        if rain.source(typed) is None:                            # a gauge or the forecast (F-223, D-42)
            yield _input_problem("no_rain_source")
        if weather and not rain.offers_hourly(weather.attributes.get("supported_features")):
            yield _input_problem("no_hourly_forecast", "forecast")

    def inputs(self, zone: str | None = None) -> dict[str, Any]:
        """The inputs by key, as `set_inputs` (or a zone's, `set_zone_inputs`) takes them."""
        if zone is not None:
            return dict(self.entities.get("zones", {}).get(zone, {}))
        notify = self.entities.get("notify") or {}
        return {k: v for k, v in self.entities.items() if k not in input_table.NOT_INPUTS} \
            | {f"notify_{k}": notify[k] for k in ("action", "data") if notify.get(k)}

    def change_inputs(self, typed: dict[str, Any], zone: str | None = None) -> list[F.Problem]:
        """Some inputs, by key, the others left as they are; an empty one is taken off. Refused for what is typed
        and for what it adds, so one refused since (a notify action gone) doesn't lock the others."""
        before = self.inputs(zone)
        after = _given(before | typed)
        for refused in (lambda inputs: _entity_problems(inputs, zone),
                        lambda inputs: _zone_unit_problems(self.hass, zone, inputs) if zone
                        else list(self._input_problems(inputs)),
                        lambda inputs: self._valve_problems(zone, inputs) if zone else []):
            had = [p for p in refused(before) if p.path.rpartition(".")[2] not in typed]
            if problems := [p for p in refused(after) if p not in had]:
                return problems
        if zone is not None:
            self.entities.setdefault("zones", {})[zone] = after
        else:
            self.set_inputs(after)
        return []

    def set_zone_inputs(self, zone: str, typed: dict[str, Any]) -> list[F.Problem]:
        """A zone's inputs, by key: taken unless refused."""
        if zone not in {z["key"] for z in self.zones}:
            return [F.Problem(f"zones.{zone}", "unknown_zone")]
        if problems := _entity_problems(typed, zone) or _zone_unit_problems(self.hass, zone, typed) \
                or meter_estimate_problems(self.settings, {"zones": {zone: typed}}) \
                or self._running_valve(zone, typed) or self.new and self._shared_valve(zone, typed):
            return problems
        self.entities.setdefault("zones", {})[zone] = _given(typed)
        return []

    def _held(self, zone: str) -> bool:
        """A valve we opened is followed, booked and closed by its zone (F-210, guard.py): so the zone keeps it while
        a pass runs, and after one that was cut or stopped, while it reads on or its report may be on its way.
        One that can't be read isn't held, so that a dead one can be replaced."""
        if (rt := self._runtime()) is None:
            return False
        night, o = rt.state.night, rt.state.ours.get(zone)
        if night.watering is not None and night.watering.zone == zone and not night.dry_run:
            return True
        if o is None:
            return False
        if not o.seen_on and dt_util.utcnow() - o.opened < night_mod.OPEN_TIMEOUT:
            return True
        st = self.hass.states.get(o.entity or rt.entities["zones"].get(zone, {}).get("valve") or "")
        return st is not None and st.state == STATE_ON

    def _running_valve(self, zone: str, inputs: dict[str, Any]) -> list[F.Problem]:
        if not self._held(zone) or inputs.get("valve") == self._runtime().entities["zones"].get(zone, {}).get("valve"):
            return []
        return [F.Problem(f"entities.zones.{zone}.valve", "valve_running")]

    def _shared_valve(self, zone: str, inputs: dict[str, Any]) -> list[F.Problem]:
        """One valve on two zones: its water would be counted twice, and each would stop the other's night. Refused
        only when it is new, not two that have shared it since before this rule."""
        valve = inputs.get("valve")
        stored = self.entry.options.get("entities", {}).get("zones", {}) if self.entry else {}

        def had(z: str) -> bool:
            return stored.get(z, {}).get("valve") == valve
        other = next((z["key"] for z in self.zones if z["key"] != zone and valve
                      and self.inputs(z["key"]).get("valve") == valve and not (had(zone) and had(z["key"]))), None)
        return [F.Problem(f"entities.zones.{zone}.valve", "valve_shared",
                          Message("problem.valve_shared", {"other": self.name(other)}))] if other else []

    def _valve_problems(self, zone: str, inputs: dict[str, Any]) -> list[F.Problem]:
        return self._running_valve(zone, inputs) or self._shared_valve(zone, inputs)

    def name(self, zone: str) -> str:
        """A zone as shown: its key only while it has no name."""
        return next((str(z.get("name") or zone) for z in self.zones if z["key"] == zone), zone)

    def says(self, problems: list[F.Problem], zone: str | None = None) -> Join:
        """The problems in words, in any language: each with the names its setting and its zone have in the forms;
        `zone`: the one being edited, not named."""
        def one(p: F.Problem) -> Message | Name:
            said, label, about = F.reason(p), _label(p), zone_of(p)
            if label is not None:
                said = Message("problem", {"path": label, "reason": said})
            return said if about in (None, zone) else Message("verdict", {"zone": self.name(about), "why": said})
        return Join(tuple(map(one, problems)))

    def drop_stray_inputs(self) -> None:
        """The inputs of zones no longer in the settings go."""
        zones = self.entities.get("zones", {})
        self.entities["zones"] = {z["key"]: zones[z["key"]] for z in self.zones if z["key"] in zones}

    # --- the whole ---

    def together(self) -> list[F.Problem]:
        """All the settings and the inputs lack of each other."""
        return [p for check in (tank_count_problems, meter_place_problems, meter_estimate_problems)
                for p in check(self.settings, self.entities)]

    def _together(self) -> list[F.Problem]:
        """The first kind of them: what a form says at once."""
        problems = self.together()
        return [p for p in problems if p.code == problems[0].code]

    def problems(self) -> list[F.Problem]:
        """The whole, before it is stored: tonight's night may have begun since a part was taken."""
        if problems := F.check(self.settings) or _unloadable(self.hass, self.settings) or self._together():
            return problems
        if gone := self._gone_tonight({z["key"] for z in self.zones}):
            return gone
        return [p for z in self.zones for p in self._valve_problems(z["key"], self.inputs(z["key"]))]

    def _to_store(self) -> dict:
        """The settings as they will be stored. Opened while the update step waited, the draft shows no run maximum:
        the one stored since is kept. Shown, and back without it, it was emptied by the owner: the default."""
        waits = self.settings.get("waits") or {}
        if not self.hidden or "block_max_min" in waits:
            return self.settings
        stored = (self.entry.options.get("settings", {}).get("waits") or {}).get("block_max_min")
        return self.settings if stored is None else {**self.settings, "waits": {**waits, "block_max_min": stored}}

    def _settings(self) -> Settings:
        """The settings the integration will run by once this is stored."""
        return Settings.from_dict(F.resolve(self._to_store(), home_site(self.hass)))

    def options(self) -> dict:
        """The entry's options to store: only what differs from the defaults."""
        whole = self._to_store()
        settings = F.minimal(whole)
        if self.hidden and "block_max_min" not in (whole.get("waits") or {}):
            settings.setdefault("waits", {})                   # the update step still to write it
        # `zones_numbered` once a zone was numbered (F-225), so no number is given twice
        return {"settings": settings, "entities": self.entities,
                **({"zones_numbered": self.numbered} if self.numbered else {})}

    def _copy(self) -> dict:
        """What it holds that others may change, without what is the update step's to write (`hidden`)."""
        waits = {k: v for k, v in (self.settings.get("waits") or {}).items() if f"waits.{k}" not in self.hidden}
        return F.copy({"settings": {**self.settings, "waits": waits}, "entities": self.entities,
                       "numbered": self.numbered})

    @property
    def stale(self) -> bool:
        """Whether the entry was changed elsewhere since the draft was opened: storing it would undo that (D-68)."""
        now = Draft.of(self.hass, self.entry)
        now.hidden = self.hidden
        return now._copy() != self._opened

    @property
    def changed(self) -> bool:
        """Whether storing it changes anything."""
        return self.options() != Draft.of(self.hass, self.entry).options()

    def asks(self) -> list[Message]:
        """What storing a change does to tonight, to be asked first (F-232): the watering under way goes on with
        it, and a force waiting for its night is cancelled."""
        out: list[Message] = []
        if (rt := self._runtime()) is None or not self.changed:
            return out
        if night_mod.under_way(rt.state.night) and not rt.state.night.dry_run:
            what = "watering" if rt.state.night.watering else "night"
            out.append(Message(f"settings.ask.{what}") if rt.night_goes_on(self._settings()) else
                       Message(f"settings.ask.{what}_ends", {"night": str(rt.state.night.night)}))
            if {z["key"] for z in self.zones} - {z.key for z in rt.settings.zones}:
                out.append(Message("settings.ask.new_zone"))
            if input_table.changed(rt.entities, self.entities) & input_table.DECIDING:
                out.append(Message("settings.ask.deciding"))
        if f := rt.state.forced:
            out.append(Message("settings.ask.force", {"force": force_mod.label(f), "night": f.night.isoformat()}))
        return out

    def tell_runtime(self, coverage_accepted: bool) -> None:
        """Just before the options are stored: what saving them says to the integration running. A change cancels the
        force waiting for its night, as `asks` said."""
        if (rt := self._runtime()) is None:
            return
        settings = self._settings()
        if coverage_accepted:                                  # saved past its warning: dismissed (D-62)
            rt.accept_coverage(settings)
        rt.replan_night(settings)
        if self.tank_saved or self._tank_part() != self._tank_stored:
            rt.heed_tank_sensor()
        if self.changed and (f := rt.state.forced):
            rt.drop_force("settings_changed", Message("force.dropped_settings", {"night": f.night.isoformat()}))

    def _runtime(self):
        """The runtime of the entry edited, once it has a state."""
        rt = getattr(self.entry, "runtime_data", None)
        return rt if rt is not None and rt.state is not None else None

    def _tank_part(self) -> dict:
        """What Tank full's word against the level sensor stands on (F-071)."""
        return F.copy({"tank": Settings.from_dict(F.resolve(self.settings, home_site(self.hass))).tank,
                       "level": self.entities.get("tank_level")})
