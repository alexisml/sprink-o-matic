from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import ServiceValidationError

from .const import AVAILABLE_MODES
from .core.model import Care, Mode
from .entity import SprinkEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities([ModeSelect(rt, entry.entry_id, "mode"), CareSelect(rt, entry.entry_id, "budget_care")])


class ModeSelect(SprinkEntity, SelectEntity):
    """Off / Dry run / Live; this build offers what it can run (const.AVAILABLE_MODES)."""

    platform_domain = "select"
    _attr_options = [m.value for m in AVAILABLE_MODES]

    @property
    def current_option(self) -> str:
        return self.runtime.state.mode.value

    async def async_select_option(self, option: str) -> None:
        """D-47: only an administrator changes the mode (a call with no user, an automation's or the
        system's, is let through: making automations is an administrator's already)."""
        user_id = self._context.user_id if self._context else None
        if user_id and (user := await self.hass.auth.async_get_user(user_id)) and not user.is_admin:
            raise ServiceValidationError(translation_domain="sprink_o_matic", translation_key="admin_only")
        self.runtime.set(mode=Mode(option))


class CareSelect(SprinkEntity, SelectEntity):
    platform_domain = "select"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [c.value for c in Care]

    @property
    def current_option(self) -> str:
        return self.runtime.state.care.value

    async def async_select_option(self, option: str) -> None:
        self.runtime.set(care=Care(option))
