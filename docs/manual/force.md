# Force irrigate

Four buttons water when the night's own rules wouldn't: through a rest night, rain or wind, and past the month's budget ([F-233](../features/planned-night.md#f-233-force-irrigate)).

## The four buttons

| Button | Waters |
|---|---|
| `button.sprink_o_matic_force_now` (Force now) | At once. |
| `button.sprink_o_matic_force_tonight` (Force tonight) | At the next night's window. |
| `button.sprink_o_matic_force_full_now` (Force full now) | At once. |
| `button.sprink_o_matic_force_full_tonight` (Force full tonight) | At the next night's window. |

- **Force** waters every zone whose deficit has reached its minimum dose (`dose_min_mm`): it gets what it is short. A zone under its minimum gets nothing, as on any night ("too little to bother").
- **Force full** waters every zone that is short by any amount, the minimum dose aside. It is not a fixed full dose: a zone that is not short gets nothing. One limit stays: a watering shorter than the shortest pass (`run_min`, [setup](setup.md#waits-when-the-night-waits)) is not run, so a zone short by a few tenths of a millimetre shows its verdict as water but gets 0 L, on its sensor too.
- **Both** give a zone at most its maximum dose (`dose_max_mm`) for the night, counting what it already had that night. Pressing twice can't go past it.
- **Every user who may control entities can press them**, administrator or not. A read-only user (Home Assistant's "read only" group) can't: not the buttons, and not the actions below. In mode Off they are unavailable. So in Live, any user who isn't read-only can water each zone up to its maximum dose per night, at any hour, and book the cost past the month's money as extra: the owner's choice ([D-56](../DESIGN.md#d-56-force-irrigate-the-figures-the-cap-who-presses-the-top-up-folded-in-the-dry-run-built)). Keep that in mind before giving others access.

## What a forced watering skips, and what still holds

| Skipped | Still holds |
|---|---|
| Rest nights | The zone paused, and "skip tonight" |
| The rain forecast, and rain measured during the night | Rain totals unknown (the deficit can't be trusted). Not in a zone whose soil probes alone say it is due |
| Wind | The tank, and a flow known for the zone |
| The soil's wet mark | "Pause while on" and "wait while on" entities |
| The month's budget (what is over it is booked as extra, below) | Someone else watering: it waits, as any night does (and their litres come off what is owed) |
| | Every safety limit: faults, valve checks, the longest pass, the rest after each pass |

A forced watering is a night like any other: the same passes and rests, the same events on the bus, the same valve checks in Live, the same Cut button. Only the rules above change.

## Now and tonight

- **Now** starts a forced watering at once, at any hour, in or outside the window. It runs until it has watered what it owes, also when the window opens or closes meanwhile: the regular night waits for it, and is then planned with what is left, if there is still time in the window (up to 2026.12.8 it stops when the next night's window opens). If it can't finish, for example because the tank stays empty, it gives up 6 hours after the press, and the Alert says what was left. It counts as part of the watering night it falls in, so the next night rests by the usual rule.
- **If a Now is stopped, what happens to the regular night depends on when** (since 2026.12.9). With the window already open, that night doesn't water, whatever stopped it: Cut, a mode change, giving up (also up to 2 minutes before the window opens; **not in 2026.12.9 yet**), or a fault. Before the window opens, that night goes on as planned; use Skip tonight if you don't want it. Cut's question says which.
- **All its water counts for the night it was pressed in,** also what it gives after midnight or once the window is open.
- **Now while a watering is under way** is refused with a message. End it first with Cut, or wait for it to end.
- **Tonight** marks the next night that hasn't begun as forced. Pressed during or after tonight's window, that is tomorrow night. A second press replaces the first (Force full after Force, for example). The mark survives a restart, and it is spent when its night begins. The Tonight sensor's plan starts with "Forced." while it is set.
- **"Tonight" holds only in the mode it was pressed in.** Changing the mode before its night (Dry run to Live, or Live to Dry run) drops it: the logbook says so and the event `force_cancelled` fires ([Events](events.md)). Press it again in the new mode if you still want it. So a press in Dry run never becomes a real watering.
- **Changing a setting cancels it,** from the panel or from Configure, after asking and naming it ([The settings](panel.md#the-settings)). A save that changes nothing, or is refused, keeps it.
- **To cancel "tonight"** before its night begins, press **Cancel the watering** on the panel's force page (up to 2026.12.8 "Take it back"), or call `sprink_o_matic.cancel_force`. A forced night under way is stopped with Cut.

## In Dry run and Live

- **Dry run:** a press is simulated like a dry-run night. The logbook says "would open…", no valve moves, and no money is booked.
- **Live:** it opens the valves through the same night, gate and safety checks as a normal night.

## The figures: one sensor per button

Each button has a sensor of the same key (`sensor.sprink_o_matic_force_now`, and so on) saying what pressing it now would do. "Now" is reckoned from now; "tonight" at the next window, both with the deficit, money and tank as they are now, calm. They are worked out again every hour, at every change of mode or setting, after each press, and when a night ends; and within a minute of the deficit moving between hours: a soil probe's value changed, its battery went low or it stopped reporting, or a watering by hand was counted. `as_of` says when.

The sensors are for the buttons, which take no amount. For an amount of your own, ask [`sprink_o_matic.force_figures`](#what-would-it-do-the-figures-for-any-press) before you press. Once Force full is set for tonight with an amount, its "tonight" sensor shows that amount's figures until the night begins, you take it back or the mode changes.

| | Meaning |
|---|---|
| State | Litres in all. |
| `minutes` | Watering minutes in all. |
| `cost`, `budget_cost`, `extra_cost` | What it would add to the bill: the part the month's money pays, and the part past it, booked as extra. |
| `zones` | Per zone: `litres`, `mm`, `minutes`, `passes`, `budget_litres`, `extra_litres`, and `why` (`water`, or why not: `under_minimum`, `nothing_short`, `night_max`, `paused`, …). |
| `night`, `start`, `as_of` | The watering night it would count for, when it would start, when the figure was worked out. |
| `refused` | `off` or `night_under_way` if a press would be refused now; otherwise empty. |
| `pressed`, `amount_mm` | "Tonight" sensors only: whether that kind is set for tonight, and its amount. With an amount, every figure of the sensor is that amount's. |

## Water this much instead

Force full takes an optional amount, in mm: each zone gets that much instead of what it is short, still at most its maximum dose for the night. The amount is your own figure, so the deficit and the rain totals don't decide it. It is for where you disagree with the reckoning: new grass, a dry patch, a probe you don't trust. The panel offers it on Force full's page, in steps of 0.5 mm up to the largest maximum dose of your zones; the action takes any amount above 0 up to 100 mm (a larger one is still cut to each zone's maximum dose):

```yaml
action: sprink_o_matic.force
data:
  config_entry_id: <your installation>
  when: now            # or tonight
  full: true
  amount_mm: 4         # optional, Force full only, up to 100
```

`sprink_o_matic.force` without `full` is Force.

## What would it do: the figures for any press

`sprink_o_matic.force_figures` takes the same data as `sprink_o_matic.force` and answers with what that press would water and cost now, an amount included. It reads the soil probes at that moment, as the press does. It presses nothing.

```yaml
action: sprink_o_matic.force_figures
data:
  config_entry_id: <your installation>
  when: now
  full: true
  amount_mm: 4
response_variable: figures
```

The answer has `litres` (in all), `kind`, `when`, `amount_mm`, `refused`, and the rest of the sensors' table above: `minutes`, `cost`, `budget_cost`, `extra_cost`, `zones`, `night`, `start` and `as_of`. The zones' `mm` shows where the maximum dose holds an amount back. It is the calculation the press itself uses, reckoned calm; rain, wind or someone else's watering can still change what a night does.

Whoever may press the buttons may call `force` and `cancel_force`; a read-only user is refused, as with the buttons. `force_figures` only answers, so every user may call it. An automation may call all three.

## The money: extra

A forced watering runs even when the month's money is spent. The month's money pays first; what goes past it is **extra**:

- `sensor.sprink_o_matic_extra_cost` shows this billing month's extra. Its attributes give the month's extra litres and the last 12 months' extra (`last_12_months`, `last_12_months_litres`).
- Extra is priced on top of the month's normal watering, so it pays the higher tariff steps it pushes the bill into.
- It never counts in `month_cost`, `year_cost` or the 12-month limit, this month or later ([D-49](../DESIGN.md#d-49-top-ups-are-extra-kept-apart-from-the-normal-budget)).
- With budget care No limit money is no limit, so nothing is extra.

This replaces the top-up that was planned earlier ([F-231](../features/planned-budget.md#f-231-top-up-for-the-month)): Force full, with its amount if needed, is how you water past the budget.
