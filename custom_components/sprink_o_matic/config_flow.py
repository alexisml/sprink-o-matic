"""Config and options flows (F-226, D-45).

The settings are edited as forms, one per group, generated from the settings table (`core/fields.py`):
the same table the panel will use, so no field is written twice. Each form is checked when saved, with
the reason under the field. Pasting the whole settings as YAML stays, as the advanced route. The entity
map is one form of selectors, plus one per zone. Both flows prefill from an optional defaults file when
one is present, so nothing site-specific lives in the code. The settings stay in the config entry.
"""
from __future__ import annotations

import json

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from . import const
from .const import DEFAULTS_FILE, DOMAIN, ENTRY_MINOR_VERSION, NAME
from .core import codec, coverage, input_table, rain
from .core import fields as F
from .core import meter as meter_mod
from .core import night as night_mod
from .core.model import Settings, Site, block_max_pending, upgrade
from .probes import is_rain
from .probes import kind as probe_kind

FORM_GROUPS = ("site", "tariff", "budget", "tank", "waits", "window")      # zones have steps of their own
NONE = "none"                                                              # a select's "not set"


def _strip(d):
    """Drop '_about' and other '_' notes."""
    if isinstance(d, dict):
        return {k: _strip(v) for k, v in d.items() if not k.startswith("_")}
    if isinstance(d, list):
        return [_strip(v) for v in d]
    return d


async def async_read_defaults(hass: HomeAssistant) -> dict:
    """{'settings': ..., 'entities': ...} from /config/<DEFAULTS_FILE>, or {}."""
    path = hass.config.path(DEFAULTS_FILE)

    def read() -> dict:
        try:
            with open(path, encoding="utf-8") as f:
                return _strip(json.load(f))
        except FileNotFoundError:
            return {}

    return await hass.async_add_executor_job(read)


def home_site(hass: HomeAssistant) -> Site:
    """Home Assistant's own location: the site's default (F-222)."""
    return Site(float(hass.config.latitude), float(hass.config.longitude), float(hass.config.elevation or 0))


def _schema(specs: tuple[input_table.Input, ...], current: dict) -> vol.Schema:
    """One entity selector per input of the table; its help text is the translation of the same key.
    The current entity is a suggestion, not a default, so a cleared optional input is removed (F-225)."""
    out = {}
    for spec in specs:
        mark = vol.Required if spec.required else vol.Optional
        value = current.get(spec.key)
        out[mark(spec.key, description={"suggested_value": value} if value else None)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=list(spec.domains), multiple=spec.multiple))
    return vol.Schema(out)


def _zone_unit_problems(hass, zone: dict) -> dict[str, str]:
    """A zone's inputs in a unit it can't read: a soil probe must report % (or be a moisture sensor), or be a water
    balance in mm, not a rain total. One not there yet is let through (it is checked each time it is read)."""
    for e in zone.get("probes") or ():
        if (st := hass.states.get(e)) is not None and probe_kind(st.attributes) is None:
            return {"probes": "probe_rain" if is_rain(st.attributes) else "probe_unit"}
    if (e := zone.get("run_time")) and (st := hass.states.get(e)) is not None \
            and st.attributes.get("unit_of_measurement") not in const.RUN_TIME_UNITS:
        return {"run_time": "run_time_unit"}                     # C-80: minutes, or no unit
    return {}


def _notify_schema(schema: vol.Schema, current: dict) -> vol.Schema:
    """The inputs form's last two fields: the safety message's notify action and its optional data (D-51)."""
    action, data = current.get("action"), current.get("data")
    return schema.extend({
        vol.Optional("notify_action", description={"suggested_value": action} if action else None):
            selector.TextSelector(),
        vol.Optional("notify_data", description={"suggested_value": data} if data else None):
            selector.ObjectSelector(),
    })


def _is_action(hass, action: str) -> bool:
    domain, _, service = action.partition(".")
    return bool(service) and hass.services.has_service(domain, service)


NOTIFY_DOMAINS = ("notify", "script")       # the safety message goes to a notify action or a script (C-86)


