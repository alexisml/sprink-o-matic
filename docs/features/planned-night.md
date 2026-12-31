# Sprink-O-Matic features: blocks, Live mode and the watering window

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

Statuses, design E and the example zones are explained under [Design E and later](../FEATURES.md#design-e-and-later).

<a id="f-204-blocks-of-continuous-watering-up-to-a-maximum-decided-in-part-d-31-d-32-d-42-d-43-d-60-released-in-2026121"></a>

### F-204 Blocks of continuous watering, up to a maximum
- **Want:** the owner's words: "Always up to max", with zones following one another inside a block after "a very short wait, like 1 minute, configurable in seconds, default 30"; the maximum is per block, "with the short gap (minimum zone change wait, or something on that lines)". His worked example matches the one below, with his own numbers.
- **Status:** Shipped 2026.12.1 (D-31, D-32, D-42, D-43, D-60); a run the controller ends early (Q-96) 2026.12.3
- **Decided (D-31, D-32):**
  - The maximum is a setting of the integration (D-31). It limits a **block**: continuous watering by whichever zones, which exists for the tank and the pump, not for one valve (D-32).
  - Blocks are always filled up to the maximum before a wait (F-205).
  - Inside a block, zones follow one another: the valve closes, a **short gap**, the next opens. The gap is a setting **in seconds, default 30**.
  - The **long wait** (the soak, the tank, the pause rules) comes only after a block.
  - The block maximum is what bounds a run; the controller's own limit is not read or required (D-42). The owner's words: "you set it. But on our integration side. We don't know about a limit in the controller. It's just aux logic on the integration side."
- **How it was built:**
  - The setting `waits.block_max_min` bounds each block, and so each pass (F-030), with the default and the update rule below; the controller's limit is information only.
  - **Blocks:** `core/blocks.py` lays the night's runs (`lay`, used by the night and the planner alike) and orders the zones (`order`, Q-52 as proposed, accepted as built, D-60). The night keeps the block in `NightState` (`block_min`, `block_zones`, `gap_until`, `last_close`, `order`). The gap is `waits.zone_gap_s` (default 30): at a close the block goes on when the next zone in order hasn't run in it and a shortest run fits what is left; the runtime and the simulator wake at the gap's end (`night.wake_at`, `night.gap_end`), between the minute's steps. Q-60 to Q-64 built as proposed (accepted as built, D-60), Q-66 (the gap starts on the close report; without one the night stops, F-052). Another valve in the gap waits in Dry run (F-039) and stops the night in Live (Q-65, F-211). Tests: `core/test_blocks.py`, `core/test_night.py` (blocks), `ha/test_blocks.py`, `core/test_state.py::test_if_watered_says_what_the_night_then_does`.
- **Before (2026.12.0):** no blocks. A pass was one valve, at most the controller's per-run limit minus 1 minute, and the soak came after every pass; a zone ran until it had all it was owed, then the next in the settings' list.
- **Example** (block maximum 15 min, gap 30 s, soak 30 min; Lawn owes 25 min and Verge 12 min):

| Block | Runs | Then |
|---|---|---|
| 1 | Lawn 15 | long wait, 30 min |
| 2 | Lawn 10, gap 30 s, Verge 5 | long wait, 30 min |
| 3 | Verge 7 | done |

- **Rules:**
  - **Block length (decided, D-43):** at most the block maximum, counting watering minutes only: the water drawn, not the time that passes. The gaps between zones don't count.
  - **Inside a block:** each zone runs at most once, so a valve never reopens straight after closing (Q-61). A run is bounded by the block, what is owed, the tank and the window; not by the controller's limit (D-42).
  - **No separate per-valve maximum:** a zone's run is at most the block maximum.
  - **A run the controller ends early** (its own limit, lower than ours): the minutes the valve was open are booked, the trace says "closed by the controller before its end", an error shows (the owner: "book it and show error"; it suggests raising the controller's limit or lowering the block maximum), and the block goes on with the next zone after the gap (Q-96, decided as proposed, D-60; since 2026.12.3). Built as: a run seen closed more than a minute before its end (`night.EARLY_MARGIN`), not by us; the alert `alert.run_ended_early` until the next night begins (so in Live the safety message says it once), the logbook line `night.ended_early`, the trace step `ended_early`; the zone's rest waits for a later block. Writer's defaults: a close by hand looks the same and is reported the same; a close with a pause entity on (the pause's, F-037) or in the first minutes after a restart (a valve not read yet) is not early; the alert is not shown in Off. Not covered: a pause entity that turns on, closes the valve and turns off again between two minute steps is never seen, so that close counts as early. Tests: `core/test_night.py::test_a_run_the_controller_ends_early_is_booked_shown_and_the_block_goes_on`, `::test_a_run_closed_on_time_is_not_early`, `::test_a_close_is_early_only_more_than_a_minute_before_its_end`, `::test_a_pause_entity_closing_the_valve_itself_is_not_early`, `::test_a_valve_unread_just_after_a_restart_is_not_an_early_close`; `core/test_alerts.py::test_a_run_closed_early_shows_until_the_next_night_begins`.
  - **Order:** the zones' minutes for the night (F-201) are laid end to end in one order and cut into blocks. A zone's minutes stay together: it finishes before the next zone starts, and it may carry over into the next block, as Lawn does above. The order is the highest weighted remaining dryness first (Q-52, accepted as built, D-60).
  - **A tail too short:** a run shorter than the shortest run (`waits.run_min`, F-032) is not started inside a block; the block ends early and that zone opens the next block (Q-62).
  - **The long wait** after a block: the soak (F-033) of the block, the tank (F-034) and the pause rules (F-037, F-038). The soak factor applies to the block's minutes (Q-60).
  - **Each zone's own rest:** a zone appears at most once in a block, and blocks are separated by the long wait. So between two runs of one zone there is always at least one long wait, and no separate per-zone soak clock is needed. A zone may water in two blocks in a row, separated by that wait.
  - **The tank:** while the tank refills, a block starts only when the whole block fits above the reserve. With no refill coming, a shorter block starts if it is at least one shortest run (Q-63). With an unlimited supply (F-227) there is no tank rule.
  - **Waits at a zone change:** wind, rain, a pause or wait entity, or someone else watering, seen at the gap, end the block there (wind, only when it holds every zone that could go next, F-035, D-50); the long wait counts from the last close (Q-64). Another valve opening during the gap: Q-65.
  - **One zone at a time** (F-031) still holds: the next valve opens only once the previous one has closed (in Live, reported closed, F-052), and then the gap (Q-66).
  - **The controller's own delays:** many controllers have their own pause between zones or a pump or master-valve delay. The gap must be at least that long, or the controller may queue or refuse the next zone. The gap's help text says so. The controller's delay is never read: an error shows when something doesn't work as expected, as Live already does for a valve that doesn't open (F-051) (D-60, Q-67).
  - **The pump's run-on** (for the gap's help text): many pumps keep running for some seconds after a valve closes. A gap shorter than that keeps the pump running through the zone change; a longer one lets it stop and start again.
  - **The controller's own limit (decided, D-42):** if the controller has one, it is the owner's to set at or above the block maximum. Nothing is refused, and runs are not shortened to it (Q-57, settled). **Proposed:** the help text says "at least 1 minute above", and when the optional `device_limit` input is set and lower than the block maximum plus 1 minute, saving the options shows a warning. **Built instead:** the same rule turns on the integration's alert (`alert.controller_limit`) while it holds, since the controller's limit can change after saving.
