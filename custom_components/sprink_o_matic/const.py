"""Names shared by the HA layer."""
from __future__ import annotations

from .core.model import Mode

DOMAIN = "sprink_o_matic"
NAME = "Sprink-O-Matic"

# Modes this build offers. B3 adds the dry run: the night runs in real time
# and logs what it would do; nothing opens and nothing is sent. Live is B4.
AVAILABLE_MODES: tuple[Mode, ...] = (Mode.OFF, Mode.DRY_RUN)

# Entity ids: set explicitly in English (sensor.sprink_o_matic_<key>), so they
# don't follow HA's language and survive renames (settled 2026-12-16). Names
# still show translated. False = let HA build ids from the translated names.
EXPLICIT_ENTITY_IDS = True

# An optional defaults file the config flow prefills from, if present.
DEFAULTS_FILE = "sprink_o_matic/defaults.json"       # under /config, outside custom_components

HOURLY_AT_MINUTE = 12      # the recorder has compiled the last hour's statistics by then
CATCH_UP_DAYS_MAX = 30     # hours missed longer ago than this fill from the monthly normal

SIGNAL_UPDATE = f"{DOMAIN}_update"
# 2: the run maximum (waits.block_max_min) is set. An entry made before it gets one once (runtime.py).
ENTRY_MINOR_VERSION = 2
