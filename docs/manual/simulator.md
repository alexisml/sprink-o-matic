# The simulator

**Not in 2026.12.0 yet:** this page describes the simulator built on `main` for the next release. 2026.12.0 has no simulator.

The simulator replays Sprink-O-Matic's own rules over your recorder's history: what it would have watered, and what that would have cost, with your settings as they are now or with some changed. It runs the same code as the integration's nights ([F-217](../features/planned-budget.md#f-217-simulator-proposed-engine-released-in-2026121)), day by day, in a second or so for a year.

**It never moves a valve and never sends anything.** It works on a copy of the integration's state and never changes the real one. The only entity it changes is `sensor.sprink_o_matic_simulation`.

## Running it

Developer tools → Actions → **Sprink-O-Matic: Simulate** (`sprink_o_matic.simulate`). Only administrators may run it. Tick "Return response" to see the report.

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
  traces: false                            # each night's trace, for runs of 3 days or fewer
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
| `real` | What the integration's own records hold for the same days: `kind` is `watered`, `dry_run` (only dry-run bookings, on paper), `mixed` or `none`. Watered litres and cost; dry-run litres apart. |
| `gaps` | Station hours missing or lacking a value, in all, per month (`months`) and the days that had any, counted as the dryness balance takes them: a solar reading missing by day fills the hour from the month's normal and is counted; at night it is 0 and not a gap. |
| `settings_changed` | The settings this run changed, by path. |
| `request` | What was asked, with the gust it used: `recorded` (each hour's maximum from the recorder) or `estimated` (the hour's mean wind). |
| `days` | One row per day: dryness at the day's end, zones past due, litres, cost, verdicts, waits, how the night stopped, gaps, and `assumed` (`rain`, `wind`). |

What a replay is not: the settings and tariff of today are applied to every past day; the wind is each hour's mean, and the rain each hour's total as a steady rate with the raining flag on whenever it rained, so a spell of wind or rain inside an hour is not seen (the notes count the nights where that could have changed the decision); the house's water is its expected month, so costs are estimates. The notes say each of these. A site left empty in the settings is Home Assistant's location, as for the integration.

The last report is kept and shown by `sensor.sprink_o_matic_simulation` (see [Entities](entities.md#sensorsprink_o_matic_simulation-simulation)). Its night traces, when asked for, are only in the stored report (read by the panel, later), not in the response.