- **Settings:** `waits.block_max_min` (minutes; default 15, kept, D-60, Q-58), `waits.zone_gap_s` (seconds; decided default 30). `waits.pass_max_min`, proposed earlier for a per-valve maximum, is replaced by `waits.block_max_min`.
- **Why 15 minutes (kept, D-60, Q-58):**
  - The earlier proposal, "none: the controller's limit minus 1, as today", needs a controller limit, which is no longer read (D-42). With no number at all, nothing would bound a run.
  - 15 minutes is a usual cycle length in cycle-and-soak advice for lawns, short enough to limit runoff on heavier soils and a pump's long runs, and the length the examples here already use.
  - It is a starting value: each install should set its own (D-20).
  - **The help text and the manual get a table** of typical maximum run times before a soak, by soil and sprinkler type, on flat ground: from 6–8 minutes (spray heads on clay) to about 60 (rotors on sand), shorter on slopes, a soak of 30–60 minutes, at least 60 on clay. The table and its sources are in F-235, which picks the row when the soil and sprinkler type are set (D-60).
  - **Existing installs on update:** the block maximum is set to the controller's limit minus 1 minute when that limit can be read at the update, so runs keep their length; otherwise 15 (Q-95; moot since D-60: existing installs need no special handling, D-59). **As built:** at start-up the controller's entities often aren't there yet (or read 0), so it waits up to 15 minutes for a limit that gives at least `run_min`, then takes the default (15, or `run_min` if longer); once set, it is stored with the settings and never changed again.
- **Shows in:** the passes of the plan and of the last night, with their times; trace `block`, `pass`, `soak`; the logbook, a line per pass.
- **Proposed and not built:** a table of blocks with their gaps in the plan and the Last night sensor, a `gap` trace step, one logbook line per block, and summary attributes `block_max_min` and `zone_gap_s`.
- **Tests:** `core/test_blocks.py`; `core/test_night.py::test_the_worked_example_blocks_full_first_a_short_gap_inside_the_long_wait_after` (the example above) and the block tests after it; `core/test_run_limit.py::test_a_new_install_gets_15_minutes`, `::test_an_updated_install_keeps_its_runs`; `ha/test_run_limit.py`, `ha/test_blocks.py`

<a id="f-205-full-blocks-first-decided-d-32"></a>

### F-205 Full blocks first
- **Want:** I want each block filled up to the maximum before a wait.
- **Decided (D-32):** "Always up to max": full-first. A night of 30 minutes at a 15-minute maximum is 15 + 15; 25 minutes is 15 + 10, and the 10 may share its block with the next zone (F-204).
- **Rejected:** even splitting (25 minutes at a 15-minute maximum as 13 + 12 instead of 15 + 10), on the owner's own example.
- **Status:** Shipped 2026.12.1, with F-204 (`core/blocks.py`): blocks are filled to the maximum, a zone carrying over into the next block. In 2026.12.0 a zone's passes are full-length first (at most the controller's limit minus 1), then the rest (F-030), each followed by the soak.

<a id="f-208-alternate-zones-pass-by-pass-parked"></a>

### F-208 Alternate zones pass by pass
- **Want:** I want a night that gets cut short to keep the split, rather than the later zone getting nothing.
- **Status:** Parked
- **Rules:**
  - Each next pass goes to the zone furthest below its part.
  - Q-52 would bring back its aim: order passes by weighted remaining dryness (F-201).
  - Parked until real windy nights show the need.

<a id="f-210-actuator-decided-b4-released-in-2026122"></a>

