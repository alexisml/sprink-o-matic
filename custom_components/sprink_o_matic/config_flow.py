"""Config and options flows (F-226, D-45).

The settings are edited as forms, one per group, generated from the settings table (`core/fields.py`): the
same table the panel will use, so no field is written twice. Each form is checked when saved, with the reason
under the field; the checks, and what is stored, are the draft's (`settings_edit.py`). Pasting the whole
settings as YAML stays, as the advanced route. The entity map is one form of selectors, plus one per zone.
Both flows prefill from an optional defaults file when one is present, so nothing site-specific lives in the
code. The settings stay in the config entry.
"""
from __future__ import annotations

import json
from collections.abc import Container

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import DEFAULTS_FILE, DOMAIN, ENTRY_MINOR_VERSION, NAME
from .core import coverage, input_table, soil
from .core import fields as F
from .core.messages import Message, Name, figure, render
from .core.model import upgrade
from .settings_edit import Draft, coverage_warning, home_site, window_says, zone_of
from .words import EDITED, async_table

FORM_GROUPS = ("site", "tariff", "budget", "tank", "waits", "window")      # zones have steps of their own
INPUT_KEYS = {i.key for i in input_table.GLOBAL} | {"notify_action", "notify_data"}
ZONE_INPUT_KEYS = {i.key for i in input_table.ZONE}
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


def _notify_schema(schema: vol.Schema, current: dict) -> vol.Schema:
    """The inputs form's last two fields: the safety message's notify action and its optional data (D-51)."""
    action, data = current.get("action"), current.get("data")
    return schema.extend({
        vol.Optional("notify_action", description={"suggested_value": action} if action else None):
            selector.TextSelector(),
        vol.Optional("notify_data", description={"suggested_value": data} if data else None):
            selector.ObjectSelector(),
    })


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
                typed: dict | None = None) -> vol.Schema:
    """A group's form from the table. Each value in use is shown (a default too) as a suggestion, so a
    field emptied and saved goes back to its default. The site shows only what was set: an empty site
    value is Home Assistant's own, which the step's description gives. A form refused is shown again
    as it was `typed`."""
    out = {}
    for f in specs:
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


def _typed(value):
    return None if value == NONE else value


