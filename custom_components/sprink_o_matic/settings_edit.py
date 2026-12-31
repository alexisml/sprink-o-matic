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

import hashlib
import json
import logging
from collections.abc import Callable, Iterable, Iterator, Mapping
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
from .core.messages import Join, Message, Name, date, figure
from .core.model import Settings, Site, block_max_pending
from .probes import is_rain
from .probes import kind as probe_kind

_LOGGER = logging.getLogger(__name__)

NOTIFY = ("notify_action", "notify_data")   # the safety message's, given with the inputs (D-51)
NOTIFY_DOMAINS = ("notify", "script")       # the safety message goes to a notify action or a script (C-86)


def home_site(hass: HomeAssistant) -> Site:
    """Home Assistant's own location: the site's default (F-222)."""
    return Site(float(hass.config.latitude), float(hass.config.longitude), float(hass.config.elevation or 0))


def digest(text: str) -> str:
    """A short code that stands for `text`: another text has another."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _input_problem(code: str, key: str = "", zone: str | None = None, why: Message | None = None) -> F.Problem:
    """An input refused, or (no key) the inputs together: the code says it all."""
    return F.Problem(".".join(("entities", *(("zones", zone) if zone else ()), key)) if key else "", code, why)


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
    missing, an entity of a kind it doesn't take, one where it takes several (or the other way), an unknown name."""
    table = {i.key: i for i in (input_table.GLOBAL if zone is None else input_table.ZONE)}
    out = [_input_problem("unknown", key, zone) for key in typed if key not in table and key not in NOTIFY]
    for key, spec in table.items():
        value = typed.get(key)
        if value in (None, "", []):
            out += [_input_problem("required", key, zone)] if spec.required else []
        elif why := _misshapen(spec, value) or _misread(spec, value if spec.multiple else [value]):
            out.append(_input_problem("bad_value", key, zone, why))
    return out


def _misread(spec: input_table.Input, ids: list[str]) -> Message | None:
    """Why an input can't be read from one of these; None when it can from each."""
    if not all(valid_entity_id(e) for e in ids):
        return Message("problem.entity_id")
    if not all(e.partition(".")[0] in spec.domains for e in ids):
        return Message("problem.entity_kind", {"kinds": ", ".join(spec.domains)})
    return None


def _misshapen(spec: input_table.Input, value: Any) -> Message | None:
    """Why an input isn't in the shape its field shows and the readers take; None when it is, or empty."""
    if value in (None, "", []) or (isinstance(value, list) and all(isinstance(e, str) for e in value) if spec.multiple
                                   else isinstance(value, str)):
        return None
    return Message("problem.entity_list" if spec.multiple else "problem.entity")


def _usable_inputs(stored: Any) -> tuple[dict[str, Any], list[F.Problem]]:
    """A copy of the stored inputs without what isn't in the shape its field shows and the readers take, and that,
    named. An entity that is gone or of another kind stays: its field shows it."""
    def split(given: Any, path: str, wrong: Callable[[str, Any], Message | None]) -> tuple[dict, list[F.Problem]]:
        if not isinstance(given, dict):
            return {}, [F.Problem(path, "bad_value", Message("problem.mapping"))]
        bad = {k: why for k, v in given.items() if (why := wrong(k, v))}
        return {k: v for k, v in given.items() if k not in bad}, [
            F.Problem(f"{path}.{k}", "bad_value", why) for k, why in bad.items()]

    def mapping(_key: str, value: Any) -> Message | None:
        return None if isinstance(value, dict) else Message("problem.mapping")

    def entity(table: tuple[input_table.Input, ...]) -> Callable[[str, Any], Message | None]:
        known = {i.key: i for i in table}
        return lambda key, value: _misshapen(known[key], value) if key in known else None      # else nobody reads it

    def part(key: str, value: Any) -> Message | None:
        return (mapping if key in ("zones", "notify") else entity(input_table.GLOBAL))(key, value)

    kept, out = split(json.loads(json.dumps(stored)), "entities", part)
    if "zones" in kept:
        kept["zones"], bad = split(kept["zones"], "entities.zones", mapping)
        out += bad
        for zone, inputs in kept["zones"].items():
            kept["zones"][zone], bad = split(inputs, f"entities.zones.{zone}", entity(input_table.ZONE))
            out += bad
    return kept, out


def unusable(options: Mapping[str, Any]) -> list[F.Problem]:
    """What stops the setup, by name: of the settings, what their one rule refuses (`fields.read`); of the inputs, what
    isn't in the shape the readers take. Configure asks the same, so there is always something to put right there."""
    return F.unusable(options.get("settings")) + _usable_inputs(options.get("entities"))[1]


def _given(typed: dict[str, Any]) -> dict[str, Any]:
    """The inputs that are set, as they are stored: an empty one is left out."""
    return {k: v for k, v in typed.items() if v not in (None, "", [])}


