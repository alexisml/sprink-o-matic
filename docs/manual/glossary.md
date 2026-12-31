# Glossary

**Balance.** The running count, per zone, of the water the soil has lost and gained. Its result is the deficit, or, after rain, what the zone has to spare.

**Billing month.** The month your water is billed for. It starts on `budget.reading_day`.

**Budget care.** How much of the month's money is kept for the nights left: Conservative, Balanced, Flexible, No reserve or No limit. See [Modes](modes.md#budget-care).

**Cap (money).** What irrigation may cost in all this month: the month's limit less the margin, or less if the 12-month limit is closer.

**Cap (`cap_mm`).** The driest a zone's deficit can count.

**Limit of the month.** The most irrigation may add to one month's bill: `budget.summer` or `budget.winter`.

**Controller.** Your irrigation controller: the device that opens the valves.

**Cut.** The button that ends tonight's night.

**Daily limit.** A cap your controller may put on minutes per day. Sprink-O-Matic only sees when one is reached.

**Deficit.** How many millimetres of water a zone's soil is short of full. 0 or below is full. It rises with evaporation and falls with rain and watering.

**Dose.** How much one night gives a zone, in mm: the deficit, kept between `dose_min_mm` and `dose_max_mm`.

**Dry run.** The mode where the night runs on paper, in real time. Nothing opens.

**Due mark.** The deficit at which a zone is watered (`due_mm`). With `budget.spread: pacing`, money can raise it for a while ("spaced out").

**ET0.** Reference evapotranspiration: the water a reference grass would lose to sun, wind, warmth and dry air, in mm. Computed every hour from your station.

**Estimated.** A figure worked out from a flow you estimated (`estimate_lpm`) rather than measured. It has "about" before it.

**Extreme.** A long dry spell: the watched zone's deficit at or over `extreme.mm` for `extreme.days_in` days.

**Kc.** The crop coefficient: how thirsty a planting is compared with the reference grass.

**Ledger.** Every valve run, kept for about 13 months, with its zone, minutes, litres and who started it.

**Litres used before the float opens.** How far the tank's level drops before its float valve opens and refilling starts (`tank.float_band_l`). Empty: the tank refills as soon as water is drawn.

**Live.** The mode that opens valves. Only an administrator selects it ([In Live](controller.md#in-live)).

**Margin.** How far under every limit the planning stays (`budget.margin`).

**Night.** One run of the watering window. A night is named by the date its window starts.

**No limit.** The budget care that lifts every money limit (`yolo`).

**No reserve.** The budget care that keeps no money for later (`no_brakes`): no nightly limit and no waterings made to wait, while the month's money and the 12 months' still hold. It isn't about the tank, whose *reserve* is the water that watering leaves in it.

**Off.** The mode that keeps the books and shows verdicts, but never runs a night.

**Pass.** The watering between two rests, by one zone or several one after another with a short gap (`waits.zone_gap_s`) between them, up to the longest pass (`waits.block_max_min`) in watering minutes. Each zone waters once in a pass ([Passes and rests](blocks.md)).

**Phase.** What the night is doing now: idle, waiting, watering, refilling or done.

**Plan.** The next night as it would go if it began now, assuming calm weather. Redone every hour.

**Reckoned tank.** The tank's level as counted, not measured: full when known, minus runs, plus an assumed refill.

**Reserve.** Water in the tank kept for the house (`tank.reserve_l`).

**Rest.** The wait after every pass, so the water soaks in (`waits.soak_min`, `waits.soak_factor`). Not a *rest night*, when a zone doesn't water after a watering.

**Run limit.** The longest single run your controller allows, in minutes.

**Trace.** The list of checks behind a decision, with what each looked at and found.

**Verdict.** A zone's decision for the night: water, or the reason not to.

**Wait.** A reason the night holds off for now: the rest after a pass, busy, pause, hold, rain, wind, tank, or the controller unreachable.

**Zone importance.** How much a zone counts when a night is too short for every zone (`weight`, 1 by default). See [How a short night is split](short-nights.md).

**Window.** The hours the night may water: from `window.start` to `window.end`, each a clock time or a sunrise or sunset with an offset and a clock limit. The night is named by its start's date.

**Zone.** A part of the garden watered by one valve.
