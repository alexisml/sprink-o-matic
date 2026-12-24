"""Suggestions by soil and sprinkler type (F-235, D-60): the longest run before the water needs a pause to soak in.
Words only: they change nothing the integration does."""
from __future__ import annotations

from .messages import Message

# How fast each type is taken to water, in mm/h: the figures below hold only near it. The guide's 1.5 and 1 in/h.
RATE = {"spray": 38, "rotor": 25}
# Typical longest runs in minutes, on flat ground. Links, and where the sources differ: F-235 in
# docs/features/planned-inputs.md.
LONGEST_RUN = {
    "clay": {"spray": "6–8", "rotor": "13"},            # 6: the city's page, for its clay; 8 and 13: the guide
    "clay_loam": {"spray": "12", "rotor": "19"},        # the guide
    "loam": {"spray": "15", "rotor": "27"},             # the guide
    "sandy_loam": {"spray": "18", "rotor": "33"},       # the guide
    "sand": {"spray": "26", "rotor": "60"},             # the guide
}


def says(data: dict) -> list[Message]:
    """Of the stored settings: each zone's row, or its one figure when its sprinkler type is set too. A zone with
    no soil, its own or the general one, leaves the whole table to look it up in."""
    general, zones = (data.get("site") or {}).get("soil"), data.get("zones") or []
    out, unset = [], not zones
    for z in zones:
        if (soil := z.get("soil") or general) is None:
            unset = True
        else:
            out.append(Message("soil.zone", {"zone": z.get("name") or z["key"], "soil": Message(f"soil.of.{soil}"),
                                             "runs": _runs(soil, z.get("sprinkler"))}))
    if unset:
        out += [Message("soil.row", {"soil": Message(f"soil.{s}"), "runs": _runs(s)}) for s in LONGEST_RUN]
    return [Message("soil.intro", dict(RATE)), *out]


def _runs(soil: str, sprinkler: str | None = None) -> Message:
    runs = LONGEST_RUN[soil]
    return Message(f"soil.runs.{sprinkler or 'both'}", dict(runs))
