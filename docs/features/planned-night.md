# Sprink-O-Matic features, not shipped: blocks, Live mode and the watering window

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

Statuses, design E and the example zones are explained under [Proposed, decided and parked](../FEATURES.md#proposed-decided-and-parked-not-shipped).

### F-204 Blocks of continuous watering, up to a maximum (decided in part, D-31, D-32, D-42, D-43, D-60; released in 2026.12.1)
- **Want:** the owner's words: "Always up to max", with zones following one another inside a block after "a very short wait, like 1 minute, configurable in seconds, default 30"; the maximum is per block, "with the short gap (minimum zone change wait, or something on that lines)". His worked example matches the one below, with his own numbers.
- **Decided (D-31, D-32):**
  - The maximum is a setting of the integration (D-31). It limits a **block**: continuous watering by whichever zones, which exists for the tank and the pump, not for one valve (D-32).
  - Blocks are always filled up to the maximum before a wait (F-205).
  - Inside a block, zones follow one another: the valve closes, a **short gap**, the next opens. The gap is a setting **in seconds, default 30**.
  - The **long wait** (the soak, the tank, the pause rules) comes only after a block.
  - The block maximum is what bounds a run; the controller's own limit is not read or required (D-42). The owner's words: "you set it. But on our integration side. We don't know about a limit in the controller. It's just aux logic on the integration side."
- **Today (2026.12.0):** there are no blocks and no zones chained in one go.
  - A pass is one valve, at most the controller's per-run limit minus 1 minute (F-030); no setting of the integration limits it.
  - **Released in 2026.12.1:** the setting `waits.block_max_min` bounds each pass instead (F-030), with the default and the update rule below; the controller's limit is information only.
  - **Released in 2026.12.1 (blocks):** `core/blocks.py` lays the night's runs (`lay`, used by the night and the planner alike) and orders the zones (`order`, Q-52 as proposed, accepted as built, D-60). The night keeps the block in `NightState` (`block_min`, `block_zones`, `gap_until`, `last_close`, `order`). The gap is `waits.zone_gap_s` (default 30): at a close the block goes on when the next zone in order hasn't run in it and a shortest run fits what is left; the runtime and the simulator wake at the gap's end (`night.wake_at`, `night.gap_end`), between the minute's steps. Q-60 to Q-64 built as proposed (accepted as built, D-60), Q-66 in part (the gap starts on the close report; no stop without one yet); Q-65 not (another valve in the gap waits, as F-039; stopping comes with Live, F-211). Tests: `core/test_blocks.py`, `core/test_night.py` (blocks), `ha/test_blocks.py`, `core/test_state.py::test_if_watered_says_what_the_night_then_does`.
  - After **every** pass of any zone comes the soak, one clock for the whole night (`soak_until` in `core/night.py`), so every pass is a block of its own (F-033).
  - A zone runs until it has all it is owed, then the next zone in the settings' list (F-031); zones never alternate.
  - The night steps once a minute (at second 30), and passes are whole minutes, so a wait in seconds can't be timed today.
- **Example** (block maximum 15 min, gap 30 s, soak 30 min; Lawn owes 25 min and Verge 12 min):

| Block | Runs | Then |
|---|---|---|
| 1 | Lawn 15 | long wait, 30 min |
| 2 | Lawn 10, gap 30 s, Verge 5 | long wait, 30 min |
| 3 | Verge 7 | done |

- **Rules (proposed; the questions in them decided, D-60):**
  - **Block length (decided, D-43):** at most the block maximum, counting watering minutes only: the water drawn, not the time that passes. The gaps between zones don't count.
  - **Inside a block:** each zone runs at most once, so a valve never reopens straight after closing (Q-61). A run is bounded by the block, what is owed, the tank and the window; not by the controller's limit (D-42).
  - **No separate per-valve maximum:** a zone's run is at most the block maximum.
  - **A run the controller ends early** (its own limit, lower than ours): the minutes the valve was open are booked, the trace says "closed by the controller before its end", an error shows (the owner: "book it and show error"; it suggests raising the controller's limit or lowering the block maximum), and the block goes on with the next zone after the gap (Q-96, decided as proposed, D-60; built 2026-12-20, not released). Built as: a run seen closed more than a minute before its end (`night.EARLY_MARGIN`), not by us; the alert `alert.run_ended_early` until the next night begins (so in Live the safety message says it once), the logbook line `night.ended_early`, the trace step `ended_early`; the zone's rest waits for a later block. Writer's defaults: a close by hand looks the same and is reported the same; a close with a pause entity on (the pause's, F-037) or in the first minutes after a restart (a valve not read yet) is not early; the alert is not shown in Off. Not covered: a pause entity that turns on, closes the valve and turns off again between two minute steps is never seen, so that close counts as early. Tests: `core/test_night.py::test_a_run_the_controller_ends_early_is_booked_shown_and_the_block_goes_on`, `::test_a_run_closed_on_time_is_not_early`, `::test_a_close_is_early_only_more_than_a_minute_before_its_end`, `::test_a_pause_entity_closing_the_valve_itself_is_not_early`, `::test_a_valve_unread_just_after_a_restart_is_not_an_early_close`; `core/test_alerts.py::test_a_run_closed_early_shows_until_the_next_night_begins`.
  - **Order:** the zones' minutes for the night (F-201) are laid end to end in one order and cut into blocks. A zone's minutes stay together: it finishes before the next zone starts, and it may carry over into the next block, as Lawn does above. The order is the highest weighted remaining dryness first (Q-52, accepted as built, D-60).
  - **A tail too short:** a run shorter than the shortest run (`waits.run_min`, F-032) is not started inside a block; the block ends early and that zone opens the next block (Q-62).
  - **The long wait** after a block: the soak (F-033) of the block, the tank (F-034) and the pause rules (F-037, F-038). The soak factor applies to the block's minutes (Q-60).
  - **Each zone's own rest:** a zone appears at most once in a block, and blocks are separated by the long wait. So between two runs of one zone there is always at least one long wait, and no separate per-zone soak clock is needed. A zone may water in two blocks in a row, separated by that wait.
  - **The tank:** while the tank refills, a block starts only when the whole block fits above the reserve. With no refill coming, a shorter block starts if it is at least one shortest run (Q-63). With an unlimited supply (F-227) there is no tank rule.
  - **Waits at a zone change:** wind, rain, a pause or wait entity, or someone else watering, seen at the gap, end the block there (wind, once a zone's own limits can differ, only when no due zone may run, F-035, D-50); the long wait counts from the last close (Q-64). Another valve opening during the gap: Q-65.
  - **One zone at a time** (F-031) still holds: the next valve opens only once the previous one has closed (in Live, reported closed, F-052), and then the gap (Q-66).
  - **The controller's own delays:** many controllers have their own pause between zones or a pump or master-valve delay. The gap must be at least that long, or the controller may queue or refuse the next zone. The gap's help text says so. The controller's delay is never read: an error shows when something doesn't work as expected, as Live already does for a valve that doesn't open (F-051) (D-60, Q-67).
  - **The pump's run-on** (for the gap's help text): many pumps keep running for some seconds after a valve closes. A gap shorter than that keeps the pump running through the zone change; a longer one lets it stop and start again.
  - **The controller's own limit (decided, D-42):** if the controller has one, it is the owner's to set at or above the block maximum. Nothing is refused, and runs are not shortened to it (Q-57, settled). **Proposed:** the help text says "at least 1 minute above", and when the optional `device_limit` input is set and lower than the block maximum plus 1 minute, saving the options shows a warning. **Built instead, released in 2026.12.1:** the same rule turns on the integration's alert (`alert.controller_limit`) while it holds, since the controller's limit can change after saving; a warning when saving can come with the form fields (F-226).
- **Settings:** `waits.block_max_min` (minutes; default 15, kept, D-60, Q-58), `waits.zone_gap_s` (seconds; decided default 30). `waits.pass_max_min`, proposed earlier for a per-valve maximum, is replaced by `waits.block_max_min`.
- **Why 15 minutes (kept, D-60, Q-58):**
  - The earlier proposal, "none: the controller's limit minus 1, as today", needs a controller limit, which is no longer read (D-42). With no number at all, nothing would bound a run.
  - 15 minutes is a usual cycle length in cycle-and-soak advice for lawns, short enough to limit runoff on heavier soils and a pump's long runs, and the length the examples here already use.
  - It is a starting value: each install should set its own (D-20).
  - **The help text and the manual get a table** of typical maximum run times before a soak, by soil and sprinkler type, on flat ground: from 6–8 minutes (spray heads on clay) to about 60 (rotors on sand), shorter on slopes, a soak of 30–60 minutes, at least 60 on clay. The table and its sources are in F-235, which picks the row when the soil and sprinkler type are set (D-60).
  - **Existing installs on update:** the block maximum is set to the controller's limit minus 1 minute when that limit can be read at the update, so runs keep their length; otherwise 15 (Q-95; moot since D-60: existing installs need no special handling, D-59). **Released in 2026.12.1:** at start-up the controller's entities often aren't there yet (or read 0), so it waits up to 15 minutes for a limit that gives at least `run_min`, then takes the default (15, or `run_min` if longer); once set, it is stored with the settings and never changed again.
- **Shows in (proposed):**
  - the plan and the Last night sensor: a table of blocks, each with its runs (zone, minutes, litres) and gaps, and the long wait after it with what set it;
  - the trace: a `block` step (its length and what set it: block maximum / owed / tank / window), a `run` step per zone in it, a `gap` step, then `soak` as today;
  - the logbook: "Block 2: Lawn 10 min, then Verge 5 min";
  - summary attributes `block_max_min`, `zone_gap_s`.
- **Tests (proposed, `core/test_night.py`):**
  - `test_blocks_fill_up_to_the_maximum_before_the_long_wait` (the example above)
  - `test_zones_chain_inside_a_block_with_the_gap`
  - `test_the_long_wait_comes_only_after_a_block`
  - `test_a_zone_runs_at_most_once_in_a_block`
  - `test_a_zone_carries_over_into_the_next_block`
  - `test_a_tail_under_the_shortest_run_ends_the_block`
  - `test_a_controller_limit_does_not_cap_a_run`
  - `test_a_run_the_controller_ends_early_is_booked_and_the_block_goes_on`
  - built: `core/test_run_limit.py::test_a_new_install_gets_15_minutes`, `::test_an_updated_install_keeps_its_runs`; `ha/test_run_limit.py`
  - `test_a_block_waits_for_the_tank_to_hold_all_of_it`
  - `test_wind_at_a_zone_change_ends_the_block`
  - `test_the_gap_is_timed_in_seconds`
  - `test_the_plan_lists_blocks_and_their_runs`

### F-205 Full blocks first (decided, D-32)
- **Want:** I want each block filled up to the maximum before a wait.
- **Decided (D-32):** "Always up to max": full-first. A night of 30 minutes at a 15-minute maximum is 15 + 15; 25 minutes is 15 + 10, and the 10 may share its block with the next zone (F-204).
- **Rejected:** even splitting (25 minutes at a 15-minute maximum as 13 + 12 instead of 15 + 10), on the owner's own example.
- **Status:** Decided 2026-12-17. Released in 2026.12.1, with F-204 (`core/blocks.py`): blocks are filled to the maximum, a zone carrying over into the next block. In 2026.12.0 a zone's passes are full-length first (at most the controller's limit minus 1), then the rest (F-030), each followed by the soak.

