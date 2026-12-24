# Sprink-O-Matic features: Passes, waits, limits and safety

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

## Passes and waits

### F-030 Passes
- **Want:** I want a night watered in short passes that the controller allows.
- **Rules:**
  - A pass is one valve for a whole number of minutes.
  - A pass is at most the run maximum (`waits.block_max_min`), and at most what is still owed.
  - It is also limited by what the tank holds above its reserve and by the time left in the window.
  - Passes are chained into blocks of continuous watering, with a short gap between zones and the soak only after a block (F-204).
  - The trace says which of these set each pass.
- **Since 2026.12.1 (D-42):** the controller's per-run limit no longer bounds a pass. The integration's own run maximum does: the block maximum of F-204. The controller's limit, if it has one, is the owner's to set at least a minute above it; `device_limit` stays an optional input, for information only: when it is set and would cut a pass short, an alert says so.
  - A new install gets 15 minutes, or `run_min` if that is longer (Q-58, kept, D-60).
  - An install made before the run maximum gets, once, the controller's limit less a minute, at most 120, so its passes keep their length (Q-95; moot since D-60: existing installs need no special handling, D-59; what was released stays). A limit that can't give a valid maximum (unknown, or at or below `run_min`, such as a 0 read before the device reports) counts as not readable yet: it waits up to 15 minutes after start-up, then takes the default. Meanwhile a night uses the default and the controller-limit alert stays off; the Configure form doesn't write the run maximum, so saving it doesn't end the wait, unless the owner types one.
  - The range, the default and the update rule are kept in one place, `core/model.py`.
- **Status:** Shipped ≤ 0.3.0; the run maximum (D-42) 2026.12.1
- **Settings:** `waits.block_max_min` (minutes, from `waits.run_min`, at least 1, to 120; 15 for a new install; emptied in the form, the default); entity map `device_limit` (information only)
- **Shows in:** trace `pass` ("set by owed / block_max / tank / window", with `block_max_min` and `controller_limit_min` in its inputs); message `night.open_dry_run`; alert `alert.controller_limit`
- **Tests:**
  - `core/test_night.py::test_dry_run_night_in_waterings`
  - `::test_the_summary_keeps_each_pass_and_a_row_per_zone`
  - `core/test_night.py::test_each_pass_is_bounded_by_our_own_maximum_not_the_controllers`
  - `core/test_run_limit.py` (the default, the range, the value on update, the warning rule)
  - `ha/test_run_limit.py` (an updated install, a controller that reports late or never, the alert)
  - `ha/test_e2e_risks.py::test_a_controller_limit_below_our_maximum_warns_and_bounds_nothing`

### F-031 One zone at a time, in order
- **Want:** I want zones watered one after the other.
- **Rules:**
  - When several zones are owed water, then the one with the highest weight × dryness goes first (Q-52), and it finishes before the next one starts. The order of the settings' zone list only breaks a tie. In 2026.12.0 the list's order decided.
  - In a block (F-204), the next zone follows after a short gap; one valve at a time still holds.
- **Status:** Shipped ≤ 0.3.0; the driest first 2026.12.1; times the weight (F-201) 2026.12.3
- **Settings:** per zone `weight` 1; the order of `zones` for a tie
- **Shows in:** trace `order`, `pass`
- **Tests:** `core/test_night.py::test_zones_in_order_the_driest_first`, `::test_the_driest_zone_goes_first_and_the_order_is_in_the_trace`

### F-032 No tiny leftovers
- **Want:** I want the pump not started just for a minute or two.
- **Rules:**
  - When what is left for a zone is less than a minimum pass, then that zone is done for tonight.
  - Passes are whole minutes, so a minimum pass is never under 1 minute, whatever `run_min` says.
- **Status:** Shipped ≤ 0.3.0. The 1-minute floor 2026.12.1: before it, `run_min` below 1 could make the pass sizing loop forever.
- **Settings:** `waits.run_min` 3 (not validated: a stored value below 1, 0 included, still loads and works as 1)
- **Shows in:** trace `remainder`, `if_watered` ("the last N L is under a 3-min pass and is dropped"); message `night.drop_remainder`
- **Tests:**
  - `core/test_planner.py::test_every_check_is_shown_and_the_deciding_one_marked`
  - `core/test_state.py::test_if_watered_says_what_the_night_then_does`
  - `core/test_run_limit.py::test_pass_sizing_always_ends`, `core/test_night.py::test_with_no_shortest_run_no_pass_is_under_a_minute`

