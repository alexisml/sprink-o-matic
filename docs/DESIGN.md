# Sprink-O-Matic design

The decisions behind the integration: what was chosen, what else was weighed and why it lost.

- The owner asked for the conversation to be recorded, not only the outcome.
- Feature ids are in [FEATURES.md](FEATURES.md); the structure is in [ARCHITECTURE.md](ARCHITECTURE.md).

Contents:
- [Decisions](#decisions) (D-nn)
- [Open questions](#open-questions) (Q-nn)
- [Code vs docs disagreements](#code-vs-docs-disagreements) (X-nn), as found at 0.6.0; the code wins
- [Changelog](#changelog-of-design-decisions)

## Decisions

### D-01 A custom integration, not YAML, AppDaemon or the controller's firmware
- **Chosen:** a Python custom integration with its own storage and entities, and zero YAML automations for its own job.
- **Weighed and rejected:**

| Option | Why not |
|---|---|
| A YAML package (drafted first) | Well over 100 helper entities and around 200 Jinja templates for one job. The replays couldn't share the logic. State sat in helpers anyone can edit. Its tests only rendered templates. |
| AppDaemon | Another runtime to keep alive. Entities without unique ids. Config in its own YAML. |
| pyscript | Not plain Python, hard to test outside HA, settings would still be helpers. |
| Logic in the controller's firmware | The device has no weather, forecast, history, cost or tank data. It keeps only its safety limits. |
| A blueprint, or `python_script` | No own state, storage or tests. |

- **Features:** all.

### D-02 Our own balance; Smart Irrigation only as a test oracle
- **Chosen:** our own hourly FAO-56 balance. Smart Irrigation's pure ET code is run offline next to ours in `tests/oracle/` (MIT notice kept).
- **Weighed:**
  - (a) use it as the balance engine;
  - (b) run both and compare live;
  - (d) fork it.
- **Why:** it fits exactly one idea (the per-zone bucket). Money, shares, backing off, the tank, waiting inside the window and the dose band are absent, and its runner can't call our controller's action. Its fast release pace and breaking changes would mean re-checking our numbers each release.
- **Reversal recorded:** an earlier plan said "both, in parallel". The owner later installed it live, separately, in "calculate only" mode. The integration doesn't read it.
- **Features:** F-002.

### D-03 A pure core and a thin HA layer
- **Chosen:** every rule lives in `core/`: no HA imports, no I/O, standard library only. The HA layer reads, calls, stores and shows.
- **Why:** the replays, the plan and the tests run the very same code as the live night, and it can be tested without HA.
- **Enforced by:** `test_source_rules.py::test_core_is_pure`.
- **Features:** F-104.

### D-04 Single choke points for valves and messages
- **Chosen:** only `actuator.py` may move a valve and only `notifier.py` may send. Both refuse unless the mode is Live **and** the build offers Live.
- **Why:** a dry run or a bug elsewhere cannot water or notify by accident. One place to review.
- **Enforced by:** `test_single_choke_points` and `ha/test_dry_run.py::test_the_gates_stay_shut_outside_live`.
- **Features:** F-055.

### D-05 One mode select; installed Off; the mode survives restarts
- **Chosen:** one select (Off / Dry run / Live). The entry is created in Off. After a restart the mode is exactly what it was; coming back in Live says so once.
- **Rejected:**
  - two booleans (the YAML package's);
  - a "back to Off after restart" option. It was proposed, and the owner chose instead to rely on the controller's own hardware limits as the safety net.
- **Features:** F-057, F-080–F-082.

### D-06 Hourly ET0, ASCE coefficients
- **Chosen:** FAO-56 Penman-Monteith hourly (Eq. 53), with ASCE-EWRI's Cd (0.24 by day, 0.96 by night) as the default. FAO-56's 0.34 is kept for checking against the published example.
- **Rejected:** daily ET0, because the night needs hour-level dryness and the station is hourly.
- **Recorded difference from Smart Irrigation:** at sunrise and sunset hours we clamp the solar angle to the horizon, as ASCE does. Over a year this gives about 2.5% more ET.
- **Features:** F-002.

### D-07 A dose that follows the deficit, inside a band
- **Chosen:**
  - due at a mark;
  - dose = deficit clamped to [min, max];
  - never two nights running;
  - a watering only "counts" once the day's real runs reach a minimum dose.
- **Rejected:**
  - Smart Irrigation's "refill to zero, capped only in time";
  - a fixed nightly target. It was parked as "other dose policies" (F-218) and is now being revisited by design E (D-23).
- **Features:** F-004, F-005, F-020.

### D-08 Money is what irrigation adds to the bill
- **Chosen:**
  - irrigation's cost = bill(house + irrigation) − bill(house);
  - a monthly ceiling by season, plus a 12-month ceiling, each planned to a margin below;
  - 12 months counted from install, from zero, with no backfill.
- **Rejected:** pricing irrigation at an average rate, which misses the block steps that make the last m³ expensive.
- **Features:** F-060, F-061.

### D-09 Money shares between zones, as ceilings
- **Chosen:**
  - each zone owns a share of the month's litres, with other shares on an extreme dry spell;
  - a paused zone's share goes to the others;
  - in the last week the first zone may use the leftovers;
  - advice, never automatic pausing.
- **Status:** shipped. **Removal decided** (D-27, F-202): one pool for all zones.
- **Features:** F-062, F-066, F-067.

### D-10 Pacing ("care") rather than hard stops
- **Chosen:** when the money pays fewer waterings than the month asks, raise tonight's due mark so the affordable waterings spread out, never past a floor.
- **Rejected:** watering until the money runs out, then nothing.
- **Care levels:** Conservative, Balanced, Flexible, No reserve and No limit (their names since D-76) set how cautious the estimate is.
- **With one pool:** pacing compares the pool with all zones' waterings together. Since D-39 it is one option of `budget.spread`, never on top of the nightly limit.
- **Features:** F-064, F-065.

### D-11 A reckoned tank, no level sensor
- **Chosen:**
  - count the tank: full by a button, minus bookings and the house's assumed draw;
  - an assumed float refill (band + rate) until a meter sees refills;
  - a pass uses only what is above the reserve;
  - while it refills, wait for a whole pass.
- **Rejected:** buying a level sensor first.
- **Since:** the owner asked on 2026-12-17 for a supply type, tank or unlimited, with a fill rate fixed or from a sensor and an optional tank level sensor. Proposed as F-227; the reckoned tank stays as the fallback. **Since decided (D-60):** unlimited by default; a tank needs a level sensor, a fill flow sensor or a fixed fill rate.
- **Features:** F-034, F-070–F-073, F-227.

### D-12 Estimated flows allowed, and always flagged
- **Chosen:**
  - no meter for now; the user enters an estimated L/min per zone;
  - an estimate is refused where a meter covers the zone;
  - everything derived from it is flagged "estimated";
  - a zone with no flow at all never waters;
  - one `water.py` holds every source, so a pump power meter later is one more source.
- **Since (D-63):** meters are decided. An estimate is required beside a meter: it is the flow a zone starts from until its meter has measured a run, and what tells a wrong meter.
- **Features:** F-021, F-022, F-214.

### D-13 The night is a resumable minute-level state machine
- **Chosen:** a decision at the window's start, then one pure `step` a minute that waits or opens the next pass. All of it lives in a stored `NightState`, so a restart mid-night carries on.
- **Rejected:** a single pass at the start with a skip when conditions are bad (Smart Irrigation's way). Waiting inside the window rescues nights a start-time skip would lose.
- **Features:** F-030–F-041, F-056.

### D-14 Wind is a wait, with limits as options
- **Chosen:** re-check before every pass (10-minute mean and gust; unknown counts as windy) and wait. The limits are options, not constants.
- **Decided 2026-12-22 by the owner** ("limit is for above"): the night waits only when the wind or the gust is strictly above its limit; exactly at it, it waters, as built. Rejected: waiting at the limit too.
- **Recorded finding:** a replay of more than 400 nights showed nights are mostly calm or windy right through, so waiting rarely saves a night. It was kept because it costs almost nothing.
- **Features:** F-035.

### D-15 Rain forecast hold, bounded
- **Chosen:** hold when the probability-weighted 48 h forecast is at least a skip mark **and** at least half the deficit, at most N nights in a row.
- **Recorded finding:** over a year of history the skip mark between 1 and 4 mm made no difference, because the half-the-deficit test decides. The probability weighting is untested on history, since no forecast probabilities are archived.
- **Features:** F-007.

### D-16 A pause after every pass; the tank stays its own wait
- **0.5.0:** the owner asked for "each pass needs a wait after. Like always. This must be a setting". The result is `soak_min`: after every pass of any zone, 0–120 minutes, 0 = off. It overlaps other waits (the longer counts) and is shared by the plan, the night and the replays.
- **0.6.0:** the owner then asked for "a configurable minimum, and a way to make it proportional to previous run (to wait for fill)". Shipped: pause = max(minimum, factor × the pass's minutes).
- **Recorded discussion:** should "proportional" stand in for waiting for the tank? No:
  - A time factor ignores whether the float has opened. After one pass that draws less than the float band, no refill has started at all.
  - "Refill what the last pass drew" is already the tank wait, which checks the reckoned tank itself.
  - So the effective pause is the longest of minimum, proportional and tank, each named in the trace.
  - Recommended factor: 0, unless longer passes should soak longer for the soil's sake.
- **Changed by D-32 (2026-12-17):** the wait now comes after every *block*, not every pass. Zones chained inside a block get only the short gap. This narrows the owner's earlier "each pass needs a wait after. Like always": each zone still gets at least one long wait between two of its own runs (F-204).
- **Features:** F-033, F-034.

### D-17 No overlap or cross-credit setting for picking splits
- **Decided 2026-12-17 (owner):** one zone's sprinklers wetting another matters only for the owner's own arithmetic when choosing numbers, "not for what the integration counts or does".
- **Conflict:** `Zone.overspray_to` / `overspray_pct` (F-023) has existed since B2, with default 0. See Q-10. **Since decided (D-60):** removed in 2026.12.3.
- **Features:** F-023, F-200–F-207.

### D-18 The trace is written by the code that decides
- **Chosen:**
  - the planner and the night emit `Step`s as they run;
  - every check is evaluated, even after the deciding one, and marked `would_…`;
  - every step carries its outcome in words;
  - the night-level picture comes first: objectives, money distribution, split, weather, window;
  - English only;
  - excluded from the recorder; under 16 KB (rules deduplicated, the night's part capped at 25 steps plus the end).
- **Rejected:**
  - a separate explainer that re-derives the reasons, because it would drift;
  - short-circuiting at the first "no". The owner: "when no, you just don't check but don't even say anything else, not fully clear".
- **Invariant:** the decision itself didn't change. It was checked by comparing old and new planner outputs on 40,000 random cases.
- **Features:** F-092.

### D-19 English code and entity ids; languages as data
- **Chosen:**
  - all code, keys, options, logs and the trace in English;
  - entity ids set explicitly in English so they don't follow HA's language;
  - names translated (en, es, es-419);
  - logbook sentences from `messages/<lang>.json`.
- **Rejected:** ids built from translated names. They change with the language and break dashboards.
- **Features:** F-093, F-097.

### D-20 No house values in the code
- **Chosen:**
  - places, tariff, zone sizes, money, tank and entity ids come from the options;
  - a local defaults file, if present, prefills them.
- **Why:** so the same code serves any garden.
- **Features:** F-099, F-104.

### D-22 The plan is the decision plus the same simulation
- **Chosen:** every hour, decide (without touching memory) and run the same `simulate` the replays use, calm, on the tank as reckoned now. The night's real decision replaces it at the window's start.
- **Rejected:** a separate estimate formula. It would disagree with the night.
- **Features:** F-090, F-068.

### D-23 Zone split, priority and night cap: design E (core decided)
- **Status:** proposed 2026-12-17. **Its core was decided the same day** (D-27, D-28, D-29). Since then F-203 (D-33) and F-205 (D-32) are decided, F-204 is decided in part (D-31, D-32, D-42), and F-206 and F-207 were decided with D-58.
- **The problem:** a dry-run night planned far more water for one zone than the owner wanted, while the other zone, a hair under its due mark, got nothing. The owner's own hand-set night had been a fixed total split between the zones, in short passes with a wait after each.
- **The conversation, in order:**
  1. **Design A:** per-zone caps through the existing `dose_max_mm`. Values only. Rejected as the long-term answer: no total cap, priority is just list order, and "not two nights running" halves a capped zone's rate.
  2. **Design B:** one night allowance split by a **share** per zone, with **priority** deciding shortages. First recommendation.
  3. The owner: "share itself might be dumb, as it competes with priority and the integration math". Analysis: share and priority both answer "who gets less", and the month's share and a night share would drift apart.
  4. **Design D:** no share. Split by need in proportion, bounded by caps. Finding: under a lasting shortage, a need-proportional split settles at the ratio of each zone's per-night cap × area, so the per-zone cap becomes a share in disguise.
  5. The owner: "with a max total, priority would have defined the share i did, approx".
  6. **Design E**, now the lead: a total night cap in minutes plus a **priority weight** per zone (equal by default) that only splits a **shortage**.
     - When there is enough, everyone gets their need.
     - Leftover from a zone that needs less goes to the others by weight.
     - A part too small for a minimum watering drops out.
     - A nearly-due zone joins a night another zone opened.
     - Shares are removed and the month's money becomes one pool.
     - Example: priorities 3 : 1 on a 40-minute cap give 30 / 10 minutes; equal gives 20 / 20.
  7. **Design C** (zones alternate pass by pass, so a cut-short night keeps the split) was parked (F-208).
  8. The owner accepted E (D-27), made the night's limit a calculation from the budget instead of a number (D-28), and chose weighted water-filling on dryness for the split (D-29). That replaces item 6's example: 3 : 1 no longer means 30 / 10 minutes.
  9. The owner renamed the per-zone priority *weight* (D-30). The items above keep the word they were written with.
- **Bad cases recorded for E, and their answers:**
  - Very little available slices into pointless passes → minimum-part rule, with a `strict` option as fallback.
  - A shortage that starts mid-night (wind) still follows sequence order → C later.
  - Weights ignore thirst → offered "priority × need" as an alternative.
- **Features:** F-200–F-208.

### D-24 Another valve opening during our pass stops the night (B4)
- **Decided 2026-12-16:** close ours, stop the night with its own reason, no resuming; the next night tries again. Between passes the "busy" wait stays. Dry run is unchanged.
- **Rejected:** waiting it out mid-pass and resuming.
- **Features:** F-211.

### D-25 The irrigation window may cross midnight and follow the sun (requirements)
- **Decided 2026-12-17 by the owner:** "it should support going from one day to the other; also, start and end based on sunrise and sunset, and with offsets".
  - A window may start on one day and end on the next.
  - Start and end are each a clock time, or sunrise or sunset plus a signed offset in minutes.
- **Settles** Q-14 (crossing midnight follows from the edges, no separate switch), Q-15 (each edge picks its own event, instead of one sun rule for the window) and Q-16 (a daytime window is any window whose edges say so; no extra guard). **Supersedes** Q-21: the old settings are migrated into the new shape (F-220).
- **Rejected:**
  - One sun rule for the whole window (before sunrise / after sunset / both / none): it can't say "2 h after sunset to 30 min before sunrise".
  - An explicit "crosses midnight" switch: the end is the first end event after the start event, so the crossing follows.
  - A second window a day (see F-220, "Why one window a day").
- **The design** was accepted by D-40: F-220 is decided, not built.
- **Features:** F-220, F-001.

### D-26 Keep our own engine; the dryness source becomes a per-zone choice
- **Decided 2026-12-17 by the owner** ("yes, add it as proposed"): the engine stays our own. Each zone's dryness may come from our hourly balance (default), another integration's water-balance sensor, or soil moisture probes. Ordinary soil moisture probes reporting a percentage are in scope, possibly several per zone.
- **Weighed:** building on Smart Irrigation as the engine (D-02 (a), again). Rejected for the same reasons: the money, the tank, the night and the dose band would still be ours. Reading its per-zone balance as one possible source gives what it does well, without depending on it.
- **Added the same day by the owner:** "we need to have the ability to support sensors like that to enhance our calculations". Probes enhance the own calculation: they reset, nudge and calibrate the balance, and tune its settings over time. They are neither only an on/off gate nor a wholesale replacement. The gate (F-006) and an external balance stay as simpler modes of the same concept.
- **Rejected:** probes replacing the balance (they see one spot, on an uncalibrated scale); probes only as a gate (wastes what they measure).
- **The design:** simplified and decided by D-41 (one setting, probe trust); the reset, nudge and calibration design described above was rejected there as cumbersome.
- **Features:** F-221, F-002, F-006.

### D-27 Design E accepted: one money pool, a weight per zone
- **Decided 2026-12-17 by the owner** ("yes, design E") as the way to split a short night:
  - one money pool for all zones;
  - no per-zone share setting;
  - a weight per zone, equal by default (first called priority; D-30).
- **How the weight splits a night** is D-29, and replaces the reading in D-23 item 6.
- **Not decided with it:** the join rule, even or greedy passes and the next night after a capped night (F-203, F-205–F-207) stay proposed. The longest run was decided later the same day (D-31).
- **Settles** Q-2 (equal by default; each zone's own weight is the user's setting), Q-3 (one pool) and Q-12 (moot: no shares).
- **Features:** F-201, F-202; F-062 is to be removed.

### D-28 The nightly limit is calculated from the budget
- **Decided 2026-12-17 by the owner:** "The limit should be there for contingency. Then the actual limit calculated by the integration, taking into account the budget limits", and "That ceiling depends on budget, as I told you. It's calculated."
  - The integration calculates each night's limit from the budget.
  - A hand-set ceiling may exist as an optional override for contingencies, empty by default. **Revised by D-58:** an absolute maximum in litres per watering night is mandatory, with a default; per zone it is optional.
- **The catch-up bound, decided the same day:** "Not 1.5, more like 1.2 with a cap of +20 minutes. Aka, if 200 minutes, instead of 240, cap at 220." A night may go over the even night by at most × 1.2 and at most + 20 minutes, whichever is smaller. Making both numbers settings, with those defaults, is proposed.
- **Decided with it:** the even night = the budget left this month ÷ the watering nights left, in minutes (in litres since D-58). The owner answered that proposal by correcting only the multiple (1.5 to 1.2), and then chose how its watering nights are counted (D-36, D-38, D-39). How it fits pacing, care and the month and season ceilings is worked out in F-200 and is a proposal; Q-48 and Q-49 were settled by D-58 (Q-47 by D-38, Q-50 by D-39).
- **Rejected:** a hand-set number as the night's limit (the earlier F-200, and Q-1's suggested default "the last hand-set night's total"); a catch-up multiple of 1.5.
- **Settles** Q-1.
- **Features:** F-200, F-064, F-060.

### D-29 A short night is split by weighted water-filling on dryness
- **Decided 2026-12-17 by the owner:** "yes, weighted water-filling". The owner raised water-filling himself: "It depends on needs. I'm sure there's like a deep waters or high waters or something method to solve this", then "Water filling but with the priorities".
  - Equal weights: the driest zone is watered first until it is level with the next, then both together, so the zones end equally dry.
  - Weighted: the zones end with their remaining dryness, in mm, in inverse proportion to their weight. Weights 2 and 1: the second ends 2 × as dry.
  - The weight defaults to 1 for all.
- **Rejected:**
  - a fixed share per zone: it competes with the weights and with the month's money (D-23 items 3–4);
  - strict priority order: it starves the lower zone, even when that zone is much the driest (F-201, example E);
  - the same percentage of need for all: it doesn't rescue the driest zone (F-201, the comparison table);
  - minutes divided in proportion to the weights (2 : 1 → two thirds and one third of the minutes), the earlier reading of design E: it ignores how dry each zone is. This decision replaces it.
- **Proposed, not decided:** the exact rules in F-201 (who takes part, the level, leftover minutes, passes) and Q-52 (since accepted as built, D-60). Minimum part (Q-51) and rounding: decided in D-58.
- **Settles** Q-5 (neither priority alone nor priority × need: water-filling on dryness, weighted per zone).
- **Features:** F-201, F-206.

### D-30 The per-zone setting is called weight, not priority
- **Decided 2026-12-17 by the owner:** "And then instead of priority, call it weight (and explain the method)".
  - The setting is `zone.weight`, default 1.
  - "Weight" is used in every doc, form label and message.
  - The method is explained for users in the manual: [How a short night is split](manual/short-nights.md), linked from the setting's help text.
- **Why "priority" was dropped:** it suggests a strict order, the first zone first and the rest after. Strict order was rejected (D-29) because it starves the other zone. A weight only tilts how a short night is shared.
- **Earlier name:** D-27, D-29, F-200–F-202 and the open questions now say weight. D-23's conversation keeps the word it was written with, and so do the owner's quotes and the rejected "strict priority order".
- **Features:** F-201.

### D-31 The longest run is a setting of the integration
- **Changed the same day by D-32:** the maximum is per block of continuous watering, not per valve. What follows is kept as it was decided first.
- **Decided 2026-12-17 by the owner:** the longest single run "should be configurable in the integration".
- **What is new:** today there is no such setting; a pass is at most the controller's per-run limit minus 1 minute (F-030). The setting is new, proposed as `waits.pass_max_min`.
- **The requirement that comes with it:** the controller's own per-run limit must be at least the longest run plus a margin (1 minute, as today). The options flow checks it, and at night a lower controller limit shortens the passes and raises an alert (F-204, proposed).
- **Proposed default:** none, meaning the controller's limit minus 1, which is today's behaviour. An update then changes nothing, and the default can't break the requirement. Each install sets its own number; no house value is a default (D-20).
- **Settles** Q-8: raising a controller's limit is part of setting up a longer run, not a design question.
- **Changed by D-42:** the requirement above goes, and so does the proposed default "none" (Q-58 now proposes 15 minutes; kept by D-60). Runs are bounded by the integration's own maximum alone; the controller's limit is not read or required. A warning from `device_limit` is proposed.
- **Features:** F-204, F-030, F-040.

### D-32 The maximum is per block of continuous watering, with a short gap between zones
- **Decided 2026-12-17 by the owner, changing D-31:** "Always up to max". His example (two zones owing different times, at his own maximum, which stays out of this repository) ran the first zone up to the maximum, a long wait, the rest of the first zone, "a very short wait, like 1 minute, configurable in seconds, default 30", the second zone up to the block's end, a long wait, and the rest of the second zone. Confirming the restatement: "yes, per block, with the short gap (minimum zone change wait, or something on that lines)".
  - A **block** is continuous watering, by whichever zones, up to the configured maximum. It exists for the tank and the pump, not for one valve.
  - Blocks are always filled up to the maximum before a wait: full-first.
  - Inside a block zones follow one another: a valve closes, a short gap, the next opens. The gap is a setting in seconds, default 30.
  - The long wait (soak, tank, pause rules) comes only after a block.
- **Rejected:** even splitting (13 + 12 instead of 15 + 10 for 25 minutes at a 15-minute maximum), on the owner's example; a per-valve maximum of the integration's own (D-31's first reading).
- **Changes what is shipped:** the soak after every pass (F-033, D-16) becomes a wait after every block, and zones may now share a block (F-031). The night's one-minute step can't time a gap in seconds (F-204).
- **Proposed, not decided:** the rules in F-204 and Q-57–Q-67. **Since settled:** Q-57 (D-42), Q-59 (D-43), Q-65 (D-53), Q-66 (D-54), the rest by D-60.
- **Asked again 2026-12-28 and kept by the owner,** after a real night whose passes looked uneven: the zones are laid one after the other, so the first ends with its short pass and the second begins with one. For example, 25 and 20 minutes at a 15-minute maximum run as 15 | 10 + 5 | 15, 75 minutes with 15-minute waits. *Rejected:* an even split of each zone (13 | 12 | 10 | 10), one wait more, 90 minutes; every block shared by all the zones, as short but with more and shorter passes, and with all the zones half done when a night is cut.
- **Settles** Q-6 (full-first, not even).
- **Features:** F-204, F-205, F-030, F-031, F-033, F-034.

### D-33 A nearly-due zone joins, from 80% of its due mark
- **Decided 2026-12-17 by the owner,** after asking for the numbers first: "yes, 80%, configurable".
  - A zone that passes every other check joins a night in which another zone waters, once it is at least 80% of its due mark dry. The threshold is a setting; 100% turns joining off.
- **The numbers:** an offline replay of the decided rules (water-filling, blocks, the budget's nightly limit, the tank) on recorded weather and on made-up dry spells, at thresholds from 100% down to 60%. Summary in F-203, in general terms:
  - joining barely changed money, water and pump starts;
  - at 80% there were clearly fewer nights that water a single zone;
  - lower thresholds added nothing, because the extra zones were mostly dropped as too small to count.
- **Replaces** the earlier suggestion for Q-4, joining from the zone's minimum dose: the threshold now follows how close the zone is to due, not the dose band.
- **Settles** Q-4.
- **Features:** F-203.

### D-34 A budget below the need is a choice, and is shown as one
- **Decided 2026-12-17 by the owner:** "The 'water will be insufficient' is by design, and should be visible in the integration as a thing."
  - A budget that covers only part of what the zones need is a trade-off the user chose. It is shown plainly, as a fact, not as an alert or a fault.
  - Once a day the integration works out what budget would meet the need fully, and what would meet a set part of it (80% by default).
- **The design is not decided:** F-228 is Proposed; Q-69–Q-75. **Since decided (D-60).**
- **Features:** F-228, F-060, F-217.

### D-35 "Raining now" counts only when rain is also measured
- **Decided 2026-12-17 by the owner:** "yes, option A, and with a minimum number configurable at code. And leave a note for maybe accounting for rain detected by zone, if the sensor is part of a zone (else use forecast)."
- **Why:** on a hand-run night the station's on/off rain flag turned on three times while one zone ran, once staying on for over an hour after the run, while every measured rain figure stayed at 0. Only the flag was fooled, by the spray.
- **Chosen (option A):** the flag makes the night wait only when rain is also measured: the rain rate, or the rise of the daily total, at or above a minimum. The minimum is configurable; F-036 proposes `waits.rain_min_mmh` 0.2.
- **Cost accepted:** drizzle too light to register never makes a night wait.
- **Rejected:**
  - ignoring the flag during our own watering and for N minutes after: it would not have covered the tail of over an hour;
  - leaving it as it is.
- **Note kept:** rain detected per zone, when the sensor sits in a zone's spray; else the forecast (F-229, parked).
- **Features:** F-036, F-224, F-229.

### D-36 Watering nights left: the waterings expected, from the forecast (chosen; made the default by D-38)
- **Chosen 2026-12-17 by the owner, on a condition:** "I think B. But need deeper explanation", then, after it: "yes, B, run the hot-month check. Use forecast."
- **Chosen (B):** the nightly limit's "watering nights left" (F-200) is the waterings expected: the smaller of the waterings the weather will ask for and the proper waterings the money can pay. Not the calendar nights left (A).
- **"Use forecast":** the waterings the weather will ask for come from the forecast for the days it covers (evaporation and rain), then the normals beyond its horizon. F-200 says what the forecast gives today, what is missing, and the fallback.
- **The hot-month check** asked for here was run; D-38 decided on it. Whether B needs a guard is Q-81 (no, D-60).
- **Settled** with D-38: Q-47.
- **Features:** F-200, F-064, F-007.

### D-37 The nights a zone rests after watering are a setting
- **Decided 2026-12-17 by the owner:** "yes, setting, default as today".
- **Today:** per zone, after a night on which a zone got at least its minimum dose, that zone is skipped the next night; no setting.
- **Chosen:** a setting, default 1, today's behaviour. One general number with an optional per-zone override, 0 = off, was decided by D-44. **Proposed:** the name `waits.rest_nights`. Pacing's "at most one every other night" follows it. F-207 still lets a zone cut short water the next night.
- **Rejected:**
  - keeping it fixed;
  - dropping it and leaving the rationing to the due marks and the budget.
- **Features:** F-005, F-064, F-200, F-207.

### D-38 Both counting modes stay, B by default, with a notification and a top-up when the month's money is gone
- **Changed by D-56:** the top-up is dropped; Force full (F-233) waters past the budget instead, and the notification opens it.
- **Decided 2026-12-17 by the owner,** after the hot-month check: "Leave A and B as configurable. B default, with a notification when budget is gone and a override function for it for the month. Override gives extra budget in mode A (I think it's like the best option, or override with mode selected?)"; then, to the advice not to fix the top-up to A: "yes, mode chosen at override, preselected B".
- **Chosen:**
  - "Watering nights left" is a setting, `budget.nights_mode`: `expected` (B, default) or `calendar` (A). Renamed `budget.spread` by D-39, which adds `pacing`.
  - A notification when the month's money is gone (F-230).
  - A top-up for the rest of the month, one-off, with the counting mode chosen when it is given, B preselected (F-231).
- **The evidence** (an offline replay, F-200): B gives proper waterings and a lower average dryness, but in a hot month it spends the month's money early and leaves a dry tail. A spreads thin, below the minimum dose.
- **Rejected:**
  - only B, or only A;
  - a top-up always in mode A, so the extra lasts to the month's end: A's nights fall below the minimum dose.
- **Settles** Q-47; D-36 is no longer pending.
- **Features:** F-200, F-230, F-231, F-228, F-060.

### D-39 Making the month's money last is one selection: expected, calendar or pacing
- **Decided 2026-12-17 by the owner:** "But I told you, this is a selection by the user you pick either one or the other".
- **Chosen:** one setting, `budget.spread` (D-38's `budget.nights_mode`, renamed since it now holds more than a count of nights), with three options that never stack:
  - `expected` (B): the nightly limit, nights counted from the waterings expected; the default for new installs;
  - `calendar` (A): the nightly limit, nights counted from the calendar;
  - `pacing`: today's pacing (F-064, on the pool), with no budget-based nightly limit.
- **Why pacing is a third option, not A:** pacing decides how often (it raises the due mark, so proper waterings come further apart); A decides how much (a thin share every night). They behave differently.
- **On update (D-58, Q-87):** no special case: an updated install gets the default, `expected`.
- **The finding behind it:** an offline replay found that pacing and the nightly limit together brake twice, leaving money unspent and the turf drier.
- **Rejected:**
  - retiring pacing outright once the nightly limit exists;
  - keeping pacing and the nightly limit as two settings that can be on together.
- **Settles** Q-50.
- **Features:** F-064, F-200, F-231.

### D-40 The watering window's design accepted as proposed
- **Decided 2026-12-17 by the owner,** after the nine open questions were put to him in plain words: "yes, accept all nine".
- **Settles,** each with the proposed answer:
  - Q-17: More than one window a day? **no: one night a day keeps "watered last night", the daily limits and the plan simple**
  - Q-18: Should "watered last night" and the day's minimum dose count by watering day (from one window start to the next) instead of calendar date? **yes**
  - Q-19: When Home Assistant starts inside a window whose night never began, begin it then? (F-220's minute-driven start does it at no extra cost.) **yes**
  - Q-20: Rename what says "night" (entity names "Last night", "Tonight", "Skip … tonight"; "Plan for tonight")? **keep ids and names; reword only `stop.no_time` to "no time left in the window"**
  - Q-22: Window edge limits: offer `earliest` on the start and `latest` on the end? **yes: the migration needs `latest`, and they keep sun-based edges sensible at high latitudes**
  - Q-23: No sunrise or sunset that day: use the edge's limit alone, and with no limit skip the night with "no sunrise or sunset today" and an alert? **yes**
  - Q-24: A "daily limit reached" sensor during a window across the controller's midnight: stop the night (today), or wait for the controller's reset? **stop, as today; revisit with F-219** (F-219 since dropped, D-60)
  - Q-25: Options flow: refuse a window that is empty all year or runs into the next night, and only report days that are empty or too short? **yes**
  - Q-26: Add the two window timestamp sensors (start, end)? **yes**
- **Status:** F-220 is decided, not built.
- **Features:** F-220, F-005, F-050, F-056, F-219.

### D-41 Soil probes: one setting, probe trust, default 80%
- **Decided 2026-12-17 by the owner,** after a plain explanation instead of the thirteen detail questions: "I think you should trust the sensors 80% and 20% the rain things. But will this be configurable? Looks cumbersome", then: "yes, one setting, probe trust 80%".
- **Chosen:**
  - dryness used = trust × the probes + (1 − trust) × the own balance, whenever usable probe readings exist;
  - one setting, `probes.trust`, 0–100 %, default 80; 0 = observe only, 100 = probes alone;
  - the rest built in: unusable probes ignored and the user told; the median of several probes; far apart for days tells the user and stops nothing;
  - each probe needs two reference points (soaked, dry), learned or typed; until then it is shown, not counted.
- **Proposed with it (F-221):** the blend is made where the dryness is read, and the balance keeps running on its own; blending into the balance each day would soon make it a copy of the probe.
- **Rejected:** the earlier design with modes, resets, nudges, confidence, a disagreement stop and learned `kc` and `rain_factor`: "cumbersome".
- **Settles, drops or keeps** the earlier questions:
  - Q-27: settled: the modes fold into the trust (`model` = trust 0 or no probes; `enhance` = trust above 0); `gate` stays as F-006's `wet_mark`.
  - Q-28: dropped: the balance is never reset by probes.
  - Q-29: dropped: no nudges; the trust replaces gain and daily limit.
  - Q-30: settled: yes, each probe's two reference points (soaked, dry) are learned automatically, or typed in.
  - Q-31: dropped: no `kc` or `rain_factor` learning for now.
  - Q-32: settled: the user is told; nothing stops.
  - Q-33: settled: the median; no separate leave-out rule.
  - Q-34: settled: built in (learning reads settled readings; no daily correction hour).
  - Q-35: settled: built in, 180 min and 24 h, as starting values.
  - Q-36: dropped: no `rain_factor`.
  - Q-38: settled: built in, warn, don't require.
  - Q-39: settled: trust 0 is the observe-only phase; no separate stage.
  - Q-37 stays open, reworded. **Since decided (D-60):** a probe input like any other.
- **Features:** F-221, F-006, F-008, F-066.

### D-42 Setup: the site, rain from a sensor or the forecast, the integration's own run limit, a short wait for the controller
- **Decided 2026-12-17 by the owner,** on seven setup questions: "2 Rain sensor or forecast. 3 automatic. 4 hmm."; the rest stand as proposed. On 3, after "automatic" was first read as learning the controller's limit: "3 no, you set it. But on our integration side. We don't know about a limit in the controller. It's just aux logic on the integration side." On 4: "yes, wait and resume but only like 15 minutes once".
- **Accepted as proposed:**
  - Q-40: `site` is an optional override, defaulting to Home Assistant's home location (F-222).
  - Q-44: the age limits (wind and gust 15 min, raining 60, rain rate 15, controller 15, soil 180), to be checked on real sensors (F-224).
  - Q-45: setup problems also as Home Assistant repair issues (F-224).
  - Q-46: a menu per group, YAML kept as an advanced step (F-226).
- **Q-41, changed: rain from a rain sensor or, with no gauge, the forecast.** One of the two is required; the Inputs step refuses when neither is set. A gauge is used when set; otherwise the weather entity's hourly forecast gives each hour's rain, kept in the integration's own record. The trace, the summary and the help text say which source is in use (F-223).
- **Q-42, changed: the run limit is the integration's own.** Runs are bounded by the block maximum (F-204), not by the controller. No controller-limit entity or number is required; `device_limit` stays optional, information only. Using it to warn when it is below the block maximum is proposed. A controller with its own limit is the owner's to set at or above ours. This removes the night that waits "controller limit unknown" and never waters (F-040).
- **Q-43, changed: wait, don't stop at once.** The controller unreachable, or "valve stuck" or "daily limit reached" unreadable, before a run: the night waits and resumes, up to 15 minutes, once a night; then (or on a second outage) it stops with an alert. During a run nothing can be done; when the controller is back, what happened is read and booked. "Valve stuck" or "daily limit reached" on: the night stops with an alert, as today. The 15 minutes are built in (F-050).
- **Changes D-31:** its requirement (the controller's limit at least the longest run plus a margin, checked by the options flow, a lower limit shortening passes at night) goes. What stays: the maximum is the integration's setting.
- **Settles** Q-57: never refuse, never shorten a run to the controller's limit. The warning when `device_limit` is lower is proposed. **Rewords** Q-58 (default 15 minutes, no longer "none") and Q-61 (no controller clause).
- **Proposed with it, not decided:** the block maximum's default of 15 minutes and how an update sets it (F-204, Q-58, Q-95); the forecast's details (F-223, Q-91–Q-94); a run the controller ends early (Q-96); an outage during a run (Q-97). **Since decided (D-60)** as proposed; Q-95 moot.
- **Features:** F-222, F-223, F-224, F-226, F-002, F-008, F-030, F-040, F-050, F-204.

### D-43 The block maximum counts watering time, not the gaps
- **Decided 2026-12-17 by the owner:** "yes, gaps don't count".
- **Chosen:** the block maximum measures watering minutes, the water drawn, not the time that passes. The short gaps between zones inside a block don't count toward it.
- **Why:** the maximum exists for the tank and the pump, and no water flows during a gap. Counting the gaps would shave the zones' runs and leave odd leftovers.
- **Rejected:** counting the gaps against the maximum.
- **For the gap's help text:** many pumps keep running for some seconds after a valve closes; a short gap keeps the pump running through a zone change, a longer one stops and restarts it.
- **Settles** Q-59.
- **Features:** F-204.

### D-44 Rest nights: one general number, with an optional per-zone override
- **Decided 2026-12-17 by the owner:** "yes, general number plus per-zone override".
- **Options he was given:** one number for all zones (the earlier proposal); a number per zone; a general number with an optional per-zone override (chosen).
- **Chosen:** a general number of rest nights, default 1 (today's behaviour), 0 = off; each zone may override it; a zone left empty follows the general number.
- **Why:** different plants want different rest (a lawn a night off, pots or a vegetable bed none, trees and shrubs several), while an install with a single lawn sets nothing.
- **Rejected:** one number for all zones; a required number per zone.
- **Extended by D-50:** the rule for which settings get a per-zone override.
- **Settles** Q-82.
- **Features:** F-005.

### D-45 A panel of its own, read-only first
- **Decided 2026-12-17 by the owner:** "yes, build the panel, read-only first", then, on the twelve details listed in plain words with the proposed answers, "yes, accept all twelve".
- **Chosen** (these points of F-232; the rest of that page stays proposed):
  - a sidebar panel shipped by the integration, with simple, advanced and debug views as tabs, the simple view first (Q-98, Q-101);
  - Configure's forms (F-226) stay, generated from the same field list as the panel's (Q-99);
  - the settings stay in the config entry, one source of truth for the panel and Configure (Q-100);
  - the simple view shows tonight, each zone, last night, the month, the tank and the alert, and offers mode, skip, pause, cut, tank full and top-up (Q-102; the top-up since dropped for force irrigate, D-56);
  - the advanced view shows tonight's plan with the new values before saving (Q-103);
  - every user sees the simple view with its buttons (a read-only user's are refused, in words, D-56); settings and debug need an administrator (Q-104);
  - the panel's script is built when the release zip is made, not committed; CI builds it on every change (Q-105). Two workflows make the zip (`publish.yml`, `prerelease.yml`) and both need the step; the CI build is a new workflow;
  - the panel's words come from Home Assistant's `config_panel` translations, with its own files as the fallback (Q-106; changed by D-57: from the integration's own message tables);
  - Lit, TypeScript and Rollup, with as few of Home Assistant's own components as possible (Q-107);
  - the order: the field list with F-226, then the read-only simple view and the debug view (roadmap row 4), the settings view once the settings stop moving (row 11) (Q-108);
  - the sidebar entry "Irrigation" ("Riego" in Spanish) with a sprinkler icon (Q-109);
  - frontend unit tests on recorded data, in both languages, at phone and desktop widths, and CI against the lowest and newest supported Home Assistant; no browser end-to-end tests for now (Q-110; changed by D-57: there are).
- **Why:** a page of its own can show what forms and cards can't (tonight with unsaved settings, each input's age, the trace as a tree); read-only first gives a clear page early while the settings still change.
- **Rejected:** no panel (forms and cards pasted from the manual); a shipped dashboard strategy; shipped cards; settings in a store of its own; an administrators-only panel; a committed build.
- **Settles** Q-98 to Q-110.
- **Features:** F-232, F-226.

### D-46 The top-up: a suggestion of 2 proper waterings, given from a panel view that shows where the money stands
- **Superseded by D-56:** the top-up is dropped for Force full (F-233); nothing of it was built.
- **Decided 2026-12-17 by the owner:** "2 proper watering as a suggestion. But show a panel view with current month, current yearly cost, max set, where we stand, and then the suggestion."
- **Options he was given** for the amount: nothing preset (the earlier proposal); a fixed amount set once; a share of the month's ceiling; the cost of N proper waterings, computed and shown (chosen, N = 2, as a suggestion).
- **Chosen:**
  - the amount is a suggestion, not a one-tap default: the cost of 2 proper waterings of every zone at the current tariff step, computed and shown; the amount stays editable;
  - a top-up is given from a top-up view in the panel (F-232), opened from the simple view and from the budget-gone notification; it shows this billing month's spending and ceiling, the year's spending and ceiling (see below), how much of each is used and what is left, the days left, then the suggestion with what it buys and what it does to the 12 months' room (which depends on Q-85), the amount, the counting mode (`expected` preselected) and Confirm or Cancel;
  - the notification's button opens that view rather than topping up blind.
- **"Yearly":** the owner said "current yearly cost". It is read here as the rolling last 12 months that the 12-month ceiling limits (F-060), the writer's choice to match that ceiling, not the owner's words; Q-115 asked him, and D-48 settled it.
- **Rejected:** no amount preset; a fixed amount; a share of the month's ceiling; a blind top-up from the notification as the default.
- **Proposed, not decided:** the number of waterings as a setting, `budget.top_up_waterings` (default 2); Q-112 (a direct button too); Q-113 (drop the top-up entities). Q-114 (who may top up) and Q-115 (which year) were settled by D-47 and D-48.
- **Settles** Q-84 and Q-86. Q-83 (when the notification fires) stays open (since decided, D-60: at most twice a month); Q-85 (how a top-up counts against the ceilings) was settled by D-49.
- **Features:** F-230, F-231, F-232.

### D-47 Who may act: the top-up and the mode for administrators, the rest for everyone
- **Revised by D-56:** the top-up is gone, and force irrigate, Force full's amount included, is for every user. The mode stays administrators-only.
- **Revised 2026-12-19 by the owner:** budget care, YOLO included, is for every user too ("leave open", asked when the panel showed it to every user). Only the mode is for administrators.
- **Decided 2026-12-17 by the owner:** "agree", to the proposal for Q-114.
- **Chosen:** the top-up and the mode change are for administrators only; skip, pause, cut and tank full are for every user; the panel hides what a user cannot do.
- **Why:** money and Live are the owner's; the other four only save water or report a fact. (Money since revised: budget care and force are for every user; only Live stays the owner's.)
- **How (the writer's design, not his words):** Home Assistant does not limit an integration's actions by user, so the integration checks: the top-up action and the mode select read the calling user from the call's context and refuse one who is not an administrator; a call with no user (an automation, or a script it starts) is allowed, since administrators write automations. Details in F-232.
- **Rejected:** no check (any user can top up and switch to Live); administrators only for every action.
- **Settles** Q-114.
- **Features:** F-232, F-231.

### D-48 "Yearly" is the last 12 months
- **Decided 2026-12-17 by the owner:** "last 12 months".
- **Chosen:** the top-up view's year is the rolling last 12 months, the total the 12-month ceiling limits (F-060), labelled "last 12 months".
- **Rejected:** the calendar year so far.
- **Settles** Q-115.
- **Features:** F-231, F-232.

### D-49 Top-ups are extra, kept apart from the normal budget
- **Carried over by D-56:** the top-up is gone; what forced waterings (F-233) cost past the month's money is the extra, built as `sensor.sprink_o_matic_extra_cost`.
- **Decided 2026-12-17 by the owner,** asked whether a top-up counts against the 12-month ceiling: "it doesn't, it goes into an 'extra' sensor".
- **Chosen:** what top-ups pay is tracked apart, in a sensor of its own; it never counts against the 12-month ceiling, this month or later. The writer's reading of "it goes into an 'extra' sensor", not his words: the month's cost and the 12-month total count normal spending only, so normal spending and extras are seen separately.
- **Rejected:** the earlier proposal (the 12-month ceiling lifted by the top-up this month, and what it paid counted as spent afterwards, shrinking the next 11 months' room).
- **Proposed, not decided** (F-231): the sensor's name and attributes (`sensor.sprink_o_matic_extra_cost`, this month and the last 12 months, given and spent); normal money pays first, then the top-up, so the top-up pays the higher tariff steps the extra water reaches; no margin taken off a top-up.
- **Settles** Q-85.
- **Features:** F-231, F-060, F-228, F-232.

### D-50 Which settings get a per-zone override
- **Decided 2026-12-17 by the owner:** he accepted the rule ("agree with all others"), and for the join threshold "yes, general only for now".
- **The rule, for this and future settings:** a setting gets an optional per-zone override when it is about that zone's plants or emitters; it stays one general value when it is about something shared (the tank, the pump, the money, the window). New settings follow it without asking each time.
- **Applied:**
  - per-zone override: rest nights (D-44), probe trust (F-221), the wind limits (F-035);
  - general only: the long wait after a block, the block maximum, the zone-change gap, the budget, `budget.spread`, the window;
  - the join threshold (F-203): general only for now, the weakest case for an override; revisited on request.
- **How (the writer's placement, proposed):** the overrides live under each zone in the panel's Advanced view, empty by default; empty follows the general value.
- **The order in the wind: decided 2026-12-23 by the owner** (proposed here at first). A zone that must wait for calm lets a later due zone that may run go first, one valve at a time as always.
  - **Its cost, accepted:** with a short tank or night, the drier zone can lose water to a less dry one. For example, with 600 L in the tank and no refill, both zones owed 500 L, and Lawn, the drier, held by the wind until 01:00: Verge gets 500 L and Lawn 100 L. Waiting for Lawn would give it 500 L and Verge 100 L.
  - *Rejected: keeping the order and waiting for the windy zone.* The calm zones would lose their time to one exposed zone, and on a night that stays windy no zone would get water.
- **Built** (in 2026.12.5): the wind limits per zone (F-035).
- **Rejected:** a per-zone value for every setting; general values only.
- **Settles** Q-111 and Q-68.
- **Features:** F-005, F-035, F-221, F-203, F-232.

### D-51 Notifications: events on the bus, a blueprint for messages, one optional plain safety message
- **Decided 2026-12-18 by the owner.** It replaces F-212's "messages go through the notifier to a person set in the options".
- **The question:** how Live tells the owner what happens. The trigger was that a person can't be notified directly in Home Assistant: a `person` has no notify action, and notifying by person goes through another integration.
- **Chosen:**
  1. **Events, always.** The integration announces what happens as events on Home Assistant's bus: one event type, with a `type` and data. The types are: night started; pass started (zone, minutes, its end instant); pass ended; night ended and why; alert on and off; back in Live after a restart. They carry the same facts as its sensors.
  2. **Rich and ongoing notifications are built outside, by automations.** This covers "live" notifications such as a running chronometer. The repository ships a blueprint that turns the events into messages, and the user picks the target: any notify action, so notifying by person through another integration works.
  3. **Built in, only one optional plain-text safety message,** sent to a notify action chosen in the options (the action, plus optional data). Nothing set means nothing is sent. It is shut outside Live.
- **The integration holds nothing specific to one phone platform.**
- **Options weighed and rejected:**
  - One plain `notify.*` service as the only path. It can't reach a person-based router, and it tempts platform-specific extras into the integration.
  - The chronometer notification built into the integration. That puts Android-only data in a public integration, and it duplicates what automations do.
- **Features:** F-212, F-055, F-230.

### D-52 What the safety message is sent for
- **Decided 2026-12-18 by the owner.** Exactly three things:
  - back in Live after a restart (once);
  - a night stopped for anything other than a normal end. Normal means it finished with nothing owed, or it ran out of time;
  - an alert turning on (once per alert per night).
- **Events only, no message:** a night starting, each pass, and a normal finish.
- **How (the writer's reading, proposed):** "out of time" covers `no_time`, `window_closed` (still owed when the window ended), and a night with no time at all (`window_empty`, `no_sun_times`). A night with no sun times also raises its alert, which sends the message once. Every other stop sends it, `cut` ("End tonight") and `another_valve` included. Leaving Live during a night cuts the night first, while still in Live: our valve is switched off and the stop ("the mode changed") is sent, as the manual's Events page says. A dry-run night's end never sends anything, even when the mode changed to Live (after the gate review).
- **Features:** F-212.

### D-53 Another valve opening in the gap between zones stops the night (Q-65)
- **Decided 2026-12-18 by the owner:** another valve opening during the gap between zones **stops** the night. The integration closes what it opened, opens nothing more, and says why.
- **Rejected:** waiting for that valve to close and then continuing. The integration would run alongside an unknown actor.
- **Settles** Q-65.
- **Features:** F-211, F-204.

### D-54 A valve that doesn't report closed: retry the close for 2 minutes, then stop (Q-66)
- **Decided 2026-12-18 by the owner:** when a valve is switched off and no close report comes, the close command is **retried for 2 minutes**. If there is still no report after 2 minutes, the night stops, opens nothing more, raises the alert, and the safety message says the valve did not report closed.
- **Interval (the writer's proposal, a constant):** every 30 seconds (`night.CLOSE_RETRY`), for 2 minutes (`night.CLOSE_RETRY_FOR`).
- **Rejected:** waiting 2 minutes without retrying.
- **Settles** Q-66, with the gap starting on the close report as built.
- **Features:** F-052, F-204.

### D-55 Force irrigate: two pairs of buttons (completed by D-56)
- **Decided 2026-12-18 by the owner, in part.** His request: "add a force irrigate button, that just triggers it now, and a force irrigate at night (usual schedule) with a calculated value that is shown based on (if we were to irrigate now or if we were to irrigate at current schedule)".
- **Chosen so far:**
  - **Two pairs of buttons,** each with "now" and "tonight (at the usual window)".
  - **Force:** skips rest nights, rain and wind. It keeps the "too little to bother" minimum (a zone under its minimum dose gets nothing), the tank, and every safety limit (faults, valve checks, the run maximum per block).
  - **Force full:** the same, but every zone short by any amount gets exactly what it is short, however little (the minimum is ignored).
  - **Not a fixed full dose:** it waters what the zone is short. He chose this reading explicitly; "reset to wet" (a fixed full dose regardless of the balance) was rejected.
  - **Money, for both:** it runs even when the month's budget is spent. Whatever is over budget is booked to the "extra" sensor, as a top-up is (D-49), so it doesn't count against the 12-month ceiling.
  - **A figure on each button:** for "now", as if watering now; for "tonight", as if watering at the scheduled window.
- **Since decided (D-56):** the figures (a sensor per button, not on the button), the dose cap, who may press, the top-up (folded into Force full), and the dry run.
- **Features:** F-233.

### D-56 Force irrigate: the figures, the cap, who presses, the top-up folded in, the dry run; built
- **Decided 2026-12-18 by the owner, one question at a time:**
  - **Figures and cap:** "the button doesn't show, there's a sensor that shows it for every button; in the frontend, we will have the buttons that take you to a subpage with all the data; agree with all".
  - **Who may press, and the top-up:** first "C" (Force for everyone, Force full for administrators), then, asked whether Force full and a top-up are the same: "C yes; and lets forget about admin only, its the same, all users".
  - **Dry run:** "A" (simulated only).
- **Chosen:**
  - **One sensor per button** carries its figures: litres, minutes, the cost split between the month's money and the extra past it, per zone in the attributes; "now" from now, "tonight" at the next window; kept current. The buttons show nothing themselves; the panel will open a page per button with all the data, and the press happens there.
  - **The cap stands, always:** at most the zone's maximum dose per night, on Force full too, the amount too.
  - **Every user may press everything**, Force full and its amount included. This revises D-47 for the top-up, which no longer exists; the mode stays administrators-only.
    - **Read-only users can't** (decided 2026-12-19 by the owner, "A"): "all users" means all who may control entities. Home Assistant's read-only users are refused force, its taking back and every other way to act, buttons and actions alike; reading the figures stays open to them. Before, the buttons refused them and the actions didn't. Rejected: truly everyone (B).
  - **The top-up (F-231) is dropped:** Force full replaces it. Its page keeps an optional "water this much instead" amount, under the same cap, booked as extra like any over-budget force. Where the owner disagrees with the reckoning (new grass, a dry patch, a wrong probe) the amount covers it.
  - **Dry run:** a press is simulated like a dry-run night: "would open…" in the logbook, nothing opens, nothing booked as money.
- **Rejected:**
  - figures printed on the buttons;
  - administrators only, for everything (A) or for Force full (C, first answer); everyone without a top-up (B);
  - keeping the top-up apart from force (the first proposal), and Force full replacing it without an amount;
  - in Dry run, really watering (B) or refusing the press (C).
- **Defaults the writer chose in building it** (not the owner's words; each is in the open notes for him, with the alternative):
  - **Mode Off:** the buttons are unavailable and the action refuses. Rejected: a press in Off simulated as a dry run; a press held until the mode changes.
  - **"Now" outside the window:** starts at once, at any hour, and runs to the end of its own work, at the latest until the next night's window opens (D-89 replaces that end: whatever the window does, for 6 hours at most); it belongs to the watering night it falls in. Rejected: "now" only inside the window (then the same as "tonight").
  - **"Now" while a night is under way:** refused with a message (the owner's since D-89). Rejected: adding the forced amounts to the night under way.
  - **"Now" with another valve on:** waits, as any night does (D-53 applies in Live). Rejected: refusing the press.
  - **What still holds a forced zone:** the pause, "skip tonight", rain totals unknown, a known flow, the tank, the pause and wait entities. Skipped: rest nights, the soil's wet mark, the rain forecast, measured rain, wind, the money and its pacing. Rejected: force also skipping the pause ("Paused" would no longer mean never); keeping the wet mark (it is a rain-like hold).
  - **The amount** is one figure for every zone and is the user's own: the dryness and rain totals unknown don't stop it. Rejected: an amount per zone (the panel can add one later).
  - **The night's cap counts what the zone already had that night,** so pressing twice never passes the maximum dose. Rejected: the cap per press.
  - **"Tonight"** is the next night not begun; a later press replaces an earlier one; `sprink_o_matic.cancel_force` takes it back (no fifth button: the panel's page offers it); it survives a restart and is spent when its night begins. Rejected: a second watering after the normal night (twice the water).
  - **A forced watering counts as a watering** for rest nights. Rejected: not counting it (the next night could water again at once).
  - **The figures** use the dryness, money and tank as they are now, calm, for "tonight" too, as the Tonight plan does. Rejected: the dryness expected at the window's start (a forecast the plan doesn't make either).
  - **Extra's price:** on top of the month's normal watering, so it pays the higher steps; the month's money pays first. Rejected: an averaged price.
  - **The sensors' state** is the litres. Rejected: the cost.
  - **"Tonight" holds only in the mode it was pressed in** (from the review: a Dry-run press became a real watering once the mode was switched to Live). Any mode change drops the mark, in both directions, with a logbook line and the event `force_cancelled`; a mark of another mode is never spent. Rejected: carrying the mark over (a simulation would water for real, or a real watering silently become paper); asking again at the window (no one to ask at 00:05).
  - **The night's cap counts paper water in Dry run only.** In Live only real water counts, since paper water from earlier that night in Dry run never reached the soil. Rejected: counting paper water in Live too (the zone would get less than its maximum for water it never had).
  - **Below the shortest pass** (`waits.run_min`), Force full's verdict is water but nothing runs, on the sensor too: the same rule as every night (F-032).
- **Settles** Q-112 and Q-113 (no top-up left to ask about).
- **Features:** F-233, F-231, F-060, F-230, F-232.

### D-57 The panel's pages: a short home, what asks first, one force page
- **Corrected by D-70 (2026-12-24):** last night, the money and the tank are tabs, not pages opened from buttons on the first page.
- **Corrected by D-71 (2026-12-24, the owner's):** "all others do" has a third exception. An explained choice applied by Save needs no second question: budget care doesn't ask, except for YOLO. A change of mode always asks.
- **Decided 2026-12-19 by the owner:**
  - **What asks "are you sure?":** "skip and pause dont need confirmation, all others do". Skip tonight and Pause (and what undoes them) act at once; every other press asks first, anything added later too. A force choice's own page, with its figures, is its question; the data marks such a press, so it is never drawn elsewhere.
  - **Force irrigate:** one "Force…" button on the first page, then one page with the four choices and their figures side by side, then the chosen one's page with the press (Force full's has "this much instead").
  - **The look:** Home Assistant's own: its cards, colours, theme and dark mode.
  - **The first page:** short: the alert, tonight, the zones, "Force…". Last night, the money and the tank are a page each, one tap away.
- **Rejected:** asking before every press, or never; the four force buttons on the first page; a style of its own; everything on one page.
- **Changes D-45 in two points:** the page's words come from the integration's message tables, so each sentence is written once (custom integrations can't use `config_panel`); and the panel gets end-to-end tests in a real browser, since everything must be testable.
- **Writer's defaults:** "all others" covers every change of mode and of budget care, not only to Live. The page follows each user's language. The page decides nothing: what a rule decides comes from `core/view.py`.
- **Features:** F-232, F-233.

### D-58 Design E's open details settled: the limit in litres, an absolute maximum, the minimum part, rounding, rest after a cut night, extreme and the advice
- **Decided 2026-12-19 by the owner,** one question at a time:
  - **The limit is in litres (Q-48):** "minutes doesn't matter per se, its just a reference point (and should be shown as the equivalent whenever we see liters and makes sense, just as FYI)". The even night, the catch-up room and tonight's limit are litres; minutes are shown beside them, at the zones' mean flow weighted by the weights. The catch-up setting stays in minutes, as the owner gave it (+ 20), and is turned into litres at that mean flow.
  - **No brakes (Q-49, Q-88):** "ignores nightly limit, but not month/year. That's the whole idea of it. YOLO is the only one with no limit at all", then "technically not 'at all', it depends on tank size, and we will have an absolute max anyway". No brakes has no calculated nightly limit and keeps the month's and the 12-month money limits. YOLO drops the money limits; the tank, the absolute maximum and the controller's limits still bind. Both stay care levels and override `budget.spread`.
  - **An absolute maximum, mandatory (revises D-28's empty contingency ceiling):** "the absolute max is not optional, it prevents logical bugs on the code, so mandatory (at least the max total); comes with a default value, shows warnings when it doesn't make sense", then "the warnings can be dismissed (and remember they are dismissed); then we will show an error if we ever reach them (and that can be dismissed obviously)".
    - A total per watering night, in litres, always set; and per zone per night, optional, empty by default. Whichever binds first wins.
    - **The default (writer's, accepted):** filled in once at setup (D-59: no update case), as every zone's maximum dose × its area, summed, × 1.2. It is stored as a number and never recalculated.
    - **Warnings (writer's, accepted),** in the form and as a repair: under the sum of the zones' minimum doses; under the largest zone's minimum dose; more than the window can deliver. Each can be dismissed, and a dismissed one stays dismissed.
    - **A night that reaches the absolute maximum** shows an error (a repair and an alert), which can be dismissed: reaching it suggests a bug or a wrong setting.
  - **Minimum part (Q-51):** "dose is better, but we can do it if all are below it", and, between the two readings offered, the first. A zone whose part is under its minimum dose drops out, one zone at a time, and the level is found again. **Unless every zone's part is under its minimum dose:** then they all water, each part at least one minimum pass; a part under one minimum pass is dropped.
  - **Rounding:** as proposed in F-201. Minutes freed by rounding down go one at a time to the zone with the highest weighted remaining dryness, within the limit, the money and each zone's need.
  - **Next night after a cut night (Q-7, F-207):** "this is a very interesting problem, run some simulations", then, on the results, "skip rest". A zone whose watering was cut short (it got less than its need) does not rest the next night. A toy replay of the decided rules (two zones of different flows, 300 random months per weather and budget) found it helps only in hot months on a tight budget, mostly the slower zone, at about one back-to-back watering a month with one rest night; more with two rest nights; no change in typical or wet months or with money to spare. The minimum dose still applies, so the back-to-back waterings are never thin.
  - **Extreme without shares (Q-53):** "A, and suggest the user either a force mode, or changing the priority, or exta budget (force mode)". Extreme keeps only its rain-figures role (F-008). When it turns on, the integration suggests Force full (money past the budget, F-233) or a higher weight for the watched zone.
  - **The advice (Q-13):** kept and rewritten for weights, and "that suggestion should be able to be dismissed". **The rule (writer's, accepted):** after a short night, a zone is uneven when its dryness × weight is more than 25% above the other zones'; when that happens on at least 6 of the last 10 short nights, a notice suggests a higher weight for that zone: the weight that would have evened those nights, rounded to 0.5. Full nights don't count. A weight the owner chose is never uneven by this test. Dismissed, it stays quiet until the zone or the suggested weight changes. The numbers are in the code, not settings.
  - **Evaporation ahead (Q-79, Q-80):** as proposed. An ET0 forecast entity when set; otherwise Hargreaves from the daily forecast's highest and lowest temperature, scaled by the station's own ET0 over the last 30 days. All the days the forecast gives, at most 7, then the month's normals.
  - **On update (Q-87):** "do not build a special case for this". An updated install gets the default, `expected`, like any setting not set.
- **Settles** Q-7, Q-13, Q-48, Q-49, Q-51, Q-53, Q-79, Q-80, Q-87 and Q-88.
- **Features:** F-200, F-201, F-206, F-207, F-064, F-065, F-066, F-067, F-215.

### D-59 Design E needs no migration: existing installations don't matter
- **Decided 2026-12-20 by the owner:** "existing installations dont matter at all, no special handling needed, just ignore (we can delete all from our installation, no problem)".
- **So:** no migration or compatibility code for design E. Stored settings with `share` or `share_extreme` are refused like any unknown key; no special case on update; old settings may simply fail to load.
- **Writer's note:** the absolute maximum per night is still filled in with its default when it is missing, at the integration's start: that is how a new entry gets it, not an update case.
- **Changes** F-202's proposed migration (dropping the old keys on load), which was built and is removed again before release.
- **Features:** F-202, F-200.

### D-60 The last open questions settled: the supply, zone keys, budget versus need, a summary notification, soil type
- **Decided 2026-12-20 by the owner, one question at a time:**
  - The owner's standing rule that existing installations need no special handling is D-59 (recorded with design E's build); it makes Q-95 moot.
  - **Water supply (F-227):** "this should be a setting yes, and in my case the tank is filled from mains, but the thing is that the pump is faster than mains, more flow; existing installs dont matter, but default to unlimited", then "the tank can have: a level sensor; a flow sensor from other place that tells us when its filling (and speed), and we know its full when no flow; or a hardcoded sensor of estimated flow and we calculate".
    - `supply.type`: `tank` or `unlimited`, **default `unlimited`**, with no "must choose" for a new entry (Q-54, replacing the proposal). No migration (D-59).
    - **A tank requires at least one of:** a level sensor (`tank.level_entity`), in litres or in % (% uses `capacity_l`); a fill flow sensor (`tank.fill_entity`): whether it is filling and how fast, and **full when the flow stops**; a fixed estimated fill rate (`fill_lpm`), calculated as today.
    - **Writer's defaults (accepted):** when several are set, the level sensor wins, then the flow sensor, then the fixed rate, each falling back to the next when the better one is stale *(changed in 2026.12.5: with a sensor set, the fixed rate only once it failed, F-071)*. "Flow stopped = full" counts only after a refill was flowing and then stopped while the sensor stayed available; a mains cut that drops the sensor to unavailable falls back to calculating.
    - **A stale level sensor (Q-55):** unavailable, or no report for 6 hours. And a freeze test: when a zone ran 10 minutes and the level didn't move, the sensor is not trusted for the rest of that night. *(Changed in 2026.12.5: until it reports something else, and only once its next report is due, F-227.)*
    - **The fill flow sensor (Q-56):** reuses F-073's refill code, built with the meters (F-214).
  - **Zone keys (F-225):** "B" (a key change is refused in the YAML editor too; renaming a zone is removing it and adding it again), and "lets call the internal key by zone number or something like that, then the key needs a zone name". Keys are internal and automatic, by number (`zone_1`, `zone_2`, …), never shown or edited, and every zone requires a name. No migration: existing installs aren't handled (D-59).
  - **Budget versus need (F-228):**
    - **Need (Q-69):** "A, we should reuse logic". The integration's own rules with money switched off (care YOLO), through the simulator's engine.
    - **Good (Q-70):** "80% of the water the grass NEEDS, ends up meaning money". 80% of the need's volume, priced through the tariff. No days-within-the-mark figure.
    - **Horizons (Q-71):** "month so far + projected month and normal year". The last 12 months are dropped. **Writer's default:** the month projected is the headline.
    - **When (Q-72):** "B plus a recalculation during the day everyday", then "not midnight, i would say midday". After each night ends, after a settings change, and once a day at midday; not at midnight.
    - **What the full budget counts (Q-73):** "A, with a warning say that the window is too short or the tank fill is too slow, or something like that, to do 100% coverage". Only water that can be delivered, plus a warning naming what, other than money, keeps full coverage out of reach: the window, the tank's fill, or the integration's own absolute maximum (D-58). The controller's limits are not counted (Q-11). **Writer's default:** it can be dismissed like the other warnings (a repair that stays dismissed).
    - **Care (Q-74):** "A". Normal care only.
    - **Where (Q-75):** "A, notification would be nice, a month end or half month+end of month notification resumee of what happened would be amazing, this one configurable". The statement in the panel and the summary sensor, plus one logbook line a month. The notification is a feature of its own, F-234 (built in 2026.12.5).
  - **A summary of what happened (F-234, new):** a notification, configurable: off, at the month's end, or mid-month and at the month's end. It gives the waterings, the money spent against the budget, the coverage and anything unusual (nights stopped, alerts). **Writer's defaults:** on, at the month's end; an event on the bus, sent through the shipped blueprint (F-212, D-51), like F-230.
  - **Daily limits in the dry run (F-219): dropped.** "controller limits are out of our scope, and should really follow our decisions, not the other way round". The integration's own absolute maximum (D-58) applies on paper and in Live alike. This settles Q-11: the controller's limits are neither read nor mirrored.
  - **The simulator (F-217):** "for now A, eventually we will review but that's future work". S-1 to S-8 are accepted as built. Reviewing those assumptions is future work.
  - **The dry run's memory (Q-9):** "B, its basically a one night simulator ish". The dry run keeps no memory between nights, so on paper a zone may "water" night after night. Questions over several nights are the simulator's.
  - **Overspray (Q-10):** "i believe it overcomplicates the math, so remove". `overspray_to` and `overspray_pct` (F-023) are removed, in line with D-17.
  - **Another integration's water balance (Q-37):** "A, for us it should be the same, we pick a sensor, that's it". It is one more probe input, picked like any sensor and weighed by the same trust. **Writer's default:** read as mm dry (positive = dry), with a "negative means dry" checkbox for balance-style sensors. Built in 2026.12.4; the build's defaults are in F-221.
  - **The block maximum's default (Q-58):** 15 minutes, kept. The owner asked: "what does the literature say? should we include suggested times based on soil type? (just a text description)". So the setting's help text and the manual get a table of typical maximum run times before a soak, by soil and sprinkler type, on flat ground. Shorter on slopes. The soak between: 30–60 minutes, at least 60 on clay. Sources: [a sprinkler maker's cycle-and-soak guide](https://support.rachio.com/en_us/cycle-and-soak-features-for-rachio-irrigation-devices-r1_FwL1Kw.md), [a university extension service's runoff leaflet (PDF)](https://www.heathtx.com/wp-content/uploads/2023/04/preventing-runoff-with-cycle-and-soak-irrigation.pdf), [a city's cycle-and-soak page](https://www.friscotexas.gov/1157/Cycle-and-Soak), [a city's watering guide](https://bozeman.net/home/showpublisheddocument/6901/638584474561200000).

    | Soil | Spray heads | Rotors |
    |---|---|---|
    | Clay | 6–8 min | about 13 min |
    | Clay loam | about 12 min | about 19 min |
    | Loam | about 15 min | about 27 min |
    | Sandy loam | about 18 min | about 33 min |
    | Sand | about 26 min | about 60 min |

    **Corrected 2026-12-23:** the table the owner accepted had 20 minutes for rotors on clay loam and 25 on loam. No source that could be read gives those; the maker's guide gives 19 and 27. The figures hold for about 38 mm/h (spray heads) and 25 mm/h (rotors), which the table didn't say. Which source gives which figure, and where they differ: F-235.

  - **Soil type and sprinkler type (F-235, new):** "should we have a soil type selector for the entire integration, so we can give better suggestions??? only for suggestions, not because it might do anything differently", then "yes". Soil type: one general value with an optional per-zone override (D-50's rule): clay, clay loam, loam, sandy loam or sand. Sprinkler type, per zone: spray or rotor. Both optional, unset by default; unset shows the whole table. They feed help-text suggestions only (the block maximum, the soak wait, later the doses) and never change what the integration does.
  - **The controller's own delay between zones (Q-67):** "A, we show an error if something doesn't work as expected". Only explained in the gap's help text, never read. An error shows when something doesn't work as expected, as Live already does for a valve that doesn't open (F-051).
  - **A guard against spending the month early (Q-81):** "A". No automatic guard.
  - **Budget gone (Q-83):** "allow twice a month". F-230 fires as proposed (the cheapest proper watering unpaid or the ceiling reached; a zone due or going to be; not in the month's last 2 nights), but at most twice per billing month. **Writer's default:** the second only after money was added since the first (for example by Force full).
  - **Rain figures missing, with probes (Q-90):** "A, but its not a 100% question, what if we are at 80% trust?", then "2". With usable probes, missing rain figures (F-008) never block automatic watering, at any trust above 0. The missed hours count as no rain in the balance's part, so the error is at most (1 − trust) × the rain missed. The trace says when this applies. Built in 2026.12.4. **Decided 2026-12-22 by the owner ("B"):** any kind of probe lifts the block, another integration's water balance too. Rejected: moisture probes only. He was told the risk: a balance on the same gauge misses the same rain, so the bound above doesn't hold for it (70 mm watered in 14 simulated rainy days). **Decided the same day by the owner:** while rain is really unknown, the probes alone, without our balance, must also say the zone is due; with a rain figure, the trust does its job as before. Rejected: no extra condition at any trust above 0. Details in F-221.
  - **Accepted as suggested, in one go (23):** Q-52, Q-60–Q-64, Q-76–Q-78, Q-91–Q-94, Q-96, Q-97 and Q-116–Q-123, each settled as its suggested answer. All were built so but two: Q-76 (measured rain makes the night wait without a flag; `rain.MEASURED_ALONE_WAITS` was still off) and Q-96 (a run the controller ends early is booked, alerted and the block goes on). The writer had presented all 23 as built; the two were then put to the owner again on their own: Q-76 "A" (measured rain alone makes the night wait when no raining flag is set; the help text says to set a flag or move a gauge that sits in a sprinkler's spray) and Q-96 "agree, book it and show error" (the minutes it was open are booked, an error shows, and the next zone follows after the gap). Both were then decided, not built; both came with 2026.12.3 (changelog).
- **Rejected:** a supply type that must be chosen; asking whether a renamed key is the same zone; reading or mirroring the controller's limits; a dry run with its own memory; the last 12 months and the days within the mark in budget versus need; a recompute at midnight; an automatic guard against spending early.
- **Settles** Q-9, Q-10, Q-11, Q-37, Q-52, Q-54, Q-55, Q-56, Q-58, Q-60–Q-64, Q-67, Q-69–Q-78, Q-81, Q-83, Q-90–Q-94, Q-96, Q-97 and Q-116–Q-123; Q-95 as moot (D-59). No question is left open.
- **Features:** F-227, F-225, F-228, F-234, F-219, F-217, F-005, F-081, F-023, F-221, F-204, F-235, F-230, F-200, F-201, F-008, F-036, F-050, F-220, F-223.

### D-61 The coverage warning: a settings check now, the nightly warning with F-228
- **Decided 2026-12-21 by the owner,** on Q-73's warning (D-60) as a gap left in F-227's build: "both, settings check now and nightly warning later".
- **Now, with F-227:** when the supply (the tank form) or the window is saved, the coverage of an average day of the hottest month is worked out once: the zones' need against the window alone (an unlimited supply), or against the window and the tank's capacity plus its fill over the window. Below 100%, the form warns and names the cause: the window is too short, or the tank fills too slowly.
- **Later, in row 13 with F-228:** the nightly warning about real nights (Q-73), as decided in D-60.
- **Writer's defaults (built 2026-12-21, in 2026.12.4), each open to the owner:**
  - the hottest month is the one with the highest normal ET0 (`budget.et0_normal`); the night checked is its 15th, its window resolved as any night's;
  - the need is each zone's crop factor × that month's normal ET0 × its area (the planner's "the month's normal ET x kc"), no rain;
  - the window: the zones run one after another at their flow estimates, in blocks of `waits.block_max_min`; between two blocks comes the pause, max(`soak_min`, `soak_factor` × the block), none after the last, and the last pass ends 2 minutes before the window;
  - the tank: full at the window's start, above its reserve, plus `fill_lpm` over the window, less the house's draw; a tank counted by sensors alone (no fixed rate) isn't checked, as its fill rate isn't known to the form;
  - zones without a flow estimate are left out, and named; with none, nothing is checked;
  - a warning, not a refusal: said once, the same settings sent again are kept (as the site far from home); a save that leaves the warning as the stored settings had it says nothing again (a form saved untouched, say; in the YAML route too); for a new entry, and the YAML route, it is said at the inputs step, where the whole settings are known;
  - the text was English, like the forms' other messages; since the settings view (F-232, D-68, 2026.12.5) it is in Home Assistant's language, English or Spanish.
- **Features:** F-227, F-228.

### D-62 Dismissed warnings: dismissed for good, one list with Restore, a weekly reminder
- **Decided 2026-12-21 by the owner,** one question at a time, after D-58's dismissable warnings and F-067's rewrite (gap 3 of row 10), then three follow-ups.
- **F-067 judges every weight:** the line "A weight chosen by the owner is never uneven by this test" is dropped: "we always warn, its just that once dismissed then thats it".
- **Dismissed for good, the entry kept up to date:** a dismissed warning stays dismissed, even when its suggestion changes later; its entry in the dismissed list takes the new figures (for example "try weight 50", then "try weight 65"), with no new notice: "dismissed for good, but the dismissed notification warning gets updated". It replaces F-067's "stays quiet until the zone or the suggested weight changes".
- **One dismissed list, in the panel, with Restore:** "we could store dismissed warnings in a panel as well, just in case", then "A" for all of them: the absolute maximum's warnings and its error (D-58), the dry-spell suggestion (F-066), the money-gone notice (F-230), the settings' coverage check (D-61) and F-067.
- **F-067 is a dismissable repair,** as the dry-spell suggestion. Home Assistant's Ignore counts as dismissing it, and moves it to the list. The warnings not dismissed show on the panel's main page.
- **The weekly reminder:** "a weekly check for notifications in the panel ... and if theres any, notify all phones with a link to the panel": when any warning is not dismissed, one notification with a link to the panel, through the existing notify action (D-51: `notify_action` and `notify_data`, as the safety message).
- **What "for good" covers (follow-up 1, "A"):** per kind and zone. A new occurrence (a new dry spell, a new value, a new suggested weight) only updates the list entry. The exception is the error "a night reached the absolute maximum", which is about its night: each new night asks again.
- **The money-gone notice (follow-up 2, "A"):** it also stands as a repair while the month's money is gone; dismissing it moves it to the list. The phone notifications stay governed by `budget.notify_gone` alone (at most twice a month, F-230).
- **The coverage check (follow-up 3, "A but already dismissed once you accept"):** it is also a repair while the saved settings fall short. Saving the form past its warning accepts it: the entry goes straight to the dismissed list, never an active repair. As in follow-up 1, it stays dismissed after later setting changes, its entry taking the new figure (since 2026-12-22, until coverage falls 10 points, below). It goes when the settings reach 100%. If it falls short with no form saved (the normals or the sun moving), it is an active repair, unless that kind is dismissed already.
- **When a dismissed coverage warning comes back (decided 2026-12-22 by the owner; in 2026.12.4):** "B BUT only comes back if we go down by 10", then "if dismissed at 70, then lowers to 60, it comes back... but if lowers to 65, not". Dismissing it remembers the coverage at that moment; 10 percentage points or more below that, the entry leaves the list and the warning is back with the new figure, and dismissing it again remembers that one. At 100% the entry leaves the list too, and a later shortfall is a new warning. Rejected: keeping the entry at 100%, marked "doesn't hold now" (it would stay silent for good if coverage fell again); warning again at any fall; after 100%, staying quiet until 90%. The 10 is a constant (`coverage.BACK_PCT`), not a setting.
  - **Writer's defaults, open to the owner:** a rise while dismissed doesn't move the remembered figure: the 10 points count from what was accepted; exactly 10 points lower is back; an entry dismissed before this rule takes the coverage of the first check as its figure; a form saved past its warning remembers the coverage it saved; coverage that can't be worked out changes nothing.
  - **Writer's default, open to the owner (2026-12-22):** coverage is shown rounded down to a whole percent, and the rule uses that same figure: 99.6% shows 99% and is short, and a fall shown as 70% to 60% is back. Rejected: rounding to the nearest, with the rule on the exact figure (99.6% read "100%" while the warning stood, and 69.6% to 60.4% read as 10 points without coming back).
- **A new entry short of coverage is warned from day one (decided 2026-12-22 by the owner, "B"; in 2026.12.4):** the repair is up from its first check, though its inputs step said so too. Rejected: starting quiet, creating the entry counting as accepting the warning (the writer's default until then). An entry made before keeps its dismissed list as it is.
- **The reminder's day is Wednesday (decided 2026-12-22 by the owner; in 2026.12.4):** "why not mid week?". Rejected: Monday (the writer's default until then), since a week's first morning is a bad moment for a reminder. No time was named, so 09:00 stays (writer's default).
- **Writer's defaults (built 2026-12-21, in 2026.12.4), each open to the owner:**
  - the reminder at 09:00 local (its day is the owner's, above), with the day and the time as settings (`notices.weekly_day`, `notices.weekly_at`, in the Budget form beside `budget.notify_gone`); each week's slot is used up whether or not anything is up: a week with nothing up sends nothing, and a warning raised later that week waits for the next slot; it starts counting at the first minute after an install or this update, so nothing goes out at once; sent in every mode but Off (the safety message's Live-only gate is for night messages); the link is Home Assistant's external URL when it has one, else the panel's path;
  - F-067's figures: a zone counts as uneven only on a night it dropped out of the split (its part under its minimum dose), the only case a higher weight would have helped; one given its whole dose with dryness to spare, or held by its own maximum, doesn't; "more than 25% above the other zones'" compares its dryness left × weight with the mean of the others' that night; a night where the others were all watered in full doubles that night's weight; the suggestion is the median, over the uneven nights, of that night's weight × its ratio, rounded up to 0.5; it holds while the weight now is under it, so taking it ends it though the old nights stay among the last 10; the last 10 short nights are those kept (`NIGHTS_KEPT` 30), each with a pass;
  - an entry whose warning no longer holds stays on the list, marked "doesn't hold now" (the coverage entry leaves it at 100%, above); the list keeps the last 5 nights that reached the absolute maximum;
  - the panel shows the warnings to every user, Dismiss and the list to administrators (as Home Assistant's repairs); dismissing from the panel counts as Ignore;
  - the money-gone repair stands from a window's start that finds the money gone (not in Off or YOLO) until one finds it isn't, or the billing month turns; a forced night leaves it as it was; it shows the month's spending and cap;
  - the coverage repair's tank figure is "—" when the tank isn't checked (a tank counted by sensors alone, D-61);
  - repairs dismissed before this release (their ids held the value or the spell) aren't carried over: each asks once more (D-59, no update case).
- **Features:** F-066, F-067, F-200 (the absolute maximum), F-227 (D-61), F-230, F-232.

### D-63 Water meters: totals or flows, a run's use, outliers, a silent meter, the house's month
- **Decided 2026-12-21 by the owner,** for F-214 and F-073 (row 10):
  - **The kind of sensor:** a meter is a running total (litres or m³), a flow (added up over the run), or both. A flow also tells when a tank is full (it falls to 0), through the same code as F-227's fill flow sensor.
  - **A zone's use in a run:** its own meter when it has one, else the supply meter's difference over the run (zones run one at a time).
  - **Outliers:** each zone keeps its last 20 measured runs as L/min, and its normal rate is their median. A run more than about 3 scaled median absolute deviations (MAD) from it is an outlier; nothing is judged before 5 runs. An outlier is credited to the zone as its normal rate × the run's minutes, the difference is ignored and not shown, and the learned rate skips it. The money always counts what the meter really measured.
  - **A flow that changed:** 3 outliers among a zone's last 5 measured runs raise a dismissable repair, and learning restarts.
  - **The house's month:** with a supply meter, the house = max(the meter − irrigation, the expected house use), the rule `budget.money` already had.
  - **A silent meter** (unavailable, or not moving while the zone runs): the run counts the learned rate × its minutes, marked estimated; 3 in a row raise a dismissable repair. Watering never stops for a meter.
  - Both repairs are dismissed for good like the others (D-62). How the meters are picked in the forms was left to the writer.
- **Weighed and rejected:**

| Option | Why not |
|---|---|
| Totals only, or flows only | Meters come as either; a flow also says when the tank is full. |
| Only a zone's own meter counts | Most gardens have one meter for everything, and zones run one at a time. |
| The plain difference, with no outlier test | One tap opened in the house during a run would count as watering, and teach a wrong flow. |
| A check on the flow's samples inside a run | More complex, for what the test between runs already catches. |
| Showing an outlier's extra as "other use" | One more figure nobody acts on; the money has it anyway. |
| Warning on the first silent run | One missed report is common, and the run is covered by the learned rate. |
| Skipping a zone whose meter is silent | The garden would go dry for a sensor's fault. |

- **Decided 2026-12-22 by the owner:** a meter is believed only within 1.5 times the zone's estimate (`meter_factor`). Rejected: no bound, as a wrong meter could then overwater.
- **Decided 2026-12-22 by the owner:** a zone with a meter needs an estimate to be watered. First he chose to let it water without one, under a ceiling of time; then he went back, because the estimate is what the water use is worked out from without a meter, and the only check on a meter. Rejected: a fixed ceiling of 2 hours; a maximum of minutes a night that such a zone must be given; an optional one. No working zone is lost: up to 2026.12.3 a zone with a meter was never watered, and the estimate was refused beside one.
- **Decided 2026-12-22 by the owner:** while a meter reads under its bound, the money counts the larger of the metered and the estimate-based litres. It is an exception to "the money always counts what the meter measured", for that case only. Rejected: always billing the meter's figure, which lets a meter that reads low leave the budget nearly untouched.
- **Decided 2026-12-22 by the owner:** when a wrong estimate, or the house's assumed use, leaves the tank's count stuck at its reserve, the watering stays held until someone acts; a repair says so and how to get out. A meter that stops rising after a watering means that the tank is full, unless the supply is gone, and the count can't tell the two apart. Rejected: counting the tank full on the fourth night without a refill, because a tank that is really empty would then run the pump dry.
- **After the review (2026-12-22), writer's defaults:** readings no pipe or zone could deliver are refused; a supply meter's small refills are the house's use, for 3 nights in a row at most; a forced night's extra isn't the house's water. The rules and what was rejected are in F-214.
- **Changes D-12:** an estimate is no longer refused where a meter covers the zone. A zone with no flow never waters, so a metered zone without one could never learn its flow: the estimate is what it starts from, and it is required (below).
- **Writer's defaults, each open to the owner:** listed under [F-214](features/planned-night.md#f-214-meters).
- **Status:** Shipped 2026.12.4.
- **Features:** F-214, F-073, F-021, F-022, F-060, F-227.

### D-64 The coverage statement names the limit that cuts it
- **Decided 2026-12-22 by the owner,** on whether a month held by the yearly ceiling should say "By design": "you should explain more, in a hint or something, telling what limit we are hitting".
- **The rule:** beside the coverage, a hint names what cuts it most: the month's budget, the yearly ceiling, the budget care, the nights already lost (a late start), nights that gave less water than worked out, the window, the tank, the absolute maximum, or missing data. For a limit that is the owner's own setting it says so, and where to change it. The panel and the sensors carry its key and its text.
- **One function decides it** (`need.limits`), for the statement, the nightly warning and its repair, so they can't disagree.
- **Rejected:** a bare "By design" (it doesn't say which of the two budgets, or that it is neither); the plain sentence "this month is on course to cover about 45%" (it leaves the reader to guess).
- **Defaults, open to the owner:** the limits are ranked by the litres that lifting each one alone would give back, not by the litres each takes; and a month switched from Live to Dry run keeps its real nights up to the switch. Both, and what they replace, are in [F-228](features/planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost).
- **Status:** Shipped 2026.12.5.
- **Features:** F-228, F-060, F-064.

### D-65 One coverage warning for one cause
- **Decided 2026-12-22 by the owner ("A"):** when the settings' coverage warning and the nightly one (D-61) are both due for the same cause, the window or the tank, only the settings' one shows. The nightly one stays quiet while it stands.
- **Rejected:** showing both (two repairs for one thing to fix).
- **Writer's default, open to the owner:** a settings' warning that was dismissed keeps the nightly one quiet for its cause too, since the owner already said they know, until the settings reach full coverage for that cause; when coverage falls 10 points it is the settings' one that comes back (D-62). A nightly warning for another cause still shows.
- **Status:** Shipped 2026.12.5.
- **Features:** F-228, F-227.

### D-66 What someone else waters: watering done, not ours to pay for
- **Decided 2026-12-22 by the owner,** for F-213, in two steps: "Outside doesn't count. Be explicit about it", then "it doesn't count for budget, but it counts as watering done. If we were due but with the manual irrigation now we are fine, then we are fine."
  - It lowers the zone's dryness and what tonight still owes it, and can be the zone's watering of the night.
  - It counts towards neither the nightly limit (`night.max_l` included), nor the month's or the 12 months' cost, nor extra, and it doesn't make the money gone. At any hour: up to 2026.12.4 its cost counted as irrigation's.
  - In budget versus need (F-228) it lowers the need, and is no part of what the budget covers: a month they watered whole is short of nothing, and names no budget.
  - It is said wherever the limit, the money or such a run is shown.
- **Ours stays ours (the writer's, from the review):** since only our own water is paid, a run on a valve we opened must not pass for theirs. It goes by the valve's entity, and an open whose valve never reported on stays outstanding for the controller's run limit plus 15 minutes (F-213). A valve of ours that reads off for less than a minute hasn't closed: it stays ours, and is closed by us when no pass runs on it (F-210).
- **How the bill sees it (the writer's reading of "not for the budget"):** as the house's use. The utility bills it, so our own litres are priced on top of it.
- **Weighed and rejected:**

| Option | Why not |
|---|---|
| All of theirs counts towards the night's limit, and the last zones in the order get less (as first built; the writer's default, which the review also favoured) | A neighbour's hose, or a program left on, would leave a due zone dry. The limit guards against our own mistakes, and shares out our own money (the owner). |
| Theirs counts only on zones due tonight | The same, for fewer nights, and harder to explain. |
| Out of the limit, but in the month's cost | The owner doesn't pay irrigation's budget for water it didn't give. |
| Not counted at all, dryness included | The zone would be watered twice. |
| Out of the tariff too, our litres priced as if theirs hadn't run | The bill would show more than the integration says: past a block's edge ours really costs the dearer price. |

- **Status:** Shipped 2026.12.5.
- **Features:** F-213, F-024, F-060, F-228.

### D-67 The oldest Home Assistant supported: 2026.11.0

*Decided 2026-12-23. Shipped 2026.12.5.*

- **The rule:** the promise starts at a version whose own dependencies are patched as far as fixes exist, and that the suite can still run on. Home Assistant 2026.10 pins a Pillow with known security problems; 2026.11.0 is the first with Pillow 13.0.0, which fixes all of them but one. That one, and four of orjson's, have no fixed release yet. The fourth of orjson's is only in Home Assistant 2026.11 or newer, whose orjson is newer; the rest are in 2026.10 too.
- **The tests** run on Home Assistant 2026.12.3, with its own test plugin, `pytest-homeassistant`. The one used before, `pytest-homeassistant-custom-component`, stopped at 2026.10.4, and held the tests there. CI runs that one version. The suite was run once on 2026.11.0, by hand, when this was decided.
- **Nothing vulnerable came with the integration:** it requires no packages, and Pillow and orjson were only in the lock of the development tools. Home Assistant brings its own.
- **Rejected:**
  - Keeping 2026.10 as the oldest: the promise would start at a version with the known problems, and one the suite no longer runs on.
  - Testing the oldest and the newest: 2026.10 needs the plugin that stopped, and twice the runs.
  - Forcing the newer packages in the lock only: it tests a set of packages that no Home Assistant release has, and stays on the plugin that stopped.

### D-68 The settings view: what shows, and what a save asks
- **Decided 2026-12-23 by the owner,** for the panel's settings view (F-232, stage 4):
- **A sensor sits beside what it serves** (the tank's on the tank's page, a zone's on the zone's), on condition that the rest can be hidden. Rejected: every sensor on one page.
- **One Advanced switch** for the whole view, off by default, remembered by each browser. One mark per row of the two tables (`advanced`) says what it hides; a required row is never hidden. Rejected: a fold of its own on each page.
- **Saving while it waters** asks first, then applies at once, and the night goes on with the new values, in Configure too. Rejected: keeping the change until the night ends, which needs a second copy of the settings.
  - **What the night decided at its start is decided again** (the split, the night's maximum, the largest dose, the areas, the budget, the window's end): the planner takes the night as it began, by the old settings and by the new. A zone it decides otherwise is owed its new part less what it had tonight, ours or someone else's; the others keep theirs, so a setting that decides nothing tonight moves nothing. *Rejected:* a fresh plan from now (the hours and the water since would change zones the settings didn't); a question that says "from tomorrow" for those settings (not what was decided).
  - **The pass under way ends as planned**, even when the new settings give its zone less. A window that is closed by the new settings ends the night after that pass. A zone added waits for the next night.
  - **The exception is a sensor the decision reads** (temperature, rain, forecast, soil, probes): what it says was read when the night began, and one just chosen has no hours counted. It counts from the next night, and the question says so.
  - **A zone's valve can't be changed until it has closed**, nor the zone removed: refused in Configure and in the panel while its pass runs, and after a night cut or stopped for as long as the valve we opened reads on (or was asked open less than 2 minutes ago and hasn't reported). The night, the booking and the guard follow a valve through its zone, so the old one's water wouldn't be booked and nothing would close it once the zone opens another. A valve that can't be read holds nothing (writer's default), so that a dead one can be replaced. *Rejected:* until the pass ends or the night is cut (a valve reports closed later than that, or never); closing it and booking the part given (a second way to end a pass, for something done once a year).
  - **What waits or ends is said in the question:** a new zone waters from the next night, and a window that isn't open at the hour of the save ends the night after the pass under way. *Rejected:* a second night the same date when the new window opens later (a night is its date, and one that ended isn't begun again).
- **One valve, one zone** (writer's default): the same valve on two zones is refused, because its water would count twice and each zone would stop the other's night. Configure checks it at Save, so two zones can trade valves there; the panel saves a zone at a time and can't. Both refuse only what the change adds: zones stored sharing one, from before the rule, lock nothing.
- **A force waiting for its night** is named, and a save that changes anything cancels it, with a logbook line and `force_cancelled` (reason `settings_changed`). Until then a save kept it. A save refused, or that changes nothing, leaves it.
- **Administrators only**, reading included, as Configure: each command refuses anyone else. Rejected: every user who may control entities.
- **Writer's defaults:** which rows are advanced; the integration's own one-time writes of a default keep the force; a dry-run night under way isn't asked about; with a night only waiting, the question says the watering isn't over instead of "it is watering now".
- **Configure, by the same code:** its Save asks the same question and cancels the force, and one opened before a change stored elsewhere is refused as `stale`, since its copy would silently bring the old values back. It ends there and says to open it again (writer's default; why, and what was rejected, in F-232).
- **Status:** Shipped 2026.12.5, all of it.
- **Features:** F-232, F-226, F-233.

### D-69 Probe trust is set in the settings, like the rest
- **Decided 2026-12-23 by the owner,** who was asked what the dashboard's *Probe trust* slider should do with a force waiting for its night: the setting goes into the settings view. It is a field of the Soil probes page, and of Configure's form from the same table, kept by Save; so a change asks and cancels a waiting force as any other does (D-68).
- **Rejected:** the slider stays and keeps the force (one setting that escapes the rule); the slider stays and cancels it silently (a slider can't ask).
- **The slider is removed,** `number.sprink_o_matic_probe_trust`, so the value is set in one way and nothing saves without asking. It wrote the same stored setting as the forms, so an install keeps its value; setup takes the old entity out of the registry. An automation or a card that used it stops working: the manual says so. *Status:* shipped 2026.12.5.
- **Features:** F-221, F-232.

### D-70 Tabs for the panel's main pages; the mode is changed in the settings
- **Corrected by D-71 (2026-12-24, the owner's):** on a phone the tabs are at the bottom, with icons; the mode is no longer text on every page; the tank's litres are on Home again.
- **Decided 2026-12-24 by the owner,** after using the panel with its settings: it should have tabs, and the choice of mode belongs with the settings. It corrects D-57, where the first page's buttons opened the other pages.
- **Chosen:** tabs for the whole panel: Home, Last night, Money (Costs since D-72), Tank and Settings. The buttons to those pages go.
- **Rejected:** only Home and Settings as tabs, the rest still opened from Home; tabs only inside the settings, for their pages.
- **The mode is changed only in the settings.** Who may change it stays as it was: administrators (D-47), who are also the only ones to see the settings. Everyone still reads it, as text, at the top of every page. The `select` entity and the question before each change stay.
- **Writer's defaults:**
  - *Which pages are under a tab:* force and its choices, and the dismissed warnings, under Home, where they are opened; debug under Settings, as its list's last line, because it too is for administrators and Home is for every day. *Rejected:* a sixth tab for debug.
  - *The mode's place:* a card of its own above the list of settings, with nothing to save and not behind Advanced. *Rejected:* a page of its own (one more tap, for three choices); a field on a settings page (it acts at once, and a field waits for Save).
  - *Home's figures go with its buttons* (the month's money and the tank's litres): each is a tap away on its tab. *Rejected:* keeping them as a line on Home, which D-57 wants short.
  - *Back from any tab is Home, and from Home out of the panel,* as before the tabs, however many were looked at. *Rejected:* a step for each tab, as in Home Assistant's dashboards: after five tabs, five Backs to leave.
  - *The tabs are on a row under the title,* which scrolls sideways when they don't fit. *Rejected:* the tabs in the title's place, which leaves no room on a phone for the arrow and the mode; icons alone; a menu for the tabs that don't fit. They are Home Assistant's own element (D-71); a first version drew its own, on the belief that a custom panel can't count on Home Assistant's. Measured, it can.
- **Status:** Shipped 2026.12.6.
- **Features:** F-232.

### D-71 A UX protocol for the panel, on Home Assistant's own elements; choices that explain themselves
- **Decided 2026-12-24 by the owner,** after using the panel:
  - **A protocol:** "elaborate a Ux protocol and base all design on it". It is [UX.md](UX.md).
  - **Home Assistant's look and parts:** "remember to keep a HA compatible look, reusing HA components and whatnot".
  - **No "?" beside the fields:** "thats old school, use a more modern approach and make it a UX design choice for the entire thing". The help is under each field, in view.
  - **Budget care explained, with Save:** it "gives option with no explanation, they need an explanation (and a save button)", as "a change that opens a spoiler". The mode has the same control.
  - **Every settings page says what it is for:** "a subtitle with one line or at most a few lines; if more is needed, add a full info at the bottom with a spoiler".
  - **Force has a place, and keeps its context:** the button was "like an alone button", and "when you go into the view you lose details that you see in the main dashboard and should still be there".
  - **Two names:** `tank.house_on_tank` is "The house also draws from the tank"; in Spanish the window is "ventana horaria".
- **Then the owner answered what the protocol left open:**

  | Question | Chosen | Rejected |
  |---|---|---|
  | The tabs on a phone | "bottom bar with icons, like HA settings" (on a wide screen, in the top bar, as there) | A row at the top that slides |
  | Budget care | Save is enough; YOLO still asks, and so does any change of mode. It corrects D-57 | Always asking |
  | Rarely used settings | "I like the advanced switch": one switch, with a line saying what it shows | A closed part at the end of each page |
  | Home | "home doesn't get mode": no mode to change or read, and the tank beside what limits tonight (corrected by D-73) | The month's money too; neither |
  | Money in Spanish | "dinero" | "plata" |

- **Rejected:**
  - *Copies of Home Assistant's look, drawn by the panel,* as until then: it drifts from the real one with each release, and does less (keyboard, screen readers, themes).
  - *A component library of our own in the panel's file:* safe from Home Assistant's changes, but it looks like something else, and is bigger. Home Assistant's contributor docs advise it.
  - *Home Assistant's elements with nothing behind them:* one renamed in a release would leave a page nobody can use.
- **So:** its elements, a plain stand-in for each, every browser test with and without them, and a run against real versions (UX.md, 1).
- **Writer's defaults:**
  - *Numbers are typed as text* in its `ha-input` and read by the panel. *Rejected:* its number selector, where "1,5" can become 15.
  - *Settings with options that need explaining* (the water supply, the supply meter's place, how the money lasts) use the same explained choice; soil and sprinkler types, whose names say it, stay lists.
  - *Without the mode on Home, the sentences carry it.* Off and a pass of a dry run said so already. A dry run's plan, and its night between passes, did not, and now do. With no plan yet (after a night, or on a new install) the sentence is there too, and adds how the last night stopped, and whether that one was a dry run. Live says nothing of itself. *Rejected:* a small mark by the title, which is the mode on Home again; a sentence only beside a plan, which left the hour after each night without the mode.
  - *The tabs' own press is stopped* and the panel's is used: Home Assistant's frame replaces the page, so Back from a tab would leave the panel.
  - *Home Assistant's elements frame the page too* (`hass-tabs-subpage`), with the same stand-in rule: without it, a plain bar at the top with the tabs under it.
  - *The help's limits and default come from the field's own data,* so they can't differ from what is checked. The sentences lost "Optional", "Required" and "empty: the default".
  - *On a phone narrower than 360 px the tab names are a point smaller,* so five of them fit in Home Assistant's bar, which is made for four. *Rejected:* a shorter name for Last night, which is also its page's title.
  - *Our settings are "Ajustes" in Spanish,* the tab, its pages and every sentence (the word for the tab is the owner's). "Configuración" is only Home Assistant's menu, and "Configurar" its flow. *Rejected:* "Configuración", Home Assistant's own word, which its bottom bar cuts off with five tabs.
  - *Tonight is one card,* the same on Home and the force pages, with each zone's dryness added where the page has no place for it.
  - *The page's lines aren't in Configure:* its forms keep their own descriptions.
- **Corrected by D-73 (2026-12-24, the owner's):** the tank isn't on Home unless chosen ("but instead of tank, what limits"). Home has its parts apart, and the Tonight card with the limits and the tank is only on the pages that ask for a decision. The name of the mode in Off and Dry run is in the banner, not in tonight's sentence.
- **Status:** Shipped 2026.12.6.
- **Features:** F-232, F-064 (its rules corrected, X-15).

### D-72 The tab Costs: the month's water beside its money
- **Decided 2026-12-24 by the owner,** after using the tabs: "instead of dinero, costos? so it can mean water usage as well (and should include)".

  | Question | Chosen | Rejected |
  |---|---|---|
  | The tab's name | "Costos" / "Costs" | "Consumo" / "Usage", which says nothing of the money |

- **"Dinero" and "money" stay** where they mean money itself, the title of the money's own card among them.
- **Writer's defaults:**
  - *The address is `/costs`,* as every tab's is its name, and `/money` still opens it: an address never stops working (UX.md, 2). *Rejected:* keeping `/money` alone, which names what the page no longer is.
  - *The icon is a bill* (a water bill has litres and money). *Rejected:* the banknote, which is money alone; a drop, too near the tank's.
  - *Money first, then water,* a card each, then budget care. The page is Costs, and its first line stays what it was. *Rejected:* one card for both, too long on a phone.
  - *The month's litres are those the cost is for:* what the meter counted, or the flow times the minutes when none did, a forced night's extra included, from the same reading of the ledger as the cost. *Rejected:* the litres credited to the zone (the Zone water sensors): after a burst pipe they would be far under what the money beside them pays; a count of its own, kept apart, which could differ from both.
  - *The last night's litres are the ones on Last night,* so one night has one figure in the panel. *Rejected:* adding up the ledger's runs of that night, which with a meter differs a little from that page.
  - *Someone else's water is told apart* and is in no figure (D-66). *Rejected:* a total with theirs in it, which isn't what the cost is for.
  - *A dry run's nights aren't in the month,* and the page says so. *Rejected:* adding them up on paper: a dry run never lowers the dryness, so each night asks again for the same water and the sum says far too much (F-234 replays the month for that reason).
  - *With free water, the litres alone,* and why. A tariff is free when none of its steps has a price; one with a lost price isn't. The money stays while the last 12 months cost something. *Rejected:* "$ 0 of $ 0", and a budget care that changes nothing.
  - *A budget of 0 is a budget:* the money shows, as "$ 0 of $ 0". With YOLO it shows what was spent and no limit, as before.
  - *No cost per zone, and none per litre:* the price of a litre depends on the bill's steps, and so on which zone is counted first.
- **Status:** Shipped 2026.12.7.
- **Features:** F-232, F-060, F-061, F-213, F-228.

### D-73 Home at a glance: one meaning for each colour, a banner, each zone's last days
- **Decided 2026-12-24 by the owner,** one question at a time over mock-ups: the main page was "too like...flat, needs some design, color maybe for when things are good, bad, due... maybe some graph of zone status for the last days".

  | Question | Chosen | Rejected |
  |---|---|---|
  | How a zone shows its state | Its bar takes the colour: green fine, amber due or waiting, red a problem, grey paused or off, with the word beside it. One meaning for the whole panel | A coloured chip with a neutral bar; a round icon as Home Assistant's tiles, without a bar |
  | The word for what the soil lacks, in Spanish | "Déficit" on screen, "déficit hídrico" where it is explained ("what does sequedad mean?") | "Déficit hídrico" everywhere; "Falta de agua" |
  | The word for a zone to water ("le toca" "sounds awful") | "Riega esta noche" / "No riega esta noche", and what holds it: "Espera por viento" | "Pendiente" / "Al día"; "Necesita riego" / "Sin necesidad", which he chose first |
  | A zone's last days | A strip of seven marks a zone, "with an optional C chart if you press a view more": all the zones' lines, the limit and the waterings | A line of the deficit under each zone |
  | The top of Home | A banner, always there, with two figures under it: "instead of tank, what limits", and the water planned; "make the cards configurable in settings" | The tank as one of the two; the figures alone; the banner only when something is wrong |
  | Tonight | Lines with icons, "with a B that can be expanded to see it (without the things that are repeated, liters and cost)" | The timeline in the lines' place |

- **Writer's defaults:**
  - *In English, "deficit" too,* in place of "dryness": the sensor was "deficit" already, and one thing has one word (UX.md, 8). *Rejected:* changing the Spanish alone. No entity's name changes: none said "dryness" or "sequedad". The trace's step keeps its name, `dryness`, which is a key.
  - *A dry run's zone keeps its colour, with "(dry run)" after its words.* Its banner is grey. *Rejected:* every zone grey in a dry run, which is where a new user first sees what each would do.
  - *A zone fine and not watering is green,* one that waters tonight is amber: due, not a fault.
  - *A zone still short of water that rests after a watering waits, in amber,* and so does the banner: it is due, and the rest holds it. *Rejected:* green, with its bar full.
  - *"All in order" is never above anything that isn't:* one list has every reason (`core/fine.py`), for the banner and the zones alike, and a kind it doesn't know counts as one. A test holds the list to its two sources: a new field of the state or of what the view reads, or a new repair, fails it until the list reads it or it is said to be no trouble. *Rejected:* a green banner with warnings under it; a condition for each case where the banner is made, which is how the first version called a night without wind data fine.
  - *What is missing is said in the evening,* not after a night without water: an input that can't be read, by name. One with a fallback is amber, and not said once its repair is ignored. *Rejected:* only the alert, which comes when the night is already lost; red for every input.
  - *A plan that is old or couldn't be made isn't tonight's:* after 90 minutes, or when the next one fails, there is no plan. *Rejected:* the old one with a note beside it.
  - *The last night's end stays in the banner until the next night begins:* red if something stopped it, amber if its time ran out, grey if a person did or it was on paper. *Rejected:* until the next plan, which is minutes later; red for them all.
  - *A pause or a skip makes the banner grey,* "Paused" or "Not every zone waters tonight". *Rejected:* green, since the person chose it: a pause forgotten for a month would look like all is well.
  - *While a night runs the title stays "Watering",* in the tone of the worst zone. *Rejected:* the title of what is wrong with another zone, with the water running.
  - *A warning that Home Assistant has just started:* five minutes in which what can't be read yet is amber. *Rejected:* red at every restart.
  - *Marks at 3 to 1 on the light card,* by mixing the theme's colour with the text's. *Rejected:* leaving amber at 1.96 to 1 since the words carry it; colours of our own, which a theme can't change.
  - *Red is also a zone short of water that nothing will help by itself:* no rain data, no flow, no money. *Rejected:* amber, as if it waited for something.
  - *The figures are up to four of six:* what limits tonight, the water planned, the zones that water, the tank, the month's cost and the month's water. They are the integration's settings, the same for everyone in the house. *Rejected:* a choice in each browser, which a second phone doesn't have; hiding them all.
  - *One mark a day:* what was done, else what went wrong, else the wait, else the rain, and the sentence has them all. A watering cut short is never green. Rain counts from 1 mm. *Rejected:* two marks in one day, too small on a phone.
  - *A night that failed and goes on says what it does:* the alert stays, and the banner red with it, but a zone being watered isn't "Doesn't water: an error". *Rejected:* the zones red until morning, against the valve.
  - *What held a short night is never the rest between passes:* it is a part of watering, as budget versus need has it (`night.held_min`, for both). *Rejected:* the longest wait of all, which with a long rest was always the rest, whatever the wind did.
  - *A day is said by a press,* under the strip. *Rejected:* a tooltip: a phone has no hover. (D-75 adds one beside the press.)
  - *The chart is in percent of each zone's own limit,* so one line at 100% is the limit of them all. *Rejected:* millimetres, with a limit line for each zone; two axes.
  - *The chart is Home Assistant's own* (`ha-chart-base`), which was there before the panel in 2026.11.0 and 2026.12.3, on every way in. It adds nothing to the file. Where it is missing, the same figures are a table, which a screen reader has either way. *Rejected:* a chart library in the panel, hundreds of kilobytes for one chart; its history card, which isn't loaded for a panel; drawing it ourselves in SVG, axes and touch included.
  - *Its history is Home Assistant's,* and the strip's the nights already kept. *Rejected:* a history of our own for the chart, a second book to keep right.
  - *A night under way shows what it did and does, not what comes:* the next passes are decided as it goes. *Rejected:* drawing the evening's plan as if it still held.
  - *The litres in ready-made sentences* ("watered, 1200 L") are put in the user's number format by the page, in one place, where the view arrives. *Rejected:* by the integration, which doesn't know that format; a number beside each sentence, for each page to put together. *Replaced by D-90.*
  - *Weight, flow, last watering and probes are folded* under each zone. *Rejected:* leaving them in view, with the strip added. (D-95 puts the last watering back in view.)
- **Status:** Shipped 2026.12.7.
- **Features:** F-232, F-221.

### D-74 The words of the settings: pass, importance, and "about"
- **Decided 2026-12-24 by the owner,** who went through a list of 37 proposals for the settings' names and the messages. Names changed; no setting's key, no entity and nothing about the watering did.

  | Question | Chosen | Rejected |
  |---|---|---|
  | The settings' names | A statement a person understands without the help under it: "Longest pass without a rest", "Largest deficit to save money", "Day the meter is read" | Leaving the short ones that needed it: "Longest block", "Floor", "Reading day" |
  | The wait after a watering, in Spanish | "Descanso mínimo entre pasadas" and "Descanso por cada minuto regado" | "Pausa para que absorba" and "Pausa, en veces lo regado" ("I don't like 22"); "Tiempo de absorción mínimo" and "por minuto regado"; keeping "Remojo" |
  | One word for a watering between two rests, where the Spanish had three | "Pasada" | "Bloque", "tanda" |
  | What a zone counts for on a short night, in Spanish | "Importancia de la zona", with a line that says what the number does | "Prioridad en noches cortas"; keeping "Peso"; "Parte que le toca cuando no alcanza" |
  | How much the soil probes count, in Spanish | Keeping "Confianza en las sondas" | "Cuánto cuentan las sondas" |
  | The window, in Spanish | Keeping "Ventana horaria" | "Horario de riego", a second name for one thing |
  | The mark of an estimate | One, before the figure, everywhere: "unos" / "about". Spanish says "cerca del 70%" of a percent, where "unos" doesn't fit; "unos 70 de cada 100 litros" was tried and rejected by the owner, to keep the percent | "(estimado)" after some, "~" before others, "cerca de" before one |

- **Writer's defaults:**
  - *In English, "pass", "rest" and "zone importance".* "Shortest rest between passes" and "Rest for each minute watered". *Rejected:* "round", a third word; "block", which is the tariff's too; "soak", which is what the water does, not what the integration does; "break".
  - *A pass is the watering between two rests, by one zone or several one after another,* and each zone waters once in it. So "Lawn 70 min in 5 passes" and "the longest pass" are the same thing. *Rejected:* a pass for each zone's part, which needs a second word for the whole.
  - *"Shortest run" is "Shortest pass" ("Pasada más corta")* by the same rule, though it wasn't on the list.
  - *The line under the importance* says that, when there isn't enough for all, zones with more get more and, at the same deficit, water first; one with 2 ends half as dry as one with 1. *Rejected:* "water first" alone: the order is the deficit times the importance, so a much drier zone goes before a more important one.
  - *What has the mark:* litres, money, and the minutes and L/min got from them, when they are worked out and not read. *What hasn't:* a limit, a setting, an amount to give; the deficit, which is a count by its definition; a 0 or an unknown. *Rejected:* a mark on the deficit too, on every line of Home.
  - *The tank's level has the mark* unless its level sensor is what counts now. *Rejected:* none, as before: a level reckoned from a fill rate looked like a reading.
  - *Each figure has its own mark,* and a total has it when any part of it is an estimate. A zone with a meter says "2300 L" beside one without that says "about 1300 L", on every page and in every sentence; someone else's litres go apart from ours. A night keeps whose litres are estimates, and one function (`night. A zone's are when its flow is an estimate, or when a run of the night is booked as one: a meter that was silent.by_estimate`) answers for a zone and for a total. What a zone is still owed is marked when anything that came off it was an estimate. *Rejected:* one flag for the night, which marked a metered zone's litres for its neighbour's; the zone's flow as it is now, which says nothing of how a past night was counted.
  - *A night kept from before* has the one flag, so all its figures keep the mark: "about" on a measured figure is less wrong than none on an estimate.
  - *What isn't watered is marked as what is:* "the budget doesn't reach (about 85 of about 3000 L)", the part too small to count, the litres a zone without a flow would need. What is left of the money goes by what was spent of it. *Rejected:* a mark only on water given, by which the same 3000 L changed its words with the verdict.
  - *The notices of a spent budget have the mark when the month's cost has it,* as the Costs tab. The repair has two texts for it, since Home Assistant shows a repair in each reader's language and a word put in would be in the server's. *Rejected:* always "about", because the bill's own reading may differ: so may the Costs tab's figure, which drops the mark when the meters counted everything.
  - *"Inicio: al amanecer o atardecer"* has one "al" less than the name chosen, which was cut in the panel at 320 px.
  - *"Ceiling" is "limit",* since the settings now say "Most for a summer month". The sensor's attribute stays `ceiling`.
  - *The code, the setting keys and the design records keep `block`, `soak` and `weight`.* *Rejected:* renaming the keys, which would need a migration and break every YAML and script that has them.
- **Kept so by tests:** `test_words.py` refuses the old words and any other mark in both languages. `core/test_marks.py` takes a metered zone and an estimated one through a whole night in both, and checks the mark of every figure said; it also fails on a new sentence with litres that has neither the mark nor a reason not to.
- **Status:** Shipped 2026.12.7.
- **Features:** F-022, F-201, F-204, F-226, F-232.

### D-75 A night that is over is told in the past, and a day's mark answers the pointer too
- **Decided 2026-12-26 by the owner,** after using the panel in Spanish: "no hace falta" is right of tonight and wrong of last night, where it is "no hizo falta"; and he likes the tap on a day's mark, and wants its sentence under the pointer as well.
- **Writer's defaults:**
  - *One sentence with both tenses,* `[no hace falta|no hizo falta] (…)`, in each language's table; what tells a finished night wraps its messages in `Past`, and rendering picks the side. A reason kept in an older night is told rightly too, since what is kept is the reason and not its tense. *Rejected:* a second key for each reason, which can be forgotten or drift from the first; storing the past when the night ends, which leaves the nights already kept as they were; the past put in by each place that tells a night, sentence by sentence.
  - *What is told of a night still under way stays in the present,* the stop and the waits with it: it turns with the night's end. An alert and its message are said as the night stops, so they speak of tonight; the logbook's line on it is read later, and is in the past.
  - *Last night says what each zone got* ("watered 1200 L"), from the function the sensor uses. It said the evening's verdict, "water 2400 L", which in the past would be "was to water 2400 L": true, and not what is asked there. The verdict stays in the trace.
  - *Home Assistant's tooltip* (`ha-tooltip`), there before the panel in 2026.11.0 and 2026.12.3: it opens under the pointer and on the keyboard's focus, and closes on a press or Escape. *Rejected:* the `title` alone, as it was: slow, a pointer's only, and it can't be reached with the keyboard (it stays where the element is missing); a bubble of our own.
  - *The tooltip is tied to a frame round the mark, not to the mark.* It takes over the name of what it is tied to, and while closed leaves it none for a screen reader. *Rejected:* tied to the button.
  - *The chart starts at 0%, or lower when a line does* (since D-86, always at -100%). Its floor at 0% cut the line of any zone with water to spare, which is every zone after a good watering or rain: the chart looked cut at the bottom. A sentence says what is under 0%, only when something is. *Rejected:* drawing those figures as 0%, which hides how long the spare water lasts; a fixed floor under 0%, empty most weeks.
- **Status:** Shipped 2026.12.8.
- **Features:** F-091, F-232.

### D-76 The budget care's names and texts, and why a cost is an estimate
- **Decided 2026-12-26 by the owner,** after using the panel in Spanish. Of the levels: "be explicit about forecast days we take into account; explain in both ways under the options, have a larger text, thats fine". Of the line on estimates: "B with the or variant", then "presupuesto with lowercase P (and a link)".

  | Question | Chosen | Rejected |
  |---|---|---|
  | The levels' names | Conservador, Equilibrado, Flexible, Sin reserva, Sin límite; in English Conservative, Balanced, Flexible, No reserve, No limit | "Guardar menos" and "No guardar" (Save less, Save nothing) for the third and the fourth, his first choice, built and dropped the same day: verbs among adjectives, where the five read better as one set that describes the level. The old ones: "Estricto" doesn't say what it is strict with, "Suave" reads as gentle on the budget and is the opposite, "Sin freno" and "YOLO" say nothing of money. "Guardar más" for the first: he chose Conservador |
  | What a level says | Both: what it does with the money, then the weather it counts on, with the days. And the trade, which the names don't say: that what is kept is the month's money, and that no level is the best one | The result alone, short; the rain alone, as a ladder |
  | Why a cost is an estimate | The reason, under the amount: the house's use set in the budget, the flow and the minutes, or both in one sentence | "It is worked out: the bill may differ", without the reason; no line at all; the old one, which explained the word "about" |

- **Why the texts name the trade:** on reading the names he asked "conservador means conservar budget, right?" and "technically the best mode is flexible?". So Conservative says that it keeps money, and may give less water now; Flexible says its risk, that money may run short if the usual rain doesn't come; and the line over the list says that no level is the best one.
- **Writer's defaults:**
  - *The values stay* (`strict`, `normal`, `relaxed`, `no_brakes`, `yolo`), and so do the entities' ids. *Rejected:* new values, which would break automations and what is stored, for a word nobody sees.
  - *The sensor "YOLO on" is "No money limit"*, since it is named after the level. Its id stays.
  - *The days and the 20% come from the code:* 7 from `limit.AHEAD_DAYS_MOST`, 2 from `budget.RAIN_AHEAD_DAYS`, 20 from `budget.DRY_SPELL`, each the one the rule uses. *Rejected:* numbers in the sentences, which nothing would keep true.
  - *"Up to" 7 days:* the forecast may have fewer. *Rejected:* the days it had tonight, a number that moves for reasons the reader can't see.
  - *"Usually" keeps the most, "can" keep less:* in a heat wave the forecast may ask for more than 20% over the usual evaporation, and then Balanced keeps more than Conservative; and when the money pays few waterings the three give the same limit. *Rejected:* "the lowest limit", "more money left", which aren't always true.
  - *That a level only sets a limit is said once,* over the list, in the form of the way the money is spread. *Rejected:* in each level.
  - *The reasons travel with the money* (`Money.estimated_by`), and the mark is that there is one. *Rejected:* the page working them out from the settings, a second judgement.
  - *The 12 months have a mark of their own* (`Money.estimated_12`, 2026-12-30, since 2026.12.10): any of them that is an estimate makes the sum one, and a sentence says so when this month's isn't. A closed month is one when its house wasn't metered or some of its litres come from a flow; those closed before know only of the first. *Rejected:* following this month's mark, as until then, which left a sum of worked-out months unmarked; no mark at all, when every other figure has its own.
  - *The Water card keeps one line,* on its litres. It isn't repeated for the money when only the house's use is assumed.
  - *The link opens the field itself,* in the budget's settings, for an administrator; for anyone else the word is plain. A field named by the address is kept in view while the page grows, until the person's first move, since Home Assistant loads what draws a field when it is first needed and nothing says when the last one has its size. *Rejected:* a wait of a fixed time, which a slow phone outlasts. Only this sentence has such a link: whether every settings page named in a sentence should be one is open.
- **Status:** Shipped 2026.12.8.
- **Features:** F-022, F-064, F-065, F-232.

### D-77 The water on Home says when it is a plan, and a zone's marks say how many days they are
- **Decided 2026-12-27 by the owner,** after using the panel in Spanish: he asked whether "Agua para esta noche" is what is planned, and wants it to say so; and he wants a small, subtle label on each zone's row of marks, that they are the last 7 days.
- **What the figure is:** until the night begins, the plan as last worked out, every hour; while it runs, the litres given so far; once it is over, "—" and "no plan yet" until the next plan, minutes later.
- **Writer's defaults:**
  - *Two titles:* "Water planned for tonight" ("Agua planificada para esta noche") for the plan, and for the lack of one; "Water tonight" ("Agua de esta noche") while a night runs, over its "given so far". *Rejected:* "planned" always, which would be untrue over what was given; "Water given tonight", which says "given" twice in one card; one title for both that says neither, which is what he asked about.
  - *The same titles in Off and in a dry run,* weighed and accepted by the owner: the plan is worked out in every mode, and the banner right above the figures names the mode and says that no night runs or no valve opens. *Rejected:* a title of its own for those modes, which would say the banner's words again.
  - *The same name where the figure is chosen,* in the settings. A test holds the two together, since Home Assistant's texts and the panel's are in different tables.
  - *"Last 7 days" is over the marks,* in the caption style of the line above it. *Rejected:* under them, where the pressed day's sentence goes; once for the whole card, away from the marks.
  - *The number is how many marks there are,* and `home.DAYS` decides that; the chart goes as far back as the marks. *Rejected:* a 7 in the texts, and another in the chart, as it was.
  - *The expander says what it opens:* "See more: the deficit in a chart" ("Ver más: el déficit en un gráfico"). It said "the last 7 days", which the marks now say right above it. Which days they are is in the sentence over the chart. *Rejected:* both with the same words.
- **Status:** Shipped 2026.12.9.
- **Features:** F-232.

### D-78 A simulation keeps nothing: no sensor, no stored report; the action stays
- **Decided 2026-12-27 by the owner,** while designing a page of the panel for the simulator: "We don't need that entity and save at all. You can remove it from dev tools"; and of the action, "Keep action if it is useful for tests".
- **Why:** the sensor showed one run's cost with nothing about what was tried, and each run replaced the last. Comparing needs several runs side by side, which the page will hold while it is open.
- **What goes:** `sensor.sprink_o_matic_simulation`; the stored report; its summary in the diagnostics; the command `sprink_o_matic/simulation`, which read it; and the field `traces`, whose night traces reached only the stored report.
- **What stays:** the action `sprink_o_matic.simulate` and the commands that run and stop one. *Rejected:* removing the action once the page exists. An assistant has no other way to run one (AI-INSTRUCTIONS, goals 3 and 4), and it tries settings the page won't have. *Rejected:* a choice of keeping the report or not: no use for a kept one is left.
- **Writer's defaults:**
  - *The action must be asked for its response,* since that is all it gives. *Rejected:* leaving it optional, a run whose result nobody gets.
  - *The update cleans up at setup, before the settings are checked,* so that a setup that then stops leaves nothing either; and at the removal, for an installation never set up since. Home Assistant would otherwise show the entity as no longer provided. *Rejected:* a version of the entry with a migration, more for the same result.
- **Status:** Shipped 2026.12.9.
- **Features:** F-217, F-098.

### D-79 Each simulated night has one reason for the whole garden
- **Why:** the owner chose, for the panel's simulator page, a calendar with one mark a night, and one chart of the zones' deficit a run (2026-12-27). The report had a verdict for each zone and night, no rain by day, and not the deficit each zone waters at, which a run can change.
- **Chosen:** the first that some zone has of: watered, a problem, no money, held for rain, another wait, resting, not needed (`sim_report.night_reason`). The owner decided that a night with a problem shows it though another zone only waited, as Home shows it red. What kept water from a zone that needed it goes before a rest, and a rest before "not needed".
- **Writer's defaults:**
  - *In the core, not in the page:* any reader of the report gets the same answer.
  - *Home's own tables decide what is wrong, waiting or not needed* (`core/fine.py`), so that a mark means the same in both places; a verdict added later counts as waiting, as on Home. So watering less often to spread the money (`spaced_out`) is a wait, not "no money".
  - *A problem goes before no money:* it is the one the user can fix. Home has no order between the two: both are red (`fine.WRONG`), and its reasons are sorted by colour alone (`fine.reasons`), so there the first zone in the settings goes first. *Rejected:* that rule here: the mark would depend on the order of the zones.
  - *A zone the plan watered and the night didn't* takes what held the night the longest, as on Home.
  - *A night is watered when it gave litres,* not when its plan was to water. *Rejected:* the verdict alone: the wind can hold the whole night.
  - *`nights_watered` counts nights,* by each night's own date, and so does the ledger's `days_watered`, which it is read beside. They counted dates with water, so a window across midnight counted one night twice, and would disagree with the calendar.
  - *Litres and cost stay by the date a watering started,* in the replay and in the ledger. So the end of the night before the period is in the ledger's litres and is none of its nights. *Rejected:* choosing the ledger's runs by night too: its litres would then leave the dates the rows go by.
  - *Known limit:* with a window set back to the evening before, a night has the next day's date, so the one that begins on the last evening is in the totals and in no row. It was so before. *Rejected:* a row past the period, or leaving out water the run gave.
  - *The day's rain is apart from the reason.* *Rejected:* "rain" for a night that needed nothing on a day it rained.
- **Status:** Shipped 2026.12.9. The calendar is D-83's, the charts D-84's.
- **Features:** F-217.

### D-80 The simulator page runs one month at most, and gets the billing months ready made
- **Decided 2026-12-27 by the owner:** "only allow up to 1 month simulation. No more days."
- **What the page offers:** the last two billing months that ended, by name, or any dates up to 31 days, counting both ends.
- **Writer's defaults:**
  - *A month is 31 days,* one number: every billing month fits in it. *Rejected:* the length of the billing month the start falls in, 28 to 31 days, so that the same period would be refused in February.
  - *It is the page's limit* (`sim_report.PAGE_DAYS_MAX`). The action keeps its 400 days, for an assistant that compares seasons.
  - *The core lists the billing months* (`sim_report.months`), each with its budget, summer or winter, and whether there is history for it. So the page knows which budget a period uses, and that a start is inside a month, with no rule of the bill of its own.
  - *No day before the ledger's 400,* where nothing says what really happened. The action has no such limit.
  - *A code says which settings a result stands beside* (`made_with`): the installation's own settings and care when the run began, whatever they are for. *Rejected:* only the settings that matter to a run, a list that would go stale unnoticed; a needless "made with older settings" costs little.
  - *A start inside a billing month is said in the report's notes,* for every caller: a new install's month has spent nothing, so the replay has the whole month's money for the days left. *Rejected:* giving it a part of the money: the live integration doesn't do that either.
- **Status:** Shipped 2026.12.9: the page is D-81's.
- **Features:** F-217.

### D-81 The simulator is a second tab inside Settings, and compares with the settings of today
- **Decided 2026-12-27 by the owner,** from drawings:
  - *Two tabs inside Settings,* "Settings" and "Simulator", each with its address. *Rejected:* a card with a button under the mode, a row beside Debug.
  - *Four things to try:* the budget care, the month's budget, the rest nights and each zone's deficit, any of them together in one run. *Rejected:* only the two about money; leaving out the zones' deficit.
  - *A table with a column for each run,* with what was tried above what would have happened. *Rejected:* bars for each measure, a card for each run, and a name to edit for each run: it is "Trial" and a number, never used again.
- **Writer's defaults:**
  - *A trial is set beside the same days with today's settings,* a run the page makes by itself when it lacks it. *Rejected:* only beside what really happened: the replay averages the hour's wind and rain and starts afresh, so the difference would mix that with what the change does. What happened is a sentence under the table.
  - *Only what differs from today is sent,* and of the budgets only those of the days chosen. A value put back as it was is no change.
  - *The page holds the 31 days:* the last day doesn't offer more, and more typed by hand is refused under it.
  - *A value the integration would refuse isn't run:* its limits are said under its field and "Simulate" is off, as for what isn't a number. The integration checks them again.
  - *Litres are written as the user's language does, and money as the integration does everywhere,* with a space between thousands, so one table can have both signs. *Rejected:* another form for either in this table alone: the same figure would be written in two ways in the panel. *Replaced by D-90.*
  - *A run whose page was loaded again can't be stopped from it:* it ends by itself, in 30 seconds at most, and a new one is refused with that reason until then. *Rejected:* a way to stop it from there, which would also stop another person's.
  - *Missing data is on the result, not only in the notes:* the days that lack some are counted, and past a fifth of the hours it is a warning (`station_gaps_many`; the share is that of budget versus need). So a thermometer with a shorter history than the gauge shows. *Rejected:* refusing the month: the month list looks only at the gauge, and the report counts every input.
  - *Money comes written by the integration* (`money` in the command's answer), so the page has no format of its own for it.
  - *Two trials are kept, and only on purpose* ("Keep to compare"): one not kept gives its place to the next. With two, nothing else is run until one is removed: the table has room for three columns on a phone. Two is the owner's number. *Rejected by the owner:* four, with the two for the table ticked; four in a table that slides.
  - *Only the same days stand side by side.* A trial of other days is kept with its dates and what it tried in its own card, without a column. *Rejected:* running it again for the new days, a wait nobody asked for.
  - *A trial keeps the settings it was made beside.* After a save it says that it is from before, and the table shows the values it really had, the ones it didn't try too. *Rejected:* clearing it: the comparison would go just when someone wants to check it.
  - *A number is never given twice,* so "Trial 2" is always the same one.
  - *Two columns when each can have 380 px* of the room the page really has, Home Assistant's side bar out. The form and the tabs stay as wide as the settings' pages, and nothing moves between the two tabs.
  - *What is typed and the results stay until the browser loads the page again,* as the settings' do, and a run goes on when the page is left. Nothing goes in the browser's storage.
- **Status:** Shipped 2026.12.9; applying a trial is D-82's, the calendar of nights D-83's, the charts D-84's.
- **Features:** F-217, F-232.

### D-82 A trial of the simulator can be applied to the settings
- **Decided 2026-12-27 by the owner,** from drawings:
  - *Each trial has its own button,* "Apply to my settings". *Rejected:* one button at the end with a choice of the trial, and one under each column of the table.
  - *It writes only what that trial changed,* and always asks first, with each setting from what it is now to what it will be.
  - *Nothing is run again after it.* The trial was today's settings plus its changes, and that is what the settings are now: its column becomes "As it is today", and today's becomes "As it was before", which can be applied to go back. *Rejected:* running everything again, a wait nobody asked for; clearing the page, which would lose the comparison behind the choice.
- **Writer's defaults:**
  - *One command for all of it* (`sprink_o_matic/simulator/apply`): refused, asked or stored as a whole, with one reload. *Rejected:* a save for each page of the settings: one reload and one question for each, and it could stop half-way.
  - *The rules are those of a save* (`panel_settings.edit`), and only what the page can try is taken.
  - *The question is about now.* The values come from the settings when it is asked. If something changes before the answer, it asks again and stores nothing.
  - *Settings changed since the trial don't stop it.* It says that the result can be different, and then no column takes another's name. *Rejected:* refusing until it is run again: the question says exactly what will be written.
  - *The care is part of the state, not a setting.* It is set only once the settings were accepted. Alone it reloads nothing and cancels no force, as from its own choice.
  - *"As it was before" takes the applied trial's place* among the two kept, or a place of its own if that one wasn't kept: the way back shouldn't go with the next simulation. There is only one, of the last trial applied. One of other days has no today's result to become it, so it changes no column. When there will be none, the question says so.
  - *With the connection lost before the answer nobody knows whether it was stored,* so the page says that, and reads the settings again once connected: a trial that was applied then says that these are your settings. *Rejected:* sending it again by itself: the question was for that moment.
  - *A trial with a zone removed since is refused whole.* *Rejected:* applying the rest: it isn't what was tried.
- **Status:** Shipped 2026.12.9.
- **Features:** F-217, F-232.

### D-83 The simulator shows its nights as a calendar
- **Decided 2026-12-27 by the owner,** from drawings:
  - *One mark for each night,* with a choice of the result, and a day pressed says what each zone did. *Rejected:* a list of the reasons with a column for each result; the list with the calendar inside.
  - *The weekdays' letters are those of the language chosen in Home Assistant* (2026-12-28), asked because Spanish showed an X for Wednesday, which is Spain's habit; Latin America writes M. The owner: "use es and es 419 as you describe". So "es" has L M X J V S D and "es-419" L M M J V S D, on Home's marks too. They come from the browser (`Intl`) for the whole locale, not a shortened "es". *Rejected:* one letter for all Spanish, M or X; letters written by hand.
  - *It starts closed on a narrow screen and open on a wide one,* by the width Home Assistant tells the panel. That is only how it starts: turning or resizing the screen moves nothing, and what was opened or closed stays for the next runs and on coming back from another page. *Rejected:* open on a phone too, about three screens long.
- **Writer's defaults:**
  - *The marks are Home's* (UX.md, 7), by the night's one reason (D-79). No money and a problem have the same red mark, as on Home; the key under the calendar and the day's own words tell them apart. A night held for rain has the rain's green mark. The key has only what these nights have.
  - *What a night did is said by the integration* (`says` in each row of the report), with the sentences Home uses for a zone's day (`home.dry`). *Rejected:* composing them in the page from the verdicts, a second place for the same words.
  - *A night's water is told on its night, all of it.* A row's litres go by date, so with a window across midnight a night that rested would show the end of the one before. *Rejected:* a line for "from the night before": the night's own total needs no explanation.
  - *One grid for all the days,* also when they are of two months: the first day and each 1st say their month.
  - *The week begins on the day chosen in the user's profile,* or else on the language's.
  - *The day pressed stays when the result changes,* so that one night can be compared between them.
  - *A last night that the days end before* has the mark of no record, or of watered if it gave water by then, and says that it isn't over.
  - *The keyboard passes the calendar with one Tab,* and goes inside it with the arrows, by days and by weeks. With Alt, Ctrl, Cmd or Shift they are the browser's. *Rejected:* a stop for each day: 31 of them before what comes next.
- **Status:** Shipped 2026.12.9.
- **Features:** F-217.

### D-84 The simulator draws the deficit in one chart for each result
- **Decided 2026-12-27 by the owner,** from drawings, after asking for Home's chart in the simulator too: *one chart for each result, one under the other,* and closed at first on a narrow screen, open on a wide one, as the calendar (D-83). *Rejected:* one chart for each zone with the results on top of each other; one chart with a choice of the result.
- **Writer's defaults:**
  - *It is Home's chart* (D-73, `frontend/src/deficit.ts`): the same lines, dots and line at 100%, and a table for a screen reader.
  - *Each zone's share is of the deficit at which it waters in that result,* which a trial can change. So 100% means "needs water" in all of them.
  - *One scale for all,* so that their heights can be compared: D-86's.
  - *A value a day, the deficit at its end.* A line drops over a day, not at the hour of the watering, and the lowest point after one isn't seen. *Rejected:* a value an hour: about two for each pixel of a phone's width.
  - *The days are names on the axis, not times,* so no time zone can move them. Home Assistant's chart then leaves out the dots with no date under them when it is narrow, so it is told to draw them all.
  - *With more than two zones and more than two weeks each zone has its own chart,* and since D-87 only one zone is shown at a time. *Rejected:* that rule always, three or more charts for each result where one reads well.
  - *What really happened isn't drawn.* It could be one more chart later, from the history that Home reads.
  - *The charts are those of the table:* a trial kept of other days has none.
  - *A zone is drawn alike in all of them,* by one list of the zones of all the results, today's first. A kept trial can have them in another order, or have one removed since, and there is one legend.
- **Status:** Shipped 2026.12.9.
- **Features:** F-217.

### D-85 A lost connection is said the same way on every page
- **Decided 2026-12-28 by the owner:** the older pages said "Couldn't do it: [object Object]" when the connection closed before the answer; that is mended in the simulator's branch, with what the simulator already did. *Rejected:* a pull request of its own after it; leaving it for later.
- **Writer's defaults:**
  - *One helper for all of them* (`failure` in `frontend/src/ha.ts`): Home Assistant's answers have a message, and an error without one is a connection that closed. *Rejected:* a check in each page.
  - *A warning, never "couldn't":* nobody knows. After a press or a save it adds that it isn't known whether it was done.
  - *Once it is back, what couldn't be read is asked again:* the settings' page always, the debug view and the week's chart if they were the ones lost, and the figures of an amount typed for a forced watering. *Rejected:* reading the debug view again every time, which would take away the runs already opened.
  - *A save that was stored after all* leaves nothing marked as not saved: what was typed is what is stored. If it wasn't, what was typed is still there. A page left before the return is read again with the next page of the settings that is opened.
  - *A zone added or removed after all,* found by the review: a zone that is gone leaves its page for the list, instead of "Couldn't do it: No such zone"; and when there is a zone with the new one's name, the page for a new zone becomes that zone's, so it isn't added twice.
  - *"Back" is when the panel has its data again,* not when the socket opens: after a restart Home Assistant answers before the integration is there.
- **Status:** Shipped 2026.12.9.
- **Features:** F-232, F-217.

### D-86 The deficit's charts always go from -100% to 200%
- **Decided 2026-12-28 by the owner:** the scale is fixed, and a line over 200% is drawn flat at the top edge, with a small mark that says "more than 200%". *Rejected:* the scale that grows with the figures, as it was: one zone far over its limit pressed all the others flat at the bottom; the fixed one with a "full scale" switch.
- **Writer's defaults:**
  - *Home's chart of the last days too,* told to the owner before it was built: it is the same drawing, and a chart that is read in one place is read in the other.
  - *Under -100% likewise,* with "less than -100%": a zone that waters at a small deficit gets there after a good rain.
  - *Only the drawing stops at the edge.* The table for a screen reader and what the chart tells on a press have the real figure.
  - *One mark for each time a line leaves the scale,* in the middle of it. Words that would be on top of others are left out, their marks aren't.
- **Status:** Shipped 2026.12.9.
- **Features:** F-217, F-232.

### D-87 With many zones over many days the simulator's charts show one zone at a time
- **Decided 2026-12-28 by the owner:** when each zone has its own chart (D-84), buttons with the zones' names choose which one is shown, so there are three charts at most: today's and the two trials'. *Rejected:* all of them one under the other, as it was: up to nine charts with three zones, and more with each zone; a part to open and close for each zone.
- **Writer's defaults:**
  - *The same on a wide screen,* told to the owner before it was built: the results are compared for one zone wherever it is read.
  - *The buttons are those that choose whose nights are shown* (D-83), and the first zone is chosen at the start. The one chosen stays for the next runs.
  - *A result that hasn't the zone,* removed from the settings or added since, has no chart of it.
  - *What is said over the charts and the legend* are of the zone shown.
- **Status:** Shipped 2026.12.9.
- **Features:** F-217.

### D-88 Short questions, and a force is cancelled, not taken back
- **Why:** Home Assistant gives a question's title one line and cuts the rest with no sign of it. Four of the panel's titles were cut on a computer or a phone, in one language or both.
- **Decided 2026-12-28 by the owner:**
  - **A title asks in a few words and its text says the rest:** "Change to No limit?", with "Budget care goes from Balanced to No limit." before what that level does; "¿Terminar el simulacro?"; "¿Tanque lleno?".
  - **"End the watering now?" is "¿Terminar el riego ahora?".** *Rejected:* "¿Terminar ya el riego?", the writer's.
  - **A forced watering set for tonight is cancelled:** "cancelar", not "quitar". "Cancel the forced watering?" ("¿Cancelar el riego forzado?"), with "The forced watering set for tonight is cancelled. Tonight is then watered as planned." The panel, the logbook, the action's description and the manual say the same, also when a change of mode or of settings cancels it (it was "dropped"). *Rejected:* "Take back the force?" ("¿Quitar el riego forzado?"), the writer's.
- **The button beside it can't be Cancel,** which could then mean the watering: "Cancel the watering" and "Go back" ("Cancelar el riego", "Volver"). *Every question was checked for the same:* the two that end a watering or a dry run under way have "Go back" too; the others keep Cancel. The data says which (`no`).
- **Writer's default:** the questions are 360 px wide on a computer, not Home Assistant's 320: "Cancel the forced watering?" is 10 px too long for that. A phone gives them its whole width.
- **No entity, action or event changes its name or id.**
- **Status:** Shipped 2026.12.9.
- **Features:** F-232, F-233.

### D-89 Force now goes on whatever the window does, for 6 hours at most
- **Why:** pressed shortly before the window opened, "now" had only the minutes until then, so it was planned small and cut short, though the button's figure is the whole watering.
- **Decided 2026-12-28 by the owner:** force now should "ignore the time window, since the nightly irrigation will be done or ongoing".
  - **It waters all it owes,** past the window's opening and past its close. The regular night waits for it, and is then planned with what is left: often nothing. If there is no time left for it by then, the forced watering has taken its place: that night doesn't begin.
  - **What still limits it is as before:** the maximum dose per zone and night, the absolute maximum, the tank and its reserve, the rests and the controller's own limits.
  - **One that can't finish gives up 6 hours after the press** (`force.GIVES_UP_H`): a whole forced watering takes far less, so by then something is wrong, and it must not start by itself the next afternoon, when the water is back. It says so, with what was left, in the panel, in last night's line and as the alert, until the next night begins. *Rejected:* 24 hours; the close of the next window.
  - **Pressed while a watering is under way, it is refused:** "A watering is already under way. End it first, or wait for it to end." *Rejected:* adding it to that watering; queueing it after it.
- **Decided 2026-12-29 by the owner:** a stuck valve, or a valve that didn't close, before the window opens leaves the regular night as planned too: it waters once the fault clears, as in 2026.12.8. *Rejected:* those two faults use up that night (the reviewer's pick), which costs one skipped night.
- **Decided 2026-12-30 by the owner:**
  - **One that is stopped before the window opens for any other reason leaves the regular night as planned,** and Cut's question says so: "Only this one ends. The next night goes on as planned." Skip tonight is there for that night. *Rejected:* using up a night still hours away.
  - **The night a forced watering used up keeps its grey mark on Home,** and says that a forced watering took its place. *Rejected:* a drop on that night too, since water fell in it (the writer's pick); a mark of its own for forced waterings, on both days.
- **Writer's defaults:**
  - **One that is stopped once the window is open uses up that night,** whatever stopped it: Cut, a mode change, giving up, the controller, a valve. Cut says "Nothing more is watered tonight", and the regular night began a minute later. *Rejected:* only Cut does, which leaves the regular night opening valves right after a stop for the controller or a valve.
  - **One that gives up within 2 minutes before the window opens uses up that night too** (changed 2026-12-30, since 2026.12.10): the night began a minute later and took the alert away before anyone could see it. *Rejected:* keeping the alert through the night that follows, unlike every other alert; a longer margin, which costs more nights.
  - **A night used up never begins:** the forced watering stays the last night, so its alert and its last-night line stay until the next night that begins. The logbook and that day's mark on Home say that a forced watering took its place. *Rejected:* a night that begins and stops at once with a reason of its own (`window_taken`), which hid the alert after a minute.
  - **All its water belongs to the night it was pressed in,** also what it gives after the window opens or after midnight: the night's cap, the extra money and the rest night count it there.
  - **It is saved so that 2026.12.8 can read it:** giving up is kept as `window_closed` with its own name beside it (`core/stored.py`), for that release can't show a reason it has no sentence for. *Rejected:* a warning in the manual that the panel breaks for about a week.
  - **"Tonight" is as it was:** it waters in the window, with the window's end.
  - **Each zone's line under a press's figures says what cuts its water,** and nothing when it gets it all: the tank doesn't hold enough, there isn't time, or it is less than the shortest pass. It said "water about 744 L" beside 0 L when the tank was at its reserve. The settings' preview has the same line.
  - **The night a force took is no alert of its own:** someone pressed for it. It spends what was set for tonight (a skip, a force), as any night that begins does.
- **Status:** Shipped 2026.12.9.
- **Features:** F-233.

### D-90 The panel writes every figure as Home Assistant does
- **Why:** the panel mixed two styles, "12.345 L" beside "$ 1 240": litres by the user's language, money and the figures inside sentences as the integration writes them.
- **Decided 2026-12-30 by the owner:** "everything should follow ha and use formatter from ha".
  - **Every number, sum of money, percentage, date and time on the panel is written by one module,** `frontend/src/format.ts`, from what the user chose in their Home Assistant profile (number format, time format, first day of the week, language) and the currency of the installation. A change in the profile shows at once on an open page. A number is typed with the same decimal sign.
- **Decided 2026-12-30 by the owner, on money and on the texts that aren't the panel's:**
  - **Money is written exactly as Home Assistant writes a sensor of money,** decimals included, and in its look of the currency ("UYU 1,240.00"). *Rejected:* whole units, as first built; "$" as an exception.
  - **Its decimals:** Home Assistant has a setting for them only by entity (its display precision), and half the sums on the panel are no entity's: the budget, the plan's cost, a force's, the simulator's. So the panel has one of its own, `home.decimals`, for every sum. Empty, a sum that one of our sensors shows has that sensor's display precision, and the rest Home Assistant's two. *Rejected:* only the sensors' precision, which leaves sums beside each other that no setting reaches.
  - **The panel never shows a sentence with a figure already written in it:** each comes as its raw value in its place, and the page writes it for who looks.
  - **A notification has no sum of money:** the month's summary and the notice that its money is gone. They go to people whose format isn't known; the panel has the sums, and so has the event's data. The logbook has the same text.
  - **The debug traces have bare numbers,** with no unit and no currency: the names of a step's inputs have the unit. A test holds every trace the suite makes to it.
  - *Rejected, for the texts outside the panel:* leaving "$ 1 240" (D-96 leaves it in the plan's and the need's); "1240 UYU" everywhere; a table of separators by language; reading one user's stored profile; a number format for the notifications in the settings, or by recipient.
- **Writer's defaults:**
  - **The sensors of money suggest no precision any more:** they suggested whole units, and Home Assistant's two decimals are now theirs too. One chosen by the user stays.
  - **The module applies Home Assistant's own rules with the browser's `Intl`, as Home Assistant does.** It gives a panel no function for a number or a date, only one for an entity's state, and that one gives the bare number until its own texts have loaded, and is replaced each time more of them load. The options for money are the ones it uses there. A test in a real Home Assistant compares the two for each number format, both clocks and a sensor's changed precision. *Rejected:* making up an entity for each figure, to have its state written; copying Home Assistant's source.
  - **The integration marks the figures in what it tells the panel** (`⟦m:1240⟧`), and the panel writes each one as it arrives (`messages.Figure`, `marked`, and `written` in the module). A test fails if a figure reaches the panel unmarked. *Rejected:* looking for numbers in finished sentences, as until now, which found only litres and could take "Bed 2026" for a figure; formatting in the integration, which doesn't know the user's profile.
  - **A stored sentence keeps its plain text,** with its marks beside it, so an older release still reads it.
  - **Hours are the garden's,** also for a user whose profile shows their own time zone: the window is an hour at the garden. *Rejected:* the profile's time zone.
  - **As they were:** what has no user to ask: the text of the plan and of the budget against the need in the sensors, the repairs, the logbook and the simulation action's report; a setting given as YAML; small fixed numbers that are part of a sentence.
- **Status:** Shipped 2026.12.10.
- **Features:** F-232, F-217.

### D-91 After a start, a night waits a little for the sensors
- **Why:** many integrations load after this one, so for some minutes after Home Assistant starts an entity can be missing, unavailable or unknown. A night that began then watered a zone that its soil probe said was wet, a repair said that an entity didn't exist, and the hour of the restart was counted as one without data, for good: the recorder has it only once Home Assistant has started.
- **Decided 2026-12-30 by the owner:** build it: a short wait with an end, and nothing that is safety waits.
- **Writer's defaults:**
  - **A night that would begin waits until every input it reads has a value,** 5 minutes at most (`night.START_GRACE_MIN`, what the controller already had), counted from Home Assistant's started event; on a reload, from the reload, and only if one has no value then. After that it begins as before, and the logbook names what had none. *Rejected:* a setting for the time; waiting for as long as it takes, which a dead sensor would turn into no watering; beginning at once and deciding again when the sensor answers, which opens a valve that then has to close.
  - **A window that is about to close isn't waited past:** its night begins in its last minute. *Rejected:* letting it go by, with nothing to say why.
  - **Cut pressed during the wait uses up that night:** it begins, on what is known, and is cut at once, so the last night says "cut by hand". *Rejected:* doing nothing, as when no night is due: a valve opened minutes after Cut; marking the night as used up without beginning it, which would leave the night before as the last, with nothing about this one.
  - **A forced watering, a night under way, Cut, the tank, the controller's limits and the watch on the valves don't wait.** *Rejected:* holding a forced watering too: someone is there and asked for it now.
  - **The repairs about an input wait as long,** but only when Home Assistant itself starts: on a reload the entities are already there. The panel says "Just started" of what has no value yet, instead of a problem.
  - **The hours the recorder doesn't have yet are waited for with no limit** (`history.caught_up`, the recorder's own signal): they come a moment after the start, and until then the balance stands where it was. *Rejected:* the same 5 minutes, after which the hour would be lost all the same.
  - **The minute's step ends the wait.** *Rejected:* a timer and a listener of its own for each sensor; there is a step a minute already.
- **Status:** Shipped 2026.12.10.
- **Features:** F-224, F-221, F-003, F-040.

### D-92 A zone that is gone from the settings
- **Why:** "No such zone" came up on a page open on a zone removed elsewhere. Behind it, a removed zone's entities stayed in Home Assistant, its name was lost to the books, and another zone could open while its valve was still closing.
- **Decided 2026-12-30 by the owner:** build it: nothing raises that error to the user, and nothing of the zone is left behind.
- **Writer's defaults, for a zone removed or given another key:**
  - **What happened stays, and says so:** the runs, the money, the month's litres and the last night show it as "Lawn (removed)", by the last name it had (`State.names`). *Rejected:* dropping it, since the totals would no longer add up; its key alone, a number that says nothing.
  - **What was to happen goes:** tonight's part, its dryness, what it learned, its pause and skip, and its warnings, as before.
  - **Its entities go from the registry** at the next load (`entity.forget_removed_zones`). *Rejected:* leaving them as "no longer provided", for each to be deleted by hand; removing every entity a load doesn't give, which would take the name and the area someone gave to one that comes back.
  - **Its open valve is closed, and nothing opens until it has.** One that can't be read any more holds the others only as long as its run could last (`guard.orphans`): its entity may be gone with the zone. *Rejected:* waiting for it to be read again, which might be never. The settings refuse to remove a zone that waters, so this is for options changed behind them. The pass isn't booked, as before: no zone is left to work out its litres.
  - **A settings page open on it** says that the zone isn't in the settings any more, drops what was typed for it and goes to the list. A simulator's trial with it was already refused in words.
- **Status:** Shipped 2026.12.10.
- **Features:** F-225, F-232.

### D-93 Something stored that can't be used is named, and the rest goes on
- **Why:** a stored setting that is empty stopped the whole integration, with the panel empty. A damaged part of the state stopped it too, with nothing named, or failed later.
- **Decided 2026-12-30 by the owner:** a repair and the panel say which one, with what to do; the integration goes on with what is safe, and waters nothing on a value it can't trust. It replaces F-226's "all that is refused stops the setup".
- **Writer's defaults, the settings and inputs:**
  - **The last ones that worked are kept** in the state at each good start, and run while the stored ones can't be used, so every figure stays right. *Rejected:* a default in the place of an empty value: a budget or an area nobody typed would go into the balance and the books.
  - **The mode is Off meanwhile,** and the one it was comes back by itself (`State.held`). Choosing another is refused in words. *Rejected:* watering on with the last ones that worked: the person may have changed that very value. *Holding only the zone it is about:* the money and the night's limit are shared by all the zones.
  - **Off can be chosen meanwhile, and then it stays Off** (the owner's, 2026-12-30). The alert, the repair and the panel say which of the two will happen. The mode shows Off already, so a list has nothing to choose: the panel's warning has a button for it, **Leave it Off**. *Rejected by the owner:* refusing Off too, with Live coming back all the same.
  - **What is only shown or told** (`home`, `notices`) holds nothing.
  - **With none that worked, the setup stops** with its repair, as before: the first start, or the update that brings this.
- **Writer's defaults, the state:**
  - **It is read part by part** (`stored.PARTS`), and an empty value isn't taken for one where the code needs one, nor a moment without its time zone. A part that can't be read starts over; of a list, only the entries that can't be read go. How dry each zone is gets worked out again from the station's last 30 days.
  - **When watering rests on the part, the mode is Off until the person chooses it again,** which also ends the repair. *Rejected:* going on with a tank taken for full, or a month's money taken for unspent; asking in a repair with a button, when choosing the mode says the same. **It outlasts the settings' own fault:** when both are damaged, putting the settings right doesn't bring the mode back.
  - **When it is which valves we opened that can't be read,** one still open is closed by the controller's own run limit, and the alert says what was lost. *Rejected:* closing every zone's valve that is on: someone may be watering by hand, and only a valve we opened is ours to close.
  - **The rest** (what meters and probes taught, the last days' weather, the notices) starts over, and is told in a repair that can be dismissed.
- **What it covers:** any setting that is empty, missing, of another kind, out of its range, unknown or at odds with another; any input that isn't an entity; any part of the state that is empty, missing though every release has kept it, or of another kind; a store that is no state at all. **What it doesn't:** a store file that isn't JSON, which Home Assistant itself sets aside and tells in a repair of its own; the integration then starts as new. Nor a text of the right kind with other words in it (a sentence's name, a reason): the panel shows nothing until the next night, and it says so in the log. *Rejected:* taking one it doesn't know for damage, since a newer release's would then turn the mode Off on going back.
- **Status:** Shipped 2026.12.10.
- **Features:** F-226, F-236.

### D-94 A deficit under 0 says how much water there is to spare
- **Why:** after rain a zone's deficit goes under 0, down to its `surplus_mm`, and the summary said "no hace falta (-3 de 8 mm)". A bare minus makes the reader work out what it means.
- **Decided 2026-12-30 by the owner:** never a bare negative. Over: "sobran 3 mm" ("Lawn: no hace falta (sobran 3 mm)"; on its card, "Sobran 3 mm"). Short: as before ("5 de 8 mm"; on its card, "Déficit 5 de 8 mm"), and exactly full is that with 0. In English, "3 mm to spare".
- **Rejected by the owner:**
  - *"Suelo lleno":* it reads badly.
  - *"Faltan 0 de 8 mm" with what is over said apart:* two figures for one thing.
  - *No figure at all when it is over:* how much there is to spare is worth knowing.
  - *Saying that the soil is at its maximum, or that the rest of the rain drained away:* it isn't what was asked, and raises a question.
  - Earlier, "le toca"; and "sequedad", which wasn't understood.
- **Writer's defaults:**
  - **One function has the words,** `messages.deficit`, for the verdicts, a night that is over ("sobraban 3 mm"), what a force would do, the money's notice, the soil probes' alert and line, a short night's split and the zone's card. The panel gets the sentence and has no rule of its own.
  - **What is stored is the figures,** and the words are chosen when it is shown. So 2026.12.9 reads the nights stored by a later release, and the nights it stored are said right after the update. *Rejected:* a reason of its own for a zone with water to spare: 2026.12.9 has no words for it, and its panel would show nothing.
  - **What rounds to 0 is 0,** neither "-0" nor "0 mm to spare".
  - **The sensor's state stays the signed number,** and so does the trace, which is for working things out. The chart keeps its scale from -100% to 200%, with its line "Under 0% it has water to spare" (D-75).
- **Status:** Shipped 2026.12.10.
- **Features:** F-002, F-004, F-232.

### D-95 The last rain and the last watering on Home
- **Asked 2026-12-30 by the owner:** "dashboard improvement: ultima lluvia, ultimo riego". The rest is the writer's:
  - **Two figures more,** `last_rain` and `last_watering`, beside the six of D-73. They are the default of the third and fourth, so Home has them after an update unless something else was chosen there; "none" takes one off. *Rejected:* a card of their own under Tonight, a sixth part of Home that no setting takes off; a line for each in the zones' card, where the rain is no zone's.
  - **Each zone's own last watering is a line in view,** under its deficit: when, how much in litres and mm, and whose. It was folded under "More about" (D-73).
  - **The last rain is how much fell and when it ended,** from the rain source in use. While it rains, how much has fallen so far. Its hours are kept as the balance counts them, with what the gauge has risen since. It ended when the gauge last rose, to the minute; after a restart in that hour, or by the forecast, with the hour. With no gauge it says that it is by the forecast.
  - **Six hours without rain end one:** what falls later is another. **Under 1 mm isn't told,** as on the days' marks: a few drops don't take the last real rain's place.
  - **It rains now** when the gauge says so as it does for a night's wait (`rain_min_mmh`). A gauge with only its daily total must have risen in the last 30 minutes too, or a shower would go on for an hour on the page. By the forecast, when the hour has that much.
  - **Whose watering it was:** a regular night's, a forced one's or someone else's. Those of the same night and kind are added up; someone else's are never added to ours. After 30 nights, when the night itself is no longer kept, all its litres are added up and it says no kind, unless every run of it was past the month's money, which only a forced one is. *Rejected:* keeping the kind on each run, a new part of the ledger for a word that nobody needs a month later.
  - **A dry run's night is no watering:** no valve opened. *Rejected:* showing it with "(dry run)": the last real one would be gone from view.
  - **Going back is safe:** a default isn't stored, 2026.12.9 ignores the rains kept, and what it had stored is read as it was. Until the first rain after the update, the last one is known by its day only.
- **Status:** Shipped 2026.12.10.
- **Features:** F-232.

### D-96 Sums of money in the texts outside the panel
- **Why:** D-90 left open the sums in the sentences that the integration finishes itself, for the sensors, the logbook and the repairs.
- **Decided 2026-12-31 by the owner:**
  - **The plan's cost in the summary sensor, and the budget against the need** (the attributes `need`, `need_hint` and `hint`, and its line in the logbook each month) **keep their sums, written with "$"** ("$ 1 240"), as they were.
  - **The repair that says that the month's money is gone stays as it is.**
  - *Rejected:* leaving the sums out, as in the notifications; bare numbers without a sign.
- **For later:** nobody's number format is known where these texts are written, and `home.decimals` is the panel's. If they can one day be written as Home Assistant writes money, the place to change is `messages.money`, which has a note.
- **Status:** Shipped 2026.12.10: nothing changed in what they say.
- **Features:** F-068, F-228, F-230.

### D-97 The panel says what a learning soil probe waits for
- **Asked 2027-01-01 by the owner:** "The front should say when waiting." A probe said "used; still learning its soaked and dry readings", with no word on why, on what it waits for or for how long. It was also untrue: a probe that lacks a point counts for nothing. The rest is the writer's:
  - **A short line on the zone's card while it is closed** ("Soil probes: drying, 6 of 9 mm"), and the whole of it beside the probes. *Rejected:* only beside the probes, two presses deep, where nobody would look for it.
  - **A wait is said once for the probes that share it,** since a zone soaks and dries as one; with their names only where a zone's probes differ. *Rejected:* the same sentences under each probe.
  - **About when it gets there** goes by the evaporation the plan last read for the days ahead, and by the month's normal without one. It is a day, never an hour, and none past 30 days. *Rejected:* a forecast asked for this alone.
  - **Points the wrong way round are their own case:** waiting never solves them, so it says what to do.
  - **Each probe's points are in view there always,** typed or learned, also once it counts.
  - **The button to type them is for administrators,** as every way to the settings.
- **Changed by D-98:** the stages, as a probe learns a line now and no longer two points. What ended a dry-down isn't kept or told any more, as nothing is lost when one ends.
- **Status:** Shipped 2027.1.0.
- **Features:** F-221, F-232.

### D-98 A soil probe learns a line as the soil dries, and no longer two points

- **Asked 2027-01-01 by the owner:** "Do what is best. Maybe you can do an initial guess then recalibrate.", then "Or maybe you can use more data to calibrate." The rest is the writer's.
- **Why:** the two points of F-221 failed twice over. Soil that drains fast still reads far above its level 12 hours after heavy rain, so full soil was later read as dry. And the dry point needs a whole dry-down to the due mark with nothing wet in between, which where it rains every few days doesn't come for weeks.
- **Decided:** reading = full − slope × balance, fitted over every hour in which the soil only dries; a first line early, with a part of the trust, and all of it once there is enough drying behind it; from the recorder's past at once where there is one. F-221 has the rules.
- **Measured** on made-up soils, 20 seasons of 120 days in each of 16 cases (a soil that drains hard, a slow one, a balance or a gauge that is off, a noisy, a flat and a moved probe), at trust 80 %. Water wasted (mm) plus thirst (mm-days more than 2 mm past the due mark), all cases added: no probe 347, 2026.12.11 440, two points with both their faults mended 296, the line 230. With rain every day and a half, a probe counts by the tenth day in 92 % of seasons, against 20 % in 2026.12.11.
- **One case is worse than 2026.12.11:** with a balance 25 % low the lawn's thirst is 72 mm-days against 57. Two points learned too soon made a probe read dry, which happened to help there. Without a probe it is 143.
- **Its limit, told on the panel and in the manual:** the line is fitted to our own balance, so it can't tell that the balance's own scale is off: a wrong `kc` stays wrong. It puts right a part of the rain that the gauge missed (wasted water 9 mm against 17 without a probe, with a gauge that reads 70 %). It saves nothing where someone waters by hand without our knowing (47 against 45 mm, every ten days): that water comes in the middle of a dry-down and bends it. *Not tried:* ending a dry-down when the reading jumps up with no water known.
- **Rain that went unknown** stops the learning until a soaking, or for a week (`ADRIFT_FOR`): about what a zone takes to dry from full to its cap in summer. Until a soaking alone, one gap could block a probe for months, as a dry run waters nothing and heavy rain is rare; and the past has every gap of four months in it, and the time before a young gauge's first figure. The price, when a storm did fall in the gap, is water wasted in the season, in mm, against waiting for the soaking: 15.4 against 8.1 in a summer with rain every 6 days, 26.5 against 13.1 in a dry one, 2.4 against 2.0 with rain every 3 days, and 28.1 against 7.8 on paper in a cool season's dry run, where a zone takes longer than a week to dry. With no probe: 16.4, 23.5, 6.8 and 63.4. Not waiting at all: 18.5, 27.8, 6.7 and 48.0.
- **A probe in two zones** has a line in each. *Rejected:* refusing the setup, which 2026.12.11 takes.
- **Rejected:**
  - *After missing rain, a settled line waits for the soaking and only a younger one for a week:* better while the probe stays where it is (148 mm wasted over 14 cases, against 257), but a probe moved after the gap keeps its old line until a soaking, which may not come: the zone is watered too late for the balance to get back to full. Where it then reads 4 mm too wet the lawn's thirst is 10.7 mm-days against 5.5, and at 10 mm 44 against 6.6 (48 against 7.0 with light rains only). Ending the wait after 30 days leaves 26 at 10 mm; ending it when probe and balance are far apart leaves 8.6, but still 10.2 at 4 mm, and keeps a third of the gain. Water wasted after a storm that no gauge saw is the smaller harm.
  - Two points with the soaked one taken later: no single hour suits both a fast and a slow soil, and the dry point still doesn't come.
  - Leaving it as it was.
  - *Draining told from drying* by how the reading falls against evaporation (a plateau, a drift in time): at most 0.3 mm better than 24 hours flat, and less steady when a reading swings with the day's temperature. 12 hours is too short, and 48 loses most of the data. In a soil that drains for days 24 hours is still a little early, which leaves it about as good as two points there.
  - Hours with the balance at 0 or more alone, with no day's wait: after a small rain the soil drains with the balance already above 0.
  - Trust lowered by how far the readings scatter: it left good probes half heard, and a lawn with a low balance thirstier (114 against 72 mm-days). Scatter only leaves a probe out, past 4 mm.
  - A cap on how far under the balance a first line, or any, may pull the deficit used: no help with a balance that reads low, and more water wasted with one that reads high (83 against 71 mm).
  - Older drying never fading: a little better while nothing changes, nearly four times the waste after a probe is moved.
  - Our deficit sensor's own past as the balance: the probes are already in it.
  - The old points as a first guess: both are wrong to the same side, and a first line takes days.
  - The past from before the install: waterings then aren't known.
- **The confidence that D-41 found cumbersome** is back inside, as a part of the trust that grows by itself: there is nothing to set.
- **Status:** Shipped 2027.1.0.
- **Features:** F-221, F-232.

## Open questions

None are open: D-71 settled the last ones. A new question takes the next id, Q-129, and is for the owner unless marked.

## Code vs docs disagreements

Found at 0.6.0. The code is right; the doc needs fixing. Ids are never reused; a missing number is retired.

| Id | Where | The doc says | The code does |
|---|---|---|---|
| X-1 | `custom_components/sprink_o_matic/__init__.py` docstring | "This build is B2: read-only … no actuator and no notifier" | **Resolved** at the move to this repository: the docstring now describes Off and Dry run, with `actuator.py` and `notifier.py` gated shut. |
| X-2 | `core/state.py` module docstring | lists `preview(state, settings, night, inputs)` | There is no `preview`. It is `begin_night` (and `plan` for the hourly preview). |
| X-4 | Modes | "Coming back in Live sends one notice (`report.after_restart`)" | `runtime.async_start` logs `restart.live` directly. `report.after_restart` is unused, and nothing is sent (notifier not built). |
| X-6 | `state.plan` vs `night._wait` | the plan is "the same night simulation" | When the controller's per-run limit is unknown, the plan assumes 15 min (`limit_min or 15`), while the real night waits (`no_limit`). The plan can show passes a night wouldn't run. **Resolved** with D-42's run maximum (built, not released): neither the plan nor the night reads the controller's limit. |
| X-7 | The actuator's planned refusals (minutes ≤ limit, other zone closed, controller online, ceiling not passed) | described as the actuator's checks | Not in `actuator.py` (B4 not built). Today only the mode gate exists. |
| X-8 | Dry run "waits as Live would" | implies Live-equivalent decisions | The planner's `last_night` check never fires from dry-run nights (Q-9), and the controller's daily limits never trip on paper (F-219). **Kept so by D-60:** the dry run has no memory between nights (Q-9), and F-219 is dropped: the integration's own absolute maximum binds on paper and in Live alike. |
| X-9 | `core/planner.py` `_advice` | advice is shown to the user | `begin_night` returned the advice, always none since the shares went (F-202), and the runtime dropped it. **Resolved** in 2026.12.5: removed; F-067's advice is a repair made in `core/uneven.py` (F-215). |
| X-10 | `manifest.json` `documentation` | — | **Resolved** at the move: it points at this repository. |
| X-11 | `README.md` | — | **Resolved** at the move: the README holds no house-specific values or names. |
| X-12 | `planner._if_watered` vs the night | "if it watered" gives the night's passes | It sizes the passes from the litres and the controller's limit but not from the window's end, so a long night can show more passes than the window lets run. |
| X-13 | FEATURES.md F-099 | "Bad settings are refused with the reason" | Only what `Settings.from_dict` checks is refused. `budget.reading_day` outside 1–28 passes and then fails at start or in the money sensors; `window.start` after the end passes and never waters; zone keys aren't checked; a tariff whose last block isn't `inf` passes and fails once a month's total exceeds it. F-099 now says so. |
| X-15 | F-064 | The care levels keep their meaning "under all three options" of `budget.spread` | Strict, Normal and Relaxed give the same limit under `calendar`: it divides the money by the nights left, and estimates no need. Relaxed is also the same as Normal without `budget.rain_normal`. The code is right: **resolved** 2026-12-24 in F-064 and the manual, and the panel says it by each option (D-71). |
| X-14 | `core/model.py` `TankSettings.capacity_l`, and the manual's setup page | `capacity_l` is required | Settings without it don't load, but `capacity_l: null` loads. The tank's arithmetic then fails (`TypeError`) once the tank has been counted full: after the Tank full button or, with `fill_lpm` set, from install. Found 2026-12-17 by a probe of `core/tank.py`; F-227 fixes it (decided, D-60): a tank's size is required and above 0, and an unlimited supply is the default. |

## Changelog of design decisions

Each row is as written on its date: what it calls "not released" may have been released since. [FEATURES.md](FEATURES.md) says which release has each feature.

### Decisions of this round (2026-12-17)

The owner decided, in one day:

- **Design E's core** (D-27–D-30): one money pool, a weight per zone, a short night split by weighted water-filling, and a nightly limit calculated from the budget.
- **Blocks** (D-31, D-32, D-42): the longest continuous watering is the integration's own setting, per block, filled up to the maximum, with a short gap between zones; no controller limit is read.
- **The join rule** (D-33): a nearly-due zone joins from 80% of its due mark.
- **Budget versus need** (D-34): a budget below the need is a choice, shown as one; the feature that shows it (F-228) shipped in 2026.12.5.
- **Raining now** (D-35): the flag counts only with rain measured.
- **Making the money last** (D-36, D-38, D-39): one selection, `budget.spread` = `expected` (default for new installs), `calendar` or `pacing`; a notice when the month's money is gone and a top-up are proposed with it.
- **Rest nights** (D-37): a setting, default 1, as today.
- **The watering window** (D-40): the design accepted as proposed.
- **Soil probes** (D-41): one setting, probe trust, default 80%.
- **Setup** (D-42): the site from Home Assistant; rain from a sensor or the forecast; a 15-minute wait, once a night, for a controller that can't be reached; repair issues; a form per settings group.

Statuses: features marked "decided in part" have the owner's core and proposed details. The open questions are under [Open questions](#open-questions).

| Date | Decision |
|---|---|
| 2026-12-15 | Automation design and implementation plan; the YAML package drafted. |
| 2026-12-16 | D-01 custom integration; D-02 Smart Irrigation as oracle; D-05 modes and restart rule; D-08 12 months from install; D-12 estimated flows; D-19 English ids; D-20 house values out of code. |
| 2026-12-16 | D-14 wind limits as options, from replays; D-15 rain skip, from replays; D-24 another valve during our pass stops the night (B4). |
| 2026-12-16 | 0.3.0 B3 Dry run installed; 0.4.0 the plan before the night (D-22). |
| 2026-12-16 | 0.5.0: D-16 soak after every pass; D-18 decision trace. |
| 2026-12-17 | 0.5.0 trace v2: objectives and distribution first, no short-circuit (D-18). |
| 2026-12-17 | 0.6.0: D-16 pause = max(minimum, factor × pass); `if_watered` sized like the night. |
| 2026-12-17 | D-17 no overlap setting for picking splits. D-23 designs A–E; E proposed, not decided. |
| 2026-12-17 | This doc set (FEATURES, ARCHITECTURE, DESIGN, DECISIONS). |
| 2026-12-17 | 0.6.0 was the last pre-public build. Public releases use CalVer (`YYYY.M.N`), from `2026.12.0`. |
| 2026-12-17 | The user manual (`docs/manual/`). F-220 (the irrigation window of my choice) proposed, Q-14–Q-21; X-13. |
| 2026-12-17 | D-25: the window may cross midnight and follow sunrise or sunset with offsets (owner). F-220 redesigned on it; Q-14–Q-16 settled, Q-21 superseded, Q-22–Q-26 added. |
| 2026-12-17 | D-26: keep our own engine; the dryness source becomes a per-zone choice, and probes enhance the own calculation (owner). F-221 proposed, Q-27–Q-39. |
| 2026-12-17 | Setup improvements from the owner's list: F-222–F-226 proposed, Q-40–Q-46. Roadmap view added to FEATURES.md. |
| 2026-12-17 | D-27 design E accepted: one pool, priority as a weight, equal by default (owner). D-28 the nightly limit calculated from the budget, a contingency ceiling empty by default, catch-up × 1.2 and + 20 min (owner). D-29 weighted water-filling on dryness (owner). Q-1, Q-2, Q-3, Q-5 and Q-12 settled; Q-47–Q-56 added. F-227 water supply, tank or unlimited, proposed from the owner's request; X-14. |
| 2026-12-17 | D-30: the per-zone setting is called weight, not priority (owner); the manual page "How a short night is split" added. |
| 2026-12-17 | D-31: the longest run is a setting of the integration (owner); the controller's limit must be at least the run plus a margin. Q-8 settled, Q-57 added. Weight examples use 2 : 1 and 3 : 1. |
| 2026-12-17 | D-32: the maximum is per block of continuous watering, full-first, with a short gap in seconds between zones and the long wait only after a block (owner); changes D-31. Q-6 settled; Q-57 reworded; Q-58–Q-67 added. |
| 2026-12-17 | F-203 join rule: the owner's conditional yes at 80% of the due mark, configurable, pending the numbers; Q-4 reworded, Q-68 added. |
| 2026-12-17 | D-33: the join rule decided at 80% of the due mark, configurable, after the numbers (owner); Q-4 settled. D-34: a budget below the need is a choice and is shown as one (owner); F-228 proposed, Q-69–Q-75. |
| 2026-12-17 | D-35: "raining now" counts only when rain is also measured, at a configurable minimum (owner); F-036 changed, F-224's row updated, F-229 parked as a note; Q-44 extended, Q-76–Q-78 added. |
| 2026-12-17 | D-36: "watering nights left" chosen as the waterings expected, from the forecast then normals (owner), pending a hot-month check; F-200 says what the forecast input gives and lacks; Q-47 reworded, Q-79–Q-81 added. |
| 2026-12-17 | D-37: the nights a zone rests after watering become a setting, `waits.rest_nights` 1 (today), 0 = off (owner); F-005, F-064, F-200 and F-207 follow; Q-82 added. |
| 2026-12-17 | D-38: "watering nights left" a setting with both modes, B by default; a notification when the month's money is gone and a top-up for the month with its mode chosen, B preselected (owner). Q-47 settled; Q-81 reworded; F-230, F-231 proposed; Q-83–Q-86 added. Q-50 stays open. |
| 2026-12-17 | D-39: making the month's money last is one selection, `budget.spread` = `expected` / `calendar` / `pacing`, never stacked (owner); pacing is its own option, not A; existing installs keeping `pacing` is proposed (Q-87). Q-50 settled; Q-87, Q-88 added. |
| 2026-12-17 | D-40: the watering window's design (F-220) accepted with the proposed answers (owner); Q-17–Q-20 and Q-22–Q-26 settled; F-220 decided, not built. |
| 2026-12-17 | D-41: soil probes with one setting, probe trust, default 80% (owner); F-221 reworked and decided, not built; the elaborate design rejected. Q-27–Q-36, Q-38, Q-39 settled or dropped; Q-37 reworded; Q-90 added. |
| 2026-12-17 | D-42: the setup questions (owner). Q-40, Q-44–Q-46 accepted; Q-41 changed (rain from a sensor or the forecast), Q-42 changed (the run limit is the integration's own; no controller limit needed), Q-43 changed (wait up to 15 minutes once, then stop). F-222–F-224 and F-226 decided, not built; D-31's requirement goes; Q-57 settled; Q-58, Q-61 reworded; Q-91–Q-97 added. |
| 2026-12-17 | D-43: the block maximum counts watering time only; the gaps between zones don't count (owner). Q-59 settled. |
| 2026-12-17 | D-44: rest nights are one general number (default 1, 0 = off) with an optional per-zone override (owner). Q-82 settled; Q-111 added. |
| 2026-12-17 | F-232 proposed: a panel of its own with simple, advanced and debug views, after research into Alarmo's and Smart Irrigation's panels and Home Assistant's alternatives (owner's request). Q-98–Q-110 added. |
| 2026-12-17 | D-45: the panel decided as proposed, read-only first; Q-98–Q-110 settled (owner). |
| 2026-12-17 | D-46: the top-up suggests 2 proper waterings and is given from a panel view that shows the month and the last 12 months first; the notification opens it (owner). Q-84 and Q-86 settled; Q-112 and Q-113 added. |
| 2026-12-17 | Review of D-45 and D-46: F-232 decided in part (the rest proposed); the top-up is an integration action any user can call (Q-114); "yearly" read as the last 12 months (Q-115); the 12 months' room depends on Q-85; research table corrected; mock-ups made consistent. |
| 2026-12-17 | D-47 (the top-up and the mode for administrators, enforced by the integration), D-48 (the last 12 months), D-49 (top-ups are extra, apart from the 12-month ceiling) and D-50 (the per-zone override rule; the join threshold general for now), all the owner's. Q-68, Q-85, Q-111, Q-114 and Q-115 settled. |
| 2026-12-18 | The irrigation window of my choice built, not released (F-220, D-25, D-40): each edge a clock time or a sun event plus an offset, with a clock limit; the night begins at its window's start (a missed one late, on the minute step inside the window). Q-17–Q-26 built as decided; Q-116–Q-119 added for what the build chose. After review: a pass across the month's turn is billed to the month it started in, a night with no sun times no longer hides last night's, the simulator doesn't run the night before its range, and the window is saved in 2026.12.0's shape where it can be. |
| 2026-12-18 | Blocks built, not released (F-204, F-205): `core/blocks.py`, the zone gap `waits.zone_gap_s` (default 30 s). Q-52 and Q-60–Q-64 built as proposed, Q-66 in part, and marked; Q-65 not yet (comes with Live). |
| 2026-12-18 | Soil probes built, not released (F-221, D-26, D-41, D-50): `core/dryness.py`, the blend read where the dryness is read, the probe trust in Configure and as a number, the deficit sensor showing both values, two alerts and a log line. Q-120–Q-123 added, as built; Q-37 and Q-90 stay open. Window follow-ups: a night with no start and no sun after a window over a day now begins (and stops) next in line. After review: readings outside 0–100 % or not in % are no reading, an unavailable probe stops counting at once, and probes taken off (or a zone removed) leave nothing in the blend; F-221 says plainly that a probe can water a zone the balance would not, and how far. |
| 2026-12-18 | D-51–D-55, the owner's: events on the bus, a blueprint and one optional plain-text safety message (D-51), sent for three things (D-52); another valve in the gap between zones stops the night (D-53, Q-65); a valve that doesn't report closed is switched off every 30 seconds for 2 minutes, then the night stops (D-54, Q-66); force irrigate decided in part (D-55, F-233). Live built, not released (F-082, F-210–F-212): the actuator sets the zone's optional run-time number to the pass's minutes rounded up, then switches the valve on, and switches it off to close; Live offered, an administrator selects it (D-47; an automation's call, which has no user, may too); our own passes booked as "auto". F-213 not built. After the gate review: every valve we open stays ours until seen closed and is switched off whenever it reads on with no pass of ours running, in any mode (`core/guard.py`); leaving Live cuts the night first, while still in Live; disabling or deleting the entry closes ours; a dry-run night sends nothing; the restart message waits for Home Assistant to have started and a reload sends none; the run-time number must be in minutes; the safety action must be `notify.*` or `script.*`; a zone without a run-time number raises a repair in Live. After the re-review: a valve we switched on that never reported on is ours only until its pass could have ended (G1: never the owner's later watering); ours is watched and closed by the entity we switched on. |
| 2026-12-18 | D-56, the owner's: force irrigate's figures on a sensor per button, the cap always, every user may press, the top-up dropped for Force full with an optional amount, the dry run simulated. F-233 built, not released, with the writer's defaults (Off unavailable, now at any hour, now refused while a night runs, the holds kept, tonight as the next night not begun) recorded in D-56; F-231 dropped; Q-112 and Q-113 settled. |
| 2026-12-19 | Force irrigate's figures for an amount (F-233): the action `sprink_o_matic.force_figures` answers them before the press, and the "tonight" sensor shows them once set. Before, the sensors ignored the amount. A separate action, not a "dry" option on `force`: an option forgotten would water. The figures read the soil probes as the press does (one read, `Runtime._probes_read`), and the sensors follow the dryness within a minute: before, both used the probes' value of the last hourly step, and could say far less than a press watered. |
| 2026-12-19 | Read-only users can't force by any way (D-56, the owner's): the integration's actions that act refuse them by one check, `actions.py`, as Home Assistant does for the buttons. |
| 2026-12-19 | D-47 revised by the owner: budget care, YOLO included, is for every user ("leave open"); only the mode stays administrators-only. |
| 2026-12-19 | D-57, the owner's: what asks first in the panel, one force page, Home Assistant's look, a short first page. The panel's data built for it (`core/view.py`), not released; the page itself not yet. |
| 2026-12-19 | The panel's simple view built (F-232, D-57), not released: a short first page (alert, tonight, zones, Force…), last night, the money and the tank a page each, the four force choices and each one's own page with Force full's amount; skip and pause act at once, every other press asks first; refused presses greyed with the reason. Lit and TypeScript in `frontend/`, built by CI and the release workflows (the release fails before tagging if the build does); browser tests on every recorded scene. |
| 2026-12-19 | The panel's debug view built (F-232), not released: for administrators, from the existing `debug` and `ledger` commands; traces, inputs, gaps, runs, raw state, read on open and on Refresh. The 48-hour balance and the budget tabs of the mockup are left for a command of their own. |
| 2026-12-19 | D-58, the owner's, one question at a time: the nightly limit in litres, minutes shown beside it (Q-48); No brakes without the nightly limit, keeping the month and the year (Q-49, Q-88); a mandatory absolute maximum per night with a default, dismissable warnings and an error when reached (revises D-28); the minimum part, with all zones watering when every part is under its dose (Q-51); rounding as proposed; no rest after a cut night, after a replay (Q-7, F-207); extreme keeps only F-008 and suggests Force full or a weight (Q-53); the advice rewritten for weights, dismissable (Q-13); evaporation ahead as proposed (Q-79, Q-80); no special case on update (Q-87). Not built. |
| 2026-12-20 | Design E built, not released: one money pool (F-202; old `share` and `share_extreme` refused, no migration, D-59), a weight per zone and weighted water-filling with the minimum part and rounding (F-201, F-206), the join rule at 80% (F-203), the nightly limit in litres with `budget.spread` and the evaporation ahead (F-200, F-064, D-39, D-58), the absolute maximum per night with its warnings and error, No brakes and YOLO as D-58, no rest after a cut night (F-207). The choices not decided are listed as writer's defaults under F-200, F-201 and F-203. F-066's suggestion and F-067's rewrite not built yet. |
| 2026-12-20 | D-60, the owner's, one question at a time: Q-95 moot by D-59 (existing installs need no special handling); the supply unlimited by default, a tank with a level sensor, a fill flow sensor or a fixed rate (F-227, Q-54–Q-56); zone keys internal and by number, every zone named (F-225); budget versus need settled (F-228, Q-69–Q-75) with a summary notification, F-234, new; F-219 dropped (Q-11); the simulator as built (F-217); no dry-run memory (Q-9); overspray removed (Q-10); a water-balance sensor as a probe input (Q-37); the block maximum's 15 minutes kept, with a table by soil and sprinkler type (Q-58); soil and sprinkler type for suggestions, F-235, new; the controller's delay explained only (Q-67); no guard (Q-81); budget gone at most twice a month (Q-83); missing rain doesn't block watering with probes (Q-90); 23 questions accepted as suggested. No question left open. Docs only; the new rules are not built. |
| 2026-12-20 | Overspray removed (D-60, Q-10, F-023), not released: `overspray_to`, `overspray_pct` and the credit code are gone; stored settings with them are refused (no migration, D-59). |
| 2026-12-20 | Budget gone built, not released (F-230, D-38, D-46, D-60): the event `budget_gone` at a window's start, at most twice a billing month, the second only after money was added (writer's default: a forced night's extra litres grew or the cap rose); quiet in the month's last 2 nights, in Off, on a forced night and in YOLO; `budget.notify_gone` (on), summary `budget_gone_at`, the logbook, in the blueprint's defaults; its `url` opens the panel's Force full page (`?page=force`). F-066's suggestion built with it (D-58): a repair while "extreme" is on, ignorable for that spell, the Ignore kept over reloads. The wording stays a writer's default. |
| 2026-12-20 | Q-76 and Q-96 built, not released (D-60): measured rain at the minimum makes the night wait by itself when no raining flag is set (`rain.MEASURED_ALONE_WAITS` removed), with the help text "if your gauge is in a sprinkler's spray, set a raining flag or move it"; a run closed more than a minute before its end, not by us, is booked as open, shown (alert `run_ended_early` until the next night, a logbook line, the trace), and the block goes on with the next zone after the gap, the zone's rest in a later block. |
| 2026-12-20 | Zone keys by number built, not released (F-225, D-60): `zone_<n>`, never in the forms; a changed key refused in YAML; a name of its own required; entity ids from it. Writer's defaults in F-225. |
| 2026-12-21 | Water supply built, not released (F-227, D-60): `supply.type` unlimited by default (no tank count, wait, reserve, Tank sensor or button); a tank counted by a level sensor, then a fill flow sensor (F-073's refill watch), then the fixed rate, each falling back to the next; the form refuses a tank without its size or a way to count it. Writer's defaults in F-227. The meters (F-214), the coverage warning (Q-73) and F-067 not built. |
| 2026-12-21 | D-62, the owner's: dismissed warnings stay dismissed for good per kind and zone, their entries kept up to date, in one list in the panel with Restore; F-067 judges every weight and is a dismissable repair; the money gone and the settings' coverage stand as repairs too (coverage saved past its warning goes straight to the list); the night that reached the absolute maximum asks each night; a weekly reminder through the notify action. Built, not released, with the writer's defaults listed. |
| 2026-12-21 | D-61, the owner's: the coverage warning as a settings check now (built with F-227, not released: an average day of the hottest month against the window and the tank, warned once in the tank and window forms) and the nightly warning later with F-228. |
| 2026-12-21 | D-63, the owner's: water meters (F-214, F-073): a running total, a flow or both; a run's use from the zone's own meter, else the supply meter's difference; outliers by the median and the scaled MAD of the last 20 runs, credited at the normal rate while the money counts the real total; 3 outliers in 5 runs, or 3 silent runs in a row, raise a dismissable repair; the house's month from the supply meter. Not built. |
| 2026-12-22 | Q-37 and Q-90 built, not released (F-221, F-008, D-60): another integration's water balance (mm, cm or in) is a kind of soil probe, with no points to learn and a per-zone "negative is dry"; a zone whose probes count, of either kind (the owner's choice), and alone say it is due, waters when rain totals are unknown; the others are held and named in the alert. A rain total is refused as a probe. While rain is unknown no dry point is learned. Writer's defaults and the options rejected in F-221. |
| 2026-12-22 | D-62, the owner's: a dismissed coverage warning comes back when coverage is 10 points or more below the figure it was dismissed at; at 100% its entry leaves the list; a new entry short of coverage is warned from day one; the weekly reminder goes on Wednesday, not Monday. Built, not released. |
| 2026-12-22 | Water meters built, not released (F-214, F-073, D-63): meters picked as entities, `zones.*.meter` and `tank.flow_samples` gone, an estimate required beside a meter, `supply_meter` only the meter's place. The owner's: a meter kept within 1.5 times the estimate (`meter_factor`), no watering beside a meter without an estimate, and the money not under the bound either. After the review: impossible readings refused, small refills before a tank taken for the house's use (3 nights in a row at most). Writer's defaults in F-214. |
| 2026-12-22 | Release 2026.12.4: everything merged since 2026.12.3 (#50–#58), which the rows above call not released: the panel catch-up (F-232), the water supply and the coverage check (F-227, D-61), dismissed warnings, the weight advice and the weekly reminder (D-62, F-067, F-215), a water balance as a probe and probes over missing rain (F-221), and water meters (F-214, F-073, D-63). |
| 2026-12-22 | Fixed, not released: after a restart, a soil probe still learning whose value came after our set-up was shown as `no_reading` until the next hourly step, and the Alert sensor could miss an alert that comes from an input read late (the controller's limit). The entities were told only when the saved state changed; now also when what they show changed (F-221, D-51). What the night read was right all along. |
| 2026-12-22 | Outside waterings during the night built, not released (F-213, B4): what a run someone else started is credited comes off what the zone is still owed, theirs and ours stay within the night's limit, and nothing opens until their run is booked. Writer's defaults and the options rejected in F-213. Found with it: with no soak pause, the run after another was sized from the tank before the last one was taken off; fixed in the shared step (Dry run, the evening's plan, the simulator) and in Live. |
| 2026-12-22 | Fixed, not released: when the money left paid any amount of water (a last block at 0, or a budget beyond any use), a night under `expected` didn't begin and the Budget left sensor failed. That money now sets no limit, and the rest still does (F-061). Of the same kind: a month with free water left and no budget was called "money gone"; a flow far too small laid runs, or split a night, without end (now a day of minutes at most, and the form asks for at least 0.01 L/min); a stored tariff without its open last block stopped the night; an infinite price could be saved, and lost: a bill that needs it is now unknown and pays for nothing, irrigation never costs under 0, and a repair asks for the price. Writer's defaults in F-061. |
| 2026-12-22 | Budget versus need built, not released (F-228, D-34, D-60, D-61): the month replayed with money off against what was booked and what the money left will water, a normal year from the normals, and the full and the good budget; three sensors, a statement in the panel and the summary sensor, a logbook line a month, and the nightly warning as one repair for each cause (the window, the tank, the absolute maximum). Writer's defaults and the options rejected in F-228. |
| 2026-12-22 | D-64 and D-65, the owner's, built with F-228, not released: a hint beside the coverage names the limit that cuts it most, and one function decides it for the statement and the warnings; the nightly warning stays quiet for a cause the settings' coverage warning stands for. |
| 2026-12-22 | The replays' tank, not released (F-217, F-227, F-228): a tank with a fixed fill rate refills without a float band too, and one without a rate is left out of the replay instead of emptying once for good. The simulator had this fault in 2026.12.4; its report now says when the tank is left out. |
| 2026-12-22 | Fixed, not released: Back (the browser's, the app's gesture) left the panel from any of its pages, because a page was only the panel's own state, with no history entry (F-232). Each page has an address now, read from the `route` Home Assistant gives the panel and changed with Home Assistant's own `navigate`; an open dialog has an entry too. Rejected: entries without addresses (a reload or a link would still show the first page); `?page=` for every page (Home Assistant tells a panel of a new path, not of a new query); the panel writing the browser's history itself for its pages (Home Assistant marks where each entry came from, which the arrow needs); the arrow always adding an entry (Back would then return to the page just left). |
| 2026-12-22 | D-66, the owner's: what someone else waters counts as watering done, at any hour, and towards neither the night's limit nor the budget. Built, not released (F-213, F-024, F-060): it revises the row on outside waterings, where theirs counted towards the limit and a forced night's budget. Found with it: a pass of ours that the night had let go of before its valve reported closed (another valve opened, a late opening) was booked as someone else's; whose run it is now follows the valves we opened (`core/guard.py`), by entity, and a valve that reports open after its pass was given up is still ours for a bounded time. |
| 2026-12-22 | Fixed, not released: with a tank counted by a level or a fill flow sensor alone, a dry run and its evening plan watered less each night, since nothing refilled the copy of the tank they draw on (F-072, F-227). It now refills at the fixed rate, or is left out without one. |
| 2026-12-22 | The owner's, built, not released (F-071, F-227): an empty float band is 0, so a tank counted by a fixed fill rate, with no sensor, refills as soon as water is drawn, in Live, on paper and in the replays alike, by one function. Before, Live refilled such a tank only by the Tank full button. Rejected: the form asking for the band. |
| 2026-12-22 | Safety, not released (F-071, F-227): a tank with a sensor is counted by the sensor. Silent, with no float band, its count holds, as before. With a band the refill is assumed, as before. A sensor that failed is told by a repair, the panel and the alert, assumed or held: unavailable, or silent though the tank must have refilled (judged by the sensor's own step and how often it reports), or silent with the held count at the reserve. Live's plan starts from Live's count (F-072). Rejected: an empty band as 0 past a silent sensor; calling any silence a failure (a sensor that reports only its changes is silent on a full tank). |
| 2026-12-22 | The month's summary built, not released (F-234, D-60): the event `summary` at 09:00 on the next billing month's first day, also on the middle day, or never (`notices.summary`): the waterings, the money, the coverage, the nights stopped and the alerts, counted as they happen. Writer's defaults and the options rejected in F-234. |
| 2026-12-23 | The owner's, built, not released (F-071, F-227): a tank whose sensor is silent goes on by its fill rate, as if there were no sensor, "but also warn that we are on fallback mode". So an empty float band is 0 there too, and only a tank with no fill rate still holds its count. This replaces the held count of the day before for a tank with a rate. Fallback mode is told by the repair, the panel, the alert, the logbook, and the night's and the month's summaries, once the sensor failed by the same evidence and after the same 15 minutes. Rejected then, and taken the same day (next row): holding the count until the failure is proven. |
| 2026-12-23 | Safety, built, not released (F-071, F-227): a real reading always beats the assumption. With a sensor set and none counting, the count holds until the sensor failed, and only then goes by the fill rate, so the refill is assumed exactly while the warning shows. Any report of the level that says something new counts in the same minute, and a level isn't distrusted before its next report is due by its own habits. Reason: with the mains off, a healthy level that reported each half hour or hour was ignored while it said that the tank was emptying, and the pump ran dry for 93 to 124 minutes. One exception to the owner's fallback mode: a tank that its level sensor last saw low is held and told, not refilled by the rate, for it should have been filling. The price: a level that reports each 2½ hours or slower can make a night of much water wait for its next report. Rejected: assuming the refill between two reports. |
| 2026-12-23 | The owner's, built, not released (F-071): the way out of a tank held on a low last reading is the **Tank full** button, not a fallback by itself after one refill's time. And pressed against a level sensor that still reads far less, his word wins: "start ignoring it (this should be a permanent warning in the integration dashboard, and the suggestion is to unset it in the integration settings)". The one exception to "a real reading beats the assumption". Writer's defaults: what contradicts, the grace for a report that was only late, the end when the tank's settings are saved. |
| 2026-12-23 | D-67, the owner's, built, not released: the oldest Home Assistant supported is 2026.11.0 (was 2026.10.0), and the tests run on 2026.12.3 with Home Assistant's own test plugin. |
| 2026-12-23 | D-68, the owner's, and the settings view's commands built, not released (F-232): `settings/get`, `check`, `preview` and `save`, for administrators, on the same checks as Configure (`settings_edit.py`). A save reaches the night under way, from Configure too, and a valve in use or another zone's is refused. How a save works, and what was rejected, is in F-232. |
| 2026-12-23 | The settings view's first two pages, Tank and meters and Soil probes, built, not released (F-232, D-68, D-69), with Home Assistant's own entity picker, tried in Home Assistant 2026.10.0, 2026.11.0 and 2026.12.3. A reload no longer takes the panel out of the sidebar, so an open page outlives a save. What was rejected is in F-232. |
| 2026-12-23 | The number entity *Probe trust* removed, its stored value kept (D-69), not released. |
| 2026-12-23 | The rest of the settings view built, not released (F-232): site, tariff, zones (add, move up, remove), budget, waits, window, and weather and controller. Removing a zone always asks. A number is read by the page itself, with a point or a comma, and is the one typed or refused; what is typed and not saved outlives going to another page of Home Assistant. A warning about the tank's sensors has a button to the tank's settings. What was rejected is in F-232. |
| 2026-12-23 | Configure's half of D-68 built, not released: Save asks what the panel asks and cancels a waiting force, and a Configure opened before a change stored elsewhere is refused. What it says of the window, the coverage and the site is in Home Assistant's language; why it refuses a value, in detail, is still in English. Every warning that a setting settles has a button to that page of the panel. With it, F-232's stages are done. |
| 2026-12-23 | Wind limits per zone built, not released (F-035, D-50): advanced, empty by default. A zone the wind holds lets the next one go first (the owner's decision, with its cost in D-50); the night waits only when it holds them all. When waiting for calm is what keeps the need out of reach, a repair (`need_wind`) and the hint now say so instead of naming the window (F-228). |
| 2026-12-23 | Soil and sprinkler type built, not released (F-235, D-60): the Waits page suggests each zone's longest run; nothing the integration does reads them. |
| 2026-12-23 | Why a value is refused, in Home Assistant's language in Configure too, not released (F-226): one sentence per reason for the forms, the YAML, the panel and the simulator. The forms name the setting and the zone as they show them; the YAML and the simulator, by path. Pasted settings are read once, by the table, so a required setting left out and an empty value (`null` too, taken and stored before) are refused by path, never in Python's words. |
| 2026-12-23 | A night that fails is never silent, built, not released (F-236): an error as a night starts or goes on, or a stored setting nothing can use, raises the Alert, a repair and a line on the panel that say watering did not run and why, once per cause, and is logged once. Before, an empty budget stopped every night with only the log to tell, about 400 lines of it a night. A weekly reminder that failed stopped the watering too: now it stands alone. The watch on our valves and the count of their water don't: with either failing, our valves close at once. One failed step is let pass, the second in a row ends the night. A setup stopped by a stored setting names it. |
| 2026-12-24 | Release 2026.12.5: everything merged since 2026.12.4 (#60–#84), which the rows above call not released: the panel's settings, with Configure asking the same (F-232, D-68, D-69), budget versus need and the month's summary (F-228, F-234), outside waterings as watering done (F-213, D-66), the tank's fallback (F-071, F-072, F-227), free water and lost prices (F-061), wind limits per zone (F-035), soil and sprinkler types (F-235), refusals in Home Assistant's language (F-226), a night that fails told (F-236), and Home Assistant 2026.11.0 as the oldest (D-67). |
| 2026-12-24 | D-70, the owner's, built, not released: the panel's main pages are tabs (Home, Last night, Money, Tank, Settings) instead of buttons on the first page, and the mode is changed in the settings, above their list; every page shows it as text. Debug moves under Settings. Every address stays, and Back from any tab still goes to the first page (F-232). |
| 2026-12-24 | D-71, the owner's, built, not released: the panel follows a written protocol, [UX.md](UX.md), and is drawn with Home Assistant's own elements, each with a plain stand-in. Help is under each field instead of behind a "?"; every settings page has its line; the mode and budget care explain each option and wait for Save; force irrigate has its own section on Home and keeps tonight's plan in view (F-232). The tabs are at the bottom on a phone, with icons; Home has the tank and no mode, and tonight's sentence names Dry run and Off in every state; budget care needs no question after Save, but for YOLO. F-064's rule on care under `calendar` corrected (X-15). |
| 2026-12-24 | Release 2026.12.6: everything merged since 2026.12.5 (#86, messages that name each settings page by its title, and a test that failed at some seconds of the clock), which the rows above call not released: the panel's tabs and the mode in its settings (D-70), and the UX protocol on Home Assistant's own elements (D-71). |
| 2026-12-24 | D-72, the owner's, built, not released: the panel's tab Money is Costs, and shows the billing month's water beside its cost: in all, by zone, and the last night's, with what is estimated, what someone else gave and what a dry run leaves out. With free water it shows the water alone. The address `/money` still opens it (F-232). |
| 2026-12-24 | D-73, the owner's, built, not released: the panel's Home at a glance. A banner says in one colour how it is and what happens tonight, green only when nothing is wrong, waiting, paused or unknown; up to four figures, chosen in the settings; tonight as lines, with a timeline to open; each zone's bar in the colour of its state, with its last seven days, and a chart of every zone's deficit. "Dryness" is "deficit" in every text a user reads ("Déficit"), and a zone "waters tonight" ("Riega esta noche") instead of being due. Corrects D-71: the tank is on Home only if chosen (F-232). |
| 2026-12-24 | Configure opens on any stored settings, not released (F-226): what it can't use is named and left out, and can be put right there. One rule says what a setting may be, for the setup, Configure, Save and the panel alike: what it refuses stops the setup, by name, but for three things that work, so no night fails on one, and F-236 no longer looks for the setting behind a failed night. Until now, settings that stopped the setup stopped Configure too, where the setup's repair sends the person. The manual's going-back part says what to do when an older release's Configure doesn't open. |
| 2026-12-24 | D-74, the owner's, built, not released: plainer names for the settings, in both languages; one word for a watering between two rests ("pass", "pasada"), for the wait after it ("rest", "descanso") and for what a zone counts for on a short night ("importance", "importancia"); and one mark for an estimate, "about" ("unos") before the figure (F-022, F-226, F-232). No key and no entity changes its name. |
| 2026-12-26 | Release 2026.12.7: everything merged since 2026.12.6 (#90), which the rows above call not released: the tab Costs (D-72), Home at a glance (D-73), Configure on any stored settings, by one rule (F-226, F-236), and plainer names with one mark for estimates (D-74). |
| 2026-12-26 | D-75, the owner's, built, not released: a night that is over is told in the past, from the same sentence that tells tonight in the present (F-091); a day's mark on Home says its sentence under the pointer and on the keyboard's focus too; and the chart of the last 7 days no longer cuts the line of a zone with water to spare (F-232). |
| 2026-12-26 | D-76, the owner's, built, not released: the budget care's levels are Conservative, Balanced, Flexible, No reserve and No limit (the values stay), and each says what it does with the money and which weather it counts on, for how many days (F-064, F-065); Costs says under the amount why it is an estimate, with a link to the setting (F-022, F-232). The manual said that Balanced goes by 48 hours of forecast rain: that is so with `pacing` only, and up to 7 days with `expected`. |
| 2026-12-26 | Release 2026.12.8: everything merged since 2026.12.7 (#92), which the rows above call not released: a finished night told in the past, a day's mark under the pointer and the chart under 0% (D-75), and the budget care's names and texts, with why a cost is an estimate (D-76). |
| 2026-12-27 | D-77, the owner's, built, not released: the water on Home is called planned while it is a plan, there and in the settings, and "Water tonight" while a night gives it; each zone's marks say how many days they are, and the expander under them says that it opens the chart (F-232). |
| 2026-12-27 | D-78, the owner's, built, not released: a simulation gives its report only to who runs it. The simulation sensor, the stored report and the action's `traces` go, and an update removes what they left (F-217, F-098). |
| 2026-12-27 | D-79, built, not released: a simulation's report has the day's rain, one reason for each night for the whole garden and the deficit each zone waters at, and counts a night across midnight once (F-217). |
| 2026-12-27 | D-80, the owner's, built, not released: a run of the simulator's page is one month at most. A simulation that starts inside a billing month says that it has the whole month's money (F-217). |
| 2026-12-28 | D-81, the owner's, built, not released: the simulator's page, a second tab inside Settings, tries the budget care, the month's budget, the rest nights and each zone's deficit over past days, beside the same days with today's settings, and keeps two trials to compare (F-217, F-232). |
| 2026-12-28 | D-82, the owner's, built, not released: a trial of the simulator can be applied to the settings, asked first and all at once, and undone (F-217, F-232). |
| 2026-12-28 | D-83, the owner's, built, not released: the simulator's page has a calendar with a mark for each night, and the report says in words what each night did (F-217). |
| 2026-12-28 | D-84, the owner's, built, not released: the simulator's page draws each zone's deficit over the days, a chart for each result, all to one scale (F-217). |
| 2026-12-28 | D-85, the owner's, built, not released: when the connection is lost before an answer, every page of the panel says so instead of "[object Object]", and reads again once it is back (F-232). |
| 2026-12-28 | D-86, the owner's, built, not released: the deficit's charts, Home's and the simulator's, always go from -100% to 200%; a line past that is flat at the edge, with a mark (F-217, F-232). |
| 2026-12-28 | D-87, the owner's, built, not released: with many zones over many days, the simulator's charts show one zone at a time, chosen by its name (F-217). |
| 2026-12-28 | D-88, the owner's, built, not released: the panel's questions have titles that fit their line, a force set for tonight is cancelled instead of taken back, and where Cancel could mean the watering the button is Go back (F-232, F-233). |
| 2026-12-28 | D-89, the owner's, built, not released: force now waters all it owes whatever the window does, and gives up 6 hours after the press; the regular night waits for it, and doesn't begin if the forced one was stopped inside its window (F-233). |
| 2026-12-30 | Release 2026.12.9: everything merged since 2026.12.8 (#94, #95), which the rows above call not released: Home says when tonight's water is a plan (D-77), the simulator in the panel, with its report given only to who runs it (D-78 to D-84, D-87), a lost connection said as such (D-85), the deficit's charts to one scale (D-86), the questions' titles and a force that is cancelled (D-88), and force now past the window (D-89). |
| 2026-12-30 | D-90, the owner's, built, not released: every number, sum of money, percentage, date and time on the panel is written by one module, as Home Assistant writes it for that user (F-232, F-217). Money with Home Assistant's decimals, or the panel's own setting; none in notifications; bare numbers in the traces. |
| 2026-12-30 | D-91, the owner's, built, not released: after a start, a night that would begin waits up to 5 minutes for the sensors, and the hour of a restart isn't lost (F-224, F-003). |
| 2026-12-30 | D-92, the owner's, built, not released: a removed zone keeps its name in the books, its entities go, and no page or valve is left asking for it (F-225). |
| 2026-12-30 | D-93, the owner's, built, not released: something stored that can't be used is named, and the rest goes on with no watering; it replaces F-226's rule that it stops the setup (F-226, F-236). |
| 2026-12-30 | D-94, the owner's, built, not released: a deficit under 0 is never shown as a bare negative: "3 mm to spare", "sobran 3 mm" (F-002, F-004, F-232). |
| 2026-12-30 | D-95, asked by the owner, built, not released: the panel's Home has the last rain and the last watering, and each zone its own (F-232). |
| 2026-12-31 | D-96, the owner's: the plan's cost and the budget against the need keep their sums with "$" outside the panel, and the repair for the month's money stays as it is (F-068, F-228, F-230). |
| 2026-12-31 | Release 2026.12.10: everything merged since 2026.12.9 (#97, and D-96's note), which the rows above call not released: the panel's figures as Home Assistant writes them, with the decimals of money a setting, and none in notifications (D-90, D-96), the wait for the sensors after a start (D-91), a removed zone gone from everywhere but the books (D-92), what is stored and can't be used named, with the rest going on (D-93), water to spare said in words (D-94), and the last rain and the last watering on Home (D-95). |
| 2026-12-31 | Release 2026.12.11: everything merged since 2026.12.10 (#100): in Home Assistant's phone app the panel's bars are where its own pages have theirs, with the room for the phone's bars left once instead of twice, also on its side and on a wide screen (F-232). |
| 2027-01-01 | D-97, asked by the owner, built, not released: the panel says what a soil probe that is still learning waits for, how far it is and about when it gets there, and shows its readings when soaked and when dry (F-221, F-232). |
| 2027-01-01 | D-98, asked by the owner, built, not released: a soil probe learns a line from every hour the soil dries, and from the recorder's past, instead of a soaked and a dry point; a first line has a part of the trust, and a flat probe is left out (F-221, F-232). |
| 2027-01-01 | Fixed, not released: where the clocks are a half or a quarter of an hour off UTC's (India, Nepal, South Australia, Newfoundland and others), no station figure was ever read, as every hour was asked for from a local hour and the recorder keeps UTC's. The balance ran on the month's normal with the rain unknown, and so did the simulator; budget against need gave nothing. An hour is the recorder's now everywhere (`clock.hour`), and a balance left between two is put on one at its next hour. The test harness gave its figures at whatever hour was asked for, which hid it; it keeps UTC's hours now (F-003, F-217, F-228). |
| 2027-01-02 | Release 2027.1.0: everything merged since 2026.12.11 (#102, #103, #104), which the rows above call not released: soil probes calibrate themselves from every hour the soil dries, and from the past (D-98), the panel says what each waits for (D-97), the station's figures are read where the clocks are part of an hour off UTC's (F-003), a watering keeps its own minutes on the night the clocks change (F-001), and the bar with Save is above a phone's own bar on a wide screen (F-232). |