### F-208 Alternate zones pass by pass (parked)
- **Want:** I want a night that gets cut short to keep the split, rather than the later zone getting nothing.
- **Rules:**
  - Each next pass goes to the zone furthest below its part.
  - Q-52 would bring back its aim: order passes by weighted remaining dryness (F-201).
  - Parked until real windy nights show the need.

### F-210 Actuator (decided, B4; released in 2026.12.2)
- **Want:** I want the integration to open and close the valves itself.
- **Rules:**
  - When the night opens a pass, then the zone's run-time number, when one is set (an optional zone input, `run_time`), gets the pass's minutes rounded up, and then the valve's switch is turned on; the valve must report open (F-051).
  - Closing is switching the valve off. With a run-time number the controller's own timer closes the valve, and the night switches it off only two minutes past the pass's end (F-052); without one the night switches it off at the pass's end.
  - A valve that doesn't report closed is switched off again every 30 seconds for 2 minutes, then the night stops (D-54).
  - A call that fails is logged; the night then sees the valve not open, or not closed, and acts as above.
  - A run-time number must be in minutes or have no unit: the zone's form refuses another unit, and the actuator doesn't open a valve whose number is in another unit (a number in seconds would close it 60 times early).
  - **Every valve we open is ours until it is seen closed** (`State.ours`). Once no pass of ours runs on it (the night stopped, a mode change, a valve that opened after the night gave up on it, a controller back with it still running), a valve of ours that reports on is switched off, every 30 seconds for 2 minutes, then left on with the alert "still on after 2 minutes" (and its safety message). A valve that reads neither on nor off is left alone until it reads again.
  - **When it stops being ours** (the rule lives in `core/guard.py`'s docstring): seen on then off, at once and for good; never seen on, at open timeout + the pass's minutes + close grace, or the window's end if sooner (G1: a valve the owner turns on by hand after that is never switched off, D-53). It is watched and closed by the entity we switched on, so a zone given another valve, or removed, still has ours closed and never the new one.
  - **Closing a valve of ours passes the gate in every mode**; opening needs Live. Leaving Live during a night cuts the night first, while still in Live (F-054).
  - Disabling or deleting the entry switches off each valve of ours not seen closed, once. A reload or an options save doesn't: the night goes on.
  - **Not guaranteed:** while Home Assistant is down nothing switches a valve off; the controller's own timer or run limit does. In Live a zone without a run-time number raises a repair.
  - Live is in the offered modes; only an administrator changes the mode (D-47); an automation's call, which has no user, may. An install keeps its own mode through an update.
- **Code:** `actuator.py` (the only code that calls a valve), `core/guard.py` (the valves we opened), `core/night.py` (`CLOSE_RETRY`, `CLOSE_RETRY_FOR`, `Snapshot.timed_valves`).
- **Tests:** `ha/test_e2e_live.py`, `ha/test_e2e_live_gate.py`, `ha/test_e2e_live_invariant.py` (random nights with random faults), `ha/test_e2e_risks.py`, `core/test_live.py`, `core/test_guard.py`.

### F-211 Another valve opens during our pass (decided, B4, D-53; released in 2026.12.2)
- **Want:** I want our watering to give way to anyone else's.
- **Rules:**
  - When a valve we didn't open opens during one of our passes, then ours closes and the night stops ("another valve opened"). It doesn't resume; the next night tries again.
  - **In the short gap between two zones of a block (D-53, Q-65):** another valve opening stops the night too. Nothing of ours is open then, so nothing is closed; nothing more opens. Rejected: waiting for it to close and going on.
  - Before a block and between blocks the "busy" wait (F-039) stays as it is.
  - Their valve is never switched off by us.
  - Dry run is unchanged.
- **Tests:** `core/test_live.py::test_another_valve_during_our_pass_closes_ours_and_stops`, `core/test_live.py::test_another_valve_in_the_gap_stops_the_night`, `ha/test_e2e_live.py` (both).

### F-212 Notifications (decided, B4, D-51, D-52; released in 2026.12.2)
- **Want:** I want to be told when it comes back in Live after a restart, when a night stops, and about alerts.
- **Rules (D-51, the owner's, replacing "a person set in the options"):**
  1. **Events on the bus, always:** one event type, `sprink_o_matic_event`, with a `type` and data: `night_started`, `pass_started` (zone, valve, minutes, start and end), `pass_ended` (zone, minutes, litres), `night_ended` (stopped and why, whether that is a normal end, litres per zone), `alert_on` and `alert_off` (the alert's key), and `live_restart`. Each carries the mode and `text`, the sentence in Home Assistant's language. They fire in every mode; the mode is in the data: for a night's events, the night's own mode (`live` or `dry_run`).
  2. **Rich and "live" notifications are built outside**, by automations. The repo ships a blueprint, `blueprints/automation/sprink_o_matic/messages.yaml`, where the user picks the events, the modes and the actions that send them (any notify action, or anything else).
  3. **Built in: one optional plain-text safety message**, to a notify action chosen in the options, with optional data. Nothing set: nothing is sent. Shut outside Live (the notifier's gate, like the actuator's).
- **When the safety message is sent (D-52):** exactly three things:
  - back in Live after a restart (once), when Home Assistant has started; a reload or an options save sends nothing;
  - a night stopped for anything other than a normal end. Normal: finished, nothing owed, or out of time (the window's end, no time for a pass, no window tonight). Everything else sends, a cut, another valve and leaving Live included (the night is cut while still in Live). A dry-run night never sends;
  - an alert turning on, once per alert per night, a night counted noon to noon. A stopped night's own alert doesn't send again.
  - Night started, each pass and a normal finish are events only.
  - The action must be `notify.…` or `script.…`.
- **Rejected:** one plain `notify.*` service as the only path; building the chronometer notification into the integration.
- **Code:** `core/events.py` (the events and the rule, pure), `runtime.py` (`_announce`), `notifier.py` (the only code that sends).
- **Tests:** `core/test_events.py`, `ha/test_e2e_live.py`.
- **Manual:** `docs/manual/events.md`.

### F-213 Outside waterings during the night (decided, B4; not built)
- **Want:** I want a watering someone else did tonight taken off what is still owed.
- **Rules:**
  - When an outside run is booked during a night, then that zone's owed litres drop by its litres.

### F-214 Meters (decided, B5)
- **Want:** I want real litres instead of estimates.
- **Rules:**
  - Wire F-073 and a zone or supply meter into the HA layer.
  - Measured flows replace the estimates, and the "estimated" flags go away.

### F-219 Daily limits in the dry run and the plan (dropped, D-60)
- **Want:** I wanted the dry run and the plan to stop where the controller's own daily limits would stop a real night.
- **Dropped 2026-12-20 by the owner** (D-60): "controller limits are out of our scope, and should really follow our decisions, not the other way round". The integration's own absolute maximum (D-58) applies on paper and in Live alike. The controller's limits are neither read nor mirrored (Q-11). Nothing of it was built.
- **What it proposed:**
  - When a zone's minutes tonight reach the controller's per-zone daily limit, or all zones reach the total, then that zone or the night stops, on paper as in Live.
  - **Why:** today only the controller's "limit reached" sensors stop a night (F-050). On paper they never trip, so a dry run can show more minutes than a live night could give.

### F-220 The irrigation window of my choice (decided, D-25, D-40)
- **Want:** I want to choose when watering may happen: a start and an end, each at a clock time or a set number of minutes before or after sunrise or sunset, and a window that may run from one day into the next.
- **Status:** Decided; released in 2026.12.1. The requirements are decided (DESIGN.md D-25), and the design below with its open questions was accepted as proposed (D-40). Built as below except the migration (Q-116). Q-116 to Q-119, chosen in the build, accepted as built (D-60). Headings below still say "proposed" where they describe the design as it was put to the owner.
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
- **A night of a day's length.** Windows longer than 16 hours (a start equal to the end gives 24 hours) are counted by the form's year check and named in its description, as a hint that a shorter one was meant.
- **A short night.** When the window holds less than one minimum pass (`waits.run_min` + 2 min), the night stops "no time", as today.
- **No sun that day** (polar day or night: Home Assistant gives no sunrise or sunset): the edge uses its limit alone, the start's `earliest` on date *D* and the end's first `latest` after the start. An end with no limit, or a start with no `earliest`, leaves that night without a window: it stops at once with a new reason "no sunrise or sunset today". The alert sensor says so while it lasts.
- **Daylight-saving days.** Clock edges are local times, sun events real instants. A clock time that doesn't exist that day moves forward by the change; the window's length is real minutes. **Released in 2026.12.1, for today's fixed start and the new day** (`core/clock.py`; F-001), with a repeated time coming once.
- **The night begins at its window's start**, on a timer at that instant (as today's 00:05), and its first step comes at the next minute's step. A start missed (Home Assistant down, or the start moved by a settings change) is begun at the first minute's step inside the window, while the night hasn't begun and its end hasn't passed, so a restart inside the window begins a missed night late (DESIGN.md Q-19). The last night is looked at first, then tonight, then tomorrow's (a start moved to the evening before by a negative offset). A night not begun whose start is still to come holds the later ones back, so the nights begin once each and in order: a night with no time today never takes the place of last night's, still to come. A night with no time begins at its start, or on its date when it has none, and stops at once.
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
- **Money** stays by the date each run **started**: a night across the billing month's first day bills each run to its month, so that night shows in both. A pass that started before midnight on the month's last day and ends after the month has closed (00:00:10) is added to the closed month when it is booked (DESIGN.md Q-118). The simulator's day rows count litres and cost by the same date.
- **The new day** (the dry-spell count, the billing month) stays at midnight: both are calendar things.
- **The controller's daily limits** reset at the controller's own midnight, so a window across midnight spans two controller days. Today a "daily limit reached" sensor stops the night; that stays, and DESIGN.md Q-24 settled it: stop, as today. F-219, which would have counted per controller day, is dropped (D-60).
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
- `runtime._window_start`'s fixed timer goes: a timer at each night's resolved start begins it (armed by the minute's step when the start is within the minute), and `_minute` begins a missed one. The simulator has the matching `WINDOW` event at each resolved start.
- `state.book()` and `planner` use the watering night for `last_watered` and the day's dose.

#### Migration (the installed instance)
- **Built instead (Q-116, accepted as built, D-60):** the settings are turned into today's shape when they are read (`model.upgrade`): the stored `start`, `latest_end` and `before_sunrise_min` become `start: {at: start}` and `end: {sun: sunrise, offset_min: −before_sunrise_min, latest: latest_end}`, and an edge written `"HH:MM"` is `{at: "HH:MM"}`. Settings with none of them get the new defaults, which are the same window. Config entry minor version 2 was already taken by the run maximum's update (D-42). The plan as written was: A config entry minor version 2 with `async_migrate_entry` turns the stored `start`, `latest_end` and `before_sunrise_min` into `start: {at: start}` and `end: {sun: sunrise, offset_min: −before_sunrise_min, latest: latest_end}`. An entry with none of them gets the new defaults, which are the same.
- **No behaviour change:** for every night where sunrise minus the offset comes after the start (everywhere sunrise is after 00:20), the resolved window is identical to today's. On days with no sunrise, both end at `latest_end`. The night's name, the stored nights and `last_watered` dates keep their meaning.
- The night begins at the same instant as today (00:05:00 by default, its first pass at 00:05:30). The one difference: a missed start inside the window is caught up.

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
- **Decisions:** DESIGN.md D-25 and D-40 (decided); Q-17–Q-20 and Q-22–Q-26 settled by D-40.

### F-233 Force irrigate (decided, D-55, D-56; built, not released)
- **Want:** the owner's words: "add a force irrigate button, that just triggers it now, and a force irrigate at night (usual schedule) with a calculated value that is shown based on (if we were to irrigate now or if we were to irrigate at current schedule)".
- **Decided (D-55, D-56):**
  - **Four buttons:** Force and Force full, each "now" and "tonight" (the usual window). Every user who may control entities can press them; a read-only user is refused, buttons and actions alike (D-56).
  - **Force:** skips rest nights, rain (measured and forecast) and wind. It keeps the minimum dose (a zone under it gets nothing), the tank and every safety limit.
  - **Force full:** every zone short by any amount gets exactly what it is short; the minimum dose is ignored. It is not a fixed full dose ("reset to wet" was rejected). It takes an optional "water this much instead" amount, a parameter of the action (above 0, up to 100 mm), and offered on the panel's Force full page in 0.5 mm steps up to the largest maximum dose (`view.amount_limits`).
  - **The cap, always:** at most the zone's maximum dose (`dose_max_mm`) per night, the amount too.
  - **Money:** it runs past the month's budget. The month's money pays first; the rest is booked as extra (D-49), never against the month's limit or the 12-month ceiling.
  - **The figures are not on the buttons:** one sensor per button carries what pressing it would do (litres, minutes, the cost split between budget and extra; per zone in the attributes), "now" from now and "tonight" at the next window, kept current.
  - **Dry run:** a press is simulated like a dry-run night ("would open…"); nothing opens, nothing is booked as money.
  - **Live:** it waters through the same night, gate, guard and events as a normal night; there is no second path to the valves.
  - **The top-up (F-231) is dropped:** Force full, with its amount, is how to water past the budget.
- **Defaults chosen in building it** (D-56; each logged for the owner):
  - **Mode Off:** the buttons are unavailable and the action refuses.
  - **Now:** starts at once, at any hour, in or outside the window, and runs to the end of its own work, at the latest until the next night's window opens. It is part of the watering night it falls in.
  - **Now while a night is under way:** refused, with a message (that night already waters what it owes; Cut it first).
  - **Now with someone else watering:** it waits, as any night does (and in Live another valve in a block's gap stops it, D-53).
  - **Still hold a forced zone:** the pause, "skip tonight", rain totals unknown, a known flow, the tank, the pause and wait entities. **Skipped:** rest nights, the soil's wet mark, the rain forecast, measured rain, wind, the money and its pacing.
  - **The amount** is one figure for every zone, the user's own: the dryness and the rain totals don't decide it.
  - **The night's cap** counts what the zone already had that night (its paper runs in Dry run), so pressing twice never passes the maximum dose.
  - **Tonight** is the next night not begun (pressed after tonight's window, tomorrow's). A later press replaces an earlier one; `sprink_o_matic.cancel_force` takes it back; it survives a restart and is spent when its night begins. The plan on the Tonight sensor starts "Forced." while it is set.
  - **A forced watering counts as a watering:** the next night rests by the usual rule.
  - **"Tonight" holds only in the mode it was pressed in:** a mode change (either way) drops it, with a logbook line and the event `force_cancelled` (reason `mode_changed`; `cancel_force` gives reason `cancelled`). A Dry-run press never waters for real.
  - **The cap's water already had:** paper runs count in Dry run only; in Live only real water.
  - **"Now" is refused while the regular night is being begun,** checked before and after its own forecast lookup.
  - **The figures** use the dryness, money and tank as they are now, calm (as the plan does), for "tonight" too.
- **How (built):**
  - `core/force.py`: the press's kinds, times and rules; `planner.decide` with `Tonight.force`: the force rules, the cap and the money split (`Verdict.extra_l`); `night.begin(force=…)`: no wait for rain or wind, and each zone's budget part (`NightState.budget_l`); `state.book`: a forced night's runs book the budget part first, the rest as `Run.extra_l`; `budget.month_use` leaves extra out, `budget.extra` prices it on top.
  - One calculation: the sensors (`state.plan` with the force), the press, the night and the simulator all go through `planner.decide` and the same night engine.
  - **Entities:** `button.sprink_o_matic_force_now`, `_force_tonight`, `_force_full_now`, `_force_full_tonight`; a sensor of each key with the figures; `sensor.sprink_o_matic_extra_cost`.
  - **Actions:** `sprink_o_matic.force` (`when`: now or tonight, `full`, `amount_mm`), `sprink_o_matic.force_figures` (the same data; answers what that press would water and cost, and presses nothing) and `sprink_o_matic.cancel_force`. The first and the last refuse a read-only user, as Home Assistant refuses them the buttons; the figures are for every user (`actions.py`). The "tonight" sensor shows a set amount's figures. The figures and the press read the soil probes through one function, and the sensors are reckoned again within a minute of the dryness moving.
  - **Events:** `night_started` carries `force` (the kind, or none); `force_cancelled` when a "tonight" goes before its night (in the blueprint's defaults).
- **Tests:** `ha/test_permissions.py` (each action and button by an administrator, an ordinary user and a read-only one); `core/test_force.py` (the rules, the cap, the amount, the money split, the extra booking, the night's waits, the press); `ha/test_force.py` end to end (the sensors, Off, dry run opens nothing, rest night, rain and wind, under the minimum, the amount and its cap, a night under way and pressing twice, after a night, the tank, another valve, tonight through a forecast, pressed twice and cancelled, after the window, across a restart, Live past the budget and inside it, Cut; a "tonight" pressed in Dry run then switched to Live opens nothing and books nothing, and one pressed in Live is dropped on leaving Live; the figures for an amount against the night they foretell, and that asking changes nothing; "now" racing the regular night's start). Core: a zone short of its own money leaves the rest of the night's money to the next; the cap counts paper water in Dry run only; a mark of another mode is never spent.
