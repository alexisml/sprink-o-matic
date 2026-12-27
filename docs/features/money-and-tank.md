# Sprink-O-Matic features: Money and the tank

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

## Money

### F-060 Monthly and yearly budget
- **Want:** I want irrigation to cost no more than a set amount a month, and a set amount over 12 months.
- **Rules:**
  - The month follows the meter's reading day.
  - Summer months have one ceiling and the rest another.
  - It plans to the ceiling less a safety margin.
  - When the 12-month total would pass its own ceiling (less the margin), then that becomes the month's limit.
  - What irrigation costs is only what it adds to the bill on top of the house's own use.
  - What someone else waters costs irrigation nothing: it counts as the house's use, for the tariff's blocks alone (D-66, F-213; up to 2026.12.4 it counted as irrigation's).
- **Since 2026.12.3 (D-49, D-56):** what forced waterings (F-233) cost past the month's money is extra, kept apart in `sensor.sprink_o_matic_extra_cost`: it is not counted in `month_cost`, `_year_cost` or the 12-month total, so it never uses the 12-month ceiling's room. (D-49 was decided for the top-up, F-231, since dropped for Force full.)
- **Status:** Shipped ≤ 0.3.0; forced waterings' extra kept apart 2026.12.3
- **Settings:**
  - `budget.summer`, `budget.winter`, `budget.year` (no default)
  - `budget.margin` 0.15, `budget.summer_months` {11, 12, 1, 2, 3}, `budget.reading_day` 1, `budget.expected_house_m3` 10
- **Shows in:**
  - `sensor.sprink_o_matic_month_cost`, `_year_cost`, `_budget_left`
  - trace `objectives`
- **Tests:**
  - `core/test_budget.py::test_billing_month_calendar`, `::test_billing_month_from_a_reading_day`, `::test_reading_day_must_exist_every_month`, `::test_ceiling_by_season`, `::test_month_allowance_is_the_tariff_edge_under_the_margin`, `::test_spent_is_irrigations_extra`, `::test_twelve_months_can_be_the_limit`, `::test_only_the_last_eleven_closed_months_count`, `::test_mains_meter_plans_against_at_least_the_usual_house`
  - `core/test_state.py::test_new_day_closes_the_billing_month`
  - `ha/test_e2e_risks.py::test_a_run_of_theirs_lowers_the_deficit_and_the_tank_and_costs_nothing`

### F-061 Tariff
- **Want:** I want water priced the way the utility bills it.
- **Rules:**
  - The bill is a fixed charge, then flat steps, then per-m³ blocks.
  - Optionally, once the month passes a set volume, every m³ above it is billed at the price of the block the total reached.
  - **A price of 0 is free water.** What the money pays is the most that can be added without passing the month's money on the way; free m³ count in it. When that has no end (the last block is free and the money pays the way to it), or is over a million m³ a month, **the money sets no limit**: no nightly limit from the budget (`unlimited`), no "money gone", while the absolute maximum, the doses, the tank and the window still hold.
  - A tariff that ends, or has no block, is refused by the form; one already stored goes on at its last price (0 without any), so a night never fails for it. A price is a number from 0 to 1e12.
  - **A lost price is unknown, never a number.** The form took infinite prices up to 2026.12.4, and the store loses them. A bill that needs one isn't known, nor is any cost that needs that bill, and the money pays for nothing whose cost isn't known (No limit asks no money, and a force press waters past it). Water whose bill needs only the other prices is still watered, at its own price. Costs not known show as unknown (`$ ?` in the panel); with nothing irrigated yet, irrigation has cost 0 whatever the bill. A repair and Home Assistant's log ask for the price, and name it (dismissed, the repair comes back when another price is lost, or one is lost again); the tariff form shows it as `?`, and Save asks for it.
  - **Irrigation never costs less than 0,** whatever the tariff. With `whole_block_from` and a price that falls from one block to the next, the bill itself falls when the month passes into the cheaper block. That is a saving on the house's water, so irrigation counts 0: it adds nothing to the month's money nor to the 12 months'. (One watering can still show a cost under 0: it lowers what the month's irrigation had cost so far.)
  - **A closed month whose cost isn't known** (a price was lost, or the month was stored under 0 or at 1e9 or more, which a lost price caused) is priced from its own m³ by the tariff as it is now. While the tariff can't say either, the 12-month cost is unknown, and that month holds nothing back from the 12 months' money; the month's ceiling still holds.
  - **m³ count to the millilitre** against the tariff's limits (`whole_block_from` too), and what the money pays is found limit by limit. Before, float rounding could put a sum a hair above a limit and bill it at the next step's price, so a whole dear or lost block could be skipped.
  - **Planning always comes back.** No loop of it turns more often because two settings are far apart: a night's runs, and each zone's part of a split night, are at most a day of minutes. Before, a flow far too small (0.000001 L/min) laid runs, or handed out a split night's spare minutes, without end, and Home Assistant froze. In a split night, a zone that would need more than a day for its minimum dose drops out.
