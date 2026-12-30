# The simulator

The simulator replays Sprink-O-Matic's own rules over your recorder's history: what it would have watered, and what that would have cost, with your settings as they are now or with some changed. It runs the same code as the integration's nights ([F-217](../features/planned-budget.md#f-217-simulator)), day by day, in a second or so for a year.

**A simulation never moves a valve and never sends anything.** It works on a copy of the integration's state and never changes the real one. Its report goes only to who runs it: nothing is stored and no entity changes.

> **Not in 2026.12.8 yet:** up to that release the last report was kept, and `sensor.sprink_o_matic_simulation` showed it. The update removes both, and the field `traces`: take them out of any dashboard, automation or script that uses them. The action must now be asked for its report: a script or automation that calls it without `response_variable` worked before, and fails after the update.

## In the panel

*Not in 2026.12.8 yet.* In the panel, **Settings** → **Simulator**, for administrators:

1. **Which past days to replay:** one of the last two billing months, or your own dates, up to 31 days. A month that your rain gauge's history doesn't reach is there and can't be chosen: a replay needs a month of history before its first day.
2. **Which settings to try:** the budget care, the most for the month (summer's, winter's, or both when the days have both), the rest nights, and the deficit at which each zone is watered. Change one or several: they are tried together. Each says what it is today.
3. **Simulate.** The page replays the days twice: as your settings are today, and with your changes. It takes a few seconds, and **Stop** ends it. If the browser loads the page again meanwhile, that run ends by itself, in 30 seconds at most; until then a new one has to wait.

The result has a column for each:

- **What you tried,** beside today's values.
- **Water and cost,** both estimates.
- **Nights watered.**
- **Days when some zone needed water:** at the day's end it was at its deficit or past it. Some are normal; many in a row mean the water wasn't enough.

Under it is **what really happened** on those days, by the integration's own records. Don't read the difference with the table as what your change does: a replay isn't the past (see the end of this page). If some days lack part of the station's data, it says how many, and warns when that is more than a fifth of the hours.

**What each night did** is a calendar with one mark for each night, on the day it began. It starts closed on a phone and open on a wide screen.

- The marks are Home's: a drop, it watered; a cloud, it waited for the rain; a clock, it waited or rested; red, no money was left or there was a problem; a dash, no zone needed water. Under the calendar is what each mark stands for in these nights.
- When there is a trial, choose above it whose nights to see: today's settings or the trial.
- Press a day to see what each zone did that night, and the rain of that day. It stays when you change the result, so you can compare the same night.
- With the keyboard, the arrows go from day to day and Enter presses one.

**See more: the deficit in a chart** has a chart for each result in the table, all to one scale, from -100% to 200%. It starts closed on a phone and open on a wide screen.

- Each line is a zone's deficit at the end of each day, as a share of the deficit at which it waters in that result. At 100% it needs water. The dots are its waterings. A line over 200% stays at the top edge with a mark, "more than 200%"; press the chart there for the real figure.
- With three zones or more and over two weeks, the charts show one zone at a time: press its name to choose it.

**Keep to compare** keeps a trial, so that the next one stands beside it instead of taking its place. You can keep two; to try another, remove one. Only trials of the same days share the table. One of other days stays under **Trials kept**, with its dates and what it tried.

**Apply to my settings** makes a trial's changes your real settings, and leaves the rest as they are. It asks first, with each value now and the new one. It also says if a force is waiting, which it cancels, or if you changed other settings after the trial, and when this page won't keep how it was before. Then:

- The trial's column becomes **As it is today**, and today's becomes **As it was before**. Nothing is run again.
- If the connection to Home Assistant is lost before the answer, the page says that it doesn't know. Once it is back, a trial that was applied says "These are your settings already".
- To go back, apply **As it was before**. It stays under **Trials kept** until you remove it, apply another trial or load the page again.
- If other settings had changed since the trial, the columns keep their names: simulate again to see your settings of now.

What you typed, the last result and the trials kept stay while you look at other pages, and go when the browser loads the page again. If you change your settings meanwhile, the page says which results are from before.

## Running it as an action

Developer tools → Actions → **Sprink-O-Matic: Simulate** (`sprink_o_matic.simulate`). Only administrators may run it. Its report is all it gives, so a script that calls it must take it, with `response_variable`.

```yaml
action: sprink_o_matic.simulate
data:
  config_entry_id: <your installation>    # required: pick it from the list
  days: 30                                 # 1 to 400; default 30
  start: "2027-03-01"                      # the first day; default: that many days before today
  settings:                                # only for this run, by path; checked like the settings form
    budget.summer: 4000
    zones.lawn.kc: 0.45                     # a zone by its key
  care: normal                             # default: the current care
  accounting: as_if_watered                # or dry_run
  forecast: none                           # or perfect
```