def _is_action(hass, action: str) -> bool:
    domain, _, service = action.partition(".")
    return bool(service) and hass.services.has_service(domain, service)


def _figured[T](hass: HomeAssistant, data: dict, work: Callable[[Settings], T]) -> T | None:
    """What a page tells of the settings as a whole; None while one of them can't be used, which its field's own check
    names: what is only told never keeps a page from opening."""
    return None if F.unusable(data) else work(Settings.from_dict(F.resolve(data, home_site(hass))))


def window_year(hass: HomeAssistant, data: dict) -> night_mod.Year | None:
    """The window over the coming year at Home Assistant's location (F-220); None if it can't be told."""
    tz = dt_util.get_time_zone(hass.config.time_zone)
    return _figured(hass, data, lambda s: night_mod.year(s.window, tz, sun.table(hass), dt_util.now(tz).date(),
                                                         s.waits.run_min))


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
    of the hottest month; None when they can, or it can't be told (the settings can't be used, no zone has a flow
    estimate, no window that night)."""
    return _figured(hass, data, lambda s: c if (c := sun.coverage(hass, s)) is not None and c.causes else None)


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


def _whole(hass: HomeAssistant, stored: Any) -> dict | None:
    """The stored settings with every default; None if they don't load."""
    return _figured(hass, stored, codec.dump)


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


def _is_input(p: F.Problem) -> bool:
    return p.path.partition(".")[0] == "entities"


def _label(p: F.Problem) -> Name | None:
    """The setting or the input a problem is about, by its name in the forms; None when it is about more, or nothing
    the forms have."""
    key = p.path.split(".")[-1]
    if _is_input(p):
        if key not in {i.key for i in (input_table.ZONE if zone_of(p) else input_table.GLOBAL)} | set(NOTIFY):
            return None
        return Name(f"options.step.{'zone' if zone_of(p) else 'inputs'}.data.{key}")
    try:
        f = F.field(p.path)
    except ValueError:
        return None
    if f.kind == "key":                                   # its reason names it, and no form has it
        return None
    return Name(f"options.step.{'zone_settings' if f.group == 'zones' else f.group}.data.{f.key}")


_GROUP_OF = {f.path.split(".")[0]: f.group for f in F.FIELDS}          # a section is all on one page


