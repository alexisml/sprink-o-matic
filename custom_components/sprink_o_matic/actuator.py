"""The only code that may move a valve. It stays closed unless the mode is
Live and this build offers Live; Off and Dry run never reach a valve."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from . import const
from .core import night as night_mod
from .core.model import Mode

if TYPE_CHECKING:
    from .runtime import Runtime

_LOGGER = logging.getLogger(__name__)


def is_open(rt: Runtime) -> bool:
    return rt.state.mode is Mode.LIVE and Mode.LIVE in const.AVAILABLE_MODES


async def async_do(rt: Runtime, action: night_mod.Open | night_mod.Close) -> bool:
    """Carry out an Open or Close; False when the gate is closed (nothing is called)."""
    if not is_open(rt):
        _LOGGER.error("valve action refused in mode %s: %s", rt.state.mode, action)
        return False
    raise NotImplementedError("valves are driven from B4 on")
