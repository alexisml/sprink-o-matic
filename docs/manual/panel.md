# The panel

**Not in 2026.12.0 yet.** Sprink-O-Matic adds its own page to Home Assistant's sidebar: **Irrigation** ("Riego" in Spanish), with a sprinkler icon. It shows what is happening tonight and lets you do the few everyday things, in Home Assistant's own look, light or dark, on a phone or a computer. It is the simple view of [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views-decided-in-part-d-45); the settings and debug views come later.

Everything it says comes from the integration, in your user's language (English or Spanish): the same sentences as the sensors and the logbook.

## The first page

- **The alert,** when there is one, in words, at the top.
- **Tonight:** the window, what the night is doing now (watering, waiting and why, done), and what each zone will do, with the cost. **Cut** ends a night under way.
- **The zones:** each zone's dryness against its due mark, as a bar with the figures beside it; whether it is paused, skipped or watering; when it last watered; its soil probes, if it has any. **Skip tonight** and **Pause** are here.
- **Force…** opens force irrigate.
- **Last night, This month, Tank:** a page each, one tap away.

The mode is the button at the top right. Only an administrator may change it; others see it greyed.

## What asks first

**Skip tonight** and **Pause** (and what undoes them) act at once. Every other press asks first, with what it will do: Cut, Tank full, a change of mode, a change of budget care, taking back a forced watering ([D-57](../DESIGN.md#d-57-the-panels-pages-a-short-home-what-asks-first-one-force-page)).

## Force irrigate

**Force…** shows the four ways to force, each with what it would water and cost. Tap one for its own page: what each zone would get, the total, the cost and how much of it is past the month's budget, and when it starts. That page is its question: its button waters (or sets tonight's watering). Force full's page also takes an amount of your own, in mm: the figures are worked out again for it once you stop typing. See [Force irrigate](force.md).

A forced watering set for tonight shows on the first page, and on the force page with **Take it back**.

## Who may do what

Every user of your Home Assistant may open the panel. A read-only user sees everything, with each button greyed and the reason beside it. Changing the mode needs an administrator; everything else is for every user who isn't read-only ([D-47](../DESIGN.md#d-47-who-may-act-the-top-up-and-the-mode-for-administrators-the-rest-for-everyone), [D-56](../DESIGN.md#d-56-force-irrigate-the-figures-the-cap-who-presses-the-top-up-folded-in-the-dry-run-built)).

## When it can't show anything

- **"Sprink-O-Matic isn't loaded":** the integration is reloading, failed, or was removed. The page comes back by itself.
- **"This page is older than the integration":** after an update, reload the page (in the companion app, pull down or restart it).
- **No Irrigation entry in the sidebar:** an install copied from the repository with git has no built page; install a release through HACS. The sensors and entities work the same without it.
