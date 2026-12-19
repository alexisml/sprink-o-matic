# Glossary

**Balance.** The running count, per zone, of the water the soil has lost and gained. Its result is the deficit.

**Billing month.** The month your water is billed for. It starts on `budget.reading_day`.

**Budget care.** How early money makes waterings back off: Strict, Normal, Relaxed, No brakes or YOLO. See [Modes](modes.md#budget-care).

**Cap (money).** What irrigation may cost in all this month: the month's ceiling less the margin, or less if the 12-month limit is closer.

**Cap (`cap_mm`).** The driest a zone's deficit can count.

**Ceiling.** The most irrigation may add to one month's bill: `budget.summer` or `budget.winter`.

**Controller.** Your irrigation controller: the device that opens the valves.

**Cut.** The button that ends tonight's night.

**Daily limit.** A cap your controller may put on minutes per day. Sprink-O-Matic only sees when one is reached.

**Deficit.** How many millimetres of water a zone's soil is short of full. 0 or below is full. It rises with evaporation and falls with rain and watering.

**Dose.** How much one night gives a zone, in mm: the deficit, kept between `dose_min_mm` and `dose_max_mm`.

**Dry run.** The mode where the night runs on paper, in real time. Nothing opens.

**Due mark.** The deficit at which a zone is watered (`due_mm`). Money can raise it for a while ("spaced out").

**ET0.** Reference evapotranspiration: the water a reference grass would lose to sun, wind, warmth and dry air, in mm. Computed every hour from your station.

**Estimated.** A figure based on a flow you estimated (`estimate_lpm`) rather than measured.

**Extreme.** A long dry spell: the watched zone's deficit at or over `extreme.mm` for `extreme.days_in` days.

**Float band.** How far the tank's level drops before its float valve opens and refilling starts (`tank.float_band_l`).

**Kc.** The crop coefficient: how thirsty a planting is compared with the reference grass.

**Ledger.** Every valve run, kept for about 13 months, with its zone, minutes, litres and who started it.

**Live.** The mode that opens valves. Not offered in 2026.12.0. **Not in 2026.12.0 yet:** offered, selected by an administrator ([In Live](controller.md#in-live)).

**Margin.** How far under every ceiling the planning stays (`budget.margin`).

**Night.** One run of the watering window. A night is named by the date its window starts.

**Off.** The mode that keeps the books and shows verdicts, but never runs a night.

**Block.** **Not in 2026.12.0 yet:** watering by one zone or several, one after another with a short gap (`waits.zone_gap_s`) between them, up to the block maximum (`waits.block_max_min`) in watering minutes; the soak pause comes after it ([Blocks of watering](blocks.md)).

**Pass.** One run of one zone, at most the run maximum (`waits.block_max_min`). **Not in 2026.12.0 yet:** in 2026.12.0, at most the controller's run limit less a minute.

**Phase.** What the night is doing now: idle, waiting, watering, refilling or done.

**Plan.** The next night as it would go if it began now, assuming calm weather. Redone every hour.

**Reckoned tank.** The tank's level as counted, not measured: full when known, minus runs, plus an assumed refill.

**Reserve.** Water in the tank kept for the house (`tank.reserve_l`).

**Run limit.** The longest single run your controller allows, in minutes.

**Share.** A zone's part of the month's money.

**Soak.** The pause after every pass, so the water soaks in.

**Trace.** The list of checks behind a decision, with what each looked at and found.

**Verdict.** A zone's decision for the night: water, or the reason not to.

**Wait.** A reason the night holds off for now: soak, busy, pause, hold, rain, wind, no limit, or tank.

**Window.** The hours the night may water: from `window.start` until `window.latest_end` or a set time before sunrise, whichever is earlier. **Not in 2026.12.0 yet:** from `window.start` to `window.end`, each a clock time or a sunrise or sunset with an offset and a clock limit; the night is named by its start's date.

**YOLO.** The budget care that lifts every money limit.

**Zone.** A part of the garden watered by one valve.