- **Weighed and rejected (free water):**
  - Refusing a price of 0 in the form: it is a real tariff (a well, a flat rate), and settings already stored would still stop the night.
  - A very large number in place of "no limit": the nightly limit, the pacing and the sensors would show it as a real figure.
  - Treating it as No limit: that is the user's own choice, with its own words and its own confirmation.
- **Weighed and rejected (a lost price):**
  - A very large number in its place (1e12): the house's own bill can hold it too. The bill past that step is then lower, irrigation "costs" less than nothing, and all water is free.
  - Watering nothing while any price is lost, needed or not: a price only a very wet month reaches would dry the garden.
  - Taking a neighbouring price: a made-up bill, shown as if it were real.
  - A negative month left as it is in the 12 months: the year would then allow more than its budget for irrigation.
- **Weighed and rejected (a flow far too small):**
  - Only a minimum in the form: a flow already stored would still freeze Home Assistant. The form has one too: **0.01 L/min** (writer's default), 0.6 L an hour. A zone of a single slow dripper, 1 L an hour, has 0.017, so no real zone is refused. A stored flow under it still loads and waters, down to 0.00005 L/min, as earlier forms took one; but **Save** names it and saves nothing until it is raised or emptied.
  - A minimum of 0.1 L/min: it catches a flow typed in m³/min (25 L/min is 0.025), but refuses a zone of one 4 L/h dripper (0.067), and such a slip can't be told from a dripper.
  - Leaving a zone with such a flow out of the night: its flow is only an estimate, and a zone silently left dry is worse to find.
- **Known limit, a follow-up:** an estimate well under the real flow, tiny or not, holds the valve open longer than it should, since the litres are counted from it. The window and the run maximum bound it. A water meter corrects it (F-214).
- **Status:** Shipped ≤ 0.3.0; free water 2026.12.5
- **Settings:** `tariff.fixed`, `tariff.flat`, `tariff.blocks`, `tariff.whole_block_from` (no defaults)
- **Shows in:** costs everywhere
- **Tests:** `core/test_balance_tariff.py` (tariff tests), `core/test_budget.py` (a lost price), `core/test_limit.py::test_money_that_pays_any_amount_sets_no_limit`, `core/test_blocks.py::test_a_flow_far_too_small_lays_a_day_at_most`, `core/test_allot.py::test_a_flow_far_from_the_others_never_takes_longer_to_split`, `core/test_state.py::test_a_plan_on_extreme_settings_comes_back_soon_and_is_plain_json`, `ha/test_free_water.py` (whole Live nights: free water, odd tariffs and budgets, a flow far too small beside a normal one, any settings the form takes)

### F-062 Money shares between zones
- **Want:** I want the month's money split between zones.
- **Removed in 2026.12.3** (D-27, F-202): one money pool for all zones. Stored settings with `share` or `share_extreme` are refused like any unknown key: no migration (D-59).
- **Rules (until 2026.12.2):**
  - Each zone gets its share of the month's litres, as a ceiling.
  - On an extreme dry spell, then the extreme shares apply.
  - A paused zone's share goes to the others.
  - A share not used tonight stays the zone's own.
  - In the last 7 days of the month, the first zone may use what the others left.
- **Status:** Shipped ≤ 0.3.0; removed in 2026.12.3 by F-202
- **Settings:** none since 2026.12.3 (before: per zone `share` 0.5, `share_extreme` none)
- **Shows in:** nothing since 2026.12.3
- **Tests:** `core/test_budget.py::test_old_shares_are_refused_like_any_unknown_key`

### F-063 Money pays a minimum dose
- **Want:** I want no watering the month's money can't pay for.
- **Rules:**
  - When what is left in the month's pool is less than a zone's minimum dose, then that zone doesn't water.
  - When it is less than the zones' full doses, then the split (F-201) shares it.
- **Status:** Shipped ≤ 0.3.0; on the one pool (F-202) 2026.12.3. Before, each zone had a share of its own.
- **Settings:** see F-060
- **Shows in:** trace `money`, `size`; message `why.no_budget`
- **Tests:** `core/test_planner.py::test_no_money`

### F-064 Spacing out when money is tight (care)
- **Want:** I want waterings spread out over the month when the money won't cover them all, never leaving a zone too dry.
- **Rules** (only with `budget.spread: pacing`):
  - Each night, it compares the waterings the rest of the month asks for with the waterings the month's money pays (one pool, F-202).
  - When the money pays fewer, then tonight's due mark is raised so they spread evenly, but never above the floor.
  - At most one watering every `waits.rest_nights` + 1 nights is asked for.
  - The care level sets how cautious it is:
    - Conservative assumes 20% more evaporation and ignores the forecast.
    - Balanced uses the rain forecast for the next 2 days.
    - Flexible also counts normal rain, if monthly normals are set.
    - No reserve never spaces out.
    - No limit drops money limits (F-065).
  - The levels' names are D-76's; their values stay `strict`, `normal`, `relaxed`, `no_brakes`, `yolo`.
- **Status:** Shipped ≤ 0.3.0; one option of `budget.spread`, not the default, and on the pool 2026.12.3; new names, and each level says the days and the weather it counts on (D-76): not in 2026.12.7 yet
- **Decided (D-39): one of three ways to make the month's money last, never on top of the nightly limit.** Making the month's money last is one selection by the user, `budget.spread` (F-200): `expected`, `calendar` or `pacing`. This feature is what `pacing` means:
  - Under `pacing`, the due mark is raised as above, on the pool (all zones' waterings against the one pool, F-202), and **there is no budget-based nightly limit**: a watering night gives each zone its dose, within the money left, the absolute maximum (D-58) and the tank.
  - Under `expected` or `calendar`, this rule does nothing; the nightly limit (F-200) does the spreading.
  - **Why they never stack:** an offline replay found that the raised due mark and the nightly limit together brake twice: in a hot month they left part of the month's money unspent and the turf drier than either one alone.
  - **Not `calendar`:** pacing decides *how often* a zone waters (it waits longer between proper waterings); `calendar` decides *how much* a night gives (thin waterings every night). They behave differently, so pacing is its own option.
  - **Care levels** keep their meaning for the assumptions (Conservative: +20% evaporation and no forecast; Balanced: the forecast, up to 7 days of rain and evaporation under `expected`, 2 days of rain under `pacing`; Flexible: also normal rain after those days) under `expected` and `pacing`, which estimate what the month still needs. Under `calendar` nothing is estimated, so Conservative, Balanced and Flexible give the same nightly limit. Without `budget.rain_normal`, Flexible is the same as Balanced. No reserve and No limit stay care levels and override the option (D-58): No reserve has no nightly limit and no pacing, and keeps the month's and the year's money; No limit also drops the money.
- **Settings:** `budget.spread` expected; `budget.floor_mm` 18, `budget.rain_normal` none; care via `select.sprink_o_matic_budget_care` (Balanced)
- **Shows in:** trace `pace`, `spacing`; message `why.spaced_out`
- **Tests:**
  - `core/test_budget.py` pace tests (8)
  - `core/test_planner.py::test_backing_off_spaces_waterings`
  - `core/test_view.py::test_each_budget_care_says_what_it_does_with_these_settings`, `::test_a_budget_care_says_how_many_days_of_forecast_it_counts_on`
  - `test_words.py::test_a_budget_care_has_one_name_everywhere`

### F-065 YOLO
- **Want:** I want to be able to switch every money limit off.
- **Rules:**
  - When care is No limit, then no money check, no spacing and no nightly limit (F-200) apply.
  - Everything else (weather, tank, waits, the absolute maximum per night) still does.
- **Status:** Shipped ≤ 0.3.0; no nightly limit, and the absolute maximum still applies (D-58), 2026.12.3; called No limit (D-76): not in 2026.12.7 yet
- **Settings:** care select, No limit (`yolo`)
- **Shows in:** `binary_sensor.sprink_o_matic_yolo`
- **Tests:** `core/test_budget.py::test_yolo_lifts_every_money_limit`, `core/test_planner.py::test_yolo_waters_past_the_money`, `core/test_allot.py::test_yolo_has_no_calculated_limit`

### F-066 Extreme dry spell
- **Want:** I want a long dry spell noticed, so the zone I care most about is protected.
- **Rules:**
  - When the watched zone's deficit has been at or over the extreme mark for 5 days, then "extreme" turns on.
  - After 3 days under it, it turns off.
  - While on, missing rain figures don't stop the watched zone (F-008).
- **Status:** Shipped ≤ 0.3.0; the extreme shares went with F-202, and the suggestion came, 2026.12.3; dismissed for good 2026.12.4
- **With one pool (D-58, since 2026.12.3):** the extreme shares went with the shares (F-202). "Extreme" keeps only its F-008 role. While it is on, the integration suggests Force full (F-233) or a higher weight for the watched zone; it never changes the weight itself.
- **The suggestion (writer's defaults, built):** a Home Assistant repair (a warning), "a long dry spell at *zone*", raised while "extreme" is on, in every mode, and a line on the panel's main page. It goes when "extreme" turns off, or with the installation. Checked at the day's change and every hour. A spell already on when this was installed has no start day stored, so it gets no suggestion; the next spell does.
- **Dismissed for good (D-62), since 2026.12.4:** Ignore, or Dismiss in the panel, moves it to the panel's dismissed list for good: a new spell only updates its entry (the zone and the day it began), with no new notice. Restore brings it back. In 2026.12.3 the next spell asks again.
- **Settings:** `extreme.mm` 15, `extreme.days_in` 5, `extreme.days_out` 3; per zone `watch_extreme` false (none set = the first zone)
- **Shows in:** deficit attribute `extreme`; trace `weather.extreme`; the repair `extreme_suggest`
- **Tests:** `core/test_budget.py::test_extreme_on_after_five_days_off_after_three`, `::test_extreme_run_breaks`, `::test_extreme_remembers_the_day_its_spell_began`; `ha/test_warnings.py::test_the_dry_spell_suggestion_is_one_repair_per_zone`, `::test_ignore_dismisses_for_good_and_the_list_keeps_the_latest`, `::test_the_panel_shows_dismisses_and_restores`; `ha/test_budget_gone.py::test_removing_the_installation_clears_its_suggestion`

### F-067 Advice on the zones' split
- **Want:** I want to be told when the zones' split leaves one zone short, and what I could change.
- **Rules (built for shares, never wired; replaced by the rewrite below):**
  - When it is extreme and the watched zone's money pays fewer waterings than asked, then it suggests pausing the others and says how many litres that frees.
  - It never pauses a zone itself.
- **Status:** Shipped 2026.12.4: the rewrite below (D-58, D-62). The pause advice was never wired; it went with the shares (F-202) in 2026.12.3.
- **Rewritten for weights (decided, D-58, D-62):**
  - After a short night, a zone is uneven when its dryness × weight is more than 25% above the other zones'. Full nights don't count.
  - When that happens on at least 6 of the last 10 short nights, a notice suggests a higher weight for that zone: the weight that would have evened those nights, rounded to 0.5.
  - Every weight is judged, the owner's too (D-62).
  - It never changes a weight itself. It is a dismissable repair (D-62): Ignore, or Dismiss in the panel, dismisses it for good; a new suggested weight only updates its entry in the dismissed list.
- **Writer's defaults (D-62):** a zone is uneven only on a night it dropped out of the split (its part under its minimum dose), as only then would a higher weight have given it more; "the other zones'" is the mean of their dryness left × weight that night; a night where they were all watered in full doubles that night's weight; the suggestion is the median, over the uneven nights, of that night's weight × its ratio, rounded up to 0.5, and holds while the weight now is under it; the short nights are those kept (30 nights), each with a pass, read from their summaries' parts.
- **Settings:** none (the numbers are in the code, `core/uneven.py`)
- **Shows in:** the repair `uneven_weight` and the panel's main page
- **Tests:** `core/test_warn.py::test_a_zone_left_drier_by_weight_on_6_of_10_short_nights_gets_a_higher_weight`, `::test_five_uneven_nights_or_full_nights_say_nothing`, `::test_only_the_last_10_short_nights_count`, `::test_25_percent_is_not_enough`, `::test_a_zone_given_its_dose_or_held_by_its_own_maximum_is_not_uneven`, `::test_the_suggestion_taken_ends_it_though_the_old_nights_remain`, `::test_the_others_fully_watered_double_the_weight`, `::test_a_weight_the_owner_chose_is_judged_too`

### F-068 Plan cost
- **Want:** I want to see what tonight's plan would add to the bill.
- **Rules:**
  - When there is a plan, then its cost is what its litres would add to this month's bill.
- **Status:** Shipped 0.4.0
- **Settings:** none
- **Shows in:** summary attribute `cost`, text "~$ …"; trace `if_watered.cost`
- **Tests:** `core/test_state.py::test_a_plan_is_the_next_night_simulated_and_saves_nothing`

## Tank

### F-070 Reckoned tank
- **Want:** I want to know roughly how much water is in the tank without a level sensor.
- **Rules:**
  - Only with a tank (`supply.type: tank`): an unlimited supply, the default, keeps no count (F-227). A level or a fill flow sensor sets the count when there is one (F-227). Both came with 2026.12.4; up to 2026.12.3 there is always a tank, and no sensor.
  - When "Tank full" is pressed, then it counts as full. A level sensor that contradicts it is ignored from then on (F-071).
  - Every booked run takes its litres off.
  - The house's assumed use since it was last full is taken off too.
  - Never seen full, and with no level read, counts as empty.
- **Status:** Shipped ≤ 0.3.0; with an unlimited supply or a tank's sensors (F-227) 2026.12.4
- **Settings:** `tank.*`
- **Shows in:**
  - `sensor.sprink_o_matic_tank` (attributes `available`, `reserve`, `full_at`, `filling`, `assumed_refill`; with F-227 also `source`, `calculated`, `fill_lpm`, `fill_from`)
  - `button.sprink_o_matic_tank_full`
- **Tests:**
  - `core/test_tank.py::test_never_seen_full_is_empty`, `::test_available_leaves_reserve_and_house_draw`, `::test_irrigation_only_tank`, `::test_book_and_inflow`
  - `core/test_state.py` (tank_full)
  - `ha/test_e2e_risks.py::test_a_tank_never_seen_full_without_a_refill_is_empty_and_waters_nothing`

### F-071 Assumed float refill
- **Want:** I want the tank's float refill assumed when no meter sees it.
- **Rules:**
  - When the tank is down by the float's band, then it starts refilling at the set rate until full.
  - When no float band is set, then it is 0: the tank refills as soon as water is drawn. The owner's decision, 2026-12-22: "When no float set, assume full (0)." It holds with a tank sensor and without one, in Live, in Dry run, in the evening's plan, the force figures, the simulator and the coverage: one function refills them all (`tank.assume_fill`). **Changed in 2026.12.5;** before, a tank with a rate and no band refilled only by the button.
  - **Fallback mode:** when a level or fill flow sensor is set and it failed (below), then the tank is counted by its fill rate, as if there were no sensor, whatever the float band: set, 0 or empty. The owner's decision, 2026-12-23: carry on by the fill rate, "but also warn that we are on fallback mode". **Changed in 2026.12.5;** before, an empty band held the count at the reserve, and a band set assumed the refill from the first silent minute, with nothing said.
    - **A real reading always beats the assumption.** While a sensor is set and none counts, the count holds, less the runs, until the sensor failed. So between two reports of a slow sensor the count can only be too low, never too high. The refill is assumed exactly while the warning shows.
    - **One exception, `tank.last_low`:** when the level sensor last read low, and the tank isn't known full since, then its refill isn't assumed at all: the count holds, and that is told (`tank_held`). Low is twice the drop a sensor is judged by (below), or its own step twice, under full; or no more than 5% of the tank above the reserve. The fallback is for a sensor that died. A tank last seen low should have been filling, so what is known of it is that it may not be: with the mains off, the rate would count water that isn't there, and the pump would run dry. **Tank full** is the way out, and the warning says so (`tank_held_low`): it counts the tank full, and fallback mode goes on by the rate, with its own warning, until the sensor reports again. The owner's, 2026-12-23. *Rejected:* going on by the rate by itself after the time one refill takes: if the low reading was real, the pump runs dry with only a warning.
    - The count goes on from the last reading, and never above the tank's size.
    - **A sensor the owner contradicts is ignored (`tank.pressed`).** The one place where a real reading yields: to his explicit word. When **Tank full** is pressed while the level sensor still gives a reading that contradicts it, then from that press the tank is counted as if no level sensor were set. The owner's, 2026-12-23: "if the sensor is still showing a bad measurement, start ignoring it (this should be a permanent warning in the integration dashboard, and the suggestion is to unset it in the integration settings)". **Since 2026.12.5;** before, the next report undid the press.
      - *Writer's default, what contradicts:* the reading is under the tank's size by more than the drop a sensor is judged by (below: the float band, 5% of the tank when that is more, 15% with an empty band) and the sensor's own step together. A sensor that never changed counts as one with a step of a tenth of the tank.
      - A sensor that is unavailable, or silent and not counting the tank, isn't ignored: it is the fallback's case, and counts again with its next report.
      - *Writer's default, the grace:* when its next report comes within its usual time (its own pace and 15 minutes, 6 hours at the most) and agrees with the count, then it was only late to say so: it counts again, and the warning goes.
      - *Writer's default, the end:* otherwise only saving ends it: the form **Tank and meters** saved, changed or not, or any save that changes the tank's settings or its level sensor. Saving another form doesn't. It is kept over restarts and reloads. A sensor that reads plausibly again later is still ignored; the warning then says that it seems to work.
      - What counts the tank instead: the fill flow sensor if one is set, else the fill rate, else only the runs and the button, and the warning says which. Only the level sensor is ignored: a flow says nothing of how full the tank is.
      - It is told by a repair, a line on the panel, the alert (after the rain's, and after a failed sensor's), the logbook at the press and at the end, the night's summary and the month's. It can't be dismissed, for it is how the install stands: Home Assistant's Ignore is undone. In Off the repair and the line stay; the alert doesn't.
    - A fill flow sensor that showed water since the last run, now reads nothing and goes silent, saw that refill end: the tank is full. Not with a supply meter's flow, which may be the house's use.
    - When the sensor reports again, then its reading is the count in the same minute, and fallback mode is over: a level that says something else than it last did, or any value from one that was unavailable or silent past its age limit. When a level then reads far under the count amid a night, then a run under way ends at its own time, no other opens while the tank holds less than the next run above its reserve, and the night waits for water until its window closes.
    - When there is no fill rate, then there is nothing to go on by: the count keeps its last figure, less the runs, and holds at the reserve.
  - When that sensor failed, then a dismissable repair, a line on the panel and the alert say so, and since when: `tank_assumed` (fallback mode: the count is assumed, and the pump can run dry if the tank isn't really filling) `tank_held` (no fill rate: nothing refills the count, and the watering ends at the reserve) or `tank_held_low` (the same, for a tank last seen low). Not in Off. **Since 2026.12.5;** before, only the Tank sensor's `calculated` showed it.
  - Fallback mode is also in the logbook, when it starts and when a sensor counts the tank again (with its reading and the count until then); in the summary of each night it touched, even one it ended in; and in the month's summary (F-234), by its alert. A month in which another alert, one that comes first, was up all through the failure doesn't name it.
  - **Silence alone isn't a failure:** a sensor that reports only its changes is silent for days on a full tank. The sensor failed (`tank.sensor_watch`) when one of these lasts 15 minutes:
    - every tank sensor set is unavailable, or can't be read;
    - none counts, a rate or a band is set, and the tank must have refilled without its sensor showing it (`tank.unanswered`), in one of two ways:
      - **our own runs drew it:** the runs booked since the sensor last showed that it works are twice the drop it is judged by;
      - **the tank was already low:** a level sensor stopped reporting with its last reading twice that drop under full. It is told once the reading is past its age limit (6 hours), before anything is drawn;
    - it is silent and the count is at the reserve, so the watering stopped.
  - Once told, it stays told until a sensor counts again.
  - **The drop a sensor is judged by** is the float band, or 5% of the tank when that is more: the real float often needs more than the band set, a stored 0 above all. With an empty band the refill a failure is judged by is 15% of the tank: empty counts as 0, but it doesn't say what the float needs, and with 5% a healthy flow sensor was called failed before its float opened.
  - **A sensor is judged by its own habits** (`tank.Heard`), learnt from its last 20 reports: the step of its level (its smallest change; a tenth of the tank until it first changes) and how often it reports (its shortest gaps; its age limit, 6 hours, until its second report).
    - A level that changed, or a flow of water coming in, shows that it works, and answers for all that was drawn until then. That level is trusted again at once.
    - A level whose step is bigger than the drop may never show a refill. What the zones drew says nothing of it.
    - A sensor that still reports an unchanged value is alive, and says that nothing moved. That is a failure only when no refill could come and go between two of its reports: what the tank takes in from one to the next is no more than the drop, less the level's step.
    - Otherwise any report of it is an answer, and it is judged only once the next one is 15 minutes overdue, or its age limit has passed.
  - **Not told:** a silent sensor on a tank that only the house draws from, unless its last level was low; and a sensor that reports seldom and is stuck at one value near full, which looks the same as a healthy one on a tank that filled up in between: the watering goes on, and the pump can run dry.
  - **The pump can still run dry in fallback mode,** when the sensor and the mains are gone together. The same goes for a fill flow sensor that reports only its changes, though it works: with the mains off it has nothing to report, so its silence looks like a failure. It is told in the minute the rate starts to count, not before. A level sensor that works never lets it: none did in the simulated failures, reporting each minute or each 4 hours.
  - **A fill flow sensor that reports seldom misses short refills.** One that works but reports each hour, on refills of 6 minutes, gave 1500 L the first night and nothing after it, and nothing told it. 2026.12.4 does the same.
  - **A fill flow sensor that goes silent while it reads a flow** goes on counting that flow for its age limit, 6 hours. With the mains off, the pump ran dry for 293 minutes over two nights, and it was told only in the second. 2026.12.4 does the same.
  - **Told wrongly, on a healthy tank:**
    - **A level coarser than the refills, or nearly,** up to all the time: it never shows them, so its count sinks to the reserve, and it is told there. A level in steps of a quarter of a 2000 L tank (500 L), with refills of 250 L, was told for up to 114 of 120 hours. The watering waits a quarter of an hour at the reserve, then goes on by the rate. A band of at least the sensor's step makes it rarer. Before its count sank to the reserve too, it was told less, and the rate counted with nothing said.
    - **A stored 0 with a float that really needs far more,** once, for up to 38 hours with a level that reports only its changes. Set the float's real band.
    - **An empty band with a float that needs far more than 15% of the tank,** with the flows right too: a sensor that reports only its changes, on a float that needs half the tank, was told for 39 to 51 hours in 5 days, until the float opened. With a float that needs 600 L of 2000, none was; with flows estimated well over the real ones, it can come sooner. Set the float's real band.
    - **An hourly sensor that sent two reports a minute apart,** as after a reconnection: with few reports heard yet it looks like one that reports every minute, for a while.
    - **A level in big steps on a tank that refills about as slowly as the zones draw,** for up to an hour: its level can stay between two steps for long.
  - **A level that reports seldom** gives no less for it while the zones draw less than the tank holds above its reserve between two reports. Past that the watering waits for the next report. On nights of 5000 L from a tank of 2000 with 500 in reserve, a level each 2 hours or faster gave 99% or more of the water; each 2½ hours, 84 to 96%; each 4 hours, 56 to 60%, and the rest came the next night. *Rejected:* assuming the refill in between, which gave it all, and ran the pump dry for 93 to 124 minutes when the mains failed.
  - **A level stuck at one value that still reports** is trusted again each night, until zones ran 10 minutes: fallback mode then ends and starts again every night, and so does its warning.
  - The alert shows one message, and the rain's come before this one, for without rain figures nothing waters. The repair and the panel's line show at the same time as any other.
  - When the warning is dismissed, then it stays so while that failure lasts. A sensor that counted again and fails again, or a silent one that goes unavailable, is a new warning (`warn.same_silence`).
  - Without a rate, and with no sensor, it only refills by the button.
  - *Rejected:* the form asking for the band; leaving such a tank to the button; holding the count past a silent sensor when the band is empty (built before the owner's decision of 2026-12-23): a sensor that broke stopped the watering of a tank that was filling; going by the rate from the first silent minute, and only telling it once the sensor failed (built first): a level that works but reports each half an hour wasn't trusted after 10 minutes of runs, not even when it said that the tank was emptying, and the pump ran dry; warning of any silence after 15 minutes (built first): a sensor that reports only its changes was then called failed for most of the day, on a healthy tank; the same rule for every sensor (built first): a level that reports every 15 minutes or more, or in steps of 200 L, was called failed for days on a healthy tank, for its refills came between two reports.
  - *Writer's default:* with a band of 0, a litre gone counts as drawn, so a full tank isn't set full again every minute. A failure is told after 15 minutes, so a restart isn't news. Twice the band, because a zone's flow is often an estimate and the real one may be half of it (as `REFILL_SHARE` in F-073): a silent sensor is told a run or two later for it.
  - A new install with a refill rate (and no supply meter) starts full.
- **Status:** Shipped ≤ 0.3.0; an empty float band as 0, a tank sensor that failed told, and its fallback mode, 2026.12.5
- **Settings:** `tank.float_band_l` none, `tank.fill_lpm` none
- **Shows in:** tank attributes `filling`, `calculated`; the repairs `tank_assumed`, `tank_held`, `tank_held_low`, `tank_ignored`, `tank_ignored_flow`, `tank_ignored_held` and `tank_ignored_again`; the tank attribute `sensor_ignored_since`; the alert; the logbook; `sensor.sprink_o_matic_last_night` and its attributes `tank_fallback` and `tank_ignored`; the month's summary
- **Tests:**
  - `core/test_tank.py::test_assumed_fill_follows_the_float`, `::test_no_float_band_refills_as_soon_as_water_is_drawn`, `::test_no_assumption_without_a_rate`
  - `ha/test_e2e_risks.py::test_a_tank_with_a_rate_and_no_float_band_refills_as_it_waters`
  - `core/test_tank.py::test_an_unavailable_sensor_leaves_the_tank_to_its_fill_rate_or_holds_the_count`, `::test_an_empty_float_band_is_a_band_of_0_with_a_sensor_too`, `::test_with_an_empty_band_a_coarse_level_that_fails_is_told_before_the_tank_is_dry`, `::test_a_working_level_never_lets_the_pump_run_dry_when_the_mains_fail`, `::test_a_level_that_comes_back_counts_at_once`, `::test_the_rate_counts_exactly_while_the_warning_shows`, `::test_a_healthy_level_keeps_all_its_litres_whatever_its_pace`, `::test_a_level_coarser_than_the_refills_can_be_warned_about_and_never_runs_the_pump_dry`, `::test_a_tank_last_seen_low_is_held_not_assumed`, `::test_a_flow_that_stopped_and_went_silent_left_the_tank_full`, `::test_tank_full_against_a_low_reading_ignores_the_sensor_until_it_is_heeded`, `::test_tank_full_ignores_no_sensor_that_agrees_or_is_silent`, `::test_a_reading_past_the_band_and_the_step_contradicts_tank_full`, `::test_a_coarse_sensor_contradicts_tank_full_only_past_its_step`, `::test_a_sensor_quiet_at_a_low_value_or_stuck_at_one_is_ignored_while_it_still_counts_or_reports`, `::test_an_ignored_sensor_stuck_where_the_count_comes_to_doesnt_seem_to_work`, `::test_tank_full_after_a_low_reading_and_silence_goes_on_by_the_rate_until_the_next_report`, `::test_a_sensor_that_agrees_with_its_next_report_was_fine_a_later_one_only_seems_to_work`, `::test_a_second_press_keeps_what_the_first_said_and_a_failed_flow_is_still_told`, `::test_the_fallback_starts_from_the_last_reading_and_never_passes_the_tanks_size`, `::test_a_night_keeps_that_its_tank_was_in_fallback_though_the_sensor_came_back`, `::test_a_working_sensor_that_reports_only_changes_is_never_a_failure`, `::test_a_sensor_that_stops_reporting_is_told_once_the_runs_should_have_shown_a_refill`, `::test_the_failures_clocks_are_kept_by_what_failed`, `::test_a_held_count_that_no_longer_holds_the_shortest_run_is_told`, `::test_only_the_part_of_a_run_after_the_refill_showed_is_unanswered`, `::test_a_working_sensor_that_reports_seldom_or_in_big_steps_is_never_a_failure`, `::test_a_sensor_that_reports_seldom_or_in_big_steps_is_told_too_when_it_fails`, `::test_a_level_that_went_quiet_on_a_low_tank_is_told_before_anything_is_drawn`, `::test_how_a_sensor_reports_is_learnt_from_its_reports`, `::test_what_a_report_answers_for`
  - `core/test_alerts.py::test_a_tank_whose_sensor_failed_is_told_after_the_rain`, `core/test_warn.py::test_the_tanks_sensor_dismissed_warns_again_at_its_next_failure`
  - `ha/test_e2e_risks.py::test_live_opens_nothing_from_a_tank_under_its_reserve`, `::test_a_refill_assumed_past_a_silent_sensor_is_told`, `::test_a_tank_whose_sensor_failed_waters_by_its_fill_rate_and_says_so`, `::test_a_dismissed_tank_sensor_warns_again_when_it_fails_again`, `::test_a_tank_sensor_is_down_only_when_it_cannot_be_read`, `::test_tank_full_against_a_low_reading_ignores_the_sensor_until_the_tanks_settings_are_saved`, `::test_a_sensor_that_was_only_late_to_say_full_counts_again_by_itself`
  - `ha/test_e2e_risks.py::test_a_new_install_with_a_refill_rate_starts_full`
  - `ha/test_e2e_risks.py::test_a_tank_never_seen_full_without_a_refill_is_empty_and_waters_nothing`

### F-072 Dry run's own tank
- **Want:** I want a dry run to show what the tank would have done, without changing the real count.
- **Rules:**
  - When a dry-run night begins, then it copies the real tank and draws on the copy.
  - The real tank only sees real runs.
  - When a level or a fill flow sensor is set, then no sensor sees the copy: it refills at the fixed rate if there is one, and without a rate it never runs short, as an unlimited supply. In Dry run the evening's plan and the force figures go by the same rule (`state.on_paper`). **Changed in 2026.12.5;** before, the copy never refilled without a rate, so a dry run stopped watering after a night or two.
  - It is so past a silent sensor too: nothing really waters in a dry run, so a sensor that reports only its changes stays silent all along. Once the sensor is unavailable, the copy goes as Live's own count does (F-071): by the fill rate, or held without one.
  - With no sensor, the copy refills as Live's own count does.
  - In Live, the rule never applies: the night reads the real tank (`state.night_water` chooses, in one place), and the plan and the force figures start from its count now. With a sensor set and no fill rate, no refill is in them, for only the sensor would see it: they can show less than the night gives. With a rate they assume the refill, whatever the band (an empty one too), from the first minute if the tank is down by the band: if it isn't really filling, a tank under its reserve is planned a night that waters nothing. *Rejected (built first):* the dry run's rule for Live's plan; with a tank under its reserve it promised a whole night, and the night gave nothing.
- **Status:** Shipped 0.3.0; a tank counted by a sensor 2026.12.5
- **Settings:** none
- **Shows in:** trace `tank` inputs
- **Tests:** `core/test_state.py::test_dry_run_runs_are_ledger_only`, `core/test_tank.py::test_paper_waters_like_live_on_the_same_tank`, `ha/test_e2e_risks.py::test_a_dry_run_goes_on_watering_whatever_counts_the_tank`

### F-073 Refills and flows from a supply meter
- **Want:** I want a supply meter to tell when the tank refilled, what each zone really draws, and what the house uses.
- **Rules:**
  - When the meter shows inflow at or over the refill rate for some minutes, then a refill has started. It ends at the first minute under the rate, and the tank is then full (D-63; the same code as F-227's fill flow sensor).
  - When the supply meter's refills since the tank was last full add up to less than half of what was booked out, then the one that ended was the house's own use: the tank isn't counted full, nothing is learned, and its litres are taken back. Several refills that together make half fill the tank, but teach no flow.
  - When a refill is refused, then that night counts, once however many it refused; and so does each night that begins with the tank still not counted full since, a refill or not. A night also counts when the one before waited for the tank and nothing has filled it since: runs are booked (its float may open below the reserve), or nothing is left above the reserve as it begins (the house's assumed use, `house_lph`, draws the count down with no run booked). A forced night counts as a night.
  - When 3 nights in a row count, then a dismissable repair says that the tank may not be filling, and how to get out: correct the estimate or the house's assumed use, and press Tank full, both. From the next night on every refill fills the tank, until one brings half again.
  - When no refill comes, then the watering stays held until someone acts: the tank isn't counted full by itself (the owner's, 2026-12-22). Rejected: counting it full on the fourth night, as a tank that is really empty would then run the pump dry.
  - Half and 3 are writer's defaults. While refills are taken all the same, or once the house's draws add up to half, the house's own use can count a tank full that isn't, and the pump can run dry: the reserve is taken from the count. Rejected: counting each refusal (three showers in one night used up the 3 before anyone could read the repair); never taking a small refill (a wrong estimate then stops the watering for good); counting only refills that end (a tank counted at its reserve waters nothing, so none ends, and the repair never came).
  - When a refill ends after a cycle where only one zone ran, then that zone's flow is learned, by the rules of F-214 (the last 20, the outliers).
  - When far more came in than was booked, then the cycle is suspicious.
  - When a billing month has a supply meter, then the house's use is the meter's month less irrigation (a forced night's extra too), and never less than `budget.expected_house_m3` (D-63), plus what someone else watered (D-66).
- **Known limit, a follow-up:** a tank counted by its own fill flow sensor (F-227) can be held the same way, by a late float or by `house_lph`, and no repair says so. Also: a night held by `house_lph` alone counts only once nothing is left above the reserve, not when less than a minimum run is, so the repair can come later (6 to 8 held nights seen with a very small `house_lph`); and a tank that can't hold a minimum run above its reserve never waters, with no repair.
- **Status:** Shipped 2026.12.4 (D-63). The suspicious cycle is only told apart, so that nothing is learned from it: it isn't shown (open to the owner).
- **Settings:** `tank.refill_lpm` 12, `tank.refill_min_minutes` 5, `tank.pump_max_lpm` 80; `supply_meter` `mains`; inputs `supply_flow`, `supply_total`
- **Shows in:** the Tank sensor; the month's money; the zones' `flow_lpm`
- **Tests:** `core/test_tank.py` (cycle and refill tests); `core/test_meter_nights.py` (whole nights of a count that sticks); `core/test_budget.py` (the house's month); `ha/test_meters.py::test_a_meter_before_the_tank_tells_the_refill_and_teaches_the_one_zone`, `::test_a_third_night_of_small_refills_is_told`, `::test_a_third_night_held_at_the_reserve_is_told`, `::test_the_houses_month_is_the_supply_meters`
