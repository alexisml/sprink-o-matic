# Sprink-O-Matic features: the budget, the nightly limit and the split

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

Statuses, design E and the example zones are explained under [Design E and later](../FEATURES.md#design-e-and-later).

<a id="f-200-nightly-limit-calculated-from-the-budget-decided-in-part-d-28"></a>

### F-200 Nightly limit, calculated from the budget
- **Status:** Shipped 2026.12.3 (design E)
- **Want:** I want each night held to a fair part of what the month's money still pays, so a dry spell can't spend the month in a few nights. A fixed ceiling of my own is only for contingencies.
- **Decided (D-28):**
  - The nightly limit is **calculated** by the integration from the budget. It is not a hand-set number.
  - A hand-set ceiling may exist for contingencies, as an optional override. It is **empty by default**. **Revised by D-58:** an absolute maximum per night is mandatory, with a default (below).
  - A night may go over the even night to catch up, by at most **× 1.2** and at most **+ 20 minutes**, whichever is smaller. Both numbers are settings, with those defaults. The owner's example: an even night of 200 minutes gives 220, not 240.
- **Decided (D-28):** the *even night* = the budget left this month ÷ the watering nights left, in minutes; **in litres since D-58**.
- **Rules:**
  - At the window's start, tonight's limit is the smallest of:
    - the calculated limit: even + the smaller of (factor − 1) × even and the catch-up minutes (in litres at the weighted mean flow);
    - the absolute maximum per night (D-58): always set; and a zone's own maximum per night, when set.
  - **The limit is on our water only.** What someone else waters doesn't count towards it, on any zone, so a night's total can end above it (D-66, F-213).
  - The controller's daily limits are neither read nor mirrored (D-60, Q-11; F-219 dropped).
  - The limit is fixed for the night once it begins. The night can still end sooner (wind, tank, window).
  - It is a ceiling, not a target. When the zones need less, each gets its need. What is not used stays in the month's money, so the even nights after it grow by itself; no separate carry-over is kept.
  - The money check stays in litres (F-063). A night never spends more than the money left, even where the limit would allow it: on the month's last watering night the even night is everything that is left, and the catch-up room (the smaller of × 1.2 and + 20 minutes) can't be spent.
  - With care **No limit** there is no calculated limit, because there are no money limits (F-065). The absolute maximum and the tank still apply.
  - With care **No reserve** there is no calculated limit either (D-58, Q-49), but the month's and the 12-month money limits apply, and the absolute maximum and the tank.
  - The split of a night that needs more than its limit is F-201.
- **In litres (D-58, Q-48):** the even night, the catch-up room and tonight's limit are litres. Minutes are only a reference, shown beside the litres wherever that makes sense, at the zones' mean flow weighted by the weights.
- **The absolute maximum (D-58, revises D-28's empty ceiling):**
  - **Mandatory** per watering night, in litres: it guards against a bug in the rules, so it too is on our water only (D-66). Per zone per night: optional, empty by default. Whichever binds first wins.
  - **Default:** filled in once, when it is missing (a new entry; no update case, D-59): every zone's maximum dose × its area, summed, × 1.2. Stored as a number, never recalculated.
  - **Warnings,** in the form and as a repair: under the sum of the zones' minimum doses; under the largest zone's minimum dose; more than the window can deliver. Each can be dismissed, and stays dismissed.
  - **Reached:** a night that reaches it shows an error (a repair and an alert), which can be dismissed.
- **Settings (built):** `night.max_l` (mandatory, default as above), per zone `max_night_l` none, `night.catch_up_factor` 1.2 and `night.catch_up_max_min` 20 (decided defaults; the minutes are turned into litres at the weighted mean flow). All in the Budget form.
- **Shows in (built):** summary and `budget_left` attributes `night_limit_l` with `night_limit_min` beside it, `night_room_l` and what set it (`night_room_by`: `budget` / `money` / `absolute_max` / `none`), the even night (`night_even_l`, `night_even_min`), the watering nights left (`night_nights`), and on `budget_left` also `spread` and `night_max_l`; trace step `limit`; repairs `night_max_under_doses`, `night_max_under_largest_dose`, `night_max_over_window`, `night_max_reached`; alert `night_max_reached`.
- **Writer's defaults** (chosen in building it, not decided; each in one place in `core/limit.py` or `core/planner.py`):
  - A forced night (F-233) has no calculated limit and no money bound; the absolute maximum still applies.
  - The weighted mean flow counts the zones not paused whose flow is known.
  - `expected` counts what the money pays as the money left ÷ the litres of one watering of every zone at its normal dose, rounded down; the count is at least 1 and at most the days left.
  - The rest cycle (F-005) caps what the weather asks: at most one watering per rest cycle.
  - Evaporation ahead: an ET0 forecast entity, when set, gives the coming day as its state and the days after it from a `forecast` attribute (a list of numbers, or of items with `et0`). A state that is no number, `nan` and `inf` included, is unknown, as an unavailable one is. Else the daily forecast's highs and lows (Hargreaves), scaled by the station's own ET0 over the Hargreaves estimate of its last 30 days with at least 20 hours, the scale held between 0.5 and 2, and 1 without a record. At most 7 days, then the month's normals. Forecast rain counts × its probability.
  - Warnings: "more than the window can deliver" is the window's minutes × the fastest zone's flow. A dismissed warning stays dismissed while its value stands; a new value warns again.
  - "Reached" is shown as an alert until the next night begins, and as a repair per night; not in mode Off. When the absolute maximum ties with the limit or the money, it is the one named.
  - The Hargreaves scale reads only the station's measured hours: hours filled from the normals don't count.
  - The window and the tank are not part of the level: they are still enforced live, pass by pass (see F-201).

#### The even night
- **Budget left this month:** the litres the money still pays this billing month: `allowance_l` of F-060. It already counts the season's ceiling, the 12-month ceiling and the margin, and with F-202 it is one pool for all zones.
- **In minutes, for reading only (D-58):** those litres ÷ the mean flow of the zones, each flow weighted by its zone's weight. With equal weights this is the plain mean: Lawn 40 and Verge 20 L/min give 30 L/min. The limit itself stays in litres.
- **Making the month's money last is one selection (decided, D-38, D-39):** `budget.spread`, three options that never stack:
  - **`expected` (B, the default for new installs):** the nightly limit, with the watering nights left counted as below.
  - **`calendar` (A):** the nightly limit, with the watering nights left = the nights left in the billing month. Care Conservative, Balanced and Flexible change nothing here.
  - **`pacing`:** no budget-based nightly limit; pacing (F-064) raises the due marks so the waterings spread out.
  - On update (D-58, Q-87): no special case; an updated install gets the default, `expected`.
- **Watering nights left** (for `expected` and `calendar`): from tonight to the end of the billing month, at least 1.
  - **`expected` (B, the default):** the smaller of the waterings the weather will ask for and the proper waterings the money can pay.
    - **What the weather will ask for** comes from the forecast for the days it covers, then the month's normals beyond its horizon. For each zone: its dryness now, plus kc × the forecast ET0 for each forecast day, plus kc × the normal ET0 for each day after, less the forecast rain, less its due mark; divided by its normal dose; at most one watering per rest cycle (F-005). The night's count is the most any zone asks, since zones water on the same nights (F-203).
    - **What the money pays:** the money left ÷ the cost of one proper watering of all zones (each at its normal dose).
  - **`calendar` (A):** the nights left in the billing month.
  - **What an offline check showed,** in general terms (a replay of the decided rules on a hot, dry month with a budget below the need):
    - B gives proper waterings, both zones on the same night, and a lower average dryness. In a hot month, though, it spends the month's money early and leaves a dry tail at the month's end.
    - A spreads the money over every night. Since a zone rests the night after watering (F-005), each watering is thin, often below the minimum dose, and the turf sits near its driest from the middle of the month on.
    - Hence B by default, with a notification when the month's money is gone (F-230) and a top-up for the month whose mode is chosen when it is given (F-231; dropped since for Force full, F-233, D-56).
- **The forecast this needs (decided, D-58):**
  - **Before,** the forecast input gave only rain: the hourly forecast's precipitation × its probability, summed over the next 48 h, for the rain hold (F-007).
  - **What it lacked:** the evaporation ahead (a daily ET0, or the inputs for one: highest and lowest temperature, and where the forecast has them humidity, wind and cloud), and rain amounts beyond 48 h. Home Assistant's daily forecast (`weather.get_forecasts` with `type: daily`) usually gives temperature, low temperature, precipitation and its probability for about 7 days; few providers give solar radiation or ET0.
  - **Decided (D-58):** read the daily forecast once a night, all the days it gives, at most 7; estimate each day's ET0 from its highest and lowest temperature (Hargreaves), scaled by how the station's own ET0 compared with that estimate over the last 30 days; or read an ET0 forecast entity when one is set.
  - **Without a forecast,** or past its horizon: the month's normals (`budget.et0_normal`, and `budget.rain_normal` when set), as pacing does. The trace says which days came from the forecast and which from normals.
- **Even night** = litres left ÷ watering nights left. The table shows minutes at 30 L/min, for reading.
- **The catch-up bound:** the factor binds below 100 minutes and the 20 minutes above it.

| Money left | Minutes left (30 L/min) | Watering nights left | Even night | × 1.2 | + 20 | Tonight's limit |
|---|---|---|---|---|---|---|
| 6,000 L | 200 | 4 | 50 | 60 | 70 | **60** |
| 6,000 L | 200 | 1 | 200 | 240 | 220 | **220**, then the money: at most 200 |
| 24,000 L | 800 | 4 | 200 | 240 | 220 | **220** |

#### How it fits the other budget features

| Feature | Before (2026.12.2) | With the nightly limit |
|---|---|---|
| F-060 monthly and yearly budget | The month's ceiling by season, a 12-month ceiling, a margin; the billing month follows the reading day. | Unchanged. The even night reads what is left after all three, and counts nights to the end of the billing month. A new season starts with a new month, so the limit follows it. |
| F-062 money shares | Each zone owns a share. | Removed (F-202, decided). The last-week rule goes with it. |
| F-063 money pays a minimum dose | A zone whose money can't pay a minimum dose doesn't water. | Applies to the pool, in litres, as the limit does (D-58). |
| F-064 pacing ("care") | Raises a zone's due mark when its money pays fewer waterings than asked. | One option of `budget.spread` (D-39), based on the pool. Never together with the nightly limit: under `pacing` there is none; under `expected` or `calendar` pacing does nothing. |
| F-065 | No money limits. | No calculated limit. No reserve: no calculated limit, the month and the year still apply (D-58). |
| F-066 extreme dry spell | Extreme shares apply. | Extreme shares go. Extreme keeps only F-008 and suggests Force full or a higher weight (D-58). |
| F-219 controller's daily limits | Not on paper. | Dropped (D-60): not read, not mirrored. The absolute maximum (D-58) binds on paper and in Live alike. |
| D-07 dose band | Each zone's dose is its deficit clamped to the band. | Unchanged: a zone never gets more than its need, whatever the limit. |

- **Tests:** `core/test_limit.py::test_the_even_night_is_the_money_left_over_the_watering_nights_left`, `::test_catch_up_is_the_smaller_of_the_factor_and_the_minutes`, `::test_the_minutes_are_turned_into_litres_at_the_weighted_mean_flow`, `::test_the_watering_nights_left_come_from_the_spread_option`, `::test_expected_is_at_most_what_the_money_pays`, `::test_expected_counts_the_forecast_evaporation_then_the_normals`, `::test_at_least_one_watering_night`, `::test_no_brakes_and_yolo_have_no_calculated_limit`, `::test_a_forced_night_has_no_calculated_limit`, `::test_the_absolute_maximum_default_is_the_max_doses_x_1_2`, `::test_the_absolute_maximum_warns_when_it_makes_no_sense`, `::test_hargreaves_and_its_scale_to_the_station`; `core/test_allot.py::test_tonights_limit_splits_a_short_night`, `::test_the_absolute_maximum_is_always_set_and_caps_the_night`, `::test_reaching_the_absolute_maximum_raises_an_error`, `::test_a_zone_maximum_caps_that_zone_when_set`, `::test_no_brakes_has_no_calculated_limit_but_keeps_the_month`, `::test_yolo_has_no_calculated_limit`, `::test_the_last_night_of_the_month_never_spends_more_than_is_left`; `ha/test_forms.py::test_the_absolute_maximum_is_stored_once_with_its_default`.

<a id="f-201-a-weight-per-zone-weighted-water-filling-decided-in-part-d-27-d-29-d-30"></a>

### F-201 A weight per zone: weighted water-filling
- **Status:** Shipped 2026.12.3 (design E)
- **Want:** I want a short night split by need: the driest zone first, so the zones end about equally dry. A zone I give more weight should end less dry, without the other getting nothing.
- **Decided (D-27, D-29):**
  - A short night is split by **weighted water-filling** on each zone's dryness in mm.
  - Each zone has a **weight**, **default 1 for all** (D-30: called weight, not priority).
  - Equal weights: the driest zone is watered first until it is level with the next, then both together, so the zones end equally dry.
  - Weighted: the zones end with their remaining dryness in inverse proportion to their weight. With weights 2 and 1, the second ends 2 × as dry as the first.
- **Rejected (D-29):** a fixed share per zone; strict priority order; the same percentage of need for all; and the earlier reading of design E, minutes divided in proportion to the weights (2 : 1 → two thirds and one third of the minutes), which this replaces.
- **Rules:** the exact rules below.
- **Settings:** per zone `weight`, any number above 0; default 1 (decided). Its help text links to the manual's [How a short night is split](../manual/short-nights.md).
- **Name (D-30):** first called *priority*. Renamed *weight* by the owner, because "priority" suggests a strict order, and strict order was rejected (D-29).
- **Shows in (built):** trace step `allot`: the level, and per zone its weight, litres, minutes, mm, what is left, and what bound it (`need` / `zone_max` / `level`), and whether it joined; a zone's own `part` step when the split mattered to it; a dropped zone's verdict `too_small`.
- **Writer's defaults** (chosen in building it, not decided; in `core/allot.py`):
  - A part is measured against its minimum dose in mm; the smallest part dropped first is the smallest in mm.
  - The level is found by bisection over litres; the window and the tank are not part of it (enforced live). The controller's limits are not used (D-60, F-219 dropped); a zone's own maximum per night (`max_night_l`) is a bound.
  - A zone with no flow or no area takes no part. A stored weight of 0 or less (the form refuses it) counts as next to nothing, so the zone still stays inside what there is.
  - Rounding never leaves a part under its minimum dose: a part rounding took under it gets the minutes back if they fit, else drops out; when that leaves every part under its dose, the thin rule applies (each at least one shortest pass, in whole minutes).
  - The night's order is by weight × dryness, the driest first (Q-52 as proposed).

#### Exact rules

Per zone taking part tonight:

| Symbol | What | From |
|---|---|---|
| *d* | dryness at the window's start, mm | the deficit (F-002) |
| *A* | area, m² | `area_m2` |
| *q* | flow, L/min | the zone's flow (F-021) |
| *w* | weight | `weight`, default 1 |
| *n* | need, mm | the dose: *d* clamped to the zone's dose band (F-020) |

- **mm and minutes:** 1 mm on 1 m² is 1 L. A zone given *g* mm gets *g* × *A* litres, which take *g* × *A* ÷ *q* minutes.
- **Who takes part:** the zones that pass every check of tonight's decision (due, not wet, not paused or skipped, not held by the rain forecast or by "not two nights running"). A zone that joins a night another zone opened takes part too (F-203). A zone that is not due and doesn't join takes no part. A joining zone is less dry than its due mark, so water-filling reaches it only once the due zones are level with it.
- **The level:** for a level *L* of 0 or more, a zone gets *g* = *d* − *L* ÷ *w*. It never gets less than 0, more than its need *n*, or more than its own maximum per night (`max_night_l`; the controller's limits are not used, D-60). So a zone ends *L* ÷ *w* dry, unless its need or its own maximum stopped it first.
- **What there is:** the smallest of tonight's limit in litres (F-200, D-58), the money left in litres (F-063) and the absolute maximum per night; a zone's own maximum per night caps that zone. **As built (writer's default):** the window's run time and the tank's water are not part of it: they are enforced live, pass by pass. The controller's limits are not used (D-60, F-219 dropped).
- **Finding the level:** the lowest *L* at which the zones' minutes and litres fit everything there is. Minutes and litres only grow as *L* falls, so that level is unique. A bisection, or a walk over the points where a zone starts or reaches its need, finds it.
- **Enough for everyone:** when every zone's need fits at *L* = 0, each gets its need and the weights do nothing.
- **Minimum part (decided, D-58):** when a zone's part is less than its minimum dose (a watering that would count, F-024), the zone with the smallest part drops out and the level is found again without it. One zone drops at a time. **Unless every zone's part is under its minimum dose:** then they all water, each part at least one minimum pass (`waits.run_min`, F-032); a part under one minimum pass is dropped. The last zone left takes what there is, if that is at least one minimum pass. This replaces F-206's rule.
- **Leftover minutes:** what a zone doesn't need goes to the others; finding the level does that. When every zone has its need, the rest of the limit is not used tonight (F-200).
- **Rounding (decided, D-58):** passes are whole minutes (F-030). Each zone's minutes are rounded down. The minutes this frees, up to what there is, go one at a time to the zone with the highest *w* × (*d* − mm given so far), still under its need and the money. Ties go to the first zone in the list.
- **Blocks:** the zones' minutes are then laid end to end and cut into blocks, full-first, with a short gap between zones inside a block and the long wait after each block (F-204, F-205). Which zone comes first: the highest weighted remaining dryness (Q-52, accepted as built, D-60).
- **The night still decides live:** wind, the tank, the window and the controller can end a night before every zone has its part. The split is the target, not a promise.

#### Worked examples

| # | Lawn: dryness, weight | Verge: dryness, weight | Limit | Lawn | Verge | Lawn ends | Verge ends | What it shows |
|---|---|---|---|---|---|---|---|---|
| A | 12 mm, 1 | 8 mm, 1 | 10 min | 10 min | 0 | 8.0 mm | 8.0 mm | The driest first, until level with the next. |
| B | 12 mm, 1 | 8 mm, 1 | 36 min | 24 min | 12 min | 2.4 mm | 2.0 mm | Then both together, ending equally dry (2.22 mm each before rounding). |
| C | 14 mm, 1 | 14 mm, 1 | 40 min | 22 min | 18 min | 5.2 mm | 5.0 mm | Equal mm, so unequal minutes: the flows differ. |
| D | 14 mm, 2 | 14 mm, 1 | 36 min | 25 min | 11 min | 4.0 mm | 8.5 mm | Before rounding 24.6 and 11.4 min, ending 4.15 and 8.31 mm: 2 × as dry. |
| E | 9 mm, 2 | 14 mm, 1 | 30 min | 15 min | 15 min | 3.0 mm | 6.5 mm | The lower weight, much drier, still gets the most water: 7.5 mm against 6 mm. |
| F | 12 mm, 1 | 8 mm, 1 | 30 min | 25 min | 0 | 2.0 mm | 8.0 mm | Verge's part, 8.9 min (4.4 mm), is under its 5 mm minimum dose: it drops out, Lawn takes its need, 5 min stay unused. |
| G | 12 mm, 1 | 8 mm, 1 | 60 min, money 1,200 L | 24 min | 11 min | 2.4 mm | 2.5 mm | The money binds first: 960 + 220 = 1,180 L. |
| H | 12 mm, 1 | 8 mm, 1 | 60 min | 25 min | 16 min | 2.0 mm | 0.0 mm | Enough for everyone: each gets its need. |

Example B, rounding: 24.4 and 11.6 minutes round down to 24 and 11. The spare minute goes to Verge, which is then drier (2.5 mm against Lawn's 2.4 mm).

Example E under strict priority would give Lawn 22 min, and Verge's remaining 8 min would be under its 10-minute minimum dose. Verge would stay 14 mm dry: this is why strict priority was rejected.

The same night as example B (36 minutes) under each method:

| Method | Lawn | Verge | Lawn ends | Verge ends |
|---|---|---|---|---|
| **Weighted water-filling** (decided), equal weights | 24 | 12 | 2.4 mm | 2.0 mm |
| Strict priority, Lawn first | 25 | 11 | 2.0 mm | 2.5 mm |
| Strict priority, Verge first | 20 | 16 | 4.0 mm | 0.0 mm |
| Same percentage of need (36 of 41 minutes) | 22 | 14 | 3.2 mm | 1.0 mm |
| Minutes in proportion to the weights, or a fixed 50/50 share (18 each; Verge needs only 16) | 20 | 16 | 4.0 mm | 0.0 mm |

The same percentage of need leaves the driest zone 3 × as dry as the other: it doesn't rescue the driest.

#### Tests (`core/test_allot.py`; built, some names differ from the list first proposed)
- `test_enough_for_everyone_gives_each_its_need` (H)
- `test_equal_weights_water_the_driest_first_until_level` (A)
- `test_equal_weights_end_equally_dry` (B, before rounding)
- `test_equal_dryness_gives_equal_mm_not_equal_minutes` (C)
- `test_weights_leave_dryness_in_inverse_proportion` (D, before rounding: 2 ×)
- `test_a_much_drier_low_weight_zone_still_gets_water` (E)
- `test_a_part_under_the_minimum_dose_drops_out_and_the_level_is_found_again` (F)
- `test_the_last_zone_left_takes_what_there_is_if_at_least_a_minimum_pass`
- `test_when_every_part_is_under_its_dose_all_water_with_at_least_a_minimum_pass`
- `test_the_money_left_can_bind_before_tonights_limit` (G)
- `test_a_zone_never_gets_more_than_its_need_and_the_rest_goes_to_the_others`
- `test_the_zone_maximum_caps_a_zone` (the controller's limits are not used, D-60)
- `test_rounding_gives_spare_minutes_to_the_weighted_driest` (B, D)
- `test_rounding_never_passes_the_limit_the_money_or_a_need`
- `test_a_zone_under_the_threshold_stays_out`, `test_a_nearly_due_zone_alone_doesnt_water` (F-203)
- `test_a_weight_of_zero_still_stays_inside_what_there_is`
- `test_the_level_never_gives_a_zone_less_with_more_room` (property of the level; the drops and the rounding can take a part away)
- `test_rounding_never_leaves_a_part_under_its_minimum_dose`, `test_the_last_zone_rounded_under_its_dose_still_takes_what_there_is`, `test_a_thin_part_is_at_least_one_whole_shortest_pass`, `test_a_dropped_zone_keeps_the_part_it_was_offered`
- `test_mean_flow_is_weighted`
- `test_the_trace_shows_the_level_and_what_bound_each_zone`

<a id="f-202-remove-money-shares-one-pool-decided-d-27"></a>

### F-202 Remove money shares: one pool
- **Want:** I want one pot of money for the month, not a split I have to keep in line with the weights.
- **Rules:**
  - All zones draw from one monthly pool.
  - The weights (F-201) count only when there isn't enough.
- **Status:** Shipped 2026.12.3 (D-27)
- **Replaces:** F-062. The last-week rule and the extreme shares go with it. Pacing (F-064), as the `pacing` option of `budget.spread` (D-39), is then based on the pool, and F-067's advice is rewritten for weights (D-58).
- **No migration (D-59, the owner):** existing installations don't matter. Stored settings with `share` or `share_extreme` are refused like any unknown key.
- **Tests:** `core/test_budget.py` (the pool; `::test_old_shares_are_refused_like_any_unknown_key`).

<a id="f-203-join-rule-decided-d-33-d-50"></a>

### F-203 Join rule
- **Status:** Shipped 2026.12.3 (design E)
- **Want:** I want a zone that is nearly due to be watered on a night another zone waters.
- **Decided (D-33):** "yes, 80%, configurable", after the numbers were run.
- **Rules:**
  - When at least one zone waters tonight, then any other zone that passes every other check and is at least the join threshold × its due mark dry joins. Default 80%.
  - A joining zone takes part in the split like the others (F-201). Being less dry than its mark, it is reached only once the due zones are level with it.
  - A joining zone whose part is too small to count drops out (F-201, "Minimum part").
  - A threshold of 100% turns joining off.
- **Settings:** `night.join_pct` 80 (% of the due mark; 100 = off; decided default). **Decided (D-50):** one general value for now, no per-zone override; to be revisited on request.
- **What the numbers showed** (an offline replay of the decided rules on recorded weather and on made-up dry spells, at thresholds from 100% down to 60%; in general terms):
  - Money, water and pump starts barely changed at any threshold. The budget, not joining, sets how much water there is.
  - At 80%, there were clearly fewer nights that water only one zone, and somewhat fewer nights with any watering.
  - The zone that joins most spent somewhat fewer days past its due mark; when money is the limit, the other zone gives up a little.
  - Below 80% nothing more was gained: the extra zones offered a place were mostly dropped as too small to count.
  - In long dry spells where the budget covers well under the need, both zones are due almost every night, so joining rarely applies.
  - How the watering nights left are counted (Q-47) changed the results more than the threshold did.
- **Writer's defaults:** a nearly-due zone alone never waters: it joins only a night some zone owes; and when the joiners would push every due zone out of the split, nobody joins and the due zones are split again on their own. Under `budget.spread = pacing` nobody joins: pacing's raised marks would stop a joining zone anyway.
- **Tests:** `core/test_allot.py::test_a_zone_at_the_join_threshold_joins`, `::test_a_nearly_due_zone_alone_doesnt_water`, `::test_a_heavy_joiner_never_cancels_the_due_zones_night`, `::test_joining_is_off_under_pacing`, `::test_a_zone_under_the_threshold_stays_out`, `::test_join_100_turns_joining_off`, `::test_a_joining_zone_too_small_to_count_drops_out`.

<a id="f-206-minimum-part-decided-d-58"></a>

### F-206 Minimum part
- **Status:** Shipped 2026.12.3 (design E)
- **Want:** I want a shortage never sliced so thin that each zone gets a pointless few minutes.
- **Rules:**
  - When a zone's part is under its minimum dose, then it drops out and its part goes to the others, one zone at a time.
  - When every zone's part is under its minimum dose, then they all water, each part at least one minimum pass.
  - When only one zone is left, then it takes what there is, if at least one minimum pass.
- **Note:** now written exactly as part of the water-filling rules (F-201, "Minimum part"); the threshold is the minimum dose, unless every part is under it (D-58).

<a id="f-207-next-night-after-a-capped-night-decided-d-58"></a>

### F-207 Next night after a capped night
- **Status:** Shipped 2026.12.3 (design E)
- **Want:** I want a zone cut short by the nightly limit allowed to water again the next night.
- **Rules:**
  - When a zone's last night was cut by the nightly limit (F-200) or a shortage, then the rest nights (F-005) don't hold it back the next night.
  - Cut short means the zone got less than its need.
  - With rest nights at 0 (D-37) this rule has nothing to do.
- **Why (D-58):** a replay of the decided rules found it helps only in hot months on a tight budget, mostly the slower zone, at about one back-to-back watering a month with one rest night, more with two; no change otherwise. The minimum dose keeps those waterings from being thin.
- **Tests:** `core/test_allot.py::test_a_zone_cut_short_does_not_rest_the_next_night`, `::test_a_zone_given_its_need_rests`

<a id="f-215-show-the-advice-decided-d-58-not-built"></a>

### F-215 Show the advice
- **Want:** I want to see F-067's suggestion on the dashboard or in a notification.
- **Decided (D-58):** the advice is rewritten for weights (F-067) and shown as a notice that can be dismissed.
- **Status:** Shipped 2026.12.4, with F-067: the repair `uneven_weight`, and a line on the panel's main page.

<a id="f-217-simulator-decided-d-60-released-in-2026121"></a>

### F-217 Simulator
- **Want:** the owner's words: "the simulator, which should work in home assistant and use the same logic as everything else (then everything should be done unit testable, and you shall implement integration/e2e tests as well)".
- **Status:** Shipped 2026.12.1. Its report kept nowhere, without the sensor (D-78), and its page in the panel (D-81 to D-87): 2026.12.9. **Decided (D-60):** "for now A, eventually we will review but that's future work". S-1 to S-8 below are accepted as built; reviewing those assumptions is future work. The engine in the core (`core/sim.py`, `core/sim_report.py`) and the action in Home Assistant (`simulate.py`, `history.py`); see the manual's [simulator page](../manual/simulator.md).
- **Rules (built):**
  - **One engine.** A simulated day calls the same core functions as the integration, in Home Assistant's order: the hourly balance at :12, the new day at 00:00:10, the window's start, and every minute at :30 the tank's minute and the night's step. No rule is written twice; what a night's actions change in the state (`state.apply_night`) is one function for both.
  - **Inputs:** station hours (gaps allowed), the weather each minute of a night (wind and gust as read, raining; the night waits on the 10-minute mean of the wind, by the integration's own rule), the forecast rain at each window's start, the sunrise of each night. The settings and tariff are the integration's own.
  - **Per day:** the dryness of each zone at the day's end and whether it is at or past its due mark; the litres and cost of that night; the night's summary (verdicts, reasons, passes, waits, stop, trace); the day's input gaps (hours missing, ET0 filled from the normal, rain unknown, solar missing). Gaps are shown, never filled quietly, counted by the balance's own rule (`state.missing`): a missing solar value by day fills the hour's ET0 from the month's normal and is counted, with the sun down it is 0 and no gap.
  - **Totals:** litres per zone, cost, days past the due mark per zone.
  - **Long runs:** `traces=False` keeps each night's summary without its trace (a year of traces is several MB).
  - **Report:** totals (litres per zone, cost, days past due, nights watered, nights stopped by reason, each zone's nights by verdict), what the integration really booked in the same days (litres, cost, days watered), the station's gaps with the days that had any, what the run assumed (start, forecast, gust, accounting) and on how many nights its rain or wind was decided inside an hour (`nights_assumed`), and a row per day (with what its night assumed). Also, since 2026.12.9 (D-79): the deficit each zone waters at in that run (`due_mm`), and in each row the day's rain (`rain_mm`) and one reason for the whole garden (`reason`, `sim_report.night_reason`); and what its night did, in words (`says`, `sim_report.night_says`, D-83). `nights_watered`, and `days_watered` of the ledger beside it, count nights: one across midnight is one. Litres and cost stay by the date each watering started, in both. Settings changed for the run are named by path. A booking's cost is one rule for the simulator and the ledger (`budget.booking_cost`).
  - **In Home Assistant:** the admin-only action `sprink_o_matic.simulate` (required `config_entry_id`; start, days up to 400, changed settings, care, accounting, forecast) and three admin-only websocket commands (run one; stop the one under way; and, since 2026.12.9, what the panel's page can try and choose, D-80; a fourth, `simulator/apply`, makes a trial the settings, D-82). It reads the station's hourly statistics and the gust's hourly maximum from the recorder, the sunrise from Home Assistant, all on the event loop; the run happens in the executor, asked once a simulated day whether to stop (unload, Home Assistant stopping, 30 seconds). One run at a time. It refuses an install with no rain gauge (a forecast keeps no past). The report is the action's response, which must be asked for, and the command's answer; nothing keeps it (D-78).
  - **In the panel** (`frontend/src/simulator.ts`, D-81, since 2026.12.9): a second tab inside Settings, `/sprink-o-matic/simulator`. It replays one of the last two billing months or up to 31 days, with other values for the budget care, the month's budget, the rest nights and each zone's deficit, beside the same days as the settings are today: litres, cost, nights watered, days when some zone needed water. It says what the integration's records hold for those days, and how many of them lack some of the station's data.
    - Up to two trials are kept to compare, in the page's memory alone. One of the same days has its column in the table; one of other days, its dates and what it tried. One made before the settings changed says so.
    - A trial can be applied (D-82): what it changed becomes the settings, asked first, with the rules of a save, all of it or nothing and one reload (`panel_simulator.ws_apply`). Its result is then today's, and today's is "As it was before", which can be applied to go back, until it is removed, another trial is applied or the page is loaded again.
    - A calendar has one mark for each night, of the result chosen, and a day pressed says what each zone did (D-83). It starts open or closed by the screen's width, and then stays as it is left.
    - Each result has a chart of the zones' deficit at the end of each day, as Home's and all to one scale, from -100% to 200% (D-84, D-86). It opens and closes as the calendar.
    - **Tests:** `ha/test_panel_simulator.py`; `core/test_sim_report.py::test_many_hours_with_no_data_are_said_louder`; in the browser, `frontend/test/simulator.spec.ts`.
  - **Never live:** it starts from a codec copy of the state and a deep copy of the options, imports nothing that reaches a valve or a message, and writes nothing. Tests prove each: the live state and every store unchanged, a run with every service call failing, no entity changed, and the import check in a fresh interpreter.
  - **Clock:** wall-clock times as Home Assistant's time triggers: a time that doesn't exist that day (clocks jump forward) doesn't fire, a repeated one fires twice. So on a day whose clocks jump over the window's start, the integration doesn't water and nor does the simulator.
- **Assumptions (accepted as built, D-60; each in one place in `core/sim.py`; a review is future work):**
  - S-1 accounting: a simulated night ends its passes by the clock, no valve, and books them as real so the dryness, memory and money follow as in Live (`Accounting.AS_IF_WATERED`, "as if watered"); `Accounting.DRY_RUN` books as the integration's dry run does, to compare with a recorded dry-run night.
  - S-2 gust: history rarely keeps gusts, and an unknown gust means "windy"; the hour's mean wind is used as both the wind read each minute and the gust.
  - S-3 raining now (D-35's rule): an hour with rain counts as raining for every minute of it when a raining flag is set, and its total is the rain measured, as a steady rate; the rule then holds the night at `rain_min_mmh` or more and ignores the flag under it, as the integration does. The 15-minute hold after rain is measured (`rain.HOLD_MIN`) is the night's own state, so the replay keeps it; the trailing 15/30/60-minute windows change nothing at hourly resolution, where the rate is the same all hour. Inside an hour the real rule reads the flag and the last minutes' rain, which hours don't keep: each night that met rain in its window, or in the hour before, while water was left to decide is counted (`Day.assumed`, `totals.nights_assumed`, note `rain_in_hour`).
  - S-8 wind inside the hour: the hour's mean stands for every minute. With the wind's hourly lowest and highest readings from the recorder, an hour whose range lies on one side of the limit decided as the night would (every 10-minute mean lies in the range); a night with an hour whose range crosses the limit, or isn't kept, while water was left to decide is counted (note `wind_hour_mean`, with the number).
  - S-4 forecast: Home Assistant keeps no past forecasts; a replay has none unless it asks for a perfect one (the rain that fell, through the integration's own 48-hour rule).
  - S-5 start: a new install on the first day, in Dry run; the balance spins up over the 30 days before. A run can also start from a given state.
  - S-6 the clock, as above.
  - S-7 "past the due mark" is read at each day's end.
- **Tests:** `core/test_sim.py` (water and money conserved, the run maximum and the window never exceeded, always ends, gaps per day, a skipped and a repeated hour, the year's turn, a year in about a second); `core/test_sim_report.py` (totals, the ledger beside the run, notes and gaps, overrides, a JSON round trip); `ha/test_simulate.py` (the action, the websocket, what the update from 2026.12.8 removes, errors, the deadline and unload stops, admins only, nothing live touched); `core/test_state.py::test_a_nights_actions_change_the_state_the_same_way_everywhere`; `ha/test_golden.py`: the same night through Home Assistant and through the simulator gives the same passes, verdicts, waits, decision inputs, ledger and state (four nights across the billing month's turn with a tank that refills; calm; wind from 02:00; showers, with one just before the window; rain in the forecast; a tank that runs short; two nights in a row). Not covered there, since the simulator has no input for them: controller faults and outages, a valve opened by someone else, pause and wait entities, the raining-now flag, soil probes, a stale station, restarts, mode changes and "End tonight".

<a id="f-218-other-dose-policies-parked"></a>

### F-218 Other dose policies
- **Want:** I want other ways to size waterings than "follow the deficit".
- **Rules (ideas):**
  - A fixed-minutes policy per zone.
  - A minimum gap of N nights instead of "not two nights running": taken up as F-005's rest nights (D-37).
  - Water at the minimum dose after N days regardless.
  - A loss per watering for small doses.
- **Status:** Parked; largely superseded by design E.

<a id="f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost-decided-d-34-d-60"></a>

### F-228 Budget versus need: what the budget covers, and what a full or a good budget would cost
- **Want:** the owner's words: "The 'water will be insufficient' is by design, and should be visible in the integration as a thing. The it should run the numbers like once a day for how a perfect budget would be, and how a 80% good would be."
- **Status:** Decided 2026-12-17 in part (D-34): the want is the owner's (a shortfall is a chosen trade-off, not a fault, shown as a fact, with the full and the 80% budgets worked out). The rest decided 2026-12-20, one question at a time (D-60, Q-69–Q-75), with the nightly warning of D-61. Shipped 2026.12.5: `core/need.py`, run by `runtime.async_refresh_need`; the writer's defaults are listed below.
- **What existed before it:**
  - Money left and spent: `sensor.sprink_o_matic_month_cost`, `_year_cost`, `_budget_left` (F-060).
  - The nightly limit and what set it (F-200); under `pacing`, `why.spaced_out` (F-064); and a zone with no money left says `why.no_budget` (F-063).
  - The settings coverage check (D-61, F-227) says when the window or the tank can't deliver an average day of the hottest month.
  - Nothing said how much of the need the budget covers, or what meeting it would cost.

#### Two parts
1. **Coverage, a statement:** how much of the zones' need the budget covers, and the shortfall in mm, litres and money. It is shown as a fact of the settings, like the budget itself. It is not an alert and not a fault: no alert sensor turns on for it.
2. **Budgets that would meet it:** the monthly and yearly budget that would meet the need fully (**full budget**, the owner's "perfect budget"), and the one that would meet a set part of it (**good budget**, default 80%, a setting).

#### What "need" means (decided, D-60, Q-69)
- The owner: "A, we should reuse logic".
- **Need** = the water the integration's own rules would give if money were no limit: the same balance, due marks, dose band, holds and rest nights, with care No limit (F-065), through the simulator's engine (F-217). So "need" follows the user's own marks and doses, not an outside rule of thumb.
- **Only water that can be delivered (Q-73):** "A, with a warning say that the window is too short or the tank fill is too slow, or something like that, to do 100% coverage". The window, the tank and the absolute maximum (D-58) stay in: a full budget never asks for water that couldn't be delivered. The controller's limits are not counted (Q-11). When something other than money keeps full coverage out of reach (the window too short, the tank's fill too slow, the absolute maximum too low), a warning names it. **Writer's default:** it can be dismissed like the other warnings (a repair that stays dismissed). **Split by D-61:** a settings check, built with F-227 (an average day of the hottest month, warned in the tank and window forms), now; the nightly warning about real nights is built here.
- **Covered** = what the integration delivered (past) or can afford (future) under the real budget, by the real rules.
- **Shortfall** = need − covered, per zone, in mm and litres, and its cost under the tariff.

#### Horizons (decided, D-60, Q-71)
- The owner: "month so far + projected month and normal year". The last 12 months are dropped.

| Horizon | Need from | Covered from | Notes |
|---|---|---|---|
| **This billing month so far** | a replay from the month's first day, from the zones' dryness that day, on the recorded hourly weather | the runs booked this month | Exact, given the balance. |
| **This billing month, projected** | so far, plus the days left at the month's normal ET0 (`budget.et0_normal`) less normal rain (`budget.rain_normal`, if set), and the forecast for the next days | so far, plus what the money left pays (F-060) | The headline number (writer's default). |
| **A normal year** | month by month from the normals: kc × ET0 normal × days, less normal rain, as litres per zone | the budget's own ceilings, through the tariff | Needs `rain_normal` to be fair. Without it, it is an upper bound, and says so. |

- **Money:** the cost of a volume is what it adds to the bill on top of the house's use, through the tariff's steps (F-061, D-08). Because of the steps, 80% of the need doesn't cost 80% of the full budget; the tariff decides.
- **Full budget:** for each month of the horizon, the cost of that month's need; reported as a summer ceiling, a winter ceiling (the highest month of each season) and a yearly total. Each is then grossed up by the budget's margin, so it is a ceiling to type in, comparable with `budget.summer`, `budget.winter`, `budget.year`.
- **Good budget (decided, D-60, Q-70):** "80% of the water the grass NEEDS, ends up meaning money". The same for the set part of the need's volume (`budget.good_pct`, default 80), priced through the tariff. No figure of the days a zone stays within its mark.
- **Coverage** = covered ÷ need, per zone and in all; and the share of the need the current budget would cover in a normal year.

#### When and how (decided, D-60, Q-72)
- The owner: "B plus a recalculation during the day everyday", then "not midnight, i would say midday".
- **After each night ends, after a settings change, and once a day at midday;** not at midnight. The replay runs in an executor thread, off Home Assistant's event loop.
- **Engine:** the simulator's (F-217), run on recorded hours without a valve: the planner, the balance, the night's passes and the tank, with money switched off. Built once and shared, not written twice.
- **Inputs:** the own balance (ET0 and rain hours, from recorder statistics as today), the zones' dryness at the start of each horizon, the forecast already read for the rain hold (F-007), the normals, the tariff, and the house's use (the mains meter, or `budget.expected_house_m3`).
- **Missing data:** hours without weather are filled as the balance already does (F-003). When too many are missing, the replay says so, and coverage shows as unknown instead of a wrong number (F-224).

#### Where it shows (decided, D-60, Q-75)
- The owner: "A, notification would be nice, a month end or half month+end of month notification resumee of what happened would be amazing, this one configurable". The statement in the panel and the summary sensor, plus one logbook line a month. The notification is its own feature, F-234.
- **`sensor.sprink_o_matic_budget_coverage`**: %, this billing month projected. Attributes:
  - `month_so_far`, `month_projected`, `normal_year`: each with `need_l`, `covered_l`, `coverage_pct`, `shortfall_l`, `shortfall_cost`, and per zone `shortfall_mm`;
  - `as_of`; `estimated` (normals or estimated flows used); `limited_by` (what cuts the coverage, the most first; since D-64, money too) and `hint`.
- **`sensor.sprink_o_matic_budget_full`**: money, the monthly ceiling that would meet the need this season. Attributes: `summer`, `winter`, `year`, and the same for the current budget side by side.
- **`sensor.sprink_o_matic_budget_good`**: money, the same for `good_pct` of the need. Attributes as above, plus `good_pct`.
- **A plain statement** in the panel and the summary sensor, not an alert: "By design, this month's budget covers about 70% of what the zones need. Meeting all of it would take about $X a month, and 80% about $Y."
- **The logbook:** the statement once a month.
- **Trace:** none per night; the night's own trace is unchanged. The replay keeps a short daily summary in the diagnostics (F-098).
- **Manual:** a page "Budget and need" (what the three sensors mean, why a shortfall is a choice, how to read the full and good budgets before changing `budget.*`), linked from the budget settings in [setup](../manual/setup.md). The dashboards page gets a card with the three sensors, built-in cards only.
- **Dashboard:** a gauge for coverage, and an entities card listing the current, good and full ceilings side by side.

#### How it fits what exists
- **F-060 budget:** unchanged; these sensors only advise. Nothing changes `budget.*` by itself.
- **F-064 pacing and care levels (decided, D-60, Q-74, "A"):** the need is computed at Balanced care only, whatever care is selected, so the numbers don't move when care changes.
- **F-065:** coverage is still shown; under No limit it is close to 100% and the cost is what was spent.
- **F-200 nightly limit:** a low coverage explains why the nightly limit binds most nights. The coverage sensor links the two in its text.
- **F-202 one pool, F-201 weights:** coverage is reported per zone and in all; the weights decide how the shortfall falls between zones.
- **F-221 probes:** when a zone's dryness comes from probes or an external sensor, the replay uses the model balance for history (probes have no replayable past), and says so.
- **F-227 supply:** with a tank, the tank stays in the replay when it has a fixed fill rate; with an unlimited supply, it isn't a limit.
- **F-217 simulator:** shares the engine, as above.
- **F-234 summary notification:** gives the coverage at the month's end (and mid-month, when chosen).

#### As built: the writer's defaults
Each is open to the owner.
- **The month's record.** The replay starts from the balance and the rest nights as they were when the billing month opened, kept in the state from then on. An install, or an update to this release, inside a month has no such record: it begins at that moment, and `since` says which day; the hours and the waterings of that day before it are in the dryness already, so they are neither missing nor counted.
- **Need against what was booked.** The need so far is what the replay had watered by now. What is booked is every real run of ours since the record began, forced ones too.
- **What someone else waters (D-66)** is watering done in every replay, the need's and the money's: each of their runs is booked when it ended, with the litres of its booking, off the zone's dryness, what that night still owed, and the tank. So it lowers the need, and it is in neither what is covered, nor the cost, nor the shortfall the hint looks for a reason for. In the tariff it is the house's use. *Rejected: counting it as covered* (built first): the budget would look as if it paid for it. *Rejected: leaving it out of the need and of what is covered alike:* a zone watered by hand would still show as short, and the hint would name the budget for it.
- **In Dry run, what Live would have covered** (`on_paper`), so the figures can be judged before Live: the month is replayed with the money on and the care selected, by the same replay as everything else here, and both the part so far and the part to come are read from it. Waterings by hand or by the controller's own program in that time count as in Live. *Rejected: adding up the nights on paper* (built first): a dry run never lowers the dryness, so the same zones water on paper every night, and any budget reached 100% in about two weeks. *Rejected: that replay only while no real run was booked;* one short run by hand would turn the figures round.
- **A month switched from Live to Dry run (default, open to the owner)** keeps its real nights and their money up to the switch, the nights lost too, and is replayed as if Live only from there. The state keeps the balance and the rest nights of that moment (`dry_from`), through Off too, until Live is chosen again. A dry run switched to Live counts only what was really watered. *Rejected: the whole month as if Live* (built first): those nights and their money are real, and nights lost in Live vanished. A state saved in Dry run by an earlier version has no such moment, so that month is replayed whole.
- **A zone's plenty hides nothing.** Covered water counts up to each zone's own need, and the percentage is rounded down: 100 only when nothing is short.
- **A tank without a fixed fill rate isn't in the month** (counted by a level or a fill flow sensor alone): a replay reads no sensor, so it couldn't refill it. The month is then worked out as from an unlimited supply, and the tank is never named as what cuts it. The hint says so beside the coverage, and the coverage sensor has `tank_left_out`: a slow tank then shows as nights that gave less. With a rate and no float band, the tank refills as soon as water is drawn, as everywhere (F-071). The normal year and the budgets always went by the rate alone, through the settings' coverage check. *Rejected: a tank that never refills in the replay* (built first): it emptied once, so almost nothing was needed, any budget covered 100%, and a repair blamed the tank.
- **The days left are one more replay,** not an estimate: from now, with the real rules, the care selected and the money left. *Rejected: the money left turned into litres and taken off the need;* it ignores the window, the tank, the split and the nights already lost.
- **The days to come** are calm, with the month's normal ET0, the forecast's rain by the hour (weighted by its probability) where it reaches, and the normal rain spread evenly after it. Rain ahead never holds a night in them.
- **A paused zone** is left out of the month, in the need and in what is covered; the normal year counts every zone.
- **Too many missing hours:** more than 20% of the hours since the record began without every value. The month is then unknown (`problem: missing_hours`), and so is the sensor. **No rain gauge** (rain from the forecast, F-223): the past rain isn't kept, so the month can't be replayed (`no_rain_history`). The normal year and the two budgets are worked out in both cases.
- **A normal month needs at most what can be delivered:** the settings' coverage check (D-61) on that month's average day, and the absolute maximum every night. *Rejected: replaying 12 made-up months;* minutes of work on a small machine, for normals that hold no real day.
- **The yearly ceiling in the normal year:** when the 12 months cost more than it, every month's money is cut in the same proportion. *Rejected: the months in their order until the money is gone;* the answer would change with the month it is asked in.
- **The budgets are rounded up to the cent,** so the full budget typed in does cover the normal year. Their state is the current season's. The percentage of the good budget is `budget.good_pct`, in the Budget form.
- **A lost price (F-061):** the litres are still worked out. A cost that needs the price is unknown: the shortfall's, and the full and good budgets, for a season as soon as one of its months needs it. They are unknown too when a month lies past the lost price and the bill there is known again (`whole_block_from`): no money gets the water through it, so no budget would meet the need. In the normal year, a month past the lost price counts what the money pays up to it.
- **The statement** says "By design, …" only when the month's budget is what cuts most and it is under the full one. Otherwise: "This month is on course to cover about 70% of what the zones need." At 100%: "This month's budget covers what the zones need", or "… all the water that can be delivered, less than the zones need" when the window, the tank or the absolute maximum keeps water out. When the money sets no limit (free water, a budget beyond any use, F-061, or No limit), 100% says so instead of naming the budget: "Money sets no limit this month: the zones get all the water they need."
- **The hint beside it (D-64)** names what cuts most, and the others by name. **Default, open to the owner:** `need.limits` ranks them by the litres that lifting each one alone would give back, measured by replaying the month without it, by the same replay as the need:
  - `budget` or `year`: the month's ceiling, or the 12 months', whichever bounds the month's money at its end. Replayed without it only when the money left then wouldn't pay for the shortfall.
  - `lost_price` (F-061): in the budget's place, when more of the shortfall is water that no budget would pay for, because its price is lost, than water a larger one would. It isn't replayed: its litres are the ones the money leaves short (writer's default). *Rejected: naming the budget;* raising it would give nothing back.
  - `care`: replayed as No reserve, only when money is left unspent. So the care is named only when it held water back.
  - `lost_nights`: the nights that didn't run to a normal end in Live (before a late start, in Off or Dry run, or stopped); a stopped one keeps what it gave. Every other replay leaves them lost: the money they didn't spend is spent later, so with a small budget running them would change little.
  - `short_nights`: the nights that ran, and gave less than their replay: they waited longer for the tank, the wind or the rain, or a zone gave less than its flow. Measured without a replay of its own: the month replayed with every limit on, less all it really gets, a zone's water past its need too. *Rejected: less the covered litres* (built first), which stop at each zone's need: a slow tank waters the zones in turns, and nights that gave everything were then named behind it.
  - `window`, `wind`, `tank`, `night_max`: only the causes the nightly warning names, and those always, even when lifting one alone gives nothing back because the money is short too.
  - `missing_data`: alone, when the month is unknown; the hint says whether hours or the rain gauge are missing.
  - **Under 1% of the need** a limit isn't named (writer's default): the last pass of a month always leaves a few litres.
  - **When none alone gives back 1%** and the month is still short (two limits that give water back only together), one is named: the budget or the year when the money left wouldn't pay for half of the shortfall, else `short_nights`, or `lost_nights` when nothing could be measured and some were lost. *Rejected: `lost_nights` for both* (built first): it told an owner whose nights all ran that some were off.
  - **Time:** each replay takes about as long as the need's own. There are none with nothing short, two or three as a rule, eight at most: on a desktop computer a whole month with its ranking took 5 to 7 seconds instead of 2.5. On a slow machine no more are made after 3 minutes; the figures are the same, and the limits are then named by the rule above.
  - *Rejected: attributing the shortfall by litres* (built first), the lost nights' need before the money's: a first month in Dry run and then Live blamed its lost nights when the budget was the reason. *Rejected: reading the window's and the tank's litres from the dryness at the month's end;* it stops at each zone's cap, several times too low. *Rejected: a fixed order;* a budget one litre short would hide a window that cuts half.
- **The nightly warning** looks at the last 14 nights of the money-off replay that owed water, in this billing month: the replay starts with the month, so the count does too, and a warning goes on its first day and is back some nights later if the cause stands. It names a cause when more than half of them, and at least 3, ended short, and a zone they left short was past its due mark on average since: a night the next one catches up is no cause. A night's cause is the absolute maximum if it cut the night; else the tank or the wind, if it is the larger part of what was missing: waiting for it was at least half of the waiting (the soaks aside), and at least half as long as watering what was missing would have taken at the zones' flows; else the window, whose waits for rain are part of it. *Rejected: the wind's waits as part of the window too* (built first): one zone with a strict limit of its own (F-035) then brought "the window is too short", which never mentioned the wind. One repair for each cause (`need_window`, `need_wind`, `need_tank`, `need_night_max`), dismissed for good on its own (D-62); none in Off, and none for a cause the settings' coverage warning already stands for, dismissed or not (D-65). *Rejected: a warning at any night cut short;* one windy night isn't a setting.
- **When it runs:** 2 minutes after a start (a settings change reloads), after each night, at 12:00, and after a change of mode, care or a pause. Not while a night is under way: its end asks again. Given up after 10 minutes, until the next. It runs in a thread, which pauses a tenth of a millisecond each simulated hour, so that Home Assistant's own work isn't kept waiting: a 10 ms timer came 2 ms late instead of 17, for a tenth more time.
- **The house's month** is the supply meter's when there is one (D-63), for this month; the usual month (`budget.expected_house_m3`) for the normal year.
- **The logbook line** is the first statement of each billing month, with its hint; none in Off.
- **The nightly limit isn't in the coverage sensor's text** (planned above): it is on the budget-left and summary sensors, and [Budget and need](../manual/budget-need.md) links the two.

#### Tests (built)
- `core/test_need.py::test_need_is_the_rules_with_money_off`
- `::test_coverage_is_covered_over_need_per_zone_and_in_all`
- `::test_what_was_booked_counts_from_the_records_first_day`
- `::test_a_dry_run_shows_what_live_would_have_covered`
- `::test_an_update_inside_the_month_begins_its_record_that_moment`
- `::test_the_money_the_house_a_pause_and_the_measured_flow_count`
- `::test_a_normal_month_is_at_most_what_can_be_delivered`
- `::test_the_full_budget_is_the_tariff_cost_of_the_need_grossed_up_by_the_margin`
- `::test_the_full_budget_typed_in_covers_the_year_and_the_good_one_its_part`
- `::test_80_percent_of_the_need_is_priced_through_the_tariff_steps_not_scaled`
- `::test_the_yearly_ceiling_cuts_every_month_alike`
- `::test_the_yearly_ceiling_pays_for_water_less_its_margin`
- `::test_the_projected_month_uses_normals_and_the_forecast_for_the_days_left`
- `::test_a_normal_year_without_rain_normals_is_marked_an_upper_bound`
- `::test_too_many_missing_hours_make_coverage_unknown`
- `::test_the_window_and_the_tank_limit_the_need`
- `::test_what_keeps_full_coverage_out_of_reach_is_named`
- `::test_the_statement_and_its_hint_name_the_limit`
- `::test_an_unknown_month_has_a_hint_and_no_statement`
- `::test_the_limits_are_ranked_by_what_lifting_each_gives_back`
- `::test_only_a_limit_that_can_matter_is_replayed_without`
- `::test_a_night_that_gave_less_than_it_should_is_not_the_cares_fault`
- `::test_no_time_to_rank_leaves_the_figures_and_a_stop_ends_it`
- `::test_nights_held_by_a_wind_limit_blame_the_wind_not_the_window`
- `::test_tonights_night_is_no_cause_yet`
- `::test_a_stopped_night_keeps_what_it_gave`
- `::test_every_way_to_count_a_tank_gives_the_same_month`
- `::test_free_water_leaves_only_what_isnt_money`
- `::test_nights_that_waited_for_a_slow_tank_are_not_called_lost`
- `::test_nights_that_gave_everything_are_not_named_behind_the_tank`
- `::test_a_covered_month_still_says_that_the_tank_isnt_counted`
- `::test_what_was_spent_before_the_record_counts_in_the_ranking_too`
- `::test_a_month_switched_to_dry_run_keeps_its_real_nights`
- `::test_the_moment_dry_run_was_chosen_is_kept_until_live`
- `::test_the_month_names_its_own_limit`
- `::test_a_night_is_lost_without_a_live_one_run_to_its_end`
- `::test_the_nightly_warning_is_quiet_for_a_cause_the_settings_one_stands_for`
- `::test_the_record_opens_with_the_billing_month_and_holds_through_it`
- `ha/test_need.py::test_coverage_runs_after_a_night_a_change_and_at_midday_off_the_event_loop`
- `ha/test_need.py::test_the_sensors_and_the_statement_say_the_same_and_a_shortfall_raises_no_alert`
- `ha/test_need.py::test_the_statement_goes_to_the_logbook_once_a_month`
- `ha/test_need.py::test_the_settings_warning_speaks_for_its_cause_dismissed_or_not`
- `ha/test_need.py::test_in_off_the_statement_stays_out_of_the_logbook`
- `ha/test_need.py::test_it_waits_for_a_night_under_way_and_runs_once_more_for_all_asked_meanwhile`
- `ha/test_need.py::test_without_a_gauge_the_month_is_unknown_and_the_budgets_are_not`
- `ha/test_need.py::test_what_keeps_the_need_out_of_reach_is_a_warning_to_dismiss`
- **Owner's decisions:** D-34, D-60 (Q-69–Q-75), D-61, D-64, D-65.

<a id="f-230-notification-when-the-months-budget-is-gone-decided-d-38-d-46-d-60-built-not-released"></a>

### F-230 Notification when the month's budget is gone
- **Want:** the owner's words: "B default, with a notification when budget is gone and a override function for it for the month." Decided as a want (D-38).
- **Status:** Shipped 2026.12.3 (D-38, D-46, D-60); as a repair too (D-62) 2026.12.4. `core/gone.py`, checked at each window's start (`state._begin`), announced by `runtime.update`.
- **Guard (D-60, Q-81):** no automatic guard against spending the month's money early; this notification and Force full are the answer.
- **Unlike F-228's coverage statement, this is a notification:** the event `budget_gone` on the bus (F-212, D-51), which the shipped blueprint (in its defaults) or the user's own automation sends. It is not an alert sensor, and not one of the three things the built-in safety message says (D-52).
- **When it fires (decided, D-60, Q-83: "allow twice a month"):**
  - At a window start, when the money left this billing month no longer pays one proper watering of the zone that is cheapest to water (its normal dose, F-064), or the month's spending has reached its ceiling.
  - And at least one zone is due tonight or will be before the month ends at the month's normal ET0, so a month of rain stays quiet.
  - And at least 2 nights of the billing month remain after tonight: the month's last 2 nights say nothing.
  - **At most twice per billing month.** **Writer's default:** the second only after money was added since the first: a forced night's litres past the budget (F-233, D-49) grew, or the month's cap rose (a higher budget). Litres, not their cost: the extra's cost rises with any later watering, as the tariff's steps climb, with no money added.
  - In either counting mode (F-200): with A it is rare, near the month's end; with B it can come early in a hot month, which is why it exists.
- **Writer's defaults (built):**
  - The zones it counts: those not paused and with an area. "Due or will be": the dryness used now plus kc × the month's normal ET0 × the days left reaches the due mark; rain is not counted.
  - Quiet in Off (nothing is watered or spent), on a forced night (money was just added), and in No limit (no money limit).
  - `budget_gone_at` is the window's start of the night it first fired this billing month.
- **What it says (proposed wording, built as a writer's default):**
  - "This month's irrigation budget is used up, with N days left." No sum of money (D-90; up to 2026.12.9 it said them): the event's data has `spent` and `cap`, which is what irrigation may cost this month (the ceiling less the margin, or the 12 months' room), as the panel's money page shows it.
  - Each zone: its dryness against its due mark, and how dry it would be at the month's end without water, at the month's normal ET0.
  - **Its button (D-56):** the event's `url` is the panel's Force irrigate page, with its four choices, `/sprink-o-matic?page=force` (the panel opens that page when asked so), for the blueprint's notification action. The top-up view it opened before (D-46) is dropped with the top-up.
- **Settings:** `budget.notify_gone` on (in the Budget form).
- **Shows in:** the event `budget_gone` (`spent`, `cap`, `days_left`, `sent`, `zones`, `url`, `text`); summary attribute `budget_gone_at`; message `notify.budget_gone`; the logbook.
- **A repair too (D-62), since 2026.12.4:** while a window's start finds the month's money gone, a repair "this month's money is gone" stands, and a line on the panel's main page, whatever `budget.notify_gone` says; it goes when a window's start finds money again or the billing month turns. Dismissing it moves it to the panel's dismissed list, for good; the notices themselves stay governed by `budget.notify_gone`. Test: `ha/test_warnings.py::test_the_money_gone_stands_as_a_repair_while_it_is`.
- **Tests (built):**
  - `core/test_budget.py::test_gone_when_the_money_left_cannot_pay_the_cheapest_proper_watering`
  - `::test_gone_counts_only_zones_not_paused`
  - `::test_gone_only_while_a_zone_is_due_or_will_be_this_month`
  - `::test_gone_at_most_twice_a_month_the_second_after_money_was_added`
  - `::test_gone_says_nothing_in_the_last_nights`
  - `::test_gone_quiet_in_off_on_a_forced_night_in_yolo_or_with_the_setting_off`
  - `::test_gone_says_what_it_found`
  - `core/test_state.py::test_a_second_budget_gone_needs_litres_added_not_a_dearer_extra` (fails if the second notice compares the extra's cost)
  - `ha/test_budget_gone.py::test_budget_gone_goes_on_the_bus_with_force_fulls_page` (the logbook too), `::test_no_budget_gone_with_the_setting_off`
  - `frontend/test/panel.spec.ts`: "opened at ?page=force (a budget-gone notice's button), the panel shows the force choices"

<a id="f-234-summary-notification-of-what-happened-decided-d-60-not-built"></a>

### F-234 Summary notification of what happened
- **Want:** the owner's words: "a month end or half month+end of month notification resumee of what happened would be amazing, this one configurable".
- **Status:** Shipped 2026.12.5 (D-60, with F-228's Q-75); with no sum of money: not in 2026.12.9 yet
- **Rules:**
  - **Configurable:** off, at the month's end, or mid-month and at the month's end. **Writer's default:** on, at the month's end.
  - **What it says:** the waterings (each zone's nights and litres, forced ones too), what someone else watered (F-213, D-66) apart, the coverage (F-228), and anything unusual: the nights stopped before a normal end and why, the alerts, the day the month's money ran out (with `budget.notify_gone` off too). "Nothing unusual" when there is none of that. No sum of money (D-90; up to 2026.12.9 it said the cost and the extra): the event's data has them, and the panel.
  - **How it is sent (writer's default):** an event on the bus (F-212, D-51), which the shipped blueprint or the user's own automation sends, like F-230, and a line in the logbook. Not the built-in safety message (D-52).
  - The month is the billing month (F-060); mid-month is its middle day (the 16th of a calendar month of 30 or 31 days, the 15th of February).
- **Writer's defaults:**
  - **When:** 09:00 local. The month's end is told on the next month's first day, when its last night is over. Rejected: the last day's evening, which leaves out the last night; a setting for the hour, one more field for little.
  - **Once.** Its moment is used up whatever the setting, so turning it on later sends nothing from before. The moment is used up as soon as the event is out, and only then: one that fails before is logged once and tried again every minute; a logbook line that fails after it is only logged. One missed while Home Assistant was off goes when it is back. After more than a month off, only the last month it was on.
  - **Part of a month:** with Sprink-O-Matic installed inside the month, it says from which day. No mid-month summary in a month begun past its middle. Updated inside a month, the waterings and the money are the whole month's; the nights stopped and the alerts count from the update.
  - **Dry run:** the waterings and the money are what Live would have watered and cost, "on paper": the very waterings the coverage was last worked out from (F-228), kept with it, so the two can't contradict each other. Whether a month is on paper goes with the coverage too, so by the mode when it was last worked out; what someone else waters meanwhile is told apart, as in Live. A month switched from Live to Dry run has its real nights up to the switch in it, and still says "on paper". When the month couldn't be replayed (no rain gauge, too many hours missing) it says so and gives no figures. *Rejected: adding up the nights on paper* (built first): the dryness never falls in a dry run, so the same zones water again every night, and the litres and the cost passed what the budget allows.
  - **Someone else's water** (by hand, another automation, the controller's own program) is one figure, the litres in all: in no zone's figure, nor in the cost, as it isn't ours to pay for (D-66). *Rejected: each zone's,* as in the night's summary: too long for a month.
  - **A lost price of the tariff** (F-061): the waterings and the coverage are told, and `spent` and `extra` are none in the data.
  - **In Off** it goes only when something happened that month.
  - **A night belongs to the month of its date;** an alert counts each time it is announced (`alert_on`; one still on over a restart isn't announced again), except a stopped night's own, which is already the stopped night.
  - **An alert or a stop without a name** (one a newer release counted, before going back) is said by its key's own words, and logged once: it never costs the summary.
  - **The coverage** is the last one worked out before the month ended, to the month's end; left out while unknown.
  - **The budget in the data** (`cap`) is the month's money, less the margin, as in F-230's; none when the budget care is No limit at the time it goes.
- **Rejected:** counting from the event history of Home Assistant's recorder, which can be off or purged; a sensor with the last summary's text, since the event and the logbook have it.
- **Settings:** `notices.summary` (`off` / `month_end` / `mid_and_month_end`, default `month_end`), in the Budget form. Proposed as `notify.summary`; it sits with the other notices.
- **Shows in:** the event `summary` in `sprink_o_matic_event` (`period`, `start`, `end`, `on_paper`, `zones`, `outside_l`, `spent`, `cap`, `extra`, `coverage_pct`, `budget_gone_on`, `nights_stopped`, `alerts`, `text`); the blueprint's defaults; the logbook; messages `recap.*`.
- **Code:** `core/recap.py` (the counts, when it is due, what it says; pure), `runtime.py` (`_recap`, `_count`).
- **Tests:** `core/test_recap.py`; `ha/test_recap.py`.

<a id="f-231-top-up-for-the-month-dropped-folded-into-force-full-f-233-d-56"></a>

### F-231 Top-up for the month
- **Dropped 2026-12-18 by the owner** (D-56): Force full (F-233) replaces the top-up. Where the top-up gave money for normal nights, Force full waters what the zones are short, past the budget, and its optional amount ("water this much instead") covers watering more than the reckoning says. Nothing of the top-up was built.
- **What stays from it:**
  - **Extra (D-49):** what forced waterings cost past the month's money is extra, kept apart, never against the month's limit or the 12-month ceiling. Built with F-233: `sensor.sprink_o_matic_extra_cost` (this billing month; its litres and the last 12 months in the attributes). The month's money pays first; extra is priced on top, so it pays the higher tariff steps.
  - **The last 12 months (D-48)** label, for the panel's money figures.
- **What goes:** the `sprink_o_matic.top_up` action and its amount and counting mode, the top-up view, the suggestion of 2 proper waterings (D-46), `budget.top_up_waterings`, the administrators-only check (D-47 for the top-up; every user may force, D-56), Q-112 and Q-113.
