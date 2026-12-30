from __future__ import annotations

from .core import codec, need


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    rt = entry.runtime_data
    return {"options": dict(entry.options), "state": codec.dump(rt.state),
            "need": need.summary(rt.need) if rt.need else None}             # budget versus need (F-228)