### F-210 Actuator
- **Want:** I want the integration to open and close the valves itself.
- **Status:** Shipped 2026.12.2 (B4)
- **Rules:**
  - When the night opens a pass, then the zone's run-time number, when one is set (an optional zone input, `run_time`), gets the pass's minutes rounded up, and then the valve's switch is turned on; the valve must report open (F-051).
  - Closing is switching the valve off. With a run-time number the controller's own timer closes the valve, and the night switches it off only two minutes past the pass's end (F-052); without one the night switches it off at the pass's end.
  - A valve that doesn't report closed is switched off again every 30 seconds for 2 minutes, then the night stops (D-54).
  - A call that fails is logged; the night then sees the valve not open, or not closed, and acts as above.
  - A run-time number must be in minutes or have no unit: the zone's form refuses another unit, and the actuator doesn't open a valve whose number is in another unit (a number in seconds would close it 60 times early).
  - **Every valve we open is ours until it has closed** (`State.ours`): seen on, then off for a minute on end, with no pass of ours on it. Once no pass of ours runs on it (the night stopped, a mode change, a valve that opened after the night gave up on it, a controller back with it still running), a valve of ours that reports on is switched off, every 30 seconds for 2 minutes, then left on with the alert "still on after 2 minutes" (and its safety message). A valve that reads neither on nor off is left alone until it reads again.
  - **When it stops being ours** (the rule lives in `core/guard.py`'s docstring): seen on, then off for a minute, for good; never seen on, at open timeout + the pass's minutes + close grace, or the window's end if sooner (G1: a valve the owner turns on by hand after that is never switched off, D-53). Whose the water of a late opening is lasts longer than that hold: F-213. It is watched and closed by the entity we switched on, so a zone given another valve, or removed, still has ours closed and never the new one.
  - **Off for a moment is not closed.** When a valve of ours reads off for less than a minute and then on again, then it never stopped being ours: the pass goes on as one, and with no pass on it the valve is switched off again at once. This holds after our own Close too. The night ends a pass as "closed before its end" only when two of its looks, a minute apart, read the valve off; the pass then ends at the first. While the night still tends the pass, the valve is ours however long it reads off. Off and then unreadable, or off when Home Assistant stopped, doesn't say it stayed off. Before, the first off let go of the valve: the rest of the pass was nobody's, and a stop then left the valve open.
    - *Rejected:* letting go at the first off (one stale report leaves our valve open with nobody to close it); letting go at once after our own Close (a controller that is polled may still report the old state right after); going by the pass's planned end (a valve can stay on past it).
    - *Writer's default, open to the owner:* the minute. The night looks once a minute, and a report gone wrong lasts seconds.
    - *Cost:* a hand that turns the valve on again within a minute of its closing is taken for ours: switched off when no pass runs on it, with the logbook saying why, and paid as ours. Turning it on again within the minute starts the minute over.
    - *Known limits:* a valve that reads off for about 2 minutes or more during our pass and then turns on by itself is nobody's: the night has moved on, stops at it (F-211), and leaves it on until the controller's own run limit ends it. A valve stuck on that also flickers gets a new round of closes at each flicker; the logbook and the event say each reason once per opening (`Ours.told`).
  - **The state is kept before the valve is called,** since the valve may report within the call: the hold and the pass are then already there to meet its report.
  - **Closing a valve of ours passes the gate in every mode**; opening needs Live. Leaving Live during a night cuts the night first, while still in Live (F-054).
  - Disabling or deleting the entry switches off each valve of ours that hasn't closed yet, once. A reload or an options save doesn't: the night goes on.
  - **An unloaded entry does nothing more.** When the entry unloads (a reload, an options save, disabling it), then every timer is cancelled and nothing new starts; a call to a valve under way is waited for up to 10 seconds and then dropped, and an hour being read is finished; the runs closed until then are booked and the state is saved. From then on the old runtime drives no valve, books nothing and writes nothing. A night being begun is left for the next runtime. A setup that fails stops its runtime the same way. Before, a run booked in the 5 seconds after an unload was lost.
  - **Not guaranteed:** while Home Assistant is down nothing switches a valve off; the controller's own timer or run limit does. In Live a zone without a run-time number raises a repair.
  - Live is in the offered modes; only an administrator changes the mode (D-47); an automation's call, which has no user, may. An install keeps its own mode through an update.
- **Code:** `actuator.py` (the only code that calls a valve), `core/guard.py` (the valves we opened), `core/night.py` (`CLOSE_RETRY`, `CLOSE_RETRY_FOR`, `Snapshot.timed_valves`).
- **Tests:** `ha/test_e2e_live.py`, `ha/test_e2e_live_gate.py`, `ha/test_e2e_live_invariant.py` (random nights with random faults), `ha/test_e2e_risks.py`, `core/test_live.py`, `core/test_guard.py`, `ha/test_unloaded.py` (what an unloaded runtime may no longer do).

<a id="f-211-another-valve-opens-during-our-pass-decided-b4-d-53-released-in-2026122"></a>

### F-211 Another valve opens during our pass
- **Want:** I want our watering to give way to anyone else's.
- **Status:** Shipped 2026.12.2 (B4, D-53)
- **Rules:**
  - When a valve we didn't open opens during one of our passes, then ours closes and the night stops ("another valve opened"). It doesn't resume; the next night tries again.
  - **In the short gap between two zones of a block (D-53, Q-65):** another valve opening stops the night too. Nothing of ours is open then, so nothing is closed; nothing more opens. Rejected: waiting for it to close and going on.
  - Before a block and between blocks the "busy" wait (F-039) stays as it is.
  - Their valve is never switched off by us.
  - Dry run is unchanged.
  - Known limit: the check is once a minute, so a valve on for less than that during our pass can go unnoticed.
- **Tests:** `core/test_live.py::test_another_valve_during_our_pass_closes_ours_and_stops`, `core/test_live.py::test_another_valve_in_the_gap_stops_the_night`, `ha/test_e2e_live.py` (both).

<a id="f-212-notifications-decided-b4-d-51-d-52-released-in-2026122"></a>

### F-212 Notifications
- **Want:** I want to be told when it comes back in Live after a restart, when a night stops, and about alerts.
- **Status:** Shipped 2026.12.2 (B4, D-51, D-52); the events `force_cancelled` and `budget_gone` 2026.12.3; a weekly reminder of warnings not dismissed (D-62, F-232) 2026.12.4
- **Rules (D-51, the owner's, replacing "a person set in the options"):**
  1. **Events on the bus, always:** one event type, `sprink_o_matic_event`, with a `type` and data: `night_started`, `pass_started` (zone, valve, minutes, start and end), `pass_ended` (zone, minutes, litres), `night_ended` (stopped and why, whether that is a normal end, litres per zone), `alert_on` and `alert_off` (the alert's key), `live_restart`, `valve_switched_off` (a valve of ours switched off outside its pass, F-210), `force_cancelled` (F-233), `budget_gone` (F-230) and `summary` (F-234, 2026.12.5). Each carries the mode and `text`, the sentence in Home Assistant's language. They fire in every mode; the mode is in the data: for a night's events, the night's own mode (`live` or `dry_run`).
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

<a id="f-213-outside-waterings-during-the-night-decided-b4-not-built"></a>

### F-213 Outside waterings during the night
- **Want:** I want water someone else gives counted as watering done, and not as mine to pay for.
- **Status:** Shipped 2026.12.5 (B4, D-66), with the writer's defaults below. Up to 2026.12.4 the run is booked and lowers the zone's dryness, but tonight's owed litres stay, and its cost counts in irrigation's money at any hour.
- **Decided (D-66, the owner's):** what someone else waters **doesn't count towards the night's limit or the budget; it counts as watering done.** "Someone else" is any run whose valve we didn't open: a person at the controller or in Home Assistant, an automation, the controller's own program. At any hour, night or day.
- **Rules:**
  - **Watering done:** when someone else's run is booked, then it lowers the zone's dryness, and may be the zone's watering of that night (F-005), as ours would. When that makes a due zone fine, then it gets nothing more; when it doesn't, then it gets only the rest. The verdict names their water.
  - **Not ours to pay for:** it is in neither the nightly limit (the budget's or `night.max_l`), nor the month's or the 12 months' cost, nor what is left, nor extra (F-233), and it never makes the money gone (F-230) by itself.
  - **Physical all the same:** the tank gave it, the meter saw it, and the utility bills it. So it comes off the tank, and in the tariff it counts as the house's use: our litres are priced on top of it, in the block they really fall in.
  - When a run someone else started is booked while a night is under way (before our first pass, between passes or after our last), then that zone's owed litres drop by what the run was credited, never under 0. The credit is the booking's own (F-024, F-214): the meter's litres, else the flow × the minutes, estimated. A run that was credited nothing (no flow known) changes nothing.
  - When what is left is under a minimum pass, then the zone is done, as after a pass of ours. When nothing is owed anywhere, then the night ends as finished.
  - When their run comes during the night, on any zone, then the other zones keep all they were owed. So a night can end above its limit, by theirs alone: the last-night sentence and the panel then give the total, ours and theirs.
  - When the night is forced, then theirs lowers what the zone still gets, and the month's budget still pays our first litres; extra is what ours goes past it (D-49).
  - Theirs and ours together are the zone's watering of that night: together they may reach the minimum dose, and the zone then rests (F-005).
  - When someone else's valve has closed and its run isn't booked yet (5 seconds, F-024), then the night waits as if it were still open, so no pass is sized without it. In a block's gap this ends the block; it doesn't stop the night.
  - **A run is ours when it is on a valve we opened** (`core/guard.py`), known by the valve's entity, so also after its night stopped or let go of it, and after the zones traded valves in the settings. It is ours until the valve has closed (F-210: off for a minute, not for a moment), over a reload and a restart. An entity renamed meanwhile is followed.
  - **A valve that reports open late:** when the night and the hold of F-210 have both given a pass up without its valve ever reporting on, then our open stays outstanding. If the valve turns on before the controller's run limit (never under our own block maximum) plus 15 minutes have passed since we asked, then that run is ours: in the month's cost and the limit, and the logbook says so. It is not switched off (D-53). After that time, or once the valve was on and has closed, the next run on it is someone else's. An open whose entity is removed is forgotten at that time too.
  - **The limit, when a run of ours is booked after the fact:** the night that asked for it stopped as it gave the pass up, and opens nothing more. So the late run only uses litres that night's limit had granted and never got, unless the valve runs past its pass; then the night can end above its limit, by as much as the controller's own run limit lets it. Its summary isn't rewritten. The money pays it, so the next night's share is smaller. When another night is already under way (a forced one, say), then the run counts in that night: off what its zone is owed, and what goes past the night's room comes off the last zones in the order.
  - In a Dry run a real run counts the same way, and also comes off the Dry run's own count of the tank. The Dry run still books nothing real.
  - F-211 comes first: in Live, a valve opened during our pass or in a block's gap stops the night. That run is then booked after the night has ended, and only the zone's dryness goes down.
- **Rejected:**
  - Leaving the owed litres and trusting the next night to be shorter: the zone gets more than its maximum dose tonight.
  - Working the night's split out again in the middle of it (F-201): zones already watered can't give any back, and the plan people saw in the evening would change for a few litres.
  - Cutting every zone in proportion: several zones left a little short, some under a minimum pass, instead of one.
  - Taking the meter's whole figure for an outlier (F-214) off the owed litres: that water never reached the zone.
  - Counting theirs in the night's limit or the money: D-66 has the options.
  - Handing what the zone no longer needs to the other zones: their parts were set by their own dryness and the money.
  - Letting the simulator invent outside runs: a simulation replays none, and uses the same step and the same booking. Budget versus need ([F-228](planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost)) replays the ones that were booked.
- **Writer's defaults, each open to the owner:**
  - A run counts by when it is **booked**, so one begun before the window and closed during the night comes off too.
  - A run that is still open past the window's end changes nothing tonight.
  - The `night_ended` event stays as it was: its litres are ours.
  - An open of ours stays outstanding for the controller's run limit + 15 minutes. By the limit a run of ours has ended on the controller, and 15 minutes is how long a night waits for a controller it can't reach, so also how late a report may be. Rejected: no bound (a hand on that valve the next day would be paid as ours); the pass's own minutes (reports have come later than that); switching the late valve off (it may be the owner's hand, D-53).
  - A verdict names theirs when it came since last night began, and only where it made the difference: the zone would have been due, rests though ours alone was under a minimum dose, or gets less than its maximum because of it. A zone cut by the money or a short night doesn't name it.
  - A closed month keeps the cost it was closed with; only the current month is counted again after an update.
- **Known limits:**
  - A valve renamed while the integration is disabled or Home Assistant is stopped isn't followed.
  - While an open of ours is outstanding, a run someone starts by hand on that same valve is taken for ours, and paid. A report later than the bound is taken for theirs, and is free.
  - Because our litres are priced on top of theirs, a lot of their water can move ours into a dearer block: our own cost then rises, and the money left pays fewer litres, just as when the house uses more.
  - A run that ends after the window has opened but before the night begins (a restart in between) only lowers the dryness the night starts from.
  - A run whose valve closed in the 5 seconds before Home Assistant stops isn't booked, as before.
  - **A run that spans a Home Assistant restart is counted only from the restart on** (older than this feature, F-024): the valve then reports on as if it had just opened, and nothing stored says since when. The part before is in neither the dryness, the money nor what is still owed, so the zone can get more than its maximum dose that night. A run that ends while Home Assistant is down isn't counted at all. A reload keeps the whole of a run that is open through it; only one that ends in the moment between the old runtime and the new is missed (as before).
  - **A Dry run's paper figures** can pass the dose by about one pass, when a real run is booked during a paper pass on the same valve. No water is given for it; Live has one run there, not two.
  - **F-211 looks once a minute** (as before): in Live, another valve on for less than that during our pass can go unnoticed, and both are open for that time. Its run is booked and counted here.
- **Code:** `core/guard.py` (`is_ours`, `outstanding`), `core/night.py` (`outside`, `late`, the `busy` wait), `core/state.py` (`book_outside`, `book_late`, `outside_l`, `own_watering`), `core/budget.py` (`month_use`, `house_m3`), `core/planner.py` (`_with_theirs`), `runtime.py` (`_snapshot`, `_valve_changed`).
- **Shows in:** the trace's `outside` and `late` steps; messages `night.outside`, `night.late` and `night.late_open` in the logbook; the verdicts; `outside_l` in the zone rows, the last-night sentence, and the panel's tonight, last night and month; `outside_m3` on the month's cost; `outside_l` in a simulation's `real`.
- **Tests:** `core/test_outside.py`; `ha/test_outside.py`; `core/test_guard.py`; `core/test_budget.py::test_what_someone_else_watered_is_the_houses_water_not_irrigations`; `core/test_night.py::test_a_paper_night_never_draws_the_tank_under_its_reserve`.

### F-214 Meters
- **Want:** I want real litres instead of estimates, from whatever meter I have, and I don't want one odd reading, or a meter that stops, to spoil the watering.
- **Decided (D-63).** Rules:
  - **The meter.** When a meter is set, then it is a running total (litres or m³), a flow (L/min), or both; a flow is added up over the run.
  - **A run's use.**
    - When a zone has its own meter, then a run used what that meter counted while its valve was open.
    - When it hasn't, and there is a supply meter, then the run used the supply meter's difference over it.
  - **The normal rate.** When a run is measured, then it is kept as L/min, the zone's last 20; their median is the zone's flow, and the "estimated" flags go away.
  - **An outlier.**
    - When a zone has at least 5 measured runs and a new one is more than about 3 scaled MAD from the median, then the zone is credited its normal rate × the run's minutes, and the learned rate skips the run.
    - The difference is ignored and not shown. The money always counts what the meter measured.
    - When 3 of a zone's last 5 measured runs are outliers, then a dismissable repair says the zone's flow changed, and learning restarts.
  - **A silent meter.**
    - When a meter is unavailable, or doesn't move while its zone runs, then the run counts the learned rate × its minutes, marked estimated.
    - When that happens 3 runs in a row, then a dismissable repair says the zone's meter isn't reporting.
    - A meter never stops a watering.
  - **A wrong meter** (the bound of 1.5 times is the owner's, 2026-12-22). Minutes are litres over the flow, so a flow read too low waters too long.
    - When a zone's learned flow is under its estimate / `meter_factor`, then that much is used instead, in the watering's minutes and in what a run is credited, and it is marked estimated. So no reading makes a zone run more than `meter_factor` times the minutes its estimate gives.
    - When a zone has a meter and no estimate, then it isn't watered by itself, in Live or in a Dry run (the owner's, 2026-12-22): the estimate is what the water is worked out from without a meter, and the only check on one. A dismissable repair asks for it, and the forms require it beside a meter. Runs started from elsewhere are still measured and counted.
    - When the learned flow is more than `meter_factor` times under or over the estimate, then a dismissable repair says the two disagree.
    - When a run's flow is over `tank.pump_max_lpm` (or `meter_factor` × the estimate, when that is more), then the run counts as a silent one, and its litres are not billed.
    - When a run's flow is under the estimate / `meter_factor`, then the money counts what the zone was credited, not the meter's figure (the owner's, 2026-12-22): the one exception to "the money always counts what the meter measured", and only while the meter is under the bound.
    - When a total rises by more than 500 L/min since it last moved, and 100 L more, or a flow says more than that, then the reading is refused: nothing is counted, and a run it fell in isn't measured by that sensor. When the total comes back in line with what it was, then it goes on from there and nothing was missed.
  - **The house's month.** When there is a supply meter, then the house's use is the meter less irrigation (a forced night's extra too), and never less than `budget.expected_house_m3`. What someone else watered comes on top of that (D-66).
  - **A tank.** When the meter before a tank has a flow, then it tells the refills and when the tank is full (F-073, F-227).
- **Rejected (D-63):** totals only or flows only; only zone meters counting; the plain difference with no outlier test; a check on flow samples inside the run; showing an outlier's extra as other use; warning on the first silent run; skipping a zone whose meter is silent. For a wrong meter: no bound, as one that reads low could overwater for hours (the owner); a warning alone, which leaves the watering running for hours until someone reads it; refusing a low reading as if the meter were silent, which would hide a meter that measures a real change, like a blocked sprinkler; bounding a high reading too, as it only shortens a watering; for a zone without an estimate, watering it under a ceiling of time, fixed at 2 hours, or a maximum of minutes given per zone, required or optional (the owner; why in D-63). For the money: always billing the meter's figure, which lets a meter that reads low leave the budget nearly untouched (the owner).
- **Status:** Shipped 2026.12.4 (decided 2026-12-21, D-63), with the writer's defaults below.
- **Writer's defaults, each open to the owner:**
  - **Picking the meters:** entities in the inputs form, like every other sensor: `supply_total` and `supply_flow` for the supply, `meter_total` and `meter_flow` per zone. The old flags (`zones.*.meter`, `tank.flow_samples`), which never worked, are gone; stored ones are dropped when read.
  - **An estimate beside a meter** is used until the zone's first measured run. Before, it was refused, and a metered zone had no flow, so it never watered and could never learn one.
  - **`supply_meter`** now says only where the supply's meter is (before the tank or after its pump). It is needed only with a tank; the forms refuse a tank and a supply meter without it.
  - **A total before a flow:** with both, the total measures the run, and the flow stands in when the total gave nothing.
  - **What a run is measured between:** its valve opening and 5 seconds after it closed (or the next valve opening). A meter that reports rarely blurs a run's edges: one that reports every few seconds is best.
  - **A run under 5 minutes** is counted, but neither learned from nor held against the meter. Under 1 L/min over a run, or a tenth of the estimate when that is less (a drip zone), the meter "doesn't move".
  - **The least spread** taken as normal is 10% of the median, so runs nearly alike don't make every small change an outlier.
  - **500 L/min** as the most any pipe delivers (30 m³/h), far over a garden's or a house's supply, and 100 L more at once: reports a slow network delivers together.
  - **Learning restarts** from the three odd runs themselves; the bound holds for them too. The repair stands until the zone has 20 measured runs again.
  - **A total that falls:** under 90% of the last reading it is a reset, and counts from zero. A smaller dip is noise. Back at its old figure within 10 minutes, it was a glitch, and nothing is counted twice. Later than that, or after a jump of over 1000 L in one reading, it still goes on from its old figure when what came in since fits a pipe.
  - **Not measured, and no fault of the meter:** two zones open at once on the supply's meter, and a run Home Assistant restarted in. They count the flow × the minutes, estimated.
  - **No age limit:** a total that stands still is what a meter does while no water runs. Silence shows on the next run.
  - **A meter before a tank** sees the refills, not the runs, so a zone's flow is learned from the refill after a cycle only it watered in (F-073). Nothing is learned from a cycle when a level sensor counts the tank, or a valve was open as the refill ended.
  - **Small refills before a tank:** while those since the tank was last full add up to under half of what was booked out, each is taken for the house's own use: it neither fills the tank nor teaches, and its litres are taken back. After 3 nights in a row of them a repair says that the tank may not be filling, and from the next night on every refill fills it until one brings enough again. A wrong estimate, or a `house_lph` too high, can still hold the watering: with the count at the reserve nothing runs, so nothing refills, and it stays held until someone acts (the owner's, 2026-12-22; F-073). The repair says how to get out.
  - **The tank** is drawn down by the litres the meter counted, or those the zone was credited when that is more, so a low meter doesn't make it look full.
  - **The month a meter is added** keeps the expected house use: the meter didn't see its start.
  - **What a watering costs** (a plan, a booking, a forced night's extra) is priced on top of the expected house use; the month's spending on top of the larger of that and what the meter gives the house so far.
  - **The counters are stored** every hour, after a run and at the new day, not every minute.
  - **The simulator** uses the flows learned and the same rules, and replays no meter: it has no readings of the nights it makes up.
- **Settings:** `supply_meter` none (`mains` or `pump`); `meter_factor` 1.5; `tank.pump_max_lpm` 80; inputs `supply_total`, `supply_flow`, and per zone `meter_total`, `meter_flow`
- **Shows in:** `sensor.sprink_o_matic_zone_water_<zone>` attributes `flow_lpm`, `flow_from`; the panel's zones; trace `flow`; repairs `flow_changed`, `meter_silent`, `meter_off`, `estimate_missing`, `refill_small`
- **How (built):** `core/meter.py` (a counter fed by a total or a flow, and a run's use between two readings), `core/water.py` (the normal rate, the bounds, the outliers, the warnings), `core/budget.py` `house_m3`.
- **Tests:** `core/test_meter.py`, `core/test_water.py`, `core/test_budget.py`, `core/test_tank.py`; `core/test_meter_nights.py` (wrong meters over whole nights); `ha/test_meters.py` end to end; `ha/test_forms.py::test_a_supply_meter_with_a_tank_needs_its_place`.

<a id="f-219-daily-limits-in-the-dry-run-and-the-plan-dropped-d-60"></a>

### F-219 Daily limits in the dry run and the plan
- **Want:** I wanted the dry run and the plan to stop where the controller's own daily limits would stop a real night.
- **Status:** Dropped 2026-12-20 by the owner (D-60): "controller limits are out of our scope, and should really follow our decisions, not the other way round". The integration's own absolute maximum (D-58) applies on paper and in Live alike. The controller's limits are neither read nor mirrored (Q-11). Nothing of it was built.
- **What it proposed:**
  - When a zone's minutes tonight reach the controller's per-zone daily limit, or all zones reach the total, then that zone or the night stops, on paper as in Live.
  - **Why:** only the controller's "limit reached" sensors stop a night (F-050). On paper they never trip, so a dry run can show more minutes than a live night could give.

<a id="f-220-the-irrigation-window-of-my-choice-decided-d-25-d-40"></a>

### F-220 The irrigation window of my choice
- **Want:** I want to choose when watering may happen: a start and an end, each at a clock time or a set number of minutes before or after sunrise or sunset, and a window that may run from one day into the next.
- **Status:** Shipped 2026.12.1. The requirements are decided (DESIGN.md D-25), and the design below was accepted as proposed (D-40). Built as below except the migration (Q-116). Q-116 to Q-119, chosen in the build, accepted as built (D-60).
- **Before (2026.12.0, F-001):**
  - Settable: `window.start` 00:05, `window.latest_end` 07:00, `window.before_sunrise_min` 15. Saving them reloads the entry, and the start timer follows.
  - Fixed in code:
    - The end is always min(`latest_end`, sunrise − `before_sunrise_min`) (`core/night.py` `window`). The sun can't be switched off, and the start can't follow the sun.
    - Start and end are put on the same date. A window that crosses midnight, or starts after that day's sunrise, ends before it starts: it never waters, and nothing warns when saved.
    - Nothing checks that `start` is before the end.
    - Sunrise comes from Home Assistant's home location (`runtime.window` calls `homeassistant.helpers.sun.get_astral_event_date`), not from `site`. When there is no sunrise that day, the end is `latest_end`.
    - The night begins on a fixed time-of-day timer (`runtime.async_start`, `async_track_time_change` at `start`). A start missed because Home Assistant was down that minute is not caught up.
    - A pass ends 2 minutes before the window (`WINDOW_MARGIN_MIN`). New day at 00:00:10, the hourly balance and plan at minute 12, the night's step at second 30.

#### Settings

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

A plain `"HH:MM"` is short for `{at: "HH:MM"}`. The defaults reproduce 2026.12.0's window exactly: `start: {at: "00:05"}`, `end: {sun: sunrise, offset_min: -15, latest: "07:00"}`.

#### Rules
- **Which night.** Night *D* is the one whose start event falls on date *D*: the clock time on *D*, or that date's sunrise or sunset. A night keeps the name *D* even when its start, after the offset, falls on *D* + 1.
- **The start** is the start event plus its offset, moved forward to `earliest` if it is before it.
- **The end** is the first end event *after the start event*, plus its offset, moved back to `latest` if it is after it. So `sunset + 120 → sunrise − 30` ends the next morning, and `00:05 → sunrise − 15` ends the same morning.
- **A limit is placed nearest the time it limits:** the occurrence of that clock time within 12 hours of the edge's own time. "Not after 07:00" means that morning's 07:00, whatever the date.
- **No crossing into the next night.** When the end is after the next night's start, it moves back to it. The options flow refuses settings where this happens on any day of the year.
- **An empty night.** When the end is at or before the start (the offsets cross over, as on short summer nights far from the equator), the night records that it had no window, owes nothing, and stops at once with a new reason "the window is empty tonight". The zones still get their verdicts, for the summary.
- **A night of a day's length.** Windows longer than 16 hours (a start equal to the end gives 24 hours) are counted by the form's year check and named in its description, as a hint that a shorter one was meant.
- **A short night.** When the window holds less than one minimum pass (`waits.run_min` + 2 min), the night stops "no time", as today.
- **No sun that day** (polar day or night: Home Assistant gives no sunrise or sunset): the edge uses its limit alone, the start's `earliest` on date *D* and the end's first `latest` after the start. An end with no limit, or a start with no `earliest`, leaves that night without a window: it stops at once with a new reason "no sunrise or sunset today". The alert sensor says so while it lasts.
- **Daylight-saving days.** Clock edges are local times, sun events real instants. A clock time that doesn't exist that day moves forward by the change; the window's length is real minutes. A repeated time comes once (`core/clock.py`; F-001).
- **The night begins at its window's start**, on a timer at that instant, and its first step comes at the next minute's step. A start missed (Home Assistant down, or the start moved by a settings change) is begun at the first minute's step inside the window, while the night hasn't begun and its end hasn't passed, so a restart inside the window begins a missed night late (DESIGN.md Q-19). The last night is looked at first, then tonight, then tomorrow's (a start moved to the evening before by a negative offset). A night not begun whose start is still to come holds the later ones back, so the nights begin once each and in order: a night with no time today never takes the place of last night's, still to come. A night with no time begins at its start, or on its date when it has none, and stops at once.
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
- **"Watered last night" and the day's minimum dose (F-005)** count by **watering night**, not calendar date: a run belongs to the night whose start is the latest at or before it. A manual run at 18:00 before a 22:00 window belongs to the previous night, so tonight skips the zone, as one expects. With the default 00:05 window this gives the same result as the calendar date.
- **The balance** stays hourly: the night reads the deficits at its start, whatever time that is.
- **Money** stays by the date each run **started**: a night across the billing month's first day bills each run to its month, so that night shows in both. A pass that started before midnight on the month's last day and ends after the month has closed (00:00:10) is added to the closed month when it is booked (DESIGN.md Q-118). The simulator's day rows count litres and cost by the same date.
- **The new day** (the dry-spell count, the billing month) stays at midnight: both are calendar things.
- **The controller's daily limits** reset at the controller's own midnight, so a window across midnight spans two controller days. A "daily limit reached" sensor stops the night (DESIGN.md Q-24). F-219, which would have counted per controller day, is dropped (D-60).
- **The tank** is reckoned every minute; nothing changes.

#### How it shows
- **Trace:** the `window` step says how each edge was resolved, for example "waters from 22:00 (sunset 20:00 + 120) to 05:26 (sunrise 05:56 − 30)", with `start`, `end`, `sunrise`, `sunset` and what set each edge (`event`, `earliest`, `latest`, `next_night`) as inputs.
- **Entities:** two timestamp sensors, `sensor.sprink_o_matic_window_start` and `sensor.sprink_o_matic_window_end`, for the next or current night. The Tonight sensor has a `window` attribute (`start`, `end`, `set_by`) for the plan and for tonight.
- **Plan:** the plan simulates the resolved window. An empty night or no sun times shows as such instead of zone lines.
- **Messages:** stops `stop.window_empty` ("the window is empty tonight") and `stop.no_sun_times` ("no sunrise or sunset today"). `stop.no_time` reads "no time left in the window" (DESIGN.md Q-20).

#### Validation in the options flow
- Each edge has exactly one of `at` and `sun`; `sun` is `sunrise` or `sunset`; `offset_min` is between −720 and 720.
- Every clock time is a quoted `"HH:MM"` string. A number is refused with "write times in quotes", since an unquoted `21:30` reads as a number.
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

<a id="f-233-force-irrigate-decided-d-55-d-56-built-not-released"></a>

### F-233 Force irrigate
- **Want:** the owner's words: "add a force irrigate button, that just triggers it now, and a force irrigate at night (usual schedule) with a calculated value that is shown based on (if we were to irrigate now or if we were to irrigate at current schedule)".
- **Status:** Shipped 2026.12.3 (D-55, D-56); a now that gives up just before the window uses up that night: not in 2026.12.9 yet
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
- **Defaults chosen in building it** (D-56):
  - **Mode Off:** the buttons are unavailable and the action refuses.
  - **Now:** starts at once, at any hour, in or outside the window, and runs to the end of its own work, whatever the window does meanwhile (D-89): the regular night waits for it, and doesn't begin at all if it was stopped with the window open or left no time in it. It gives up 6 hours after the press (`force_gave_up`). It is part of the watering night it falls in.
  - **Now while a night is under way:** refused, with a message (D-89: neither added to it nor queued after it).
  - **Now with someone else watering:** it waits, as any night does (and in Live another valve in a block's gap stops it, D-53).
  - **Still hold a forced zone:** the pause, "skip tonight", rain totals unknown, a known flow, the tank, the pause and wait entities. **Skipped:** rest nights, the soil's wet mark, the rain forecast, measured rain, wind, the money and its pacing.
  - **The amount** is one figure for every zone, the user's own: the dryness and the rain totals don't decide it.
  - **The night's cap** counts what the zone already had that night (its paper runs in Dry run), so pressing twice never passes the maximum dose.
  - **Tonight** is the next night not begun (pressed after tonight's window, tomorrow's). A later press replaces an earlier one; `sprink_o_matic.cancel_force` cancels it; it survives a restart and is spent when its night begins. The plan on the Tonight sensor starts "Forced." while it is set.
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

### F-236 A night that fails is never silent
- **Want:** when a night can't start, for whatever reason, I am told that watering did not run and why.
- **Status:** Shipped 2026.12.5; something stored that can't be used is named and the rest goes on (D-93): not in 2026.12.9 yet
- **Before:** an empty value stored by an earlier release (`budget.summer: null`) made the start of every night fail. It was tried again each minute, about 400 lines in the log a night, and nothing else said that nothing was watered.
- **Rules:**
  - **What is told:** the Alert (so its event, and in Live the safety message), a repair, and a line on the panel's main page: since which night, and why. In Dry run and in Live alike. In Off nothing is owed, so only the log has it.
  - **Why, in plain words:** the cause isn't known and Home Assistant's log has the error: an exception's text is never shown. No stored setting can be the cause: one that nothing can use stops the setup, whose repair names it (below).
  - **Once per cause, not per try.** A cause is the error's type and the function that raised it, whether it stops a night's start or a later step. The night after, the same cause changes nothing: the text keeps the first night.
  - **At the second failure in a row**, of the start or of a step: one that works a minute later stops nothing, and is only in the log. Only the minute's own steps count, so two are a minute apart: the timers of a window's start, a gap's end and a pass's end try in between. At once when no other try comes before the window ends.
  - **Logged once:** the first error of each kind in full, the rest at debug level. So are the plan, the force figures, budget versus need and the hourly balance, which fail with it.
  - **It goes** when a night takes a step. One that started and couldn't go on goes when a night has watered and ended without that failure: the error may wait further into the night, which would then tell it again every night. A night with nothing due, or in Off, takes no step and clears nothing.
  - **A restart in Live** doesn't say that tonight's watering will run while it stands. The `live_restart` event still goes out, with no text.
  - **It can't be dismissed**, as the ignored tank sensor (F-071) can't.
- **A night that starts and then fails:**
  - **One failed step with water running** is let pass. The valve stays open until the next minute's step: it is still ours, the watch on our valves and the water's count have just worked, and the controller's own timer runs. What can come up to a minute late is the close for a pause entity, a stuck valve, another valve open, the controller's daily cap or a controller that is offline. Wind, rain and the tank don't close a running pass, with or without a failure. A pass that is over isn't let run on: if the step that closes it fails, on the minute or by the timer between two, the valve closes at once, and is asked again as any close is. Rejected: leaving it to the next minute's step, which added up to two minutes to a pass that a zone gap had opened.
  - **At the second in a row** the valve closes, with the guard's retries (F-210), and the night ends with the reason `failed`.
  - **With no water running** its steps are tried again until its window ends. Then it ends the same way, so that the next night can begin. If one works before that, the night goes on: it waters, the panel's Home says what each zone does, and it ends as any night. The alert and the repair stay, by the rule above (corrected 2026-12-24, since 2026.12.7: until then that night was still ended with `failed`).
- **No water of ours runs unwatched or uncounted.** The watch on our valves and the reading of the meters are part of the night's step. If either fails, our valves close at once, at the first failure, and are asked again every minute while they don't read off. The night goes on if the next step works, and ends at the second failure. No zone opens as a gap ends without them. What ran is booked all the same, by its minutes when the meter couldn't be read.
  - The watch has nothing to look at, so nothing to fail on, until a valve is ours. If it is broken from the start, one valve opens and closes in the same moment. After that none does.
- **A valve's close waits for nothing:** an error before it (the log, the alert, the store, telling the failure itself) doesn't stop it.
- **Each other part of the minute stands alone:** the weekly reminder, the month's summary, the alert, the force figures. An error in one is logged once and the rest go on. A reminder that failed stopped the whole step, and with it every night: now the nights run, and only the reminder doesn't go out.
- **The panel** can meet the same error in its figures. Then it shows the alert and the warnings alone, and to an administrator the settings, with the mode.
- **A setup stopped by stored settings** (by F-226's one rule; since D-93 only when none that worked are kept, and else the rest goes on with no watering): a repair names every one of them, and so does the integration's line in Devices & services. Configure opens with them.
- **Limits:** the alert stays until a night takes a step, which can be days if nothing is due. An error just after an opening is stored (in its event or the alert) leaves the valve never asked to open, and the night ends with "the valve didn't open", as before. With a watch that stays broken, a valve of ours is asked to close only for as long as a run of ours could last: later it may be on by hand.
- **Writer's defaults:** the rules on when it goes; two failures in a row; that a running pass is then ended rather than left to the controller's timer; that it can't be dismissed.
- **Rejected:**
  - Taking an empty stored value as its default: a budget has none, and a limit the owner believes is set would silently be another.
  - Watering with an empty value stored until a night fails on it (as first built): which ones are harmless isn't known, so since F-226's rule each stops the setup, whose repair names it (writer's default).
  - Ending the night at its first failed step, water or not: a single odd reading would lose the whole night. It did, with water running, as first built.
  - The watch on our valves and the meters as parts that stand alone, as first built: the nights watered in full, and nothing was booked nor told.
  - Finding which stored setting an error comes from, by doing what failed again on paper with each one mended in turn (in 2026.12.5 and 2026.12.6). It was a second opinion on what a setting may be, given at night, when nobody is there to put it right. The setup now refuses every value that could make a night fail (F-226), so there is nothing left to trace (since 2026.12.7).
  - Any night that ends well clears it: nights with nothing due did, and the message went out again and again.
- **Code:** `core/failed.py` (the cause, the words, when it is over; pure), `core/guard.py` (`unwatched`), `core/night.py` (`closing`), `runtime.py` (`_night_failed`, `_told_failed`, `_night_works`, `_watch`, `_part`, `_log_once`), `__init__.py` (`_setup_failed`), `core/view.py` (`outline`).
- **Tests:** `core/test_failed.py`, `ha/test_failed_night.py`.
- **Manual:** `docs/manual/messages.md`, `docs/manual/troubleshooting.md`.