class _Steps:
    """The steps both flows share: the group forms, the zones, the YAML step, the inputs."""

    draft: Draft
    table: dict[str, str]                  # the sentences and the forms' names, in Home Assistant's language
    zone_keys: list[str]
    zone_index: int = 0
    forms: bool = False                    # editing by forms: each part comes back to the menu (or goes on)
    zone_edit: str | None = None           # the zone being edited (None: a new one)
    site_warned: dict | None = None
    coverage_warned: dict | None = None       # the settings last warned of short coverage (F-227): kept if sent again
    coverage_stored: list[Message] = []       # the warning the stored settings already had (the YAML route's)

    async def _open(self, draft: Draft) -> None:
        self.draft, self.zone_keys = draft, []
        self.table = await async_table(self.hass, self.hass.config.language, EDITED)

    def _text(self, says: list[Message], between: str = " ") -> str:
        return between.join(render(m, self.table) for m in says)

    # --- the group forms ---

    async def _group(self, group: str, user_input: dict | None, zone: str | None = None) -> ConfigFlowResult:
        step = "zone_settings" if group == "zones" else group
        draft, specs = self.draft, self.draft.fields(group)
        errors: dict[str, str] = {}
        error = ""
        if user_input is not None:
            change = draft.change(group, {k: _typed(v) for k, v in user_input.items()}, zone)
            errors, error = self._refused(change.problems, {f.key for f in specs}, change.zone)
            site = change.settings.get("site")
            if not errors and (far := draft.site_far(change)) and site != self.site_warned:
                self.site_warned = site                                      # said once; saved if sent again
                error = self._text([far])
                errors["base"] = "site_far"
            if not errors and change.settings != self.coverage_warned and (short := draft.coverage_short(change)):
                self.coverage_warned = F.copy(change.settings)               # said once; saved if sent again
                error, errors["base"] = self._text(coverage.says(short)), "coverage_short"
            if not errors:
                draft.take(change)
                return await (self._zone_saved(change.zone) if group == "zones" else self._next())
        return self.async_show_form(
            step_id=step, data_schema=form_schema(specs, draft.settings, zone, user_input), errors=errors,
            description_placeholders={"error": error, "zone": self._zone_name(zone), **self._site_text(),
                                      "window_year": self._text(window_says(self.hass, draft.settings))
                                      if group == "window" else "",
                                      "soil": self._text(soil.says(draft.settings), "\n\n")
                                      if group == "waits" else ""})

    def _refused(self, problems: list[F.Problem], keys: Container[str], zone: str | None = None
                 ) -> tuple[dict[str, str], str]:
        """The form's errors, each under its field when the form has it, and their text; `zone`: the form's own."""
        errors = {}
        for p in problems:
            try:
                key = F.field(p.path).key
            except ValueError:
                key = p.path.split(".")[-1]
            errors[key if key in keys else "base"] = p.code
        return errors, self._text([self.draft.says(problems, zone)])

    def _zone_name(self, key: str | None) -> str:
        """A zone as shown: by its name (F-225); its key only while a defaults file gives it none."""
        return next((str(z.get("name") or key) for z in self.draft.zones if z.get("key") == key), "")

    def _site_text(self) -> dict:
        used = F.resolve(self.draft.settings, home_site(self.hass))["site"]
        src = F.site_source(self.draft.settings)
        return {"site": self._text([Message(f"settings.site.{where}", {
            "name": Name(f"options.step.site.data.site_{k}"), "value": figure(used[k], "g")})
            for k, where in src.items()], ", ")}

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

    async def async_step_home(self, user_input: dict | None = None) -> ConfigFlowResult:
        """The figures on the panel's Home (D-73): in Configure only, as the probes."""
        return await self._group("home", user_input)

    # --- zones ---

    async def async_step_zone_add(self, user_input: dict | None = None) -> ConfigFlowResult:
        self.zone_edit = None
        return await self.async_step_zone_settings()

    async def async_step_zone_settings(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self._group("zones", user_input, self.zone_edit)

    async def async_step_zones(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Pick a zone, and edit, remove or move it up; or add one."""
        zones = self.draft.zones
        keys = [z["key"] for z in zones]
        errors = {}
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
                self.draft.move_up(key)
                return await self._next()
            elif problems := self.draft.remove_zone(key):
                errors["zone"] = problems[0].code                  # says it all
            else:
                return await self._next()
        schema = vol.Schema({
            vol.Optional("zone", description={"suggested_value": keys[0]} if keys else None):   # shown by name
                selector.SelectSelector(selector.SelectSelectorConfig(options=[
                    selector.SelectOptionDict(value=z["key"], label=str(z.get("name") or z["key"])) for z in zones]
                    or [NONE])),
            vol.Required("action", default="edit"): selector.SelectSelector(selector.SelectSelectorConfig(
                options=["edit", "add", "up", "remove"], translation_key="zone_action")),
        })
        return self.async_show_form(step_id="zones", data_schema=schema, errors=errors)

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
            if problems := self.draft.paste(user_input["settings"]):
                errors["settings"] = "invalid_settings"
                placeholders["error"] = self._text([F.refusal(problems)])    # by path, as in the YAML
            else:
                self.zone_keys = [z["key"] for z in self.draft.zones]
                self.forms = False                                  # today's route: inputs, every zone, saved
                return await self.async_step_inputs()
        schema = vol.Schema({vol.Required("settings", default=self.draft.settings or {}): selector.ObjectSelector()})
        return self.async_show_form(step_id="settings", data_schema=schema, errors=errors,
                                    description_placeholders=placeholders)

    # --- inputs ---

    async def async_step_inputs(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors = {}
        error = ""
        if user_input is not None:
            settings = self.draft.settings
            if problems := self.draft.set_inputs(user_input):
                errors, text = self._refused(problems, INPUT_KEYS)
                error = text if zone_of(problems[0]) else ""      # which zone; else the code says it
            elif (self.draft.new or not self.forms) and settings != self.coverage_warned \
                    and (warn := coverage_warning(self.hass, settings)) \
                    and warn != self.coverage_stored:                       # the whole settings: once, if new
                self.coverage_warned = F.copy(settings)
                errors["base"], error = "coverage_short", self._text(warn)
            elif self.forms and self.draft.new and (problems := self.draft.problems()):
                errors["base"], error = "invalid_settings", self._text([self.draft.says(problems)])  # a new one: last
            elif self.forms:
                self.inputs_done = True
                return await self._next()
            else:
                self.zone_index = 0
                return await self.async_step_zone()
        return self.async_show_form(step_id="inputs", data_schema=_notify_schema(
            _schema(input_table.GLOBAL, self.draft.entities), self.draft.entities.get("notify") or {}),
            errors=errors, description_placeholders={"error": error})

    async def async_step_zone(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            errors, _ = self._refused(self.draft.set_zone_inputs(self.zone_keys[self.zone_index], user_input),
                                      ZONE_INPUT_KEYS)
            if not errors:
                self.zone_index += 1
        if self.zone_index == len(self.zone_keys):
            self.draft.drop_stray_inputs()
            return await (self._next() if self.forms else self._done())
        key = self.zone_keys[self.zone_index]
        shown = user_input if errors else self.draft.entities.get("zones", {}).get(key, {})
        return self.async_show_form(step_id="zone", data_schema=_schema(input_table.ZONE, shown), errors=errors,
                                    description_placeholders={"zone": self._zone_name(key)})

    async def _next(self) -> ConfigFlowResult:
        raise NotImplementedError

    async def _done(self) -> ConfigFlowResult:
        """The YAML's route, at its end."""
        return self._finish()

    def _finish(self) -> ConfigFlowResult:
        raise NotImplementedError


class SprinkOMaticConfigFlow(_Steps, ConfigFlow, domain=DOMAIN):
    """Created in Off: there is no way to create it in another mode. By forms, one group after another,
    then the zones (at least one) and the inputs; or the settings pasted as YAML."""

    VERSION = 1
    MINOR_VERSION = ENTRY_MINOR_VERSION

    def __init__(self) -> None:
        self.queue: list[str] = []
        self.inputs_done = False

    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        defaults = await async_read_defaults(self.hass)
        settings = upgrade(defaults.get("settings", {}))               # a file from an older version too
        settings, numbered, _ = F.number_zones(settings, None, 0)      # keyless: numbered
        await self._open(Draft(self.hass, settings, defaults.get("entities", {}), numbered=numbered))
        return self.async_show_menu(step_id="user", menu_options=["forms", "settings"])

    async def async_step_forms(self, user_input: dict | None = None) -> ConfigFlowResult:
        self.forms = True
        self.queue = [*FORM_GROUPS[1:], "zones"]
        return await self.async_step_site()

    async def _next(self) -> ConfigFlowResult:
        if self.queue:
            step = self.queue.pop(0)
            if step == "zones":
                return await (self.async_step_more_zones() if self.draft.zones
                              else self.async_step_zone_add())
            return await getattr(self, f"async_step_{step}")()
        if self.inputs_done:
            return self._finish()
        return await self.async_step_more_zones()

    async def async_step_more_zones(self, user_input: dict | None = None) -> ConfigFlowResult:
        """After a zone: another, or on to the inputs. A zone from the defaults file is listed here too."""
        missing = [z["key"] for z in self.draft.zones if z["key"] not in self.draft.entities.get("zones", {})]
        if missing:                                                 # every zone needs its valve
            self.zone_keys, self.zone_index = missing, 0
            return await self.async_step_zone()
        return self.async_show_menu(step_id="more_zones", menu_options=["zone_add", "inputs"],
                                    description_placeholders={
                                        "zones": ", ".join(z.get("name", z["key"]) for z in self.draft.zones)})

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(title=NAME, data={}, options=self.draft.options())

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry) -> "SprinkOMaticOptionsFlow":
        return SprinkOMaticOptionsFlow()


class SprinkOMaticOptionsFlow(_Steps, OptionsFlowWithReload):
    """A menu of the groups, each a form that comes back to it; Save saves (each form was checked whole).
    Saving reloads the entry (a second; no restart). The YAML step keeps today's route: settings, inputs,
    every zone's inputs, saved. What the save does to tonight is asked first, as in the panel (D-68)."""

    asked: list[Message]                   # the question on screen: a yes is to it only

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        await self._open(Draft.of(self.hass, self.config_entry))
        self.coverage_stored = coverage_warning(self.hass, self.draft.settings)
        return await self._next()

    async def _next(self) -> ConfigFlowResult:
        self.forms = True
        return self.async_show_menu(step_id="init", menu_options=[
            *FORM_GROUPS[:2], "zones", *FORM_GROUPS[2:], "probes", "home", "inputs", "settings", "save"],
            description_placeholders={"left_out": self._text(self.draft.says_left_out()), **self._site_text()})

    async def async_step_save(self, user_input: dict | None = None) -> ConfigFlowResult:
        """The whole settings checked, then saved; what is still refused is named (sent again: the menu)."""
        if user_input is not None:
            return await self._next()
        self.asked = []
        return await self.async_step_ask()

    async def async_step_ask(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Saved, unless the save asks something not answered yet. Everything is looked at again after the answer: the
        night, a force or the settings may have changed while the question was on screen."""
        if self.draft.stale:
            return self.async_abort(reason="stale")
        if problems := self.draft.problems():
            return self.async_show_form(step_id="save", data_schema=vol.Schema({}),
                                        errors={"base": "invalid_settings"},
                                        description_placeholders={"error": self._text([self.draft.says(problems)])})
        if (asks := self.draft.asks()) and asks != self.asked:
            self.asked = asks
            return self.async_show_menu(step_id="ask", menu_options=["store", "back"],
                                        description_placeholders={"asks": self._text(asks, "\n\n")})
        return self._finish()

    async def async_step_store(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Yes to the question."""
        return await self.async_step_ask()

    async def async_step_back(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Not saved: the parts again, with what was changed."""
        return await self._next()

    async def _done(self) -> ConfigFlowResult:
        return await self.async_step_save()

    def _finish(self) -> ConfigFlowResult:
        self.draft.tell_runtime(coverage_accepted=self.coverage_warned is not None)
        return self.async_create_entry(data=self.draft.options())
