from __future__ import annotations

from . import simulate
from .core import codec, need


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    rt = entry.runtime_data
    report = simulate.simulations(hass).reports.get(entry.entry_id)
    return {"options": dict(entry.options), "state": codec.dump(rt.state),
            "need": need.summary(rt.need) if rt.need else None,             # budget versus need (F-228)
            "simulation": simulate.summary(report, rt.table) if report else None}    # the summary, not the days
