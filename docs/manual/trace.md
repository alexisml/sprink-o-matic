# The debug trace

Every decision leaves a **trace**: each check in the order it ran, what it looked at, and what it found, in words ([F-092](../features/modes-and-reporting.md#f-092-debug-trace)). The trace is written by the same code that makes the decision, so it can't disagree with it.

## Where to find it

| Sensor | Attribute `trace` holds |
|---|---|
| **Tonight** (`sensor.sprink_o_matic_summary`) | Before a night: how the plan was reached. During a night: tonight's decision, and the night so far. |
| **Last night** (`sensor.sprink_o_matic_last_night`) | The whole of the last night. |

To read it: **Developer tools → States**, find the sensor, and look at its attributes. Or put it on a dashboard with a Markdown card (see [Dashboards](dashboards.md#the-trace-on-a-dashboard)).

The trace is not stored in the recorder's history (it is too big), so you only see the current one. Only the newest night keeps its trace; older nights keep their numbers.

## Its shape

```yaml
trace:
  inputs:  [ ...steps... ]          # the night as a whole, before any zone
  zones:
    lawn:  [ ...steps... ]          # each zone's checks, in order
    verge: [ ...steps... ]
  run:     [ ...steps... ]          # what the night did, step by step
  rules:   { check: rule, ... }     # each check's rule, written once
  run_dropped: 12                   # only if the night had more steps than are kept
```

Each step has these keys (empty ones are left out):

| Key | Meaning |
|---|---|
| `check` | The check's name (below). |
| `out` | Its outcome (below). |
| `says` | What it found, in words. Start here. |
| `in` | The values it looked at. The unit is in the name: `_mm`, `_l` (litres), `_min`, `_lpm` (litres per minute), `_kmh`, `_m2`. |
| `did` | What it changed, if anything (for example "due mark 8 -> 11.5 mm"). |
| `at` | The time, for steps of the night. |
| `rule` | The rule, only when it differs from the one in `rules`. |

## Outcomes

| `out` | Meaning |
|---|---|
| `pass` | The check let the zone through. |
| `decided` | **This check settled it.** The zone's verdict comes from here. |
| `adjust` | It changed a number (for example the due mark). |
| `info` | It reports a figure without deciding anything. |
| `unknown` | It could not be evaluated; `says` tells why. |
| `would_pass`, `would_stop`, `would_adjust`, `would_info` | A check **after** the one that decided. Every check still runs, so you can see how far a "no" was from a "yes". |
| `wait`, `run`, `stop` | In the night: it waited, started a pass, or ended. |

## The checks

### `inputs`: the night as a whole

| Check | Says |
|---|---|
| `objectives` | What the night aims for: each zone's due mark and dose range, the month's money, what is spent and what is left. |
| `limit` | Tonight's limit in litres, minutes beside it: the even night (the money left over the watering nights left, by `budget.spread`), the catch-up room, what the night may use and what set it, and the absolute maximum ([F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget)). |
| `allot` | How the night is shared: enough for everyone, or the level of a short night and each zone's litres, minutes, mm, what is left and what bound it; a zone too small to count is dropped ([F-201](../features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling)). |
| `weather` | Whether rain totals are known, the forecast rain, and whether it is a long dry spell. |
| `fallback` | Only when an input can't be read: each one and the fallback it uses tonight, for example "solar: 3 h of the last 24 from the month's normal; forecast: unavailable: no rain hold" ([F-224](../features/planned-inputs.md#f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale)). |
| `window` | From when until when the night may water, what set each edge, and in which mode. |
| `order` | The order of the zones, and the blocks the night expects ([Blocks](blocks.md)). Only when a zone waters. |

### `zones`: each zone's checks, in order

The first check with `out: decided` is the verdict ([DECISIONS.md](../DECISIONS.md), tree 2).

| Check | Asks | Feature |
|---|---|---|
| `paused` | Is the zone paused? | [F-009](../features/watering.md#f-009-pause-a-zone-skip-it-tonight) |
| `skip_tonight` | Is "skip tonight" on? | [F-009](../features/watering.md#f-009-pause-a-zone-skip-it-tonight) |
| `dryness` | Only in a zone with soil probes: the balance, the probes and the trust, and the dryness used. Information, not a check. | [F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes) |
| `deficit` | Is the zone's deficit known? | [F-002](../features/watering.md#f-002-soil-water-balance-the-deficit) |
| `rain_known` | Are rain totals known? It also passes when the zone's soil probes alone say it is due, and says what they say. | [F-008](../features/watering.md#f-008-rain-totals-unknown) |
| `pace` | Does the money pay the waterings the month asks for? With `budget.spread: pacing`, if not, the due mark is raised. | [F-064](../features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care) |
| `due` | Has the deficit reached the due mark? Says how far, and about how many days. | [F-004](../features/watering.md#f-004-due-mark) |
| `last_night` | Was it watered within its rest nights? | [F-005](../features/watering.md#f-005-not-two-nights-running) |
| `soil` | Is the soil still wet? | [F-006](../features/watering.md#f-006-soil-still-wet) |
| `rain_forecast` | Is enough rain coming? | [F-007](../features/watering.md#f-007-rain-forecast-hold) |
| `dose` | How much: the deficit kept between the minimum and maximum dose. | [F-020](../features/watering.md#f-020-dose) |
| `money` | Does the month's money pay a minimum dose? | [F-063](../features/money-and-tank.md#f-063-money-pays-a-minimum-dose) |
| `spacing` | Has the deficit reached the raised due mark? Only with `pacing`. | [F-064](../features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care) |
| `size` | The litres, at most what the money pays. | [F-020](../features/watering.md#f-020-dose) |
| `part` | Only on a short night or when the zone's own maximum binds: the zone's part of the night, from `allot`. | [F-201](../features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling) |
| `flow` | Is a flow known? | [F-021](../features/watering.md#f-021-flow-sources) |
| `if_watered` | If it waters: its passes, how much of the night they take with the pauses, and the cost. Assumes calm weather and enough tank. | [F-030](../features/passes-and-safety.md#f-030-passes) |

### `run`: what the night did

| Check | `out` | Says |
|---|---|---|
| `pass` | `run` | A pass: zone, minutes, litres, and what set its length (`owed`, `block_max`, `tank` or `window`); its inputs give the run maximum and, if set, the controller's limit. |
| `soak`, `busy`, `pause`, `hold`, `rain`, `wind`, `tank`, `unreachable` | `wait` | A wait began. One step per stretch of the same wait, not one per minute. `says` also lists any other wait that would have held it. |
| `wind` | `info` | **Not in 2026.12.4 yet.** The wind holds a zone by its own limits, and the next one it doesn't hold goes first. |
| `pause` | `stop` | A "pause while on" entity cut a running pass. |
| `remainder` | `stop` | What a zone still owes is under a minimum pass: that zone is done. |
| `outside` | `info` | **Not in 2026.12.4 yet.** Someone else's watering was counted: its litres, and what the zone is still owed; not counted towards tonight's limit or the budget. In a zone's own checks: what someone else gave it since last night, when that made its verdict ([F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night)). |
| `late` | `info` | **Not in 2026.12.4 yet.** A run of ours that an earlier night had given up on was counted in this one: its litres, and what is still owed ([F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night)). |
| `no_flow` | `stop` | A zone with no flow is dropped for tonight. |
| `end` | `pass` or `stop` | How the night ended: "done: nothing more owed", or the stop reason. |

The night keeps its first 25 steps and always its end. Later steps are counted in `run_dropped`.

## Reading one: an example

A zone that didn't water:

```yaml
- check: due
  out: decided
  says: "decides: deficit 6.2 of 7 mm: 0.8 mm to go, under a day at 3.4 mm/day (the month's normal ET x kc)"
- check: last_night
  out: would_pass
  says: "would pass: last watered 2026-12-14"
```

Read it as: the zone isn't due yet (6.2 of 7 mm). It would probably be due tomorrow night. Nothing else would have held it back.
