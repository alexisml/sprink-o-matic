# Sprink-O-Matic features: Passes, waits, limits and safety

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

## Passes and waits

### F-030 Passes
- **Want:** I want a night watered in short passes that the controller allows.
- **Rules:**
  - A pass is one valve for a whole number of minutes.
  - A pass is at most the controller's per-run limit minus one minute, and at most what is still owed.
  - It is also limited by what the tank holds above its reserve and by the time left in the window.
  - The trace says which of these set each pass.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `device_limit` (the controller's per-run limit)
- **Shows in:** trace `pass` ("set by owed / device_limit / tank / window"); message `night.open_dry_run`
- **Tests:**
  - `core/test_night.py::test_dry_run_night_in_waterings`
  - `::test_the_summary_keeps_each_pass_and_a_row_per_zone`

### F-031 One zone at a time, in order
- **Want:** I want zones watered one after the other.
- **Rules:**
  - When several zones are owed water, then the first one in the settings' zone list runs until done, then the next.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** the order of `zones`
- **Shows in:** trace `pass`
- **Tests:** `core/test_night.py::test_zones_in_order`

### F-032 No tiny leftovers
- **Want:** I want the pump not started just for a minute or two.
- **Rules:**
  - When what is left for a zone is less than a minimum pass, then that zone is done for tonight.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `waits.run_min` 3
- **Shows in:** trace `remainder`, `if_watered` ("the last N L is under a 3-min pass and is dropped"); message `night.drop_remainder`
- **Tests:**
  - `core/test_planner.py::test_every_check_is_shown_and_the_deciding_one_marked`
  - `core/test_state.py::test_if_watered_says_what_the_night_then_does`

### F-033 Soak after every pass
- **Want:** I want a wait after every pass, always, so the water soaks in.
- **Rules:**
  - When any pass of any zone ends, then the next pass waits at least the minimum.
  - When a factor is set, then it waits the factor times the pass's minutes instead, if that is longer.
  - When the tank also needs time, then the longer wait counts, not both added.
  - The plan and the night use the same rule.
- **Status:** Shipped 0.5.0 (minimum); 0.6.0 (factor)
- **Settings:** `waits.soak_min` 30 (0–120, 0 = off); `waits.soak_factor` 0 (0–10, 0 = off)
- **Shows in:**
  - trace `soak` ("set by the 30-min minimum" or "set by 2.5 x the 14-min pass")
  - summary attributes `soak_min`, `soak_factor`; `waits_min.soak`; message `wait.soak`
- **Tests:**
  - `core/test_night.py::test_every_pass_of_any_zone_is_followed_by_the_soak`
  - `::test_the_pause_grows_with_the_pass_it_follows`
  - `::test_the_soak_and_the_tank_overlap_rather_than_add`
  - `::test_the_soak_is_an_option_from_0_to_120_minutes`
  - `ha/test_integration.py::test_an_entry_from_before_the_soak_gets_it_and_can_set_it`

### F-034 Tank reserve
- **Want:** I want the tank never drawn below its reserve.
- **Rules:**
  - A pass uses only what the tank holds above its reserve (and above the house's assumed use since it was last full).
  - When the tank is refilling, then it waits until a whole pass fits.
  - When no refill is coming, then it takes what is there, if that is at least a minimum pass.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `tank.capacity_l` (no default), `tank.reserve_l` 0, `tank.house_on_tank` true, `tank.house_lph` 0
- **Shows in:** trace `tank`; message `wait.tank`; phase `refilling`
- **Tests:**
  - `core/test_night.py::test_tank_short_waits_for_the_refill`
  - `::test_no_water_ends_short`
  - `::test_a_low_tank_still_gives_a_shorter_pass`
  - `::test_while_refilling_it_waits_for_a_whole_pass`

### F-035 Wind
- **Want:** I want no watering while it is windy.
- **Rules:**
  - Before each pass, the 10-minute mean wind and the gust must both be under their limits, or it waits.
  - Unknown wind counts as windy.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `waits.wind_mean_kmh` 12, `waits.gust_kmh` 25; entity map `wind`, `gust`
- **Shows in:** trace `wind`; message `wait.wind`
- **Tests:** `core/test_night.py::test_delays`, `::test_wind_limits_are_options`, `::test_windy_all_night_ends_with_the_reason`

### F-036 Raining now
- **Want:** I want no pass started while it is raining.
- **Rules:**
  - When the "raining" sensor is on, then it waits.
  - When that sensor is unknown, then it doesn't wait (the rain totals and forecast already count).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `raining`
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
  - When a zone valve is open that this night didn't open, then it waits.
  - The other watering is booked like any run (F-024).
- **Status:** Shipped ≤ 0.3.0. Stopping the night when this happens during our pass is F-211, decided for B4.
- **Settings:** entity map `zones.<zone>.valve`
- **Shows in:** trace `busy`; message `wait.busy`
- **Tests:** `ha/test_dry_run.py::test_an_outside_watering_is_booked_and_holds_the_dry_run`

### F-040 Controller limit unknown
- **Want:** I want no pass started without knowing the controller's own limit.
- **Rules:**
  - When the controller's per-run limit can't be read, then the night waits.
- **Status:** Shipped ≤ 0.3.0. The hourly plan assumes 15 min in that case (see DESIGN.md, disagreement X-6).
- **Settings:** entity map `device_limit`
- **Shows in:** trace `no_limit`; message `wait.no_limit`
- **Tests:** `core/test_night.py::test_delays` (`limit=None`)

### F-041 Waits counted once
- **Want:** I want to see how long the night waited, and for what, without double counting.
- **Rules:**
  - Each waiting minute is counted under the first reason that applies, in this order: soak, someone else watering, pause, wait while on, rain, wind, controller limit unknown, then tank.
  - The trace also lists the other reasons that were true at the same time.
- **Status:** Shipped ≤ 0.3.0; soak added 0.5.0
- **Settings:** none
- **Shows in:** `waits_min` on the last-night sensor; trace wait steps ("would also wait for: …")
- **Tests:** `core/test_night.py::test_the_soak_and_the_tank_overlap_rather_than_add`

## Limits and safety

### F-050 Controller trouble stops the night
- **Want:** I want the night stopped when the controller is offline, a valve is stuck, or the controller's daily limit is reached.
- **Rules:**
  - When the controller has been offline for 5 minutes, then the night stops.
  - When the "valve stuck" sensor is on, then the night stops.
  - When any "daily limit reached" sensor is on, then the night stops.
  - Any valve we opened is asked to close.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `device_online`, `valve_stuck`, `daily_cap`
- **Shows in:** trace `end`; messages `stop.device_offline`, `stop.valve_stuck`, `stop.daily_cap`
- **Tests:** `core/test_night.py::test_faults_stop_the_night`, `::test_a_fault_closes_our_open_valve`

### F-051 Valve that never opens
- **Want:** I want the night stopped if a valve we asked to open doesn't.
- **Rules:**
  - When a valve hasn't reported open 2 minutes after we asked, then the night stops and it is asked to close, in case it opens late.
- **Status:** Built, not wired. The engine does it; it applies only in Live (F-082).
- **Settings:** none
- **Shows in:** trace `end`; message `stop.valve_did_not_open`
- **Tests:** `core/test_night.py::test_valve_that_never_opens_stops_the_night`, `::test_real_night_waits_for_the_valve`

### F-052 Our valve closes
- **Want:** I want our valve closed, even if the controller misses it.
- **Rules:**
  - When a pass is 2 minutes past its end and the valve is still open, then we ask it to close.
  - We keep asking while it stays open.
- **Status:** Built, not wired (Live only)
- **Settings:** none
- **Shows in:** message `night.close_overdue`
- **Tests:**
  - `core/test_night.py::test_close_is_asked_again_while_the_valve_stays_open`
  - `::test_switching_off_mid_watering_closes_ours`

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
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** message `stop.mode_changed`
- **Tests:** `core/test_night.py::test_mode_change_mid_night_ends_it`, `::test_switching_off_mid_watering_closes_ours`

### F-055 Single choke points
- **Want:** I want exactly one piece of code able to open a valve, and one able to send a message, and both shut unless Live.
- **Rules:**
  - Only the actuator may move a valve, and only the notifier may send.
  - Both refuse unless the mode is Live **and** this build offers Live.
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
- **Status:** Shipped ≤ 0.3.0. The Live notice is only written to the log; sending it is F-212.
- **Settings:** none
- **Shows in:** `select.sprink_o_matic_mode`; message `restart.live`
- **Tests:** `core/test_report.py::test_restart_notice_only_in_live`. The fall back to Off is not covered.
