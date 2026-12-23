# The panel

Sprink-O-Matic adds its own page to Home Assistant's sidebar: **Irrigation** ("Riego" in Spanish), with a sprinkler icon. It shows what is happening tonight and lets you do the few everyday things, in Home Assistant's own look, light or dark, on a phone or a computer. It is the simple view, and for administrators the debug view, of [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views); the settings view comes later.

Everything it says comes from the integration, in your user's language (English or Spanish): the same sentences as the sensors and the logbook.

## The first page

- **The alert,** when there is one, in words, at the top. It is the same one alert as the alert sensor, the first by priority: a valve left open, a night stopped, a run the controller closed early, the absolute maximum reached, and the rest.
- **Warnings:** the warnings not dismissed (the absolute maximum's, a long dry spell, the money gone, the settings' coverage, a zone left drier on short nights, a meter's warnings), the same as Home Assistant's repairs. An administrator can **Dismiss** each: for good, but the settings' coverage can come back, and so does the tank's sensor at its next failure ([D-62](../DESIGN.md#d-62-dismissed-warnings-dismissed-for-good-one-list-with-restore-a-weekly-reminder)); see [Repairs](messages.md#repairs).
- **Tonight:** the window, what the night is doing now (watering, waiting and why, done), and what each zone will do, with the cost. **Cut** ends a night under way. Under it, tonight's limit in litres with its minutes beside it (or why there is none), what the night may use and what set that (tonight's limit, the money left, or the absolute maximum), and the absolute maximum per night. If the night reached the absolute maximum, or the plan is held there, that is said in red: check the settings (not in Off).
- **The zones:** each zone's dryness against its due mark, as a bar with the figures beside it; its weight; whether it is paused, skipped or watering; when it last watered; its flow, measured or estimated; its soil probes, if it has any. **Skip tonight** and **Pause** are here. Below the zones, the last short night: tap it to see how it was shared by weight, each zone's litres and how dry it was left (see [Short nights](short-nights.md)).
- **Force…** opens force irrigate.
- **Dismissed warnings,** for an administrator, when any are: each with when it was dismissed, its latest figures, whether it holds now, and **Restore**. The settings' coverage leaves the list by itself at 100%, or when it falls 10 points or more below what it was when dismissed (then it warns again).
- **Last night, This month, Tank:** a page each, one tap away (Tank only with a tank as the water supply, [F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited)). This month also shows how the money is made to last (`budget.spread`) and whether this month's "money is gone" notice went, once or twice, and when the first did. **Not in 2026.12.4 yet:** it also says how much of the zones' need this month's budget covers, and what cuts it most ([Budget and need](budget-need.md)). When someone else watered too, Last night gives the total, ours and theirs, and This month their litres, which are in none of the money's figures.

The mode is the button at the top right. Only an administrator may change it; others see it greyed.

## Each page has its own address

**Not in 2026.12.4 yet.** You can bookmark a page, link to it from a dashboard, or reload it:

| Page | Address |
|---|---|
| The first page | `/sprink-o-matic` |
| Force irrigate, and one choice | `/sprink-o-matic/force`, `/sprink-o-matic/force/force_now` (or `force_tonight`, `force_full_now`, `force_full_tonight`) |
| Last night, This month, Tank | `/sprink-o-matic/last_night`, `/sprink-o-matic/money`, `/sprink-o-matic/tank` |
| Dismissed warnings, Debug (administrators) | `/sprink-o-matic/dismissed`, `/sprink-o-matic/debug` |

**Back** (the browser's, or your phone's back gesture) does what the arrow at the top does: from a page to the first page, from a force choice to the force page. With a question or a list of choices open, Back closes that first, without answering. Up to 2026.12.4, Back left the panel from any of its pages.

## What asks first

**Skip tonight** and **Pause** (and what undoes them) act at once. Every other press asks first, with what it will do: Cut, Tank full, a change of mode, a change of budget care, taking back a forced watering ([D-57](../DESIGN.md#d-57-the-panels-pages-a-short-home-what-asks-first-one-force-page)).

## Force irrigate

**Force…** shows the four ways to force, each with what it would water and cost. Tap one for its own page: what each zone would get, the total, the cost and how much of it is past the month's budget, and when it starts. That page is its question: its button waters (or sets tonight's watering). Force full's page also takes an amount of your own, in mm: the figures are worked out again for it once you stop typing. See [Force irrigate](force.md).

A forced watering set for tonight shows on the first page, and on the force page with **Take it back**.

## Who may do what

Every user of your Home Assistant may open the panel. A read-only user sees everything, with each button greyed and the reason beside it. Changing the mode needs an administrator; everything else is for every user who isn't read-only ([D-47](../DESIGN.md#d-47-who-may-act-the-top-up-and-the-mode-for-administrators-the-rest-for-everyone), [D-56](../DESIGN.md#d-56-force-irrigate-the-figures-the-cap-who-presses-the-top-up-folded-in-the-dry-run-built)).

## The debug view

For administrators, the first page has one more line: **Debug**, why it decided what it decided. Its tabs:

- **Tonight** and **Last night:** the night's trace, step by step: each check, its outcome (✓ passes, ✗ stops, ⏸ waits, ~ adjusts, → decides, ▶ runs, • notes, ? unknown; a plan's steps are paler), its sentence; tap a step for its rule and numbers. Before a night begins, Tonight is the plan's trace.
- **Inputs:** every entity you set, as read now: its value and unit, how long ago it reported, and whether it is fresh, stale past its age limit, or unavailable.
- **Gaps:** the last hour counted, the hours filled from the month's normals, the hours with no rain reading, the hours an input was missing.
- **Runs:** every booked run, newest first, fifty at a time.
- **State:** the stored state, raw.

The traces are the integration's working notes, in English in every language. It is read when you open it and when you press **Refresh**, not kept live. It is the same as the diagnostics download, shown, and it is what to send with a question about a night (see [The debug trace](trace.md)).

## When it can't show anything

- **"Sprink-O-Matic isn't loaded":** the integration is reloading, failed, or was removed. The page comes back by itself.
- **"This page is older than the integration":** after an update, reload the page (in the companion app, pull down or restart it).
- **No Irrigation entry in the sidebar:** an install copied from the repository with git has no built page; install a release through HACS. The sensors and entities work the same without it.
