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
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from . import const, sun
from .core import codec, coverage, input_table, rain
from .core import fields as F
from .core import meter as meter_mod
from .core import night as night_mod
from .core.model import Settings, Site, block_max_pending, upgrade
from .probes import is_rain
from .probes import kind as probe_kind

NOTIFY_DOMAINS = ("notify", "script")       # the safety message goes to a notify action or a script (C-86)


def home_site(hass: HomeAssistant) -> Site:
    """Home Assistant's own location: the site's default (F-222)."""
    return Site(float(hass.config.latitude), float(hass.config.longitude), float(hass.config.elevation or 0))


def _input_problem(code: str, key: str = "", zone: str | None = None) -> F.Problem:
    """An input refused, or (no key) the inputs together: the code says it all."""
    return F.Problem(".".join(("entities", *(("zones", zone) if zone else ()), key)) if key else "", code, "")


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
    out = [_input_problem("bad_value", key, zone) for key in typed if key not in table]
    for key, spec in table.items():
        value = typed.get(key)
        if value in (None, "", []):
            out += [_input_problem("required", key, zone)] if spec.required else []
        elif not isinstance(value, list if spec.multiple else str) or not all(
                isinstance(e, str) and valid_entity_id(e) and e.partition(".")[0] in spec.domains
                for e in (value if spec.multiple else [value])):
            out.append(_input_problem("bad_value", key, zone))
    return out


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
        out.append(F.Problem("window.end.at", "window_empty_all_year", "the window is empty every night of the year"))
    if y.into_next:
        out.append(F.Problem("window.end.at", "window_into_next_night",
                             f"the window runs into the next night's start on {y.into_next} nights of the year"))
    return out


def coverage_warning(hass: HomeAssistant, data: dict) -> str | None:
    """F-227 (D-61): the warning when the window or the tank can't deliver what the zones need on an average day
    of the hottest month, naming the cause; None when they can, or it can't be told (the settings don't load,
    no zone has a flow estimate, no window that night)."""
    try:
        settings = Settings.from_dict(F.resolve(data, home_site(hass)))
    except (KeyError, TypeError, ValueError):
        return None
    c = sun.coverage(hass, settings)
    return coverage.say(c) if c is not None and c.causes else None


def window_text(hass: HomeAssistant, data: dict) -> str:
    """The window form's description: on how many nights of the coming year it is empty or too short."""
    y = window_year(hass, data)
    if y is None:
        return ""
    text = ("Over the coming year it has time to water every night." if not (y.empty or y.short) else
            f"Over the coming year it is empty on {y.empty} nights and shorter than a minimum pass on "
            f"{y.short} nights.")
    if y.long:                                   # start = end gives a whole day (C4): say so
        text += f" It is longer than 16 hours on {y.long} nights: check it isn't meant to be shorter."
    return text


def _same_ids(data: dict) -> list[F.Problem]:
    """Two zone names that make the same entity id part ("Back yard" and "back-yard"): refused like one name twice."""
    seen: set[str] = set()
    out = []
    for z in data.get("zones") or []:
        part = slugify(str(z.get("name") or ""))
        if part and part in seen:
            out.append(F.Problem(f"zones.{z.get('key')}.name", "duplicate_name",
                                 "another zone's name gives the same entity ids"))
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
    return [F.Problem("supply.type", "tank_needs_a_count",
                      "a tank needs a level sensor, a fill flow sensor (inputs) or a fixed fill rate (tank.fill_lpm)")]


def meter_place_problems(settings: dict, entities: dict) -> list[F.Problem]:
    """F-214: with a tank, a supply meter's place says whether it sees each zone's runs or the tank's refills.
    Asked where `tank_count_problems` is."""
    if ((settings.get("supply") or {}).get("type") or "unlimited") != "tank" or settings.get("supply_meter") \
            or not (entities.get("supply_total") or entities.get("supply_flow")):
        return []
    return [F.Problem("supply_meter", "meter_needs_a_place",
                      "with a tank, say where the supply's meter is: mains (before the tank) or pump (after its pump)")]


