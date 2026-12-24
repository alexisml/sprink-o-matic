# Events, the blueprint and the safety message

Sprink-O-Matic tells you what it does in three ways ([F-212](../features/planned-night.md#f-212-notifications), DESIGN.md D-51 and D-52):

1. **Events on Home Assistant's bus, always,** in every mode. Automations can react to them.
2. **A blueprint** in this repository that turns the events into messages, sent with whatever actions you choose: a phone notification, a speaker, a chat. Rich or "live" notifications are built this way, outside the integration.
3. **One optional plain-text safety message,** built in, sent only in Live, only for three things. It needs nothing but a notify action.

## The events

One event type, `sprink_o_matic_event`. Each event's data has:

| Key | Always | What it is |
|---|---|---|
| `type` | yes | What happened (below). |
| `mode` | yes | `off`, `dry_run` or `live`: the mode when it happened. A dry-run night announces its passes too, marked `dry_run`. |
| `text` | yes | The sentence, in your Home Assistant language (English or Spanish). |

And by `type`:

| `type` | When | More data |
|---|---|---|
| `night_started` | A night begins, at its window's start. | `night` (the night's date), `window_end`, `dry_run`, `verdicts` (each zone's verdict), `force` (`force` or `full` for a [forced watering](force.md), else none). |
| `pass_started` | A pass opens a zone's valve (in a dry run: would open). | `zone` (its key), `valve`, `minutes`, `start`, `end`, `dry_run`, `night`. |
| `pass_ended` | The pass ends: the valve reported closed (a dry run: its minutes are over). | `zone`, `valve`, `start`, `minutes` (as run), `litres`, `dry_run`, `night`. |
| `night_ended` | The night ends, for whatever reason. | `night`, `stopped` (the reason's key, or none for a night that finished), `normal` (true for a normal end), `dry_run`, `delivered_l` and `short_l` (litres per zone). |
| `alert_on` | The Alert sensor turns on, or changes to another alert. | `key`: which alert. |
| `alert_off` | That alert goes away. Its `text` is "Cleared: " and the alert's sentence. | `key`. |
| `valve_switched_off` | Sprink-O-Matic switched off a valve it had switched on, with no watering of its own running ([Your controller](controller.md#in-live)). Once per valve and reason until it is opened for another pass, not per retry. | `zone`, `valve` (the entity), `why`: `late_open` (it turned on during the hold after a switch-on that didn't take, by hand too) or `left_on` (left on after a stop, or on again within a minute of our run's end), `until` (for `late_open`: when the hold ends). |
| `force_cancelled` | A [forced watering for tonight](force.md) went before its night: taken back with `sprink_o_matic.cancel_force`, or dropped because the mode changed (a press holds only in the mode it was made in) or, **not in 2026.12.4 yet**, because the settings were changed, from the panel or from Configure. | `night`, `kind` (`force` or `full`), `amount_mm`, `reason`: `cancelled`, `mode_changed` or `settings_changed`. Its `mode` is the mode it was pressed in, so a press made in Live and dropped by leaving Live is still a Live event. |
| `budget_gone` | At a window's start, this billing month's money no longer pays one proper watering of the cheapest zone to water, or its spending reached the ceiling, while a zone is due or will be before the month ends ([F-230](../features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone)). At most twice a billing month, the second only after money was added (a forced night's extra, or a higher budget); not in the month's last 2 nights, not in Off, not on a forced night, not in YOLO, not with `budget.notify_gone` off. In the blueprint's defaults. | `spent`, `cap` (this month, in the bill's currency), `days_left`, `sent` (1 or 2), `zones` (by key: `dryness_mm`, `due_mm`, `month_end_mm`: how dry at the month's end without water, at the month's normal evaporation), `url`: the panel's Force full page (`/sprink-o-matic?page=force`), for a notification's button. |
| `summary` | **Not in 2026.12.4 yet.** What happened in the billing month ([F-234](../features/planned-budget.md#f-234-summary-notification-of-what-happened)): at 09:00 on the next month's first day, and with `notices.summary` on `mid_and_month_end` also on the middle day; never with `off`. In every mode; in Off only when something happened that month. In the blueprint's defaults. | `period` (`mid` or `end`), `start` and `end` (dates), `zones` (by key: `nights`, `litres`), `outside_l` (what someone else watered, in no other figure), `on_paper` (true: a dry run, so what Live would have watered and cost), `spent` (none: a dry run whose month couldn't be replayed, or a lost price of the tariff), `cap` (none: no limit) and `extra` (forced, past the budget; none: a lost price), in the bill's currency, `coverage_pct` ([Budget and need](budget-need.md)), `budget_gone_on` (the day the money ran out), `nights_stopped` (how many, by the reason's key), `alerts` (how many times, by the alert's key). |
| `live_restart` | Home Assistant started with the mode in Live, once it has started (so a notify action loaded after Sprink-O-Matic is there). A reload or an options save is no restart: nothing then. **Not in 2026.12.4 yet:** while a night's failure stands ([Messages](messages.md)), it has no `text` and the safety message doesn't go out. | none. |

Every event also carries `mode`: for a night's events (`night_started`, `pass_started`, `pass_ended`, `night_ended`) the mode that night runs in, `live` or `dry_run`, whatever the select says by the time; for the others the select's mode.

Times are ISO 8601 strings with their offset. The reasons in `stopped` are those of [Messages: why a night stopped](messages.md); **a normal end** is a night that finished, owed nothing, or ran out of time (`window_closed`, `no_time`, `window_empty`, `no_sun_times`).

To see them: **Developer tools → Events**, listen to `sprink_o_matic_event`.

## The blueprint

`blueprints/automation/sprink_o_matic/messages.yaml`, in this repository. Import it (**Settings → Automations & scenes → Blueprints → Import blueprint**, with its address on GitHub), then make an automation from it:

- **What to send:** the kinds of event. By default: a night begins, a zone starts, a night ends, an alert turns on, back in Live after a restart, a valve switched off outside a watering, a forced watering for tonight dropped or cancelled, the month's money gone, and the month's summary (not in 2026.12.4 yet).
- **In which modes:** Live by default. Add Dry run to see what a real night would say, and Off to hear alerts while it is off. A night's events count in the mode that night ran in.
- **Send with:** your actions. In them, `{{ text }}` is the sentence and `{{ event }}` all of the event's data, for example `{{ event.zone }}` or `{{ event.end }}`.

A "zone starts" event carries its end time, so a phone notification can show a countdown or a progress bar built from `start` and `end`, with whatever your phone's notify action supports.

## The safety message

In the integration's options, **Inputs** step: **Safety message: notify action** (for example `notify.notify`, or a phone's `notify.mobile_app_…`) and, optionally, **Safety message: data** (added to the call, for example a `title`).

- **Only in Live.** In Off and Dry run it isn't sent, whatever is set. A dry-run night never sends anything, even when its end comes from switching to Live. Leaving Live during a night stops that night first, while still in Live, so its stop is sent.
- **The action must be a notify action** (`notify.…`) **or a script** (`script.…`); the form refuses anything else.
- **Nothing set, nothing sent.**
- The same action also gets the weekly reminder of warnings you haven't dismissed, in every mode but Off ([Repairs](messages.md#repairs)).
- **Sent for exactly three things:**
  - back in Live after a restart (once);
  - a night stopped for anything but a normal end: a fault, the controller unreachable, a valve that didn't open or didn't report closed, another valve opening, a cut by hand, a mode change;
  - an alert turning on, once per alert per night, and a night that keeps failing for one cause once in all (not in 2026.12.4 yet) (a "night" here runs noon to noon, so an alert by day isn't counted with the night before). A stopped night's own alert isn't sent again. One of them: a valve Sprink-O-Matic opened that is still on after 2 minutes of switching it off, when no night of ours is running it ([Your controller](controller.md#in-live)).
- A night beginning, each pass and a normal end are events only: use the blueprint for those.
- It is plain text: the same sentence as the event's `text`.