def _selector(f: F.Field):
    if f.kind in ("number", "integer"):
        return selector.NumberSelector(selector.NumberSelectorConfig(
            mode=selector.NumberSelectorMode.BOX, step=1 if f.kind == "integer" else "any",
            **({"unit_of_measurement": f.unit} if f.unit else {}),
            **({"min": f.low} if f.low is not None else {}), **({"max": f.high} if f.high is not None else {})))
    if f.kind == "boolean":
        return selector.BooleanSelector()
    if f.kind == "time":
        return selector.TimeSelector()
    if f.kind == "months":
        return selector.SelectSelector(selector.SelectSelectorConfig(
            options=[str(m) for m in range(1, 13)], multiple=True, translation_key="months",
            mode=selector.SelectSelectorMode.DROPDOWN))
    if f.kind == "choice":
        return selector.SelectSelector(selector.SelectSelectorConfig(
            options=[NONE, *f.choices], translation_key=f.key, mode=selector.SelectSelectorMode.DROPDOWN))
    return selector.TextSelector(selector.TextSelectorConfig(multiline=f.kind in ("rows", "monthly")))


def form_schema(specs: tuple[F.Field, ...], data: dict, zone: str | None = None,
                hidden: frozenset[str] = frozenset(), typed: dict | None = None) -> vol.Schema:
    """A group's form from the table. Each value in use is shown (a default too) as a suggestion, so a
    field emptied and saved goes back to its default. The site shows only what was set: an empty site
    value is Home Assistant's own, which the step's description gives. A form refused is shown again
    as it was `typed`."""
    out = {}
    for f in specs:
        if f.path in hidden:
            continue
        if typed is not None:
            value = typed.get(f.key)
        else:
            value = F.get(data, f.path, zone) if f.group == "site" else F.shown(data, f, zone)
            if f.kind == "choice" and value is None:
                value = NONE
            elif f.kind == "months" and value is not None:
                value = [str(m) for m in value]
            value = F.format_value(f, value)
        mark = vol.Required if f.required else vol.Optional
        out[mark(f.key, description={"suggested_value": value} if value is not None else None)] = _selector(f)
    return vol.Schema(out)


def window_year(hass: HomeAssistant, data: dict) -> night_mod.Year | None:
    """The window over the coming year at Home Assistant's location (F-220); None if the settings don't load."""
    from . import sun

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
    from . import sun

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


def _typed(value):
    return None if value == NONE else value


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


def _say(problems: list[F.Problem]) -> str:
    return "; ".join(f"{p.path or 'settings'}: {p.detail}" for p in problems)