<a id="f-033-soak-after-every-pass"></a>

### F-033 Soak after every block
- **Want:** I want a wait after every block of watering, always, so the water soaks in.
- **Rules:**
  - When a block ends (F-204), then the next block waits at least the minimum. Inside a block, zones follow one another after the short gap only.
  - When a factor is set, then it waits the factor times the block's watering minutes instead, if that is longer (Q-60).
  - When the tank also needs time, then the longer wait counts, not both added.
  - The plan and the night use the same rule.
- **Status:** Shipped 0.5.0 (minimum, after every pass); the factor 0.6.0; after every block instead of every pass 2026.12.1
- **Settings:** `waits.soak_min` 30 (0–120, 0 = off); `waits.soak_factor` 0 (0–10, 0 = off)
- **Shows in:**
  - trace `soak` (what set it: the minimum, or the factor times the block)
  - summary attributes `soak_min`, `soak_factor`; `waits_min.soak`; message `wait.soak`
- **Tests:**
  - `core/test_night.py::test_every_block_is_followed_by_the_soak`
  - `::test_the_pause_grows_with_the_pass_it_follows`
  - `::test_the_soak_and_the_tank_overlap_rather_than_add`
  - `::test_the_soak_is_an_option_from_0_to_120_minutes`
  - `ha/test_integration.py::test_an_entry_from_before_the_soak_gets_it_and_can_set_it`
  - `ha/test_e2e_risks.py::test_every_pass_is_followed_by_the_soak`

