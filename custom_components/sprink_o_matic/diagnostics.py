from __future__ import annotations

from .core import codec


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    rt = entry.runtime_data
    return {"options": dict(entry.options), "state": codec.dump(rt.state)}
