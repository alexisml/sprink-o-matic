# Budget and need

Your budget may be smaller than what the garden would like. That is a choice, not a fault, so Sprink-O-Matic doesn't warn about it: it says plainly how much of the need the budget covers, and what covering more would cost. The rules are in [F-228](../features/planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost).

## What it says

On the panel's **Costs** page (**not in 2026.12.6 yet**: Money), and in the summary sensor's `need` attribute:

> By design, this month's budget covers about 70% of what the zones need. Meeting all of it would take about $ 3 668 a month, and 80% about $ 2 463.
> What cuts it most is this month's budget, $ 3 000: your setting, in Configure → Budget.

The second line names what cuts the coverage most, by the water you would get back without it, then the others:

| `limited_by` | What it means | What to do |
|---|---|---|
| `budget` | This month's money runs out first. | Your choice: `summer` or `winter`, in Configure → Budget. |
| `year` | The limit for 12 months is nearly used up, so this month gets less than its own budget. | Your choice: `year`, in Configure → Budget. |
| `lost_price` | A price of the tariff is lost, and no budget pays for water that needs it. The full and good budgets that need it are unknown too. | Type the price again in Configure → Tariff, where it shows as `?`. |
| `care` | There is money left, and the budget care keeps it back to make it last. | Your choice: the Budget care select. |
| `lost_nights` | Watering began late in the month, or some nights were off, in Dry run or stopped. | Nothing; look at the stopped nights, if any. |
| `short_nights` | The nights ran, and gave less water than worked out: they waited for the tank, the wind or the rain, or a zone gave less than its flow. | With a tank, check its fill rate and `float_band_l` in Configure → Tank and meters. |
| `window`, `wind`, `tank`, `night_max` | The water can't be delivered, whatever the budget. | See [below](#when-money-isnt-the-reason). |
| `missing_data` | The coverage isn't known: too much weather is missing, or there is no rain gauge. | See `problem` on the sensor. |

If your budget would be enough in a normal month and this one still falls short, it says that the month is on course to cover about 70%, with no budget to suggest. The first statement of each billing month also goes to the logbook.

Three [sensors](entities.md#money) carry the figures:

- **Budget coverage:** the part of this month's need that is covered, to the month's end. Its attributes have the month so far and a normal year too.
- **Full budget:** the monthly budget that would meet all of the need, this season.
- **Good budget:** the one that would meet a part of the water: 80%, or your own `good_pct`.

## What "need" is

The water the integration's own rules would give if money were no limit: your due marks, doses, rest nights, window and tank stay as they are. So a different due mark changes the need. The budget and the budget care don't.

A tank counts only with a fixed fill rate (`tank.fill_lpm`). With a level or fill flow sensor alone, its refills can't be worked out ahead, so the month is shown as if water never ran short, and the tank is never named as the reason; the second line says so, and the sensor's `tank_left_out` is `true`. Set the rate too, as an estimate, to have the tank counted. If its float waits for the level to drop, set the *Litres used before the float opens* (`tank.float_band_l`) too: empty, the tank refills as soon as water is drawn.

- **This month** is replayed on the weather your station recorded, and to the month's end on your normals and the forecast. "Covered" is the water the integration really delivered, plus what the money left will water. **What someone else waters** (you by hand, another automation, the controller's own program) lowers the need instead: a zone it leaves fine needs nothing, and nothing is short there. It costs irrigation nothing, so the budget is never named for it.
- **A normal year** comes from your monthly normals. Without `rain_normal` it counts no rain at all, so the need and both budgets come out too high (`upper_bound`): fill it in before you trust them.

In a dry run nothing is really watered. The month then shows what Live would have covered, with your budget and your care (`on_paper`), so you can judge a budget before you go Live. Water you gave by hand meanwhile lowers the need, as in Live. If the month began in Live, its real nights count up to the day you chose Dry run.

## Before you change the budget

1. Fill in `rain_normal` ([First setup](setup.md)).
2. Compare your `summer`, `winter` and `year` with the full and the good ones: they already include your `margin`, so they are figures to type in.
3. The good budget is usually much less than 80% of the full one: the last water you buy is the dearest, by the tariff's steps.

Nothing changes your budget by itself.

## When money isn't the reason

A repair names what else keeps the need out of reach, on most of the last 14 nights of this billing month that owed water: the window is too short, the wind limits leave too little calm, the tank fills too slowly, or the absolute maximum per night is too low. No budget helps there. The wind or the tank is named only when waiting for it cost at least half of the missing watering time; otherwise it is the window. The count starts again with each billing month, so a repair can go on its first day and come back some nights later. See [Repairs](messages.md#repairs); you can dismiss it for good. When the warning about your [settings' coverage](messages.md#repairs) already stands for the same cause, or you dismissed that one, this one stays quiet.

A low coverage also explains why [tonight's limit](entities.md#money) holds most nights: the money is spread over the month.

## When it is worked out

After each night, at midday, and 2 minutes after a start or a settings change. When too many hours of weather are missing, or the rain comes only from the forecast, the month's coverage is unknown, and `problem` says why; the two budgets are still worked out.