### F-034 Tank reserve
- **Want:** I want the tank never drawn below its reserve.
- **Rules:**
  - Only with a tank (`supply.type: tank`, F-227): an unlimited supply has no reserve and no tank wait.
  - A pass uses only what the tank holds above its reserve (and above the house's assumed use since it was last full).
  - When the tank is refilling, then it waits until the whole block fits (F-204).
  - When no refill is coming, then it takes what is there, if that is at least a minimum pass.
- **Status:** Shipped ≤ 0.3.0. Up to 2026.12.3 there is always a tank; the choice of an unlimited supply (F-227) came with 2026.12.4.
- **Settings:** `supply.type` unlimited (F-227); `tank.capacity_l` (no default; required with a tank), `tank.reserve_l` 0, `tank.house_on_tank` true, `tank.house_lph` 0
- **Shows in:** trace `tank`; message `wait.tank`; phase `refilling`
- **Tests:**
  - `core/test_night.py::test_tank_short_waits_for_the_refill`
  - `::test_no_water_ends_short`
  - `::test_a_low_tank_still_gives_a_shorter_pass`
  - `::test_while_refilling_it_waits_for_a_whole_pass`

### F-035 Wind
- **Want:** I want no watering while it is windy.
- **Rules:**
  - Before each pass, the 10-minute mean wind and the gust must both be at or under their limits, or it waits: exactly at a limit it waters (D-14).
  - Unknown wind counts as windy.
- **Status:** Shipped ≤ 0.3.0; limits per zone (D-50): merged, not in 2026.12.4 yet
- **Settings:** `waits.wind_mean_kmh` 12, `waits.gust_kmh` 25, and per zone `wind_mean_kmh`, `gust_kmh` none (the general ones); entity map `wind`, `gust`
- **Limits per zone (D-50), merged, not in 2026.12.4 yet:** each zone may have its own limit for the wind, the gust or both (a zone more exposed than the rest, or with fine spray); one left empty follows the general limit. `Settings.zone_setting` resolves them, for the night, the dry run and the simulator alike: all of them run `core/night.py` `step`. The evening plan runs it too, but always in calm air, since tonight's wind isn't known: it shows a windy zone in its usual place, as before.
  - **The night waits for wind only when every zone that could go next is held by its own limits.** Otherwise the first zone in the order that may run goes, and the windy one is tried again at the next zone change or block. One valve at a time, as always (F-031). Decided by the owner (D-50), with its cost: with a short tank or night, the drier zone can lose water to a less dry one.
  - **At a zone change** the block goes on with a zone the wind doesn't hold; when it holds all that are left, the block ends there (Q-64), and a zone with more to come gets it after the soak.
  - **A zone held to the end** is left short, like any other the night couldn't finish. The others keep their parts: its water isn't given to them.
  - **The trace** says which zone waited, on which readings and limits, and which went first, once for as long as the same zones are held; a wait for wind names each zone's limits when they differ.
  - **When the wind is why the need isn't met,** on most of the last nights, a repair and the hint name the wind limits, not the window (F-228).
  - **A forced night** heeds no wind limit, a zone's own included (F-233).
  - **The simulator** counts a night's wind as decided inside an hour when the hour's readings straddle any zone's limit.
  - **Rejected:** keeping the order and waiting for the windy zone, which would lose the calm zones' time to one exposed zone (D-50); sharing out again what a windy zone doesn't take, since the wind may drop and the zone still be owed it.
- **Shows in:** trace `wind`; message `wait.wind`
- **Tests:** `core/test_night.py::test_delays`, `::test_wind_limits_are_options`, `::test_only_above_a_wind_limit_waits`, `::test_windy_all_night_ends_with_the_reason`, `::test_a_zone_over_its_own_wind_limits_lets_the_next_go_first`, `::test_the_trace_says_once_that_a_zone_waits_for_calm`, `::test_a_zone_that_waited_for_wind_is_tried_again_at_the_zone_change`; `core/test_sim.py::test_a_replay_heeds_each_zones_own_wind_limits`; `ha/test_e2e.py::test_wind_and_gust_at_their_limits_water`, `::test_a_zones_own_wind_limits_hold_only_that_zone`

### F-036 Raining now
- **Want:** I want no pass started while it is raining, and not while my own sprinklers only make the rain sensor think so.
- **Before 2026.12.1:**
  - When the "raining" on/off sensor is on, then the night waits before the next pass.
  - When that sensor is unknown, then it doesn't wait (the rain totals and forecast already count).
  - It never cuts a pass already running; only pause entities do (F-037).
  - The rain rate input is not read by the night at all. It feeds only the hourly balance, as the hour's rain when there is no daily total.
- **Found in testing:** on one installation, during a hand-run night, the station's on/off rain flag turned on three times while one zone ran, once staying on for over an hour after the run. Every measured rain figure (rate, hourly, daily, event) stayed at 0. The sprinklers' spray fooled the flag; the measured side was clean. A night in Live would have waited on its own water.
- **Decided (D-35), option A:** the "raining now" flag makes the night wait only when rain is also **measured**: the rain rate, or the rise of the daily rain total, at or above a minimum. The flag alone, with nothing measured, is ignored. The minimum is configurable.
- **Rules:**
  - **Measured rain:** the rain rate's current value is at or above the minimum, in mm/h; or, when there is no rate to read, the daily rain total rose at that rate over the last 15, 30 or 60 minutes. A daily total that resets at midnight counts its increase (as `balance.rain_increment` does).
  - **The wait:** while the flag is on **and** rain is measured, the night waits before the next pass, as today. It still never cuts a running pass.
  - **Flag on, nothing measured:** no wait. The trace's `rain` step says "the rain flag is on, but no rain is measured (rate 0 mm/h): ignored".
  - **Flag unknown:** no wait, as today.
  - **No measured input set, or the measured inputs unknown:** the flag counts alone, as today, and the trace says it couldn't be checked (Q-77, accepted as built, D-60).
  - **Measured rain without a flag set (D-60, Q-76; since 2026.12.3):** measured rain at the minimum is enough: the night waits by itself. Its help text (the rain fields and the raining flag) says: if your gauge is in a sprinkler's spray, set a raining flag or move it.
- **Settings:** `waits.rain_min_mmh` 0.2. The owner said "a minimum number configurable at code"; it is an ordinary setting with that default, so nobody edits code (Q-78, accepted as built, D-60).
- **Why 0.2 mm/h:** two tips of a 0.1-mm gauge in an hour, so a single stray tip doesn't stop a night. Rain lighter than that still reaches the balance through the hourly totals (F-002); only the wait ignores it.
- **The cost:** drizzle too light to register on the gauge never makes a night wait. A night may then water during light drizzle, and the balance counts that drizzle afterwards.
- **Rejected:**
  - ignoring the flag while our own valves run and for N minutes after: the long tail seen (over an hour) would not have been covered;
  - leaving it as it is: a Live night would wait on its own spray.
- **Tests of the rule:**
  - `core/test_rain.py::test_the_flag_alone_with_no_measured_rain_is_ignored`
  - `core/test_night.py::test_with_no_rain_flag_set_measured_rain_waits_by_itself` (Q-76); `core/test_rain.py::test_measured_rain_without_a_flag_set_waits_by_itself`; `core/test_sim.py::test_without_a_raining_flag_measured_rain_holds_the_night`
  - `core/test_rain.py::test_the_flag_and_a_rate_at_the_minimum_wait`
  - `::test_a_rise_of_the_daily_total_counts_when_there_is_no_rate`
  - `::test_a_midnight_reset_of_the_daily_total_is_not_a_fall`
  - `::test_without_a_measured_input_the_flag_counts_alone`
  - `core/test_night.py::test_rain_never_cuts_a_running_pass`
- **Note for later (the owner's request, not designed):** a rain sensor may sit inside a zone's spray. The integration could know which zone the sensor belongs to and account for what it detects per zone, telling our own water from rain; where no trustworthy sensor applies, it would use the forecast. Kept as F-229 (parked).
- **Status:** Shipped ≤ 0.3.0; the flag checked against measured rain (D-35) 2026.12.1; measured rain waits by itself when no flag is set (D-60, Q-76) 2026.12.3
- **As built:** Q-77 as proposed, accepted (D-60): the flag counts alone when no gauge can be read. The daily total is read every minute, all day (`Inputs.sample_rain`), kept for the last hour across a settings save; its rise is compared as a rate: the largest over the trailing 15, 30 and 60 minutes (`rain.RISE_WINDOWS_MIN`), each over the minutes its readings cover, and needs 15 min of readings (`rain.RISE_MIN_SPAN_MIN`): until then, after a restart, the flag counts alone and the trace says the rain measured is not known yet. With no reading for 15 minutes (the input table's age limit) the rise is unknown too, and the trace says the total hasn't reported and must report at least every 15 minutes (`Snapshot.rain_total_silent_min`). Rises count from the running maximum: a drop to under half of it is the midnight reset; a smaller one, and its return, add nothing. Rain measured stays measured for 15 minutes (`rain.HOLD_MIN`, `NightState.rain_measured_at`). A rate at the minimum counts whatever unit it came in. The trace notes each time the flag starts being ignored. Tests: `core/test_rain.py` (the rule), `core/test_night.py::test_the_flag_with_no_rain_measured_doesnt_wait_and_the_trace_says_so`, `::test_the_flag_and_rain_measured_wait`, `::test_the_rain_minimum_is_a_setting`, `::test_rain_never_cuts_a_running_pass`; `ha/test_e2e.py::test_the_rain_flag_without_measured_rain_is_ignored`, `::test_the_rain_flag_with_rain_measured_waits`, `::test_rain_from_the_windows_start_stops_the_passes_as_soon_as_it_can_be_measured`, `::test_a_tipping_bucket_stops_the_passes_from_its_first_tip`, `::test_a_total_near_the_minimum_doesnt_flip_the_night_every_few_minutes`, `::test_a_daily_total_that_stops_reporting_isnt_read_as_no_rain`; `ha/test_dry_run.py::test_a_raining_flag_on_with_the_gauge_still_is_ignored`, `::test_a_raining_flag_with_no_gauge_to_read_counts_alone`.
- **Settings:** entity map `raining`; `waits.rain_min_mmh`, read with `rain_rate` and `rain_daily`.
- **Shows in:** trace `rain`; message `wait.rain`
- **Tests:** `core/test_night.py::test_delays`

### F-037 Pause while in use
- **Want:** I want watering to stop while someone in the house needs the water.
- **Rules:**
  - When any "pause while on" entity turns on during a pass, then that pass ends.
  - No new pass starts until those entities have been off for the hold time.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `waits.pause_hold_min` 10; entity map `pause_while_on`
- **Shows in:** trace `pause`; messages `wait.pause`, `night.close_pause`
- **Tests:** `core/test_night.py::test_pause_cuts_a_running_watering_and_holds`, `::test_pause_on_paper_too`

### F-038 Wait while in use
- **Want:** I want watering delayed while something else is going on, without cutting a pass.
- **Rules:**
  - When any "wait while on" entity is on, then no new pass starts. A running pass continues.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `wait_while_on`
- **Shows in:** trace `hold`; message `wait.hold`
- **Tests:** `core/test_night.py::test_delays`

### F-039 Someone else is watering
- **Want:** I want it never to water over another watering.
- **Rules:**
  - When a zone valve is open that this night didn't open, before a block or between blocks, then it waits. In Live, one that opens during our pass or in the gap between two zones stops the night (F-211).
  - The other watering is booked like any run (F-024). Not in 2026.12.4 yet: it also comes off what is still owed tonight, for none of the night's limit or the budget, and the wait lasts until it is booked (F-213).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `zones.<zone>.valve`
- **Shows in:** trace `busy`; message `wait.busy`
- **Tests:** `ha/test_dry_run.py::test_an_outside_watering_is_booked_and_holds_the_dry_run`, `core/test_outside.py::test_nothing_opens_until_theirs_is_booked`

### F-040 Controller limit unknown
- **Want:** I want no pass started without knowing the controller's own limit.
- **Rules:**
  - When the controller's per-run limit can't be read, then the night waits.
- **Removed in 2026.12.1 (D-42): this wait is gone.** No controller limit is needed: passes are bounded by the integration's own run maximum (F-030), so an unset or unavailable limit changes nothing. Disagreement X-6 went with it.
- **Status:** Shipped ≤ 0.3.0; removed in 2026.12.1 (D-42)
- **Settings:** none
- **Shows in:** nothing. The message `wait.no_limit` stays only to word nights kept from an earlier version.
- **Tests:**
  - `core/test_night.py::test_an_unknown_controller_limit_no_longer_holds_the_night`
  - `ha/test_e2e_risks.py::test_a_controller_that_never_reports_its_limit_holds_nothing`

### F-041 Waits counted once
- **Want:** I want to see how long the night waited, and for what, without double counting.
- **Rules:**
  - Each waiting minute is counted under the first reason that applies, in this order: soak, someone else watering, pause, wait while on, rain, wind, then tank. While the controller can't be reached (F-050), that is the reason. "Controller limit unknown" is gone since 2026.12.1 (D-42).
  - The trace also lists the other reasons that were true at the same time.
- **Status:** Shipped ≤ 0.3.0; soak 0.5.0; controller unreachable 2026.12.1
- **Settings:** none
- **Shows in:** `waits_min` on the last-night sensor; trace wait steps ("would also wait for: …")
- **Tests:** `core/test_night.py::test_the_soak_and_the_tank_overlap_rather_than_add`

## Limits and safety

### F-050 Controller trouble stops the night
- **Want:** I want the night stopped when the controller is offline, a valve is stuck, or the controller's daily limit is reached.
- **Rules:**
  - When the controller can't be reached (see below), then the night waits up to 15 minutes, once a night, and then stops.
  - When the "valve stuck" sensor is on, then the night stops.
  - When any "daily limit reached" sensor is on, then the night stops.
  - Any valve we opened is asked to close.
  - **Since 2026.12.1:** a pass running when the night stops for a fault ends as "End tonight" ends it: its minutes so far count in the night's summary, and in Dry run it is booked in the ledger. In Live the ledger books what the controller reports when the valve closes, as for any run (F-024). Before, a dry-run pass stopped by a fault was dropped: no pass and no ledger entry.
  - An unset input counts as fine (F-224); a set one that is unknown or unavailable counts as unreachable.
- **Since 2026.12.1 (D-42):** the owner's words: "yes, wait and resume but only like 15 minutes once".
  - **Before a run,** when the controller is unreachable (online off, unknown, unavailable or missing), or its "valve stuck" or "daily limit reached" sensors can't be read (unknown, unavailable or missing): the night waits and checks again, and resumes when they are back. Only inputs that are set count.
  - **At most 15 minutes, once a night:** when they aren't back within 15 minutes, or they drop out a second time that night, the night stops, and an alert says why.
  - **During a run:** nothing can be done while the controller can't be reached; the pass is left to run its course. When it is back, the night reads the valve's state again and the valve's last run is booked as usual. **Built to Q-97's proposed answer (accepted as built, D-60):** that outage is the night's one; not back within 15 minutes, the night stops (our valve is asked to close; a dry run books the pass up to then).
  - **"Valve stuck" or "daily limit reached" reading on:** the night stops at once, as before; the alert, new, says so until the next night.
  - **The 15 minutes are built in, not a setting:** the owner gave one number, and a setting would add a field few would change. It can become one later without breaking anything.
  - **No age limit** for these: they are on/off entities, which report only when they change, so silence means unchanged (a departure from Q-44's list, see F-224). "Can't be reached" comes from the entity turning unavailable or unknown.
  - **Counted from the outage's stored start,** so a Home Assistant restart in the middle keeps it.
  - **An outage counts once it has lasted 2 minutes** (`OUTAGE_MIN_MIN`): a shorter drop makes the night wait, but isn't the night's one outage. Down 14 minutes, back 1, down again: the second stops the night once it has lasted 2 minutes.
  - **Start-up grace:** for 5 minutes after Home Assistant (the integration) starts (`START_GRACE_MIN`), the controller's entities may still be unknown: the night waits, but that isn't an outage. Still down after the grace, the outage starts then. An outage already running keeps its stored start.
  - **The window's end comes first:** with no pass running, a night whose window has closed or that owes nothing ends as usual (`window_closed` or done), even while the controller can't be reached; a wait never carries a night past its window. A dry-run pass ending by the clock during an outage is treated the same.
  - **Live, mid-pass:** while the controller can't be reached, nothing can be sent, so the run maximum isn't enforced; only the controller's own timer closes the valve. So Live sends each pass's minutes to the zone's run-time number before opening, and raises a repair for a zone without one (F-210); keep the controller's own run limit set too.
  - The 15 minutes, the one outage, the 2 minutes and the 5-minute grace are `UNREACHABLE_WAIT_MIN`, `OUTAGES_PER_NIGHT`, `OUTAGE_MIN_MIN` and `START_GRACE_MIN` in `core/night.py`.
- **Status:** Shipped ≤ 0.3.0; the controller wait (D-42) 2026.12.1. The 5-minute offline stop is gone.
- **Settings:** entity map `device_online`, `valve_stuck`, `daily_cap`
- **Shows in:** wait `unreachable` (trace `unreachable` with what was down and since when, and a `pass` step when it is back); stop `device_unreachable`; alert `alert.night_stopped` for this stop and for `valve_stuck` and `daily_cap`, until the next night begins. The stop `device_offline` is only in nights kept from earlier versions.
- **Tests:**
  - `core/test_night.py`: `::test_faults_stop_the_night`, `::test_a_fault_closes_our_open_valve`, `::test_an_unreachable_controller_before_a_run_waits_and_resumes`, `::test_back_on_the_15th_minute_is_in_time`, `::test_an_unreachable_controller_for_15_minutes_stops_the_night`, `::test_a_second_outage_in_one_night_stops_it`, `::test_unreadable_valve_stuck_or_daily_limit_waits_like_offline`, `::test_an_outage_during_a_run_is_the_nights_one_and_the_pass_goes_on`, `::test_an_outage_during_a_dry_run_pass_past_15_minutes_books_what_ran`, `::test_a_live_pass_cut_by_the_outage_stop_is_asked_to_close`, `::test_a_restart_during_an_outage_keeps_its_start`, `::test_down_14_up_1_down_again_stops_at_the_second`, `::test_a_blip_doesnt_use_up_the_nights_outage`, `::test_an_outage_at_the_windows_end_ends_the_night_as_usual`, `::test_an_outage_in_the_last_pass_with_nothing_owed_after_finishes_the_night`, `::test_unknown_at_start_up_isnt_an_outage`, `::test_still_down_after_the_start_up_grace_is_an_outage_from_then`, `::test_a_fault_books_the_running_pass_as_a_cut_does`, `::test_a_fault_in_live_closes_ours_and_counts_the_pass_booked_by_the_controller`
  - `ha/test_controller_reach.py` (what counts as unreachable; the alert), `ha/test_dry_run.py::test_a_controller_away_at_the_window_waits_then_resumes`, `::test_a_controller_away_15_minutes_stops_the_night_with_the_alert`, `::test_a_restart_mid_night_doesnt_use_up_the_outage`
  - `ha/test_e2e.py::test_a_fault_mid_pass_books_the_pass_as_end_tonight_does`

### F-051 Valve that never opens
- **Want:** I want the night stopped if a valve we asked to open doesn't.
- **Rules:**
  - When a valve hasn't reported open 2 minutes after we asked, then the night stops and it is asked to close, in case it opens late.
- **Status:** Shipped 2026.12.2 (Live only, F-082)
- **Settings:** none
- **Shows in:** trace `end`; message `stop.valve_did_not_open`. The alert too, until the next night begins, like a controller stop (F-050).
- **Tests:**
  - `core/test_night.py::test_valve_that_never_opens_stops_the_night`, `::test_real_night_waits_for_the_valve`; `core/test_alerts.py::test_a_night_stopped_by_the_controller_comes_first`
  - `ha/test_e2e_risks.py::test_live_a_valve_that_never_opens_stops_the_night_and_is_closed`, `::test_live_a_valve_that_never_opens_raises_the_alert`

### F-052 Our valve closes
- **Want:** I want our valve closed, even if the controller misses it.
- **Rules:**
  - When a pass is 2 minutes past its end and the valve is still open, then we ask it to close.
  - We ask again every 30 seconds for 2 minutes, then the night stops (D-54), with an alert.
- **Status:** Shipped 2026.12.2 (Live only, F-082)
- **Settings:** none
- **Shows in:** message `night.close_overdue`; stop `stop.valve_did_not_close`
- **Tests:**
  - `core/test_night.py::test_close_is_asked_again_while_the_valve_stays_open`
  - `::test_switching_off_mid_watering_closes_ours`
  - `ha/test_e2e_risks.py::test_live_a_valve_that_stays_open_is_asked_again_then_the_night_stops`

### F-053 Cut tonight
- **Want:** I want a button that ends tonight.
- **Rules:**
  - When "cut" is pressed, then our pass ends, nothing more is owed tonight, and the night ends "cut by hand".
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** `button.sprink_o_matic_cut`; message `stop.cut`
- **Tests:** `core/test_night.py::test_cut`

### F-054 Mode change ends the night
- **Want:** I want a mode change mid-night to end that night cleanly.
- **Rules:**
  - When the mode changes during a night (or is set to Off), then the night ends "the mode changed" and our valve is asked to close.
  - **Leaving Live** (since 2026.12.2): the night is cut before the mode changes, while still in Live, so the Close passes the gate and the stop's safety message is sent. A Close of a valve we opened passes the gate in any mode anyway (F-210).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** message `stop.mode_changed`
- **Tests:** `core/test_night.py::test_mode_change_mid_night_ends_it`, `::test_switching_off_mid_watering_closes_ours`, `ha/test_e2e_live_gate.py::test_leaving_live_during_a_pass_closes_our_valve_and_says_so`

### F-055 Single choke points
- **Want:** I want exactly one piece of code able to open a valve, and one able to send a message, and both shut unless Live.
- **Rules:**
  - Only the actuator may move a valve, and only the notifier may send.
  - Both refuse unless the mode is Live. Two exceptions: closing a valve we opened passes in every mode (F-210), and the weekly reminder of warnings not dismissed (D-62) is sent in any mode but Off.
  - The only outside service the integration calls is the weather forecast.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none (`const.AVAILABLE_MODES`)
- **Shows in:** log "valve action refused in mode …"
- **Tests:**
  - `test_source_rules.py::test_single_choke_points`
  - `ha/test_dry_run.py::test_the_gates_stay_shut_outside_live`, `::test_a_dry_run_night_plans_logs_and_opens_nothing`
  - `ha/test_integration.py::test_it_calls_no_service_of_its_own`

### F-056 Restart safe
- **Want:** I want a restart, even mid-night, to carry on where it was.
- **Rules:**
  - Everything it keeps is saved: right away after a booking or a choice, otherwise within 10 seconds.
  - When it starts again, then it reloads that state and the night continues minute by minute.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** storage file `.storage/sprink_o_matic.<entry>`
- **Tests:**
  - `core/test_night.py::test_restart_mid_watering`
  - `core/test_state.py::test_the_whole_state_round_trips_through_json`
  - `ha/test_integration.py::test_state_survives_a_reload`

### F-057 Mode across restarts
- **Want:** I want the mode kept as it was after a restart, but never one this build can't run.
- **Rules:**
  - When it restarts, then the mode is what it was.
  - When that mode isn't offered by this build, then it goes back to Off.
  - When it comes back in Live, then it says so once.
- **Status:** Shipped ≤ 0.3.0 (in the log); sent as an event and as the safety message (F-212) 2026.12.2
- **Settings:** none
- **Shows in:** `select.sprink_o_matic_mode`; message `restart.live`
- **Tests:** `core/test_report.py::test_restart_notice_only_in_live`. The fall back to Off is not covered.
