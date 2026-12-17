# Sprink-O-Matic features, not shipped: blocks, Live mode and the watering window

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

Statuses, design E and the example zones are explained under [Proposed, decided and parked](../FEATURES.md#proposed-decided-and-parked-not-shipped).

### F-204 Maximum pass length (proposed, design E)
- **Want:** I want no single run longer than a length I choose.
- **Rules:**
  - A pass is at most this long, and still at most the controller's limit minus one minute.
- **Settings (proposed):** `waits.pass_max_min` (none = the controller's limit − 1)

### F-205 Even or greedy passes (proposed, design E)
- **Want:** I want a zone's time split into passes the way I'd split it by hand.
- **Rules:**
  - Greedy: full-length passes, then the rest (30 min at a 20-min maximum = 20 + 10).
  - Even: equal passes (30 = 15 + 15). Even never leaves a leftover too short to run.

### F-208 Alternate zones pass by pass (parked)
- **Want:** I want a night that gets cut short to keep the split, rather than the later zone getting nothing.
- **Rules:**
  - Each next pass goes to the zone furthest below its part.
  - Parked until real windy nights show the need.

### F-210 Actuator (decided, B4)
- **Want:** I want the integration to open and close the valves itself.
- **Rules:**
  - When the night opens a pass, then the controller is told the zone and the minutes, and the valve must report open.
  - Closing is switching the valve off.
  - Then Live is added to the offered modes.

### F-211 Another valve opens during our pass (decided, B4)
- **Want:** I want our watering to give way to anyone else's.
- **Rules:**
  - When a valve we didn't open opens during one of our passes, then ours closes and the night stops ("another valve opened"). It doesn't resume; the next night tries again.
  - Between passes the "busy" wait (F-039) stays as it is.
  - Dry run is unchanged.

### F-212 Notifications (decided, B4)
- **Want:** I want to be told when it comes back in Live after a restart, when a night stops, and about alerts.
- **Rules:**
  - Messages go only through the notifier (F-055), to a person set in the options.
  - Only the owner gets them while testing.

### F-213 Outside waterings during the night (decided, B4)
- **Want:** I want a watering someone else did tonight taken off what is still owed.
- **Rules:**
  - When an outside run is booked during a night, then that zone's owed litres drop by its litres.

### F-214 Meters (decided, B5)
- **Want:** I want real litres instead of estimates.
- **Rules:**
  - Wire F-073 and a zone or supply meter into the HA layer.
  - Measured flows replace the estimates, and the "estimated" flags go away.

### F-219 Daily limits in the dry run and the plan (proposed)
- **Want:** I want the dry run and the plan to stop where the controller's own daily limits would stop a real night.
- **Rules:**
  - When a zone's minutes tonight reach the controller's per-zone daily limit, or all zones reach the total, then that zone or the night stops, on paper as in Live.
- **Why:** today only the controller's "limit reached" sensors stop a night (F-050). On paper they never trip, so a dry run can show more minutes than a live night could give.

### F-220 The irrigation window of my choice (proposed)
- **Want:** I want to choose when watering may happen: a start and an end, each at a clock time or a set number of minutes before or after sunrise or sunset, and a window that may run from one day into the next.
- **Status:** Proposed. The requirements are decided (DESIGN.md D-25); the design below is not.
- **Today (2026.12.0, F-001):**
  - Settable: `window.start` 00:05, `window.latest_end` 07:00, `window.before_sunrise_min` 15. Saving them reloads the entry, and the start timer follows.
  - Fixed in code:
    - The end is always min(`latest_end`, sunrise − `before_sunrise_min`) (`core/night.py` `window`). The sun can't be switched off, and the start can't follow the sun.
    - Start and end are put on the same date. A window that crosses midnight, or starts after that day's sunrise, ends before it starts: it never waters, and nothing warns when saved.
    - Nothing checks that `start` is before the end.
    - Sunrise comes from Home Assistant's home location (`runtime.window` calls `homeassistant.helpers.sun.get_astral_event_date`), not from `site`. When there is no sunrise that day, the end is `latest_end`.
    - The night begins on a fixed time-of-day timer (`runtime.async_start`, `async_track_time_change` at `start`). A start missed because Home Assistant was down that minute is not caught up.
    - A pass ends 2 minutes before the window (`WINDOW_MARGIN_MIN`). New day at 00:00:10, the hourly balance and plan at minute 12, the night's step at second 30.

#### Settings (proposed)

Each edge of the window is an **event** (a clock time, sunrise or sunset), a signed **offset** in minutes, and an optional clock **limit**:

```yaml
window:
  start: {sun: sunset, offset_min: 120, earliest: "21:00"}   # 2 h after sunset, not before 21:00
  end:   {sun: sunrise, offset_min: -30, latest: "07:00"}    # 30 min before sunrise, not after 07:00
```

| Key | Meaning | Default |
|---|---|---|
| `at` | A clock time, `"HH:MM"`. Exactly one of `at` and `sun`. | |
| `sun` | `sunrise` or `sunset`. | |
| `offset_min` | Minutes after the event (negative = before), −720 to 720. | 0 |
| `earliest` (start only), `latest` (end only) | A clock time the edge may not cross: the start is never before it, the end never after it. | none |

A plain `"HH:MM"` is short for `{at: "HH:MM"}`. The defaults reproduce today's window exactly: `start: {at: "00:05"}`, `end: {sun: sunrise, offset_min: -15, latest: "07:00"}`.

#### Rules (proposed)
- **Which night.** Night *D* is the one whose start event falls on date *D*: the clock time on *D*, or that date's sunrise or sunset. A night keeps the name *D* even when its start, after the offset, falls on *D* + 1.
- **The start** is the start event plus its offset, moved forward to `earliest` if it is before it.
- **The end** is the first end event *after the start event*, plus its offset, moved back to `latest` if it is after it. So `sunset + 120 → sunrise − 30` ends the next morning, and `00:05 → sunrise − 15` ends the same morning.
- **A limit is placed nearest the time it limits:** the occurrence of that clock time within 12 hours of the edge's own time. "Not after 07:00" means that morning's 07:00, whatever the date.
- **No crossing into the next night.** When the end is after the next night's start, it moves back to it. The options flow refuses settings where this happens on any day of the year.
- **An empty night.** When the end is at or before the start (the offsets cross over, as on short summer nights far from the equator), the night records that it had no window, owes nothing, and stops at once with a new reason "the window is empty tonight". The zones still get their verdicts, for the summary.
- **A short night.** When the window holds less than one minimum pass (`waits.run_min` + 2 min), the night stops "no time", as today.
- **No sun that day** (polar day or night: Home Assistant gives no sunrise or sunset): the edge uses its limit alone, the start's `earliest` on date *D* and the end's first `latest` after the start. An end with no limit, or a start with no `earliest`, leaves that night without a window: it stops at once with a new reason "no sunrise or sunset today". The alert sensor says so while it lasts.
- **Daylight-saving days.** Clock edges are local times, sun events real instants. A clock time that doesn't exist that day moves forward by the change; the window's length is real minutes.
- **The night begins on the minute step**, not on a fixed timer: at the first step at or after the start, while the night hasn't begun and its end hasn't passed. A restart inside the window therefore begins a missed night late (DESIGN.md Q-19).
- **One window a day** (DESIGN.md Q-17).

#### Worked example

`start: {sun: sunset, offset_min: 120}`, `end: {sun: sunrise, offset_min: -30}`, sun times computed for made-up sites:

| Site | Night | Sunset | Start | Next sunrise | End | Window |
|---|---|---|---|---|---|---|
| 30° S | 21 Jun | 18:07 | 20:07 | 07:55 | 07:25 | 11 h 18 min |
| 30° S | 21 Dec | 20:00 | 22:00 | 05:56 | 05:26 | 7 h 26 min |
| 65° N | 21 Dec | 15:04 | 17:04 | 11:31 | 11:01 | 17 h 57 min |
| 65° N | 21 Jun | 00:21 (22 Jun) | 02:21 | 02:22 | 01:52 | **empty** (end before start) |
| 70° N | 21 Jun | none | | none | | **no sun times**: limits alone, or no night |

At 65° N the June night is empty because the sun is down for only two hours. With `latest: "07:00"` on the end, the 21 December window would end at 07:00 instead.

#### What belongs to which night
- **"Watered last night" and the day's minimum dose (F-005)** count by **watering night**, not calendar date: a run belongs to the night whose start is the latest at or before it. A manual run at 18:00 before a 22:00 window belongs to the previous night, so tonight skips the zone, as one expects. With today's 00:05 window this gives the same result as the calendar date.
- **The balance** stays hourly: the night reads the deficits at its start, whatever time that is.
- **Money** stays by the run's own date: a night across the billing month's first day bills each run to its month.
- **The new day** (the dry-spell count, the billing month) stays at midnight: both are calendar things.
- **The controller's daily limits** reset at the controller's own midnight, so a window across midnight spans two controller days. Today a "daily limit reached" sensor stops the night; that stays, and DESIGN.md Q-24 asks whether to wait for the reset instead. F-219, when built, must count per controller day.
- **The tank** is reckoned every minute; nothing changes.

#### How it shows
- **Trace:** the `window` step says how each edge was resolved, for example "waters from 22:00 (sunset 20:00 + 120) to 05:26 (sunrise 05:56 − 30)", with `start`, `end`, `sunrise`, `sunset` and what set each edge (`event`, `earliest`, `latest`, `next_night`) as inputs.
- **Entities:** two new timestamp sensors, `sensor.sprink_o_matic_window_start` and `sensor.sprink_o_matic_window_end`, for the next or current night. The Tonight sensor gains a `window` attribute (`start`, `end`, `set_by`) for the plan and for tonight.
- **Plan:** the plan simulates the resolved window. An empty night or no sun times shows as such instead of zone lines.
- **Messages:** new stops `stop.window_empty` ("the window is empty tonight") and `stop.no_sun_times` ("no sunrise or sunset today"). `stop.no_time` is reworded "no time left in the window" (DESIGN.md Q-20).

#### Validation in the options flow
- Each edge has exactly one of `at` and `sun`; `sun` is `sunrise` or `sunset`; `offset_min` is between −720 and 720.
- Every clock time is a quoted `"HH:MM"` string. A number is refused with "write times in quotes", which also fixes today's crash on an unquoted `21:30`.
- `earliest` only on the start, `latest` only on the end.
- The window is resolved for every day of the coming year at Home Assistant's location. Refused when it is empty on every day, or runs into the next night on any day. Accepted otherwise; the form's description then says on how many days it is empty or shorter than a minimum pass.

#### Code reused and changed
- `core/night.py` `window()` stays the single place a window is resolved. It becomes pure over a table of sun times (sunrise and sunset for *D* and *D* + 1, each possibly missing) that the HA layer passes in, so the core still imports nothing from Home Assistant.
- `runtime.window()` keeps using `get_astral_event_date`, now for sunrise and sunset on *D* and *D* + 1.
- `state.next_night()` becomes "the first night whose window hasn't ended and hasn't begun".
- `runtime._window_start`'s timer goes; `_minute` begins the night instead.
- `state.book()` and `planner` use the watering night for `last_watered` and the day's dose.

#### Migration (the installed instance)
- A config entry minor version 2 with `async_migrate_entry` turns the stored `start`, `latest_end` and `before_sunrise_min` into `start: {at: start}` and `end: {sun: sunrise, offset_min: −before_sunrise_min, latest: latest_end}`. An entry with none of them gets the new defaults, which are the same.
- **No behaviour change:** for every night where sunrise minus the offset comes after the start (everywhere sunrise is after 00:20), the resolved window is identical to today's. On days with no sunrise, both end at `latest_end`. The night's name, the stored nights and `last_watered` dates keep their meaning.
- The one difference: the night now begins on the minute step, so it may begin up to a minute later than today's timer (at second 30 instead of 0), and a missed start inside the window is caught up.

#### Why one window a day
A second window doesn't earn its place yet:
- The deficit is credited once; two windows would only split one night's dose in two, which passes and the soak pause already do.
- "Watered last night", the day's minimum dose and the controller's daily limits are all per day, and would each need a per-window rule.
- Evening and morning together can be had with one window across midnight.
- A use that would need it (a short cooling spray on hot afternoons) is a different feature, not a second night.

#### Size (estimate)
- Code about 240 lines:
  - the edge settings and their checks (~40);
  - resolving the window from the sun table (~60);
  - the sun table, the minute-driven start and the next night in the HA layer (~40);
  - the watering night in `state.book` and the planner (~30);
  - the migration (~25);
  - the year scan in the options flow (~30);
  - the two window sensors (~15).
- Two new messages and one reworded, in three tables.
- About 25 tests (~350 lines):
  - each edge kind, offsets of both signs, both limits;
  - crossing midnight;
  - the worked example's rows (empty night, no sun times);
  - no crossing into the next night;
  - daylight-saving days;
  - "watered last night" by watering night, including a manual evening run;
  - the plan and the trace for a window across midnight;
  - a restart inside the window;
  - the migration giving today's window on a year of dates;
  - the options flow refusing bad windows.
- **Decisions:** DESIGN.md D-25 (decided), Q-17–Q-20 and Q-22–Q-25 (open).