class _Steps:
    """The steps both flows share: the group forms, the zones, the YAML step, the inputs."""

    settings: dict
    entities: dict
    zone_keys: list[str]
    zone_index: int = 0
    forms: bool = False                    # editing by forms: each part comes back to the menu (or goes on)
    creating: bool = False                 # a new entry: checked group by group, the whole at the inputs
    zone_edit: str | None = None           # the zone being edited (None: a new one)
    hidden: frozenset[str] = frozenset()   # settings the form mustn't write (the run maximum's update step)
    zones_numbered: int = 0                # F-225: the highest zone number given (never given again)
    site_warned: dict | None = None
    coverage_warned: dict | None = None       # the settings last warned of short coverage (F-227): kept if sent again
    tank_saved: bool = False                  # the tank's form was sent: a sensor kept on purpose (F-071)
    coverage_stored: str | None = None        # the warning the stored settings already had (the YAML route's)

    # --- the group forms ---

    async def _group(self, group: str, user_input: dict | None, zone: str | None = None) -> ConfigFlowResult:
        step = "zone_settings" if group == "zones" else group
        specs = tuple(f for f in F.in_group(group)              # a zone's key: given by number, never shown
                      if f.path not in self.hidden and not (group == "zones" and f.name == "key"))
        errors: dict[str, str] = {}
        error = ""
        if user_input is not None:
            data = F.copy(self.settings)
            new = zone is None and group == "zones"
            if new:
                zone, numbered = F.next_zone_key(data.get("zones") or [], self.zones_numbered)
                data.setdefault("zones", []).append({"key": zone})
            for edge in F.EDGES:                     # a window edge is saved whole, as the form shows it
                if any(F.edge_of(f.path) == edge for f in specs):
                    F.replace_edge(data, edge)
            problems = [p for f in specs if (p := F.apply(data, f, _typed(user_input.get(f.key)), zone))]
            if not problems and not errors:
                if self.creating:                                        # group by group; all at the inputs
                    problems = [p for p in F.check(data, home_site(self.hass)) if self._ours(p, group)]
                else:                                                    # only what this save adds
                    problems = F.new_problems(self.settings, data, home_site(self.hass))
                if not problems and group == "window":                # only what this save adds, too
                    had = {q.code for q in window_problems(self.hass, self.settings)}
                    problems = [q for q in window_problems(self.hass, data) if q.code not in had]
            if not problems and group == "zones":            # only a clash this save adds, as for the rest
                had = {p.path for p in _same_ids(self.settings)}
                problems = [p for p in _same_ids(data) if p.path not in had]
            for p in problems:
                errors[self._key(p, specs)] = p.code
            error = _say(problems)
            if not errors and group == "site" and (far := F.site_far(data, home_site(self.hass))) \
                    and data.get("site") not in (self.site_warned, self.settings.get("site")):
                self.site_warned = data.get("site")                          # said once; saved if sent again
                error = f"{far:.0f} km from Home Assistant's location, where sunrise comes from"
                errors["base"] = "site_far"
            if not errors and group in ("tank", "window") and not self.creating and data != self.coverage_warned \
                    and (warn := coverage_warning(self.hass, data)) \
                    and warn != coverage_warning(self.hass, self.settings):         # only what this save changes
                self.coverage_warned = F.copy(data)                          # said once; saved if sent again
                error, errors["base"] = warn, "coverage_short"
            if not errors:
                self.settings = data
                self.tank_saved = self.tank_saved or group == "tank"
                if new:
                    self.zones_numbered = numbered
                return await (self._zone_saved(zone) if group == "zones" else self._next())
            if new:
                zone = None
        return self.async_show_form(
            step_id=step, data_schema=form_schema(specs, self.settings, zone, self.hidden, user_input), errors=errors,
            description_placeholders={"error": error, "zone": self._zone_name(zone), **self._site_text(),
                                      "window_year": window_text(self.hass, self.settings) if group == "window"
                                      else ""})

    def _zone_name(self, key: str | None) -> str:
        """A zone as shown: by its name, never its key (F-225)."""
        return next((str(z.get("name") or "") for z in self.settings.get("zones") or [] if z.get("key") == key), "")

    def _ours(self, p: F.Problem, group: str) -> bool:
        """A new entry is checked group by group: only this group's problems (all of them at the inputs)."""
        if not self.creating:
            return True
        try:
            return F.field(p.path).group == group
        except ValueError:
            return p.path.split(".")[0] == group

    @staticmethod
    def _key(p: F.Problem, specs) -> str:
        try:
            f = F.field(p.path)
        except ValueError:
            return "base"
        return f.key if f in specs else "base"

    def _site_text(self) -> dict:
        used = F.resolve(self.settings, home_site(self.hass))["site"]
        src = F.site_source(self.settings)
        return {"site": ", ".join(f"{k} {used[k]:g} ({'set here' if src[k] == 'settings' else 'Home Assistant'})"
                                  for k in ("latitude", "longitude", "elevation_m"))}

    async def async_step_site(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self._group("site", user_input)

    async def async_step_tariff(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self._group("tariff", user_input)

    async def async_step_budget(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self._group("budget", user_input)

    async def async_step_tank(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self._group("tank", user_input)

    async def async_step_waits(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self._group("waits", user_input)

    async def async_step_window(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self._group("window", user_input)

    async def async_step_probes(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Soil probes (F-221): in Configure only; setup leaves them at the default."""
        return await self._group("probes", user_input)

    # --- zones ---

    async def async_step_zone_add(self, user_input: dict | None = None) -> ConfigFlowResult:
        self.zone_edit = None
        return await self.async_step_zone_settings()

    async def async_step_zone_settings(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self._group("zones", user_input, self.zone_edit)

    async def async_step_zones(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Pick a zone, and edit, remove or move it up; or add one."""
        zones = self.settings.get("zones") or []
        keys = [z["key"] for z in zones]
        errors, error = {}, ""
        if user_input is not None:
            action, key = user_input["action"], user_input.get("zone")
            if action == "add":
                return await self.async_step_zone_add()
            if key not in keys:
                errors["zone"] = "unknown_zone"
            elif action == "edit":
                self.zone_edit = key
                return await self.async_step_zone_settings()
            elif action == "up":
                i = keys.index(key)
                zones = self.settings["zones"]
                if i:
                    zones[i - 1], zones[i] = zones[i], zones[i - 1]
                return await self._next()
            elif key in self._tonight():
                errors["zone"] = "zone_in_tonight"
            else:                                                            # remove
                data = F.copy(self.settings)
                data["zones"] = [z for z in data["zones"] if z["key"] != key]
                if problems := F.check(data, home_site(self.hass)):
                    errors["zone"], error = problems[0].code, _say(problems)
                else:
                    self.settings = data
                    self.entities.get("zones", {}).pop(key, None)
                    return await self._next()
        schema = vol.Schema({
            vol.Optional("zone", description={"suggested_value": keys[0]} if keys else None):   # shown by name
                selector.SelectSelector(selector.SelectSelectorConfig(options=[
                    selector.SelectOptionDict(value=z["key"], label=str(z.get("name") or z["key"])) for z in zones]
                    or [NONE])),
            vol.Required("action", default="edit"): selector.SelectSelector(selector.SelectSelectorConfig(
                options=["edit", "add", "up", "remove"], translation_key="zone_action")),
        })
        return self.async_show_form(step_id="zones", data_schema=schema, errors=errors,
                                    description_placeholders={"error": error})

    async def _zone_saved(self, key: str) -> ConfigFlowResult:
        """A zone's settings saved: its inputs next."""
        self.zone_edit = key
        self.zone_keys, self.zone_index = [key], 0
        return await self.async_step_zone()

    # --- the YAML step (advanced) ---

    async def async_step_settings(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        if user_input is not None:
            known = None if self.creating else {z.get("key") for z in self.settings.get("zones") or []}
            pasted, numbered, refused = F.number_zones(user_input["settings"], known, self.zones_numbered)
            zs = pasted.get("zones") if isinstance(pasted, dict) else None
            keys = {z.get("key") for z in (zs if isinstance(zs, list) else []) if isinstance(z, dict)
                    and isinstance(z.get("key"), str)}
            if refused:                                         # F-225: a key isn't changed here either
                errors["settings"] = "invalid_settings"
                placeholders["error"] = _say(refused)
            elif gone := sorted(self._tonight() - keys):
                errors["settings"] = "invalid_settings"
                placeholders["error"] = f"zones {', '.join(gone)}: tonight's night still needs them; remove after it"
            elif problems := F.check(pasted, home_site(self.hass)) or _same_ids(pasted) or \
                    window_problems(self.hass, upgrade(pasted)):
                errors["settings"] = "invalid_settings"
                placeholders["error"] = _say(problems)
            else:
                self.settings, self.zones_numbered = upgrade(pasted), numbered
                self.zone_keys = [z["key"] for z in self.settings["zones"]]
                self.forms = False                                  # today's route: inputs, every zone, saved
                return await self.async_step_inputs()
        schema = vol.Schema({vol.Required("settings", default=self.settings or {}): selector.ObjectSelector()})
        return self.async_show_form(step_id="settings", data_schema=schema, errors=errors,
                                    description_placeholders=placeholders)

    # --- inputs ---

    async def async_step_inputs(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors = {}
        error = ""
        if user_input is not None:
            user_input = dict(user_input)
            notify = {"action": user_input.pop("notify_action", None) or None,
                      "data": user_input.pop("notify_data", None) or None}
            self.entities = {**user_input, "zones": self.entities.get("zones", {})}
            if notify["action"]:                                       # D-51: the safety message
                self.entities["notify"] = {k: v for k, v in notify.items() if v}
            weather = self.hass.states.get(user_input.get("forecast") or "")
            if notify["action"] and notify["action"].partition(".")[0] not in NOTIFY_DOMAINS:
                errors["notify_action"] = "not_a_notify_action"
            elif notify["action"] and not _is_action(self.hass, notify["action"]):
                errors["notify_action"] = "unknown_action"
            elif notify["data"] is not None and not isinstance(notify["data"], dict):
                errors["notify_data"] = "notify_data"
            elif rain.source(user_input) is None:                     # a gauge or the forecast (F-223, D-42)
                errors["base"] = "no_rain_source"
            elif weather and not rain.offers_hourly(weather.attributes.get("supported_features")):
                errors["forecast"] = "no_hourly_forecast"
            elif tank_count_problems(self.settings, self.entities):
                errors["base"] = "tank_needs_a_count"
            elif meter_place_problems(self.settings, self.entities):
                errors["base"] = "meter_needs_a_place"
            elif problems := meter_estimate_problems(self.settings, self.entities):
                errors["base"], error = problems[0].code, _say(problems)
            elif (self.creating or not self.forms) and self.settings != self.coverage_warned \
                    and (warn := coverage_warning(self.hass, self.settings)) \
                    and warn != self.coverage_stored:                       # the whole settings: once, if new
                self.coverage_warned = F.copy(self.settings)
                errors["base"], error = "coverage_short", warn
            elif self.forms and self.creating and (problems := F.check(self.settings, home_site(self.hass))):
                errors["base"], error = "invalid_settings", _say(problems)     # a new entry: the whole, last
            elif self.forms:
                self.inputs_done = True
                return await self._next()
            else:
                self.zone_index = 0
                return await self.async_step_zone()
        return self.async_show_form(step_id="inputs", data_schema=_notify_schema(
            _schema(input_table.GLOBAL, self.entities), self.entities.get("notify") or {}),
            errors=errors, description_placeholders={"error": error})

    async def async_step_zone(self, user_input: dict | None = None) -> ConfigFlowResult:
        zones = self.entities.setdefault("zones", {})
        errors = {}
        if user_input is not None:
            if bad := _zone_unit_problems(self.hass, user_input):
                errors = bad
            elif problems := meter_estimate_problems(self.settings, {"zones": {
                    self.zone_keys[self.zone_index]: user_input}}):
                errors = {"base": problems[0].code}
            else:
                zones[self.zone_keys[self.zone_index]] = user_input
                self.zone_index += 1
        if self.zone_index == len(self.zone_keys):
            keys = [z["key"] for z in self.settings["zones"]]
            self.entities["zones"] = {k: zones[k] for k in keys if k in zones}   # zones removed from settings go
            return await self._next() if self.forms else self._finish()
        key = self.zone_keys[self.zone_index]
        name = next(z.get("name", key) for z in self.settings["zones"] if z["key"] == key)
        shown = user_input if errors else zones.get(key, {})
        return self.async_show_form(step_id="zone", data_schema=_schema(input_table.ZONE, shown), errors=errors,
                                    description_placeholders={"zone": name})

    def _numbered(self) -> dict:
        """Stored beside the settings once a zone was numbered (F-225), so no number is given twice."""
        return {"zones_numbered": self.zones_numbered} if self.zones_numbered else {}

    def _tonight(self) -> set[str]:
        """The zones tonight's night still needs (owes, or runs a pass of): not to be removed until it ends."""
        return set()

    async def _next(self) -> ConfigFlowResult:
        raise NotImplementedError

    def _finish(self) -> ConfigFlowResult:
        raise NotImplementedError


class SprinkOMaticConfigFlow(_Steps, ConfigFlow, domain=DOMAIN):
    """Created in Off: there is no way to create it in another mode. By forms, one group after another,
    then the zones (at least one) and the inputs; or the settings pasted as YAML."""

    VERSION = 1
    MINOR_VERSION = ENTRY_MINOR_VERSION

    def __init__(self) -> None:
        self.settings, self.entities, self.zone_keys = {}, {}, []
        self.queue: list[str] = []
        self.creating, self.inputs_done = True, False

    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        defaults = await async_read_defaults(self.hass)
        self.settings = upgrade(defaults.get("settings", {}))          # a file from an older version too
        self.settings, self.zones_numbered, _ = F.number_zones(self.settings, None, 0)   # keyless: numbered
        self.entities = defaults.get("entities", {})
        return self.async_show_menu(step_id="user", menu_options=["forms", "settings"])

    async def async_step_forms(self, user_input: dict | None = None) -> ConfigFlowResult:
        self.forms = True
        self.queue = [*FORM_GROUPS[1:], "zones"]
        return await self.async_step_site()

    async def _next(self) -> ConfigFlowResult:
        if self.queue:
            step = self.queue.pop(0)
            if step == "zones":
                return await (self.async_step_more_zones() if self.settings.get("zones")
                              else self.async_step_zone_add())
            return await getattr(self, f"async_step_{step}")()
        if self.inputs_done:
            return self._finish()
        return await self.async_step_more_zones()

    async def async_step_more_zones(self, user_input: dict | None = None) -> ConfigFlowResult:
        """After a zone: another, or on to the inputs. A zone from the defaults file is listed here too."""
        missing = [z["key"] for z in self.settings["zones"] if z["key"] not in self.entities.get("zones", {})]
        if missing:                                                 # every zone needs its valve
            self.zone_keys, self.zone_index = missing, 0
            return await self.async_step_zone()
        return self.async_show_menu(step_id="more_zones", menu_options=["zone_add", "inputs"],
                                    description_placeholders={
                                        "zones": ", ".join(z.get("name", z["key"]) for z in self.settings["zones"])})

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(title=NAME, data={},
                                       options={"settings": F.minimal(self.settings), "entities": self.entities,
                                                **self._numbered()})

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry) -> "SprinkOMaticOptionsFlow":
        return SprinkOMaticOptionsFlow()


class SprinkOMaticOptionsFlow(_Steps, OptionsFlowWithReload):
    """A menu of the groups, each a form that comes back to it; Save saves (each form was checked whole).
    Saving reloads the entry (a second; no restart). The YAML step keeps today's route: settings, inputs,
    every zone's inputs, saved."""

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        stored = self.config_entry.options.get("settings", {})
        # every setting, those the entry predates included (with their defaults), so each can be seen and set;
        # the site only as set: an empty value is Home Assistant's own (F-222)
        self.settings = codec.dump(Settings.from_dict(F.resolve(stored, home_site(self.hass))))
        site = {k: v for k, v in (stored.get("site") or {}).items() if v is not None}
        self.settings.pop("site")
        if site:
            self.settings["site"] = site
        self.hid_block_max = _block_max_pending(self.config_entry)
        if self.hid_block_max:
            del self.settings["waits"]["block_max_min"]     # not the form's to write: the update step's
            self.hidden = frozenset({"waits.block_max_min"})
        self.entities = json.loads(json.dumps(self.config_entry.options.get("entities", {})))
        self.tank_stored = self._tank_part()
        self.coverage_stored = coverage_warning(self.hass, self.settings)
        self.zones_numbered = F.highest_zone(self.settings.get("zones") or [],
                                             self.config_entry.options.get("zones_numbered", 0))
        self.zone_keys = []
        return await self._next()

    async def _next(self) -> ConfigFlowResult:
        self.forms = True
        return self.async_show_menu(step_id="init", menu_options=[
            *FORM_GROUPS[:2], "zones", *FORM_GROUPS[2:], "probes", "inputs", "settings", "save"],
            description_placeholders=self._site_text())

    async def async_step_save(self, user_input: dict | None = None) -> ConfigFlowResult:
        """The whole settings checked, then saved; what is still refused is named (sent again: the menu)."""
        if user_input is not None:
            return await self._next()
        if problems := F.check(self.settings, home_site(self.hass)) \
                or tank_count_problems(self.settings, self.entities) \
                or meter_place_problems(self.settings, self.entities) \
                or meter_estimate_problems(self.settings, self.entities):
            return self.async_show_form(step_id="save", data_schema=vol.Schema({}),
                                        errors={"base": "invalid_settings"},
                                        description_placeholders={"error": _say(problems)})
        return self._finish()

    def _tonight(self) -> set[str]:
        rt = getattr(self.config_entry, "runtime_data", None)
        return night_mod.needs(rt.state.night) if rt is not None and rt.state is not None else set()

    def _tank_part(self) -> dict:
        """What Tank full's word against the level sensor stands on (F-071)."""
        return F.copy({"tank": Settings.from_dict(F.resolve(self.settings, home_site(self.hass))).tank,
                       "level": self.entities.get("tank_level")})

    def _finish(self) -> ConfigFlowResult:
        # a form opened while the update step waited showed no run maximum: keep the one stored since.
        # A form that showed it and comes back without it was emptied by the owner: the default.
        stored = (self.config_entry.options.get("settings", {}).get("waits") or {}).get("block_max_min")
        waits = self.settings.setdefault("waits", {})
        if self.hid_block_max and "block_max_min" not in waits and stored is not None:
            waits["block_max_min"] = stored
        rt = getattr(self.config_entry, "runtime_data", None)
        if rt is not None and rt.state is not None and self.coverage_warned is not None:
            try:                                            # saved past the coverage warning: dismissed (D-62)
                rt.accept_coverage(Settings.from_dict(F.resolve(self.settings, home_site(self.hass))))
            except (KeyError, TypeError, ValueError):
                pass
        if rt is not None and rt.state is not None and (self.tank_saved or self._tank_part() != self.tank_stored):
            rt.heed_tank_sensor()
        settings = F.minimal(self.settings)                 # only what differs from the defaults
        if self.hid_block_max and "block_max_min" not in waits:
            settings.setdefault("waits", {})               # the update step still to write it
        return self.async_create_entry(data={"settings": settings, "entities": self.entities, **self._numbered()})


def _block_max_pending(entry: ConfigEntry) -> bool:
    """An install made before the run maximum whose update step hasn't settled it (runtime.py)."""
    return block_max_pending(entry.minor_version, ENTRY_MINOR_VERSION,
                             entry.options.get("settings", {}).get("waits") or {})