def _in_group(p: F.Problem, group: str) -> bool:
    return _GROUP_OF.get(p.path.split(".")[0]) == group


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
                 entry: ConfigEntry | None = None, hidden: frozenset[str] = frozenset(),
                 left_out: Iterable[F.Problem] = ()) -> None:
        self.hass, self.entry = hass, entry
        self.settings, self.entities = settings, entities
        self.numbered = numbered                 # F-225: the highest zone number given (never given again)
        self.hidden = hidden                     # settings not to be written (the run maximum's update step)
        self.left_out = list(left_out)           # what is stored and can't be used, until its part is taken
        self.mended = bool(self.left_out)
        self.tank_saved = False                  # the tank's group was taken: a sensor kept on purpose (F-071)
        self._tank_stored = self._tank_part() if entry is not None else None
        self._opened = self._copy() if entry is not None else None              # what it was opened on

    @classmethod
    def of(cls, hass: HomeAssistant, entry: ConfigEntry) -> Draft:
        """Every setting, those the entry predates included (with their defaults), so each can be seen and set;
        the site only as set: an empty value is Home Assistant's own (F-222). It opens on anything stored: what
        can't be used is left out and named (`left_out`), or the owner couldn't put it right."""
        stored, numbered, left_out = F.usable(entry.options.get("settings", {}),
                                              F.highest_given(entry.options.get("zones_numbered")))
        if (settings := _whole(hass, stored)) is None:             # one that must be given is missing, or two disagree
            settings = F.copy(stored)                              # Save names it
        site = {k: v for k, v in (stored.get("site") or {}).items() if v is not None}
        settings.pop("site", None)
        if site:
            settings["site"] = site
        # an install made before the run maximum whose update step hasn't settled it (runtime.py)
        pending = block_max_pending(entry.minor_version, const.ENTRY_MINOR_VERSION, stored.get("waits") or {})
        if pending:
            settings.get("waits", {}).pop("block_max_min", None)      # not the editor's to write: the update step's
        entities, bad = _usable_inputs(entry.options.get("entities", {}))
        return cls(hass, settings, entities, entry=entry, left_out=left_out + bad,
                   numbered=F.highest_zone(settings.get("zones") or [], numbered),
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
        edges = [e for e in F.EDGES if any(F.edge_of(f.path) == e for f in specs)]
        for edge in edges:                           # a window edge is saved whole, as it is shown
            F.replace_edge(data, edge)
        problems = [p for f, raw in F.emptied_last({f: typed.get(f.key) for f in specs})
                    if (p := F.apply(data, f, raw, zone))]
        for edge in edges if not problems else ():
            F.fill_edge(data, edge)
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
        return Message("settings.ask.site_far", {"km": figure(far)})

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
        self._put_right(lambda p: p.path == "settings" or
                        _in_group(p, change.group) and zone_of(p) in (None, change.zone))

    def _put_right(self, these: Callable[[F.Problem], bool]) -> None:
        """What was left out isn't told any more once its part is taken."""
        self.left_out = [p for p in self.left_out if not these(p)]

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
        if problems := problems or _same_ids(plain) or window_problems(self.hass, plain):
            return problems
        self.settings, self.numbered = plain, numbered
        self._put_right(lambda p: not _is_input(p))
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
        if problems := F.new_problems(self.settings, data):
            return problems
        self.settings = data
        self.entities.get("zones", {}).pop(key, None)
        self._put_right(lambda p: zone_of(p) == key)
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
        problems = _entity_problems(typed) or list(self._input_problems(typed))[:1] or self._together()
        if not problems:
            zones = {z["key"] for z in self.zones}
            self._put_right(lambda p: _is_input(p) and zone_of(p) not in zones)
        return problems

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
        self._put_right(lambda p: _is_input(p) and zone_of(p) == zone)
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
        stored = _usable_inputs(self.entry.options.get("entities", {}))[0].get("zones", {}) if self.entry else {}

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
        return Join(tuple(self._one(p, _label(p), zone) for p in problems))

    def _one(self, p: F.Problem, label: Name | str | None, zone: str | None = None) -> Message | Name:
        said, about = F.reason(p), zone_of(p)
        if label is not None:
            said = Message("problem", {"path": label, "reason": said})
        return said if about in (None, zone) else Message("verdict", {"zone": self.name(about), "why": said})

    def says_left_out(self) -> list[Message]:
        """What is stored and can't be used, by its name in the forms or, with no field of its own, as it is written."""
        if not self.left_out:
            return []
        return [Message("settings.left_out", {"problems": Join(tuple(
            self._one(p, None if p.code == "bad_key" else _label(p) or p.path) for p in self.left_out))})]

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
        if problems := F.check(self.settings) or self._together():
            return problems
        if self.mended and (problems := [p for z in (None, *(z["key"] for z in self.zones))
                                         for p in _entity_problems(self.inputs(z), z) if p.code != "unknown"]):
            return problems              # an input left out may be one it can't do without; an unknown one isn't read
        if gone := self._gone_tonight({z["key"] for z in self.zones}):
            return gone
        return [p for z in self.zones for p in self._valve_problems(z["key"], self.inputs(z["key"]))]

    def _to_store(self) -> dict:
        """The settings as they will be stored. Opened while the update step waited, the draft shows no run maximum:
        the one stored since is kept. Shown, and back without it, it was emptied by the owner: the default."""
        waits = self.settings.get("waits") or {}
        if not self.hidden or "block_max_min" in waits:
            return self.settings
        stored = F.usable(self.entry.options.get("settings", {}), 0)[0].get("waits", {}).get("block_max_min")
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
        return self.mended or self.options() != Draft.of(self.hass, self.entry).options()

    def asks(self) -> list[Message]:
        """What storing a change does to tonight, to be asked first (F-232): the watering under way goes on with
        it, and a force waiting for its night is cancelled."""
        out: list[Message] = []
        if (rt := self._runtime()) is None or not self.changed:
            return out
        if night_mod.under_way(rt.state.night) and not rt.state.night.dry_run:
            what = "watering" if rt.state.night.watering else "night"
            out.append(Message(f"settings.ask.{what}") if rt.night_goes_on(self._settings()) else
                       Message(f"settings.ask.{what}_ends", {"night": date(rt.state.night.night)}))
            if {z["key"] for z in self.zones} - {z.key for z in rt.settings.zones}:
                out.append(Message("settings.ask.new_zone"))
            if input_table.changed(rt.entities, self.entities) & input_table.DECIDING:
                out.append(Message("settings.ask.deciding"))
        if f := rt.state.forced:
            out.append(Message("settings.ask.force", {"force": force_mod.label(f), "night": date(f.night)}))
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
            rt.drop_force("settings_changed", Message("force.dropped_settings", {"night": date(f.night)}))

    def _runtime(self):
        """The runtime of the entry edited, once it has a state."""
        rt = getattr(self.entry, "runtime_data", None)
        return rt if rt is not None and rt.state is not None else None

    def _tank_part(self) -> dict:
        """What Tank full's word against the level sensor stands on (F-071)."""
        settings = _whole(self.hass, self.settings) or {}
        return F.copy({"tank": settings.get("tank"), "level": self.entities.get("tank_level")})
