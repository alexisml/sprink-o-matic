# Sprink-O-Matic features, not shipped: the budget, the nightly limit and the split

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

Statuses, design E and the example zones are explained under [Proposed, decided and parked](../FEATURES.md#proposed-decided-and-parked-not-shipped).

### F-200 Nightly limit, calculated from the budget (decided in part, D-28)
- **Want:** I want each night held to a fair part of what the month's money still pays, so a dry spell can't spend the month in a few nights. A fixed ceiling of my own is only for contingencies.
- **Decided (D-28):**
  - The nightly limit is **calculated** by the integration from the budget. It is not a hand-set number.
  - A hand-set ceiling may exist for contingencies, as an optional override. It is **empty by default**.
  - A night may go over the even night to catch up, by at most **× 1.2** and at most **+ 20 minutes**, whichever is smaller. Making both numbers settings, with those defaults, is proposed. The owner's example: an even night of 200 minutes gives 220, not 240.
- **Decided (D-28):** the *even night* = the budget left this month ÷ the watering nights left, in minutes.
- **Rules (proposed):**
  - At the window's start, tonight's limit is the smallest of:
    - the calculated limit: even + the smaller of (factor − 1) × even and the catch-up minutes;
    - the contingency ceiling, when set;
    - the controller's daily total, when known (F-219).
  - The limit is fixed for the night once it begins. The night can still end sooner (wind, tank, window).
  - It is a ceiling, not a target. When the zones need less, each gets its need. What is not used stays in the month's money, so the even nights after it grow by itself; no separate carry-over is kept.
  - The money check stays in litres (F-063). A night never spends more than the money left, even where the limit would allow it: on the month's last watering night the even night is everything that is left, and the catch-up room (the smaller of × 1.2 and + 20 minutes) can't be spent.
  - With care **YOLO** there is no calculated limit, because there are no money limits (F-065). The contingency ceiling and the controller's limits still apply. **No brakes**: see Q-49.
  - The split of a night that needs more than its limit is F-201.
- **Settings (proposed names):** `night.max_min` none (the contingency ceiling; decided: empty by default), `night.catch_up_factor` 1.2 and `night.catch_up_max_min` 20 (decided defaults).
- **Shows in (proposed):** summary attribute `night_limit_min` with what set it (`budget` / `contingency` / `controller` / `none`) and the even night; trace step `limit`.

#### The even night (proposed)
- **Budget left this month:** the litres the money still pays this billing month: `allowance_l` of F-060. It already counts the season's ceiling, the 12-month ceiling and the margin, and with F-202 it is one pool for all zones.
- **In minutes:** those litres ÷ the mean flow of the zones, each flow weighted by its zone's weight. With equal weights this is the plain mean: Lawn 40 and Verge 20 L/min give 30 L/min (Q-48).
- **Making the month's money last is one selection (decided, D-38, D-39):** `budget.spread`, three options that never stack:
  - **`expected` (B, the default for new installs):** the nightly limit, with the watering nights left counted as below.
  - **`calendar` (A):** the nightly limit, with the watering nights left = the nights left in the billing month.
  - **`pacing`:** no budget-based nightly limit; pacing (F-064) raises the due marks so the waterings spread out.
  - Proposed (Q-87): an install updated from 2026.12.0 or earlier gets `pacing`, which is what it does today.
- **Watering nights left** (for `expected` and `calendar`): from tonight to the end of the billing month, at least 1.
  - **`expected` (B, the default):** the smaller of the waterings the weather will ask for and the proper waterings the money can pay.
    - **What the weather will ask for** comes from the forecast for the days it covers, then the month's normals beyond its horizon. For each zone: its dryness now, plus kc × the forecast ET0 for each forecast day, plus kc × the normal ET0 for each day after, less the forecast rain, less its due mark; divided by its normal dose; at most one watering per rest cycle (F-005). The night's count is the most any zone asks, since zones water on the same nights (F-203).
    - **What the money pays:** the money left ÷ the cost of one proper watering of all zones (each at its normal dose).
  - **`calendar` (A):** the nights left in the billing month.
  - **What an offline check showed,** in general terms (a replay of the decided rules on a hot, dry month with a budget below the need):
    - B gives proper waterings, both zones on the same night, and a lower average dryness. In a hot month, though, it spends the month's money early and leaves a dry tail at the month's end.
    - A spreads the money over every night. Since a zone rests the night after watering (F-005), each watering is thin, often below the minimum dose, and the turf sits near its driest from the middle of the month on.
    - Hence B by default, with a notification when the month's money is gone (F-230) and a top-up for the month whose mode is chosen when it is given (F-231).
- **The forecast this needs (proposed, Q-79, Q-80):**
  - **Today** the forecast input gives only rain: the hourly forecast's precipitation × its probability, summed over the next 48 h, for the rain hold (F-007). Nothing else from it is used.
  - **Missing:** the evaporation ahead (a daily ET0, or the inputs for one: highest and lowest temperature, and where the forecast has them humidity, wind and cloud), and rain amounts beyond 48 h. Home Assistant's daily forecast (`weather.get_forecasts` with `type: daily`) usually gives temperature, low temperature, precipitation and its probability for about 7 days; few providers give solar radiation or ET0.
  - **Proposed:** read the daily forecast once a night; estimate each day's ET0 from its highest and lowest temperature (Hargreaves), scaled by how the station's own ET0 compared with that estimate over the last 30 days; or read an ET0 forecast entity when one is set.
  - **Without a forecast,** or past its horizon: the month's normals (`budget.et0_normal`, and `budget.rain_normal` when set), as pacing does today. The trace says which days came from the forecast and which from normals.
- **Even night** = minutes left ÷ watering nights left.
- **The catch-up bound:** the factor binds below 100 minutes and the 20 minutes above it.

| Money left | Minutes left (30 L/min) | Watering nights left | Even night | × 1.2 | + 20 | Tonight's limit |
|---|---|---|---|---|---|---|
| 6,000 L | 200 | 4 | 50 | 60 | 70 | **60** |
| 6,000 L | 200 | 1 | 200 | 240 | 220 | **220**, then the money: at most 200 |
| 24,000 L | 800 | 4 | 200 | 240 | 220 | **220** |

#### How it fits the budget features that exist (proposed)

| Feature | Today | With the nightly limit |
|---|---|---|
| F-060 monthly and yearly budget | The month's ceiling by season, a 12-month ceiling, a margin; the billing month follows the reading day. | Unchanged. The even night reads what is left after all three, and counts nights to the end of the billing month. A new season starts with a new month, so the limit follows it. |
| F-062 money shares | Each zone owns a share. | Removed (F-202, decided). The last-week rule goes with it. |
| F-063 money pays a minimum dose | A zone whose money can't pay a minimum dose doesn't water. | Applies to the pool, in litres, alongside the limit in minutes (F-201 finds the split that fits both). |
| F-064 pacing ("care") | Raises a zone's due mark when its money pays fewer waterings than asked. | One option of `budget.spread` (D-39), based on the pool. Never together with the nightly limit: under `pacing` there is none; under `expected` or `calendar` pacing does nothing. |
| F-065 YOLO | No money limits. | No calculated limit. |
| F-066 extreme dry spell | Extreme shares apply. | Extreme shares go (Q-53). |
| F-219 controller's daily limits | Not on paper. | The controller's daily total is one of the bounds of tonight's limit. |
| D-07 dose band | Each zone's dose is its deficit clamped to the band. | Unchanged: a zone never gets more than its need, whatever the limit. |

- **Tests (proposed, `core/test_budget.py`):**
  - `test_the_even_night_is_the_money_left_over_the_watering_nights_left`
  - `test_catch_up_is_the_smaller_of_the_factor_and_the_minutes` (50 → 60; 200 → 220; both bounds equal at 100)
  - `test_the_contingency_ceiling_is_off_by_default_and_caps_when_set`
  - `test_the_controller_total_caps_the_limit`
  - `test_minutes_not_used_tonight_raise_the_next_even_night`
  - `test_the_last_night_of_the_month_never_spends_more_than_is_left`
  - `test_yolo_has_no_calculated_limit`
  - `test_the_watering_nights_left_come_from_the_spread_option`

### F-201 A weight per zone: weighted water-filling (decided in part, D-27, D-29, D-30)
- **Want:** I want a short night split by need: the driest zone first, so the zones end about equally dry. A zone I give more weight should end less dry, without the other getting nothing.
- **Decided (D-27, D-29):**
  - A short night is split by **weighted water-filling** on each zone's dryness in mm.
  - Each zone has a **weight**, **default 1 for all** (D-30: called weight, not priority).
  - Equal weights: the driest zone is watered first until it is level with the next, then both together, so the zones end equally dry.
  - Weighted: the zones end with their remaining dryness in inverse proportion to their weight. With weights 2 and 1, the second ends 2 × as dry as the first.
- **Rejected (D-29):** a fixed share per zone; strict priority order; the same percentage of need for all; and the earlier reading of design E, minutes divided in proportion to the weights (2 : 1 → two thirds and one third of the minutes), which this replaces.
- **Rules (proposed):** the exact rules below.
- **Settings:** per zone `weight`, any number above 0; default 1 (decided). Its help text links to the manual's [How a short night is split](../manual/short-nights.md).
- **Name (D-30):** first called *priority*. Renamed *weight* by the owner, because "priority" suggests a strict order, and strict order was rejected (D-29).
- **Shows in (proposed):** trace step `allot`: the level, and per zone its dryness, weight, need, minutes, mm, what is left, and what bound it (`need` / `level` / `controller` / `dropped`); summary attribute `split`.

#### Exact rules (proposed)

Per zone taking part tonight:

| Symbol | What | From |
|---|---|---|
| *d* | dryness at the window's start, mm | the deficit (F-002) |
| *A* | area, m² | `area_m2` |
| *q* | flow, L/min | the zone's flow (F-021) |
| *w* | weight | `weight`, default 1 |
| *n* | need, mm | the dose: *d* clamped to the zone's dose band (F-020) |

- **mm and minutes:** 1 mm on 1 m² is 1 L. A zone given *g* mm gets *g* × *A* litres, which take *g* × *A* ÷ *q* minutes.
- **Who takes part:** the zones that pass every check of tonight's decision (due, not wet, not paused or skipped, not held by the rain forecast or by "not two nights running"). A zone that joins a night another zone opened takes part too (F-203, proposed). A zone that is not due and doesn't join takes no part. A joining zone is less dry than its due mark, so water-filling reaches it only once the due zones are level with it.
- **The level:** for a level *L* of 0 or more, a zone gets *g* = *d* − *L* ÷ *w*. It never gets less than 0, more than its need *n*, or more than the controller's per-zone daily limit (F-219). So a zone ends *L* ÷ *w* dry, unless its need or the controller stopped it first.
- **What there is:** tonight's limit in minutes (F-200), the money left in litres (F-063), and estimates at the window's start of the window's run time and the tank's water, from the same simulation the plan uses (D-22). The window and the tank are still enforced live, pass by pass.
- **Finding the level:** the lowest *L* at which the zones' minutes and litres fit everything there is. Minutes and litres only grow as *L* falls, so that level is unique. A bisection, or a walk over the points where a zone starts or reaches its need, finds it.
- **Enough for everyone:** when every zone's need fits at *L* = 0, each gets its need and the weights do nothing.
- **Minimum part:** when a zone's part is less than its minimum dose (a watering that would count, F-024), the zone with the smallest part drops out and the level is found again without it. One zone drops at a time. The last zone left takes what there is, if that is at least one minimum pass (`waits.run_min`, F-032). This replaces F-206's rule. The threshold is Q-51.
- **Leftover minutes:** what a zone doesn't need goes to the others; finding the level does that. When every zone has its need, the rest of the limit is not used tonight (F-200).
- **Rounding:** passes are whole minutes (F-030). Each zone's minutes are rounded down. The minutes this frees, up to what there is, go one at a time to the zone with the highest *w* × (*d* − mm given so far), still under its need, the controller's limit and the money. Ties go to the first zone in the list.
- **Blocks:** the zones' minutes are then laid end to end and cut into blocks, full-first, with a short gap between zones inside a block and the long wait after each block (F-204, F-205). Which zone comes first is Q-52.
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

#### Tests it needs (proposed, `core/test_allot.py`)
- `test_enough_for_everyone_gives_each_its_need` (H)
- `test_equal_weights_water_the_driest_first_until_level` (A)
- `test_equal_weights_end_equally_dry` (B, before rounding)
- `test_equal_dryness_gives_equal_mm_not_equal_minutes` (C)
- `test_weights_leave_dryness_in_inverse_proportion` (D, before rounding: 2 ×)
- `test_a_much_drier_low_weight_zone_still_gets_water` (E)
- `test_a_part_under_the_minimum_dose_drops_out_and_the_level_is_found_again` (F)
- `test_the_last_zone_left_takes_what_there_is_if_at_least_a_minimum_pass`
- `test_money_in_litres_can_bind_before_the_limit_in_minutes` (G)
- `test_a_zone_never_gets_more_than_its_need_and_the_rest_goes_to_the_others`
- `test_the_controller_per_zone_limit_caps_a_zone`
- `test_rounding_gives_spare_minutes_to_the_weighted_driest` (B, D)
- `test_rounding_never_passes_the_limit_the_money_or_a_need`
- `test_a_zone_not_due_and_not_joining_gets_nothing`
- `test_a_joining_zone_is_reached_only_once_the_due_zones_are_level_with_it`
- `test_weight_defaults_to_one_and_zero_or_less_is_refused`
- `test_more_limit_never_gives_a_zone_less` (property)
- `test_the_trace_shows_the_level_and_what_bound_each_zone`

### F-202 Remove money shares: one pool (decided, D-27)
- **Want:** I want one pot of money for the month, not a split I have to keep in line with the weights.
- **Rules:**
  - All zones draw from one monthly pool.
  - The weights (F-201) count only when there isn't enough.
- **Status:** Decided 2026-12-17 (D-27). Not built.
- **Replaces:** F-062. The last-week rule and the extreme shares go with it. Pacing (F-064), as the `pacing` option of `budget.spread` (D-39), is then based on the pool, and F-067's advice loses its premise (Q-13).
- **Migration (proposed):** the `share` and `share_extreme` settings are dropped from stored settings when the entry is loaded, as other renamed settings are.

### F-203 Join rule (decided, D-33, D-50)
- **Want:** I want a zone that is nearly due to be watered on a night another zone waters.
- **Decided (D-33):** "yes, 80%, configurable", after the numbers were run.
- **Rules:**
  - When at least one zone waters tonight, then any other zone that passes every other check and is at least the join threshold × its due mark dry joins. Default 80%.
  - A joining zone takes part in the split like the others (F-201). Being less dry than its mark, it is reached only once the due zones are level with it.
  - A joining zone whose part is too small to count drops out (F-201, "Minimum part").
  - A threshold of 100% turns joining off.
- **Settings:** `join_pct` 80 (% of the due mark; 100 = off; decided default). **Decided (D-50):** one general value for now, no per-zone override; to be revisited on request.
- **What the numbers showed** (an offline replay of the decided rules on recorded weather and on made-up dry spells, at thresholds from 100% down to 60%; in general terms):
  - Money, water and pump starts barely changed at any threshold. The budget, not joining, sets how much water there is.
  - At 80%, there were clearly fewer nights that water only one zone, and somewhat fewer nights with any watering.
  - The zone that joins most spent somewhat fewer days past its due mark; when money is the limit, the other zone gives up a little.
  - Below 80% nothing more was gained: the extra zones offered a place were mostly dropped as too small to count.
  - In long dry spells where the budget covers well under the need, both zones are due almost every night, so joining rarely applies.
  - How the watering nights left are counted (Q-47) changed the results more than the threshold did.
- **Tests (proposed):** `core/test_allot.py::test_a_zone_at_the_join_threshold_joins`, `::test_a_zone_under_the_threshold_stays_out`, `::test_join_100_turns_joining_off`, `::test_a_joining_zone_too_small_to_count_drops_out`.

### F-206 Minimum part (proposed, design E)
- **Want:** I want a shortage never sliced so thin that each zone gets a pointless few minutes.
- **Rules:**
  - When a zone's part is under one minimum watering, then it drops out and its part goes to the others.
  - When only one zone is left, then it takes what there is.
- **Note:** now written exactly as part of the water-filling rules (F-201, "Minimum part"); the threshold is Q-51.

### F-207 Next night after a capped night (proposed, design E)
- **Want:** I want a zone cut short by the nightly limit allowed to water again the next night.
- **Rules:**
  - When a zone's last night was cut by the nightly limit (F-200) or a shortage, then the rest nights (F-005) don't hold it back the next night.
  - With rest nights at 0 (D-37) this rule has nothing to do.

### F-215 Show the advice (proposed)
- **Want:** I want to see F-067's suggestion on the dashboard or in a notification.
- **Note:** F-202 (decided) removes the shares this advice is about; see Q-13.

### F-217 Simulator (proposed; engine built, not released)
- **Want:** the owner's words: "the simulator, which should work in home assistant and use the same logic as everything else (then everything should be done unit testable, and you shall implement integration/e2e tests as well)".
- **Status:** Proposed. Built, not released: the engine in the core (`core/sim.py`, `core/sim_report.py`) and the action in Home Assistant (`simulate.py`, `history.py`); see the manual's [simulator page](../manual/simulator.md).
- **Rules (built):**
  - **One engine.** A simulated day calls the same core functions as the integration, in Home Assistant's order: the hourly balance at :12, the new day at 00:00:10, the window's start, and every minute at :30 the tank's minute and the night's step. No rule is written twice; what a night's actions change in the state (`state.apply_night`) is one function for both.
  - **Inputs:** station hours (gaps allowed), the weather each minute of a night (wind and gust as read, raining; the night waits on the 10-minute mean of the wind, by the integration's own rule), the forecast rain at each window's start, the sunrise of each night. The settings and tariff are the integration's own.
  - **Per day:** the dryness of each zone at the day's end and whether it is at or past its due mark; the litres and cost of that night; the night's summary (verdicts, reasons, passes, waits, stop, trace); the day's input gaps (hours missing, ET0 filled from the normal, rain unknown, solar missing). Gaps are shown, never filled quietly, counted by the balance's own rule (`state.missing`): a missing solar value by day fills the hour's ET0 from the month's normal and is counted, with the sun down it is 0 and no gap. **Built, not released.**
  - **Totals:** litres per zone, cost, days past the due mark per zone.
  - **Long runs:** `traces=False` keeps each night's summary without its trace (a year of traces is several MB).
  - **Report:** totals (litres per zone, cost, days past due, nights watered, nights stopped by reason, each zone's nights by verdict), what the integration really booked in the same days (litres, cost, days watered), the station's gaps with the days that had any, what the run assumed (start, forecast, gust, accounting) and on how many nights its rain or wind was decided inside an hour (`nights_assumed`), and a row per day (with what its night assumed); a night's trace only when asked. Settings changed for the run are named by path. A booking's cost is one rule for the simulator and the ledger (`budget.booking_cost`).
  - **In Home Assistant:** the admin-only action `sprink_o_matic.simulate` (required `config_entry_id`; start, days up to 400, changed settings, care, accounting, forecast, traces for 3 days or fewer) and two admin-only websocket commands (run one; read the last). It reads the station's hourly statistics and the gust's hourly maximum from the recorder, the sunrise from Home Assistant, all on the event loop; the run happens in the executor, asked once a simulated day whether to stop (unload, Home Assistant stopping, 30 seconds). One run at a time. It refuses an install with no rain gauge (a forecast keeps no past). The response leaves the night traces out; the report, with them, goes to its own store; `sensor.sprink_o_matic_simulation` shows its cost and totals.
  - **Never live:** it starts from a codec copy of the state and a deep copy of the options, imports nothing that reaches a valve or a message, and writes only its own store and sensor. Tests prove each: the live state and its store unchanged, a run with every service call failing, no other entity changed, and the import check in a fresh interpreter.
  - **Clock:** wall-clock times as Home Assistant's time triggers: a time that doesn't exist that day (clocks jump forward) doesn't fire, a repeated one fires twice. So on a day whose clocks jump over the window's start, the integration doesn't water and nor does the simulator.
- **Open (proposed answers, each in one place in `core/sim.py`):**
  - S-1 accounting: a simulated night ends its passes by the clock, no valve, and books them as real so the dryness, memory and money follow as in Live (`Accounting.AS_IF_WATERED`, "as if watered"); `Accounting.DRY_RUN` books as the integration's dry run does, to compare with a recorded dry-run night.
  - S-2 gust: history rarely keeps gusts, and an unknown gust means "windy"; the hour's mean wind is used as both the wind read each minute and the gust.
  - S-3 raining now (D-35's rule): an hour with rain counts as raining for every minute of it when a raining flag is set, and its total is the rain measured, as a steady rate; the rule then holds the night at `rain_min_mmh` or more and ignores the flag under it, as the integration does. The 15-minute hold after rain is measured (`rain.HOLD_MIN`) is the night's own state, so the replay keeps it; the trailing 15/30/60-minute windows change nothing at hourly resolution, where the rate is the same all hour. Inside an hour the real rule reads the flag and the last minutes' rain, which hours don't keep: each night that met rain in its window, or in the hour before, while water was left to decide is counted (`Day.assumed`, `totals.nights_assumed`, note `rain_in_hour`). **Built, not released.**
  - S-8 wind inside the hour: the hour's mean stands for every minute. With the wind's hourly lowest and highest readings from the recorder, an hour whose range lies on one side of the limit decided as the night would (every 10-minute mean lies in the range); a night with an hour whose range crosses the limit, or isn't kept, while water was left to decide is counted (note `wind_hour_mean`, with the number). **Built, not released.**
  - S-4 forecast: Home Assistant keeps no past forecasts; a replay has none unless it asks for a perfect one (the rain that fell, through the integration's own 48-hour rule).
  - S-5 start: a new install on the first day, in Dry run; the balance spins up over the 30 days before. A run can also start from a given state.
  - S-6 the clock, as above.
  - S-7 "past the due mark" is read at each day's end.
- **Tests:** `core/test_sim.py` (water and money conserved, the run maximum and the window never exceeded, always ends, gaps per day, a skipped and a repeated hour, the year's turn, a year in about a second); `core/test_sim_report.py` (totals, the ledger beside the run, notes and gaps, overrides, a JSON round trip); `ha/test_simulate.py` (the action, the websocket, the sensor, the store, errors, the deadline and unload stops, admins only, nothing live touched); `core/test_state.py::test_a_nights_actions_change_the_state_the_same_way_everywhere`; `ha/test_golden.py`: the same night through Home Assistant and through the simulator gives the same passes, verdicts, waits, decision inputs, ledger and state (four nights across the billing month's turn with a tank that refills; calm; wind from 02:00; showers, with one just before the window; rain in the forecast; a tank that runs short; two nights in a row). Not covered there, since the simulator has no input for them: controller faults and outages, a valve opened by someone else, pause and wait entities, the raining-now flag, soil probes, a stale station, restarts, mode changes and "End tonight".

### F-218 Other dose policies (parked)
- **Want:** I want other ways to size waterings than "follow the deficit".
- **Rules (ideas):**
  - A fixed-minutes policy per zone.
  - A minimum gap of N nights instead of "not two nights running": taken up as F-005's rest nights (D-37).
  - Water at the minimum dose after N days regardless.
  - A loss per watering for small doses.
- **Status:** Parked; largely superseded by design E.

### F-228 Budget versus need: what the budget covers, and what a full or a good budget would cost (decided in part, D-34)
- **Want:** the owner's words: "The 'water will be insufficient' is by design, and should be visible in the integration as a thing. The it should run the numbers like once a day for how a perfect budget would be, and how a 80% good would be."
- **Status:** Decided in part 2026-12-17 (D-34): the want is the owner's (a shortfall is a chosen trade-off, not a fault, shown as a fact, with the full and the 80% budgets worked out once a day); the rules below are a proposal.
- **What exists today (2026.12.0):**
  - Money left and spent: `sensor.sprink_o_matic_month_cost`, `_year_cost`, `_budget_left` (F-060).
  - Pacing says when it spaces waterings out (`why.spaced_out`, F-064), and a zone with no money left says `why.no_budget` (F-063).
  - Nothing says how much of the need the budget covers, or what meeting it would cost.

#### Two parts
1. **Coverage, a statement:** how much of the zones' need the budget covers, and the shortfall in mm, litres and money. It is shown as a fact of the settings, like the budget itself. It is not an alert and not a fault: no alert sensor turns on and no notification is sent.
2. **Budgets that would meet it, once a day:** the monthly and 12-month budget that would meet the need fully (**full budget**, the owner's "perfect budget"), and the one that would meet a set part of it (**good budget**, default 80%, a setting).

#### What "need" means (proposed, Q-69)
- **Need** = the water the integration's own rules would give if money were no limit: the same balance, due marks, dose band, holds and "not two nights running", with care YOLO (F-065). So "need" follows the user's own marks and doses, not an outside rule of thumb.
- The nightly window, the tank and the controller's limits stay in. A full budget never asks for water that couldn't be delivered (Q-73).
- **Covered** = what the integration delivered (past) or can afford (future) under the real budget, by the real rules.
- **Shortfall** = need − covered, per zone, in mm and litres, and its cost under the tariff.

#### Horizons (proposed, Q-71)

| Horizon | Need from | Covered from | Notes |
|---|---|---|---|
| **This billing month so far** | a replay from the month's first day, from the zones' dryness that day, on the recorded hourly weather | the runs booked this month | Exact, given the balance. |
| **This billing month, projected** | so far, plus the days left at the month's normal ET0 (`budget.et0_normal`) less normal rain (`budget.rain_normal`, if set), and the forecast for the next days | so far, plus what the money left pays (F-060) | The headline number. |
| **Last 12 months** | a replay over the hourly statistics Home Assistant keeps, from install at most (D-08) | the runs booked | Shorter until 12 months of history exist; says how many months it covers. |
| **A normal year** | month by month from the normals: kc × ET0 normal × days, less normal rain, as litres per zone | the budget's own ceilings, through the tariff | Needs `rain_normal` to be fair. Without it, it is an upper bound, and says so. |

- **Money:** the cost of a volume is what it adds to the bill on top of the house's use, through the tariff's steps (F-061, D-08). Because of the steps, 80% of the need doesn't cost 80% of the full budget; the tariff decides.
- **Full budget:** for each month of the horizon, the cost of that month's need; reported as a summer ceiling, a winter ceiling (the highest month of each season) and a 12-month total. Each is then grossed up by the budget's margin, so it is a ceiling to type in, comparable with `budget.summer`, `budget.winter`, `budget.year`.
- **Good budget:** the same for the set part of the need (`budget.good_pct`, default 80). "Part of the need" means part of the volume; Q-70 asks whether he meant that, or the part of days a zone stays within its mark.
- **Coverage** = covered ÷ need, per zone and in all; and the share of the need the current budget would cover in a normal year.

#### When and how (proposed)
- **Once a day**, after the day closes (the integration's existing 00:00:10 step), and after a settings change. The replay runs in an executor thread, off Home Assistant's event loop.
- **Engine:** the same pure core as the night, run on recorded hours without a valve: the planner, the balance, the night's passes and the tank, with money switched off. This is the first slice of the simulator (F-217): a daily replay is a simulator run over a stored period. Built once and shared, not written twice.
- **Inputs:** the own balance (ET0 and rain hours, from recorder statistics as today), the zones' dryness at the start of each horizon, the forecast already read for the rain hold (F-007), the normals, the tariff, and the house's use (the mains meter, or `budget.expected_house_m3`).
- **Missing data:** hours without weather are filled as the balance already does (F-003). When too many are missing, the replay says so, and coverage shows as unknown instead of a wrong number (F-224).

#### Where it shows (proposed)
- **`sensor.sprink_o_matic_budget_coverage`**: %, this billing month projected. Attributes:
  - `month_so_far`, `month_projected`, `twelve_months`, `normal_year`: each with `need_l`, `covered_l`, `coverage_pct`, `shortfall_l`, `shortfall_cost`, and per zone `shortfall_mm`;
  - `months_of_history`; `as_of`; `estimated` (normals or estimated flows used).
- **`sensor.sprink_o_matic_budget_full`**: money, the monthly ceiling that would meet the need this season. Attributes: `summer`, `winter`, `year`, and the same for the current budget side by side.
- **`sensor.sprink_o_matic_budget_good`**: money, the same for `good_pct` of the need. Attributes as above, plus `good_pct`.
- **A plain statement** in the plan and the summary, not an alert: "By design, this month's budget covers about 70% of what the zones need. Meeting all of it would take about $X a month, and 80% about $Y."
- **Trace:** none per night; the night's own trace is unchanged. The replay keeps a short daily summary in the diagnostics (F-098).
- **Manual:** a page "Budget and need" (what the three sensors mean, why a shortfall is a choice, how to read the full and good budgets before changing `budget.*`), linked from the budget settings in [setup](../manual/setup.md). The dashboards page gets a card with the three sensors, built-in cards only.
- **Dashboard:** a gauge for coverage, and an entities card listing the current, good and full ceilings side by side.

#### How it fits what exists
- **F-060 budget:** unchanged; these sensors only advise. Nothing changes `budget.*` by itself.
- **F-064 pacing and care levels:** the need is computed at Normal care, whatever care is selected, so the numbers don't move when care changes. Strict care's +20% evaporation could be offered as a second need (Q-74).
- **F-065 YOLO:** coverage is still shown; under YOLO it is close to 100% and the cost is what was spent.
- **F-200 nightly limit:** a low coverage explains why the nightly limit binds most nights. The coverage sensor links the two in its text.
- **F-202 one pool, F-201 weights:** coverage is reported per zone and in all; the weights decide how the shortfall falls between zones.
- **F-221 probes:** when a zone's dryness comes from probes or an external sensor, the replay uses the model balance for history (probes have no replayable past), and says so.
- **F-227 supply:** with a tank, the tank stays in the replay; with an unlimited supply, it isn't a limit.
- **F-217 simulator:** shares the engine, as above.

#### Size (estimate)
- core: about 250 lines (the money-off replay on stored hours, the four horizons, inverting the tariff for a ceiling);
- Home Assistant layer: about 120 lines (three sensors, the daily job in an executor, the statement in the summary);
- translations for the statement and attributes in three languages;
- about 20 tests.

#### Tests (proposed)
- `core/test_coverage.py::test_need_is_the_rules_with_money_off`
- `::test_coverage_is_covered_over_need_per_zone_and_in_all`
- `::test_the_full_budget_is_the_tariff_cost_of_the_need_grossed_up_by_the_margin`
- `::test_80_percent_of_the_need_is_priced_through_the_tariff_steps_not_scaled`
- `::test_the_projected_month_uses_normals_and_the_forecast_for_the_days_left`
- `::test_twelve_months_says_how_many_months_of_history_it_covers`
- `::test_a_normal_year_without_rain_normals_is_marked_an_upper_bound`
- `::test_too_many_missing_hours_make_coverage_unknown`
- `::test_the_window_and_the_tank_limit_the_need`
- `ha/test_integration.py::test_coverage_runs_once_a_day_off_the_event_loop`
- `ha/test_integration.py::test_a_shortfall_raises_no_alert`
- **Owner's decisions:** Q-69–Q-75.

### F-230 Notification when the month's budget is gone (decided in part, D-38, D-46)
- **Want:** the owner's words: "B default, with a notification when budget is gone and a override function for it for the month." Decided as a want (D-38); the rules below are a proposal.
- **Unlike F-228's coverage statement, this is a notification:** an event on the bus (F-212, D-51), which the shipped blueprint or the user's own automation sends. It is not an alert sensor, and not one of the three things the built-in safety message says (D-52).
- **When it fires (proposed, Q-83):**
  - At a window start, when the money left this billing month no longer pays one proper watering of the zone that is cheapest to water (its normal dose, F-064), or the month's spending has reached its ceiling.
  - And at least one zone is due tonight or will be before the month ends at the month's normal ET0, so a month of rain stays quiet.
  - And at least 2 nights of the billing month remain; on the last night it says nothing.
  - **Once per billing month,** and once more after each top-up (F-231) runs out.
  - In either counting mode (F-200): with A it is rare, near the month's end; with B it can come early in a hot month, which is why it exists.
- **What it says (proposed):**
  - "This month's irrigation budget is used up: $spent of $ceiling, with N days left."
  - Each zone: its dryness against its due mark, and how dry it would be at the month's end without water, at normals.
  - The suggested top-up (F-231): its amount and what it would buy.
  - **Decided (D-46):** its button, "Top up …", opens the panel's top-up view (F-232), which shows where the money stands before anything is given. By default the notification's button opens the view; a direct "Top up (suggested)" button as well is Q-112.
- **Settings (proposed):** `budget.notify_gone` on. No default amount: the suggestion is computed (F-231, D-46).
- **Shows in (proposed):** the notification; the logbook; summary attribute `budget_gone_at` (when this month's money ran out); message `notify.budget_gone`.
- **Tests (proposed):**
  - `core/test_budget.py::test_gone_when_the_money_left_cannot_pay_the_cheapest_proper_watering`
  - `::test_gone_only_while_a_zone_is_due_or_will_be_this_month`
  - `::test_gone_once_a_month_and_again_after_a_top_up_runs_out`
  - `::test_gone_says_nothing_in_the_last_nights`
  - `ha/test_integration.py::test_budget_gone_goes_through_the_notifier_and_opens_the_top_up_view`

### F-231 Top-up for the month (decided in part, D-38, D-46, D-47, D-48, D-49)
- **Want:** the owner's words: "a override function for it for the month. Override gives extra budget in mode A (I think it's like the best option, or override with mode selected?)", then: "yes, mode chosen at override, preselected B". Decided as a want (D-38); the rules below are a proposal.
- **What it is:** extra money for the rest of the current billing month, given by hand, with the counting mode (F-200) for the rest of that month chosen when it is given, B preselected.
  - **One-off:** at the next billing month the normal ceilings and the counting mode setting come back.
  - More than one top-up in a month adds up; the mode of the latest one holds.
- **How it is given (decided, D-46):** from a **top-up view** in the panel (F-232), opened by the simple view's "Top up …" and by the budget-gone notification (F-230). It first shows where the money stands, then the suggestion:
  - this billing month: spent so far, its ceiling, how much of it is used, what is left, and the days left;
  - **the last 12 months (decided, D-48):** spent, the ceiling, how much is used, what is left; the rolling total the 12-month ceiling limits (F-060), without top-ups (D-49);
  - **the suggestion:** the cost of **2 proper waterings** of every zone (each zone's normal dose, F-064) at the current tariff step, computed, not set; what it buys (waterings, minutes and mm per zone); and that the 12 months' room stays as it is, since top-ups don't count against it (D-49);
  - the amount, editable, filled with the suggestion; the counting mode, `expected` preselected (D-38); Confirm and Cancel.
  - The number of waterings is 2; making it a setting, `budget.top_up_waterings` (default 2), is proposed.
- **Underneath (proposed):** the view calls one action, `sprink_o_matic.top_up`, with `amount` (money, > 0) and `mode` (`expected`, `calendar` or `pacing`, default `expected`); automations and scripts can call it too. It logs who gave it and when. **Only administrators may top up (decided, D-47):** the action itself checks the caller, as F-232 describes. The number, select and button entities proposed earlier would be dropped, the view replacing them (Q-113).
- **How the money counts (decided, D-49):** a top-up is **extra**, kept apart from the normal budget. It does not count against the 12-month ceiling, now or later; it goes into its own sensor. The rest is proposed:
  - **This month's limit** is the normal limit (F-060) plus the top-up. The margin is not taken off the top-up: it is money given on purpose.
  - **Which money pays (proposed):** the normal budget first, then the top-up. The month's irrigation cost builds up night by night as today (what each night adds to the bill, F-060, F-061); the first part, up to the month's normal limit, is normal spending; anything after it is paid by the top-up. A top-up given early waits until the normal money is used.
  - **The tariff steps (proposed):** the water is billed in the same month, so the price is the real marginal one. Because the top-up pays last, it pays the higher steps the extra water pushes the bill into; the normal spending keeps the price it would have had without the top-up. Nothing is averaged.
  - **The sensors:** `sensor.sprink_o_matic_month_cost` and the 12-month total (`_year_cost`) count normal spending only, so the 12 months' room is the same whether or not a month had a top-up. The new **extra** sensor shows the top-ups apart (below). The real bill's irrigation share is the two added.
  - **Margin and ceilings in later months:** unchanged by a top-up.
- **Undo (proposed):** `sprink_o_matic.top_up` with `amount: 0`, or the button "Cancel top-up", takes back what is left of this month's top-ups. Money already spent stays spent.
- **With other features:**
  - **F-200 nightly limit:** the even night is worked out again at once, with the top-up and the chosen mode.
  - **F-228 budget versus need:** coverage counts the water really delivered, what top-ups paid for included. The month's line shows normal and extra spending apart, so the full and good budgets can be compared with both. The full and good budgets themselves don't change.
  - **Care (F-064):** unchanged; with YOLO (F-065) money is no limit, so a top-up is accepted but changes nothing, and says so.
  - **F-230:** the notification fires again once the top-up's money is gone.
  - **`pacing`:** a top-up given in mode `pacing` lowers the raised due marks at once, since the money now pays more waterings.
- **Shows in (proposed):**
  - **`sensor.sprink_o_matic_extra_cost`** (decided as a sensor of its own, D-49; name and attributes proposed): state, what top-ups paid this billing month; attributes `given_month`, `spent_month`, `left_month`, `given_12_months`, `spent_12_months`, and the month's top-ups (amount, mode, given at, by whom).
  - `sensor.sprink_o_matic_budget_left` counts what is left of the top-up.
  - `sensor.sprink_o_matic_month_cost`: normal spending only; attributes `ceiling` (normal) and `with_extra` (normal + extra, the irrigation share of the bill).
  - Trace `limit`: the mode and the top-up behind tonight's even night; trace `objectives`: the month's ceiling with the top-up.
  - The logbook: "Top-up of $X for this month, mode B, by Y".
- **Tests (proposed):**
  - `core/test_budget.py::test_a_top_up_raises_this_month_only`
  - `::test_a_top_up_takes_no_margin`
  - `::test_a_top_up_never_counts_against_the_twelve_month_ceiling`
  - `::test_normal_money_pays_first_and_the_top_up_pays_the_higher_steps`
  - `::test_month_cost_is_normal_spending_and_extra_cost_is_the_rest`
  - `::test_top_ups_add_up_and_the_latest_mode_holds`
  - `::test_cancel_takes_back_only_what_is_left`
  - `core/test_planner.py::test_the_top_up_mode_sets_the_watering_nights_left_until_the_month_ends`
  - `core/test_budget.py::test_the_suggestion_is_two_proper_waterings_of_every_zone_at_the_current_step`
  - `ha/test_panel_api.py::test_the_top_up_view_shows_month_and_twelve_months_before_the_suggestion`