def meter_estimate_problems(settings: dict, entities: dict) -> list[F.Problem]:
    """F-214: a zone with a meter, its own or the supply's, needs its estimate: what tells a wrong meter. Asked
    where `tank_count_problems` is, and with a zone's own inputs."""
    ids = meter_mod.entities_of(entities)
    return [F.Problem(f"zones.{z['key']}.estimate_lpm", "meter_needs_an_estimate",
                      f"{z.get('name') or z['key']} has a meter, so it needs its estimated flow (estimate_lpm)")
            for z in settings.get("zones") or [] if meter_mod.covers(ids, z["key"]) and not z.get("estimate_lpm")]


def say(problems: list[F.Problem]) -> str:
    """The problems in English, each with its path; one whose code says it all (no detail) is left out."""
    return "; ".join(f"{p.path or 'settings'}: {p.detail}" for p in problems if p.detail)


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
        specs, home = self.fields(group), home_site(self.hass)
        data, numbered = F.copy(self.settings), self.numbered
        if group == "zones" and zone is None:
            zone, numbered = F.next_zone_key(data.get("zones") or [], numbered)
            data.setdefault("zones", []).append({"key": zone})
        for edge in F.EDGES:                         # a window edge is saved whole, as it is shown
            if any(F.edge_of(f.path) == edge for f in specs):
                F.replace_edge(data, edge)
        problems = [p for f in specs if (p := F.apply(data, f, typed.get(f.key), zone))]
        if not problems and self.new:
            problems = [p for p in F.check(data, home) if _in_group(p, group)]
        elif not problems:
            problems = F.new_problems(self.settings, data, home)
            if not problems and group == "window":
                had = {q.code for q in window_problems(self.hass, self.settings)}
                problems = [q for q in window_problems(self.hass, data) if q.code not in had]
        if not problems and group == "zones":
            had = {p.path for p in _same_ids(self.settings)}
            problems = [p for p in _same_ids(data) if p.path not in had]
        return Change(group, data, problems, zone, numbered)

    def site_far(self, change: Change) -> float | None:
        """How far the site just set is from Home Assistant's, when that is worth a warning (F-222)."""
        if change.group != "site" or change.settings.get("site") == self.settings.get("site"):
            return None
        return F.site_far(change.settings, home_site(self.hass))

    def coverage_short(self, change: Change) -> str | None:
        """The coverage warning (F-227) a change of the tank or the window brings: not one that was there."""
        if change.group not in ("tank", "window") or self.new:
            return None
        warn = coverage_warning(self.hass, change.settings)
        return warn if warn != coverage_warning(self.hass, self.settings) else None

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
        if gone := sorted(self.tonight() - keys):
            return [F.Problem(f"zones {', '.join(gone)}", "zone_in_tonight",
                              "tonight's night still needs them; remove after it")]
        if problems := F.check(pasted, home_site(self.hass)) or _same_ids(pasted) or \
                window_problems(self.hass, upgrade(pasted)):
            return problems
        self.settings, self.numbered = upgrade(pasted), numbered
        return []

    # --- the zones ---

    def tonight(self) -> set[str]:
        """The zones tonight's night still needs (owes, or runs a pass of): not to be removed until it ends."""
        rt = self._runtime()
        return night_mod.needs(rt.state.night) if rt is not None else set()

    def move_up(self, key: str) -> None:
        zones = self.zones
        if i := [z["key"] for z in zones].index(key):
            zones[i - 1], zones[i] = zones[i], zones[i - 1]

    def remove_zone(self, key: str) -> list[F.Problem]:
        """With its inputs, unless refused."""
        if key in self.tonight():
            return [F.Problem(f"zones.{key}", "zone_in_tonight", "")]
        data = {**self.settings, "zones": [z for z in self.zones if z["key"] != key]}
        if problems := F.check(data, home_site(self.hass)):
            return problems
        self.settings = data
        self.entities.get("zones", {}).pop(key, None)
        return []

    # --- the inputs ---

    def set_inputs(self, typed: dict[str, Any]) -> list[F.Problem]:
        """Every input that isn't a zone's, by key, with the safety message's `notify_action` and `notify_data`
        (D-51). Kept as typed, refused or not, to be shown again: `options` is only for a draft without problems."""
        typed = dict(typed)
        action, data = typed.pop("notify_action", None) or None, typed.pop("notify_data", None) or None
        self.entities = {**typed, "zones": self.entities.get("zones", {})}
        if action:
            self.entities["notify"] = {"action": action} | ({"data": data} if data else {})
        if problems := _entity_problems(typed):
            return problems
        weather = self.hass.states.get(typed.get("forecast") or "")
        if action and action.partition(".")[0] not in NOTIFY_DOMAINS:
            return [_input_problem("not_a_notify_action", "notify_action")]
        if action and not _is_action(self.hass, action):
            return [_input_problem("unknown_action", "notify_action")]
        if data is not None and not isinstance(data, dict):
            return [_input_problem("notify_data", "notify_data")]
        if rain.source(typed) is None:                            # a gauge or the forecast (F-223, D-42)
            return [_input_problem("no_rain_source")]
        if weather and not rain.offers_hourly(weather.attributes.get("supported_features")):
            return [_input_problem("no_hourly_forecast", "forecast")]
        return self._together()

    def set_zone_inputs(self, zone: str, typed: dict[str, Any]) -> list[F.Problem]:
        """A zone's inputs, by key: taken unless refused."""
        if zone not in {z["key"] for z in self.zones}:
            return [F.Problem(f"zones.{zone}", "unknown_zone", f"no zone {zone}")]
        if problems := _entity_problems(typed, zone) or _zone_unit_problems(self.hass, zone, typed) \
                or meter_estimate_problems(self.settings, {"zones": {zone: typed}}):
            return problems
        self.entities.setdefault("zones", {})[zone] = typed
        return []

    def drop_stray_inputs(self) -> None:
        """The inputs of zones no longer in the settings go."""
        zones = self.entities.get("zones", {})
        self.entities["zones"] = {z["key"]: zones[z["key"]] for z in self.zones if z["key"] in zones}

    # --- the whole ---

    def _together(self) -> list[F.Problem]:
        """What the settings and the inputs need of each other."""
        return tank_count_problems(self.settings, self.entities) \
            or meter_place_problems(self.settings, self.entities) \
            or meter_estimate_problems(self.settings, self.entities)

    def problems(self) -> list[F.Problem]:
        """The whole, before it is stored."""
        return F.check(self.settings, home_site(self.hass)) or self._together()

    def _to_store(self) -> dict:
        """The settings as they will be stored. Opened while the update step waited, the draft shows no run maximum:
        the one stored since is kept. Shown, and back without it, it was emptied by the owner: the default."""
        waits = self.settings.get("waits") or {}
        if not self.hidden or "block_max_min" in waits:
            return self.settings
        stored = (self.entry.options.get("settings", {}).get("waits") or {}).get("block_max_min")
        return self.settings if stored is None else {**self.settings, "waits": {**waits, "block_max_min": stored}}

    def options(self) -> dict:
        """The entry's options to store: only what differs from the defaults."""
        whole = self._to_store()
        settings = F.minimal(whole)
        if self.hidden and "block_max_min" not in (whole.get("waits") or {}):
            settings.setdefault("waits", {})                   # the update step still to write it
        # `zones_numbered` once a zone was numbered (F-225), so no number is given twice
        return {"settings": settings, "entities": self.entities,
                **({"zones_numbered": self.numbered} if self.numbered else {})}

    def tell_runtime(self, coverage_accepted: bool) -> None:
        """Just before the options are stored: what saving them says to the integration running."""
        if (rt := self._runtime()) is None:
            return
        if coverage_accepted:                                  # saved past its warning: dismissed (D-62)
            try:
                rt.accept_coverage(Settings.from_dict(F.resolve(self._to_store(), home_site(self.hass))))
            except (KeyError, TypeError, ValueError):
                pass
        if self.tank_saved or self._tank_part() != self._tank_stored:
            rt.heed_tank_sensor()

    def _runtime(self):
        """The runtime of the entry edited, once it has a state."""
        rt = getattr(self.entry, "runtime_data", None)
        return rt if rt is not None and rt.state is not None else None

    def _tank_part(self) -> dict:
        """What Tank full's word against the level sensor stands on (F-071)."""
        return F.copy({"tank": Settings.from_dict(F.resolve(self.settings, home_site(self.hass))).tank,
                       "level": self.entities.get("tank_level")})
