"""The only code that may send a notification. It stays closed unless the
mode is Live and this build offers Live; Off and Dry run send nothing."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from .actuator import is_open
from .core.messages import Message

if TYPE_CHECKING:
    from .runtime import Runtime

_LOGGER = logging.getLogger(__name__)


async def async_send(rt: Runtime, message: Message) -> bool:
    """Send one message; False when the gate is closed (nothing is called)."""
    if not is_open(rt):
        _LOGGER.debug("not sent in mode %s: %s", rt.state.mode, message)
        return False
    raise NotImplementedError("notifications are sent from B4 on")