- **The past only.** The last day must be before today.
- **Changed settings** are checked as the settings forms check a save: each against its row, then the whole, refused only for what the change adds. A stored value a newer version refuses doesn't block every run. A refusal names each setting and why, in Home Assistant's language.
- **Start:** each run starts as a new installation would on the first day, its balance worked out over the 30 days before it. So you need about a month more of history than the days you ask for.
- **Accounting:** *As if watered* counts each night's water as if it had been delivered: the soil gets wetter and the money is spent, as it would be in Live. *Dry run* counts it as the integration's dry run does: nothing is credited, so the next night owes it again. Use it to compare with nights the integration ran in dry run.
- **Forecast:** Home Assistant keeps no past forecasts. *None* never holds a night for rain ahead, so it waters more than a real run would. *Perfect* treats the rain that fell as foreseen exactly, so it waters less.
- One simulation runs at a time; it stops after 30 seconds, and when Home Assistant stops.

It needs a rain gauge (a daily total or a rate). With only a forecast for rain there is no rain history: every past hour would count as dry, so it refuses.

## The report

The response has:

| Part | What it says |
|---|---|
| `notes` | What the replay assumed, in words. Read these first. |
| `period` | First day, last day, number of days. `spin_up_from`: where the balance starts. |
| `totals` | Litres per zone, cost, days each zone was at or past its due mark, nights watered, nights stopped early by reason, `verdicts`: each zone's nights by verdict (`water`, `resting`, `not_due`, …), and `nights_assumed`: the nights whose rain or wind was decided inside an hour, which the station's history doesn't keep. |
| `real` | What the integration's own records hold for the same days: `kind` is `watered`, `dry_run` (only dry-run bookings, on paper), `mixed` or `none`. Watered litres, and the cost of ours; dry-run litres apart. `days_watered`: the nights that gave water, counted as `nights_watered` (*not in 2026.12.8 yet:* up to that release both count dates, so a night across midnight counts twice). `outside_l`: the part of the litres someone else gave, in no cost. |
| `gaps` | Station hours missing or lacking a value, in all, per month (`months`) and the days that had any, counted as the deficit balance takes them: a solar reading missing by day fills the hour from the month's normal and is counted; at night it is 0 and not a gap. |
| `settings_changed` | The settings this run changed, by path. |
| `request` | What was asked, with the gust it used: `recorded` (each hour's maximum from the recorder) or `estimated` (the hour's mean wind). |
| `due_mm` | The deficit at which each zone waters, in this run. *Not in 2026.12.8 yet.* |
| `made_with` | A code for the installation's own settings and care when the run began. Two reports with different codes don't have the same settings behind what was tried. *Not in 2026.12.8 yet.* |
| `days` | One row per day: deficit at the day's end, zones past due, litres, cost, verdicts, waits, how the night stopped, gaps, and `assumed` (`rain`, `wind`). *Not in 2026.12.8 yet:* `rain_mm`, the rain the station measured that day; `reason`, one word for what the night did for the whole garden; and `says`, what the night did in words: a line for each zone, with all the water the night gave it, and one for the rain. |

*Not in 2026.12.8 yet:* `reason` is the first of these that some zone has: `watered` (any zone got water), `problem` (a zone can't be watered: no flow known, no rain readings, or a fault cut the night off), `money` (none left for it), `rain` (held for rain, falling or ahead), `waited` (the wind, the tank, no time left, saving for later), `rested`, `not_needed`. So one zone with a problem names the night, though another only waited. It is empty when the last night wasn't over at the end of the run. `nights_watered` counts the `watered` ones: a night across midnight is one.

With a window across midnight, litres and nights don't fall on the same rows. The litres and the cost are in the row of the date each watering started; the verdicts, the waits and the `reason` are in the row of the night's own date, the day it began. So a row can say `rested` and have litres: they are the end of the night before. `says` tells a night's water on the night's own row. A window set back to the evening before (`00:05` with an offset of −180 minutes) gives each night the date of the next day: the night that begins on the last evening has its litres in that day's row and in the totals, and no row or count of its own. A watering under way when the last day ends is in the records' figures (`real`) and not in the simulation's: one watering and one night at most.

What a replay is not: the settings and tariff of today are applied to every past day; the wind is each hour's mean, and the rain each hour's total as a steady rate with the raining flag on whenever it rained, so a spell of wind or rain inside an hour is not seen (the notes count the nights where that could have changed the decision); the house's water is its expected month, so costs are estimates. The notes say each of these. A site left empty in the settings is Home Assistant's location, as for the integration.

Nothing keeps the report: note the figures you want to compare.
