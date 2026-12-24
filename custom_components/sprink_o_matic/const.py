"""Names shared by the HA layer."""
from __future__ import annotations

from .core.model import Mode

DOMAIN = "sprink_o_matic"
NAME = "Sprink-O-Matic"

# Modes this build offers. Live (F-082) opens the valves; an administrator selects it (D-47), and an
# install keeps its own mode through an update.
AVAILABLE_MODES: tuple[Mode, ...] = (Mode.OFF, Mode.DRY_RUN, Mode.LIVE)

# What happens, announced on the bus (D-51): one event type, its `type` in core/events.TYPES.
EVENT = f"{DOMAIN}_event"

# Entity ids: set explicitly in English (sensor.sprink_o_matic_<key>), so they
# don't follow HA's language and survive renames (settled 2026-12-16). Names
# still show translated. False = let HA build ids from the translated names.
EXPLICIT_ENTITY_IDS = True

# An optional defaults file the config flow prefills from, if present.
DEFAULTS_FILE = "sprink_o_matic/defaults.json"       # under /config, outside custom_components


SIGNAL_UPDATE = f"{DOMAIN}_update"
# 2: the run maximum (waits.block_max_min) is set. An entry made before it gets one once (runtime.py).
ENTRY_MINOR_VERSION = 2
RUN_TIME_UNITS = (None, "min")          # a zone's run-time number: minutes, or no unit (taken as minutes)
PANEL_URL = "sprink-o-matic"                       # the sidebar panel's page: /sprink-o-matic
FORCE_PAGE_URL = f"/{PANEL_URL}?page=force"      # its Force full page, for a notice's button (F-230)


def settings_url(page: str | None) -> str | None:
    """A settings page's address, for a repair's link: Home Assistant opens it in place."""
    return page and f"homeassistant://{PANEL_URL}/settings/{page}"
