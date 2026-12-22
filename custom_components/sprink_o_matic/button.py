from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.util import dt as dt_util

from .core import force as force_mod
from .core import night as night_mod
from .core import state as S
from .core.model import Mode
from .entity import SprinkEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    tank = [TankFullButton(rt, entry.entry_id, "tank_full")] if rt.settings.has_tank else []    # F-227
    async_add_entities([CutButton(rt, entry.entry_id, "cut"), *tank]
                       + [ForceButton(rt, entry.entry_id, key, kind, when) for kind, when, key in force_mod.BUTTONS])


class ForceButton(SprinkEntity, ButtonEntity):
    """Force irrigate (F-233): Force or Force full, now or tonight. For every user who may control
    entities (D-56). Unavailable in Off; 'now' while a night is under way is refused with a message. Its figures are
    on the sensor of the same key."""

    platform_domain = "button"

    def __init__(self, runtime, entry_id: str, key: str, kind: force_mod.Kind, when: force_mod.When) -> None:
        super().__init__(runtime, entry_id, key)
        self.kind, self.when = kind, when

    @property
    def available(self) -> bool:
        return self.runtime.state.mode is not Mode.OFF

    async def async_press(self) -> None:
        await self.runtime.async_force(self.kind, self.when)


class CutButton(SprinkEntity, ButtonEntity):
    """Ends tonight: nothing more owed. In Live, a valve of ours that is open is switched off."""

    platform_domain = "button"

    async def async_press(self) -> None:
        rt = self.runtime
        rt.apply_night(*night_mod.cut(rt.state.night, dt_util.now(rt.tz)))


class TankFullButton(SprinkEntity, ButtonEntity):
    platform_domain = "button"

    async def async_press(self) -> None:
        rt = self.runtime
        rt.update(S.tank_full(rt.state, rt.settings, dt_util.now(rt.tz)), now=True)
