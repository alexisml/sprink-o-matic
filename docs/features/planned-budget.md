# Sprink-O-Matic features, not shipped: the budget, the nightly limit and the split

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

Statuses, design E and the example zones are explained under [Proposed, decided and parked](../FEATURES.md#proposed-decided-and-parked-not-shipped).

### F-200 Night cap (proposed, design E)
- **Want:** I want a limit on how much one night may make up, however dry the zones are.
- **Rules:**
  - When the zones together need more than the cap, then the night gives only the cap.
  - When they need less, then each zone simply gets its need.
- **Settings (proposed):** `night.cap_min` (minutes, all zones; none = off)

### F-201 Priority as a weight on a shortage (proposed, design E)
- **Want:** I want to say which zone matters more, so that when there isn't enough, it gets more, without the other getting nothing.
- **Rules:**
  - When there is enough for everyone, then priority does nothing.
  - When there isn't, then each zone gets its priority's part of what there is (for example 7 : 3 gives 70/30).
  - A zone never gets more than its need. What it doesn't need goes to the others by priority.
  - Zones run highest priority first.
  - "What there is" is the smallest of the cap, the money, the controller's daily limits, the window and the tank.
- **Settings (proposed):** per zone `priority` 1 (equal)

### F-202 Remove money shares (proposed, design E)
- **Want:** I want one pot of money for the month, not a split I have to keep in line with priority.
- **Rules:**
  - All zones draw from one monthly pool.
  - Priority (F-201) decides only when there isn't enough.
- **Replaces:** F-062. The last-week rule and F-067 go with it.

### F-203 Join rule (proposed, design E)
- **Want:** I want a zone that is nearly due to be watered on a night another zone opened.
- **Rules:**
  - When a night opens because one zone is due, then any zone that passes every other check and is at least its minimum dose dry joins.
- **Settings (proposed):** on, at `dose_min_mm`

### F-206 Minimum part (proposed, design E)
- **Want:** I want a shortage never sliced so thin that each zone gets a pointless few minutes.
- **Rules:**
  - When a zone's part is under one minimum watering, then it drops out and its part goes to the others.
  - When only one zone is left, then it takes what there is.

### F-207 Next night after a capped night (proposed, design E)
- **Want:** I want a zone cut short by the cap allowed to water again the next night.
- **Rules:**
  - When a zone's last night was cut by the cap or a shortage, then "not two nights running" (F-005) doesn't hold it back.

### F-215 Show the advice (proposed)
- **Want:** I want to see F-067's suggestion on the dashboard or in a notification.
- **Note:** moot if F-202 removes shares.

### F-217 Simulator (placeholder)
- **Want:** not written yet. Kept here so it has an id.

### F-218 Other dose policies (parked)
- **Want:** I want other ways to size waterings than "follow the deficit".
- **Rules (ideas):**
  - A fixed-minutes policy per zone.
  - A minimum gap of N nights instead of "not two nights running".
  - Water at the minimum dose after N days regardless.
  - A loss per watering for small doses.
- **Status:** Parked; largely superseded by design E.
