"""Config and options flows: the settings (one object, edited as YAML) and
the entity map (selectors). Both prefill from an optional defaults file when
one is present, so nothing site-specific lives in the code."""
from __future__ import annotations

import json

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import DEFAULTS_FILE, DOMAIN, ENTRY_MINOR_VERSION, NAME
from .core import codec, input_table, rain
from .core.model import Settings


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
    """One entity selector per input of the table; its help text is the translation of the same key."""
    fields = {}
    for spec in specs:
        default = current.get(spec.key)
        mark = vol.Required if spec.required else vol.Optional
        fields[mark(spec.key, **({"default": default} if default else {}))] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=list(spec.domains), multiple=spec.multiple))
    return vol.Schema(fields)


class _Steps:
    """The three steps both flows share: settings, then global inputs, then
    one step per zone."""

    settings: dict
    entities: dict
    zone_keys: list[str]
    zone_index: int = 0

    async def async_step_settings(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        if user_input is not None:
            try:
                parsed = Settings.from_dict(user_input["settings"])
                if problems := parsed.form_errors():           # stored ones still load; new ones are refused
                    raise ValueError("; ".join(problems))
            except (ValueError, TypeError, KeyError) as err:
                errors["settings"] = "invalid_settings"
                placeholders["error"] = str(err)
            else:
                self.settings = user_input["settings"]
                self.zone_keys = [z.key for z in parsed.zones]
                return await self.async_step_inputs()
        schema = vol.Schema({vol.Required("settings", default=self.settings or {}): selector.ObjectSelector()})
        return self.async_show_form(step_id="settings", data_schema=schema, errors=errors,
                                    description_placeholders=placeholders)

    async def async_step_inputs(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            self.entities = {**user_input, "zones": self.entities.get("zones", {})}
            weather = self.hass.states.get(user_input.get("forecast") or "")
            if rain.source(user_input) is None:                     # a gauge or the forecast (F-223, D-42)
                errors["base"] = "no_rain_source"
            elif weather and not rain.offers_hourly(weather.attributes.get("supported_features")):
                errors["forecast"] = "no_hourly_forecast"
            else:
                self.zone_index = 0
                return await self.async_step_zone()
        return self.async_show_form(step_id="inputs", data_schema=_schema(input_table.GLOBAL, self.entities),
                                    errors=errors)

    async def async_step_zone(self, user_input: dict | None = None) -> ConfigFlowResult:
        zones = self.entities["zones"]
        if user_input is not None:
            zones[self.zone_keys[self.zone_index]] = user_input
            self.zone_index += 1
        if self.zone_index == len(self.zone_keys):
            self.entities["zones"] = {k: zones[k] for k in self.zone_keys}     # zones removed from settings go
            return self._finish()
        key = self.zone_keys[self.zone_index]
        name = next(z["name"] for z in self.settings["zones"] if z["key"] == key)
        return self.async_show_form(step_id="zone", data_schema=_schema(input_table.ZONE, zones.get(key, {})),
                                    description_placeholders={"zone": name})

    def _finish(self) -> ConfigFlowResult:
        raise NotImplementedError


class SprinkOMaticConfigFlow(_Steps, ConfigFlow, domain=DOMAIN):
    """Created in Off: there is no way to create it in another mode."""

    VERSION = 1
    MINOR_VERSION = ENTRY_MINOR_VERSION

    def __init__(self) -> None:
        self.settings, self.entities, self.zone_keys = {}, {}, []

    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        defaults = await async_read_defaults(self.hass)
        self.settings = defaults.get("settings", {})
        self.entities = defaults.get("entities", {})
        return await self.async_step_settings()

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(title=NAME, data={},
                                       options={"settings": self.settings, "entities": self.entities})

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry) -> "SprinkOMaticOptionsFlow":
        return SprinkOMaticOptionsFlow()


class SprinkOMaticOptionsFlow(_Steps, OptionsFlowWithReload):
    """Same steps, prefilled with the entry's current options. Saving reloads
    the entry (a second; no restart)."""

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        # every setting, those the entry predates included (with their defaults), so each can be seen and set
        self.settings = codec.dump(Settings.from_dict(self.config_entry.options.get("settings", {})))
        self.hid_block_max = _block_max_pending(self.config_entry)
        if self.hid_block_max:
            del self.settings["waits"]["block_max_min"]     # not the form's to write: the update step's
        self.entities = json.loads(json.dumps(self.config_entry.options.get("entities", {})))
        self.zone_keys = []
        return await self.async_step_settings()

    def _finish(self) -> ConfigFlowResult:
        # a form opened while the update step waited showed no run maximum: keep the one stored since.
        # A form that showed it and comes back without it was emptied by the owner: the default.
        stored = (self.config_entry.options.get("settings", {}).get("waits") or {}).get("block_max_min")
        waits = self.settings.setdefault("waits", {})
        if self.hid_block_max and "block_max_min" not in waits and stored is not None:
            waits["block_max_min"] = stored
        return self.async_create_entry(data={"settings": self.settings, "entities": self.entities})


def _block_max_pending(entry: ConfigEntry) -> bool:
    """An install made before the run maximum whose update step hasn't settled it (runtime.py)."""
    stored = entry.options.get("settings", {}).get("waits") or {}
    return entry.minor_version < ENTRY_MINOR_VERSION and "block_max_min" not in stored

