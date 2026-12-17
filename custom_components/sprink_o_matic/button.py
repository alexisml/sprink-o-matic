from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.util import dt as dt_util

from .core import night as night_mod
from .core import state as S
from .entity import SprinkEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities([CutButton(rt, entry.entry_id, "cut"), TankFullButton(rt, entry.entry_id, "tank_full")])


class CutButton(SprinkEntity, ButtonEntity):
    """Ends tonight: nothing more owed. In this build no valve is ours to close."""

    platform_domain = "button"

    async def async_press(self) -> None:
        rt = self.runtime
        rt.apply_night(*night_mod.cut(rt.state.night, dt_util.now(rt.tz)))


class TankFullButton(SprinkEntity, ButtonEntity):
    platform_domain = "button"

    async def async_press(self) -> None:
        rt = self.runtime
        rt.update(S.tank_full(rt.state, rt.settings, dt_util.now(rt.tz)), now=True)
