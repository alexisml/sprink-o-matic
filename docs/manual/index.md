# Sprink-O-Matic user manual

This manual is for people who run Home Assistant and want to try Sprink-O-Matic. You don't need to be a programmer, but you'll need to edit one block of settings written in YAML (the format Home Assistant uses for its own configuration).

It describes release **2026.12.0**. Every statement comes from that release's code, except passages marked **Not in 2026.12.0 yet:**: those describe what is built on `main` for the next release, and say what 2026.12.0 does instead. The release that brings them removes the marker. Where a rule is already described in [FEATURES.md](../FEATURES.md), the manual links to it by its id (for example [F-001](../features/watering.md#f-001-night-window)) instead of repeating it.

> **Warning: in development.** Sprink-O-Matic is experimental and is being built and tested on a single installation. Its behaviour, settings, entities and stored data may change or break without notice, and an update may need manual steps. **This release never opens a valve:** it offers only the modes Off and Dry run. Do not rely on it to water a garden unattended. It does not replace your controller's own limits, or someone looking at the garden.

## What it is

Sprink-O-Matic is a Home Assistant integration. It decides, every night, whether each part of your garden (each **zone**) needs water and how much. It works this out from:

- **Your weather station.** Every hour it works out how much water the soil lost to the sun, wind and warmth. Rain puts water back. The running result per zone is the **deficit**: how many millimetres short of "full" the soil is. See [F-002](../features/watering.md#f-002-soil-water-balance-the-deficit).
- **Your water bill.** You describe your tariff and how much you are willing to spend each month and each year. Watering stays inside that budget. When money runs short, waterings are spaced out rather than stopped. See [F-060](../features/money-and-tank.md#f-060-monthly-and-yearly-budget).
- **Your irrigation controller and tank.** Watering happens in short passes the controller allows, with a pause after each one, so the water soaks in and a tank can refill. See [F-030](../features/passes-and-safety.md#f-030-passes) and [F-033](../features/passes-and-safety.md#f-033-soak-after-every-pass).
- **Things that should make it wait:** wind, rain, a rain forecast, a tank that is refilling, and any entity you choose (a light, a pump, a "guests are here" switch).

Before each night it shows a **plan** of what it will do. After each night it shows **what it did**, and a **trace** that explains every decision.

Everything runs inside Home Assistant. The only outside data it uses is your weather entity's forecast.

## What it is not

- **Not a valve driver, yet.** This release offers Off and Dry run. Dry run plays the whole night "on paper", in real time, and writes what it would do to the logbook. Live (opening valves) is not offered yet; see [Not yet](not-yet.md).
- **Not a replacement for your controller.** It reads your controller's state and limits. It never changes them. (**Not in 2026.12.0 yet:** in Live it switches the valves and, when you give one, sets a zone's run time before each pass; see [In Live](controller.md#in-live).)
- **Not a sprinkler schedule.** You don't give it times and durations per zone. You give it your garden, your weather and your budget, and it decides.
- **Not a cloud service.** Nothing leaves your Home Assistant.

## Contents

| Page | What you'll find |
|---|---|
| [Install](install.md) | What you need, installing through HACS, updating, removing. |
| [First setup](setup.md) | The three setup steps and every setting, in plain words: meaning, unit, default and how to choose it. |
| [Modes, a day and a night](modes.md) | Off and Dry run, and what happens hour by hour. |
| [The panel](panel.md) | **Not in 2026.12.0 yet.** The Irrigation page in the sidebar: tonight, the zones, force irrigate, last night, the money and the tank. |
| [Entities](entities.md) | Every entity and attribute, and how to read it. |
| [Plans, summaries and messages](messages.md) | The plan, the last-night summary, the logbook, the alerts, and every message with what to do about it. |
| [Events, the blueprint and the safety message](events.md) | **Not in 2026.12.0 yet.** The events on Home Assistant's bus, the blueprint that sends them, and the safety message in Live. |
| [The debug trace](trace.md) | How to read why a zone did or didn't water. |
| [Your controller's limits](controller.md) | How the controller's per-run and daily limits, and its own programs, interact with Sprink-O-Matic. |
| [Dashboards](dashboards.md) | Examples with Home Assistant's built-in cards only. |
| [Force irrigate](force.md) | **Not in 2026.12.0 yet.** The four force buttons, their sensors, and the extra money. |
| [The simulator](simulator.md) | **Not in 2026.12.0 yet.** Replaying the rules over your history: what it would have watered and cost. |
| [Troubleshooting](troubleshooting.md) | Symptoms, causes and fixes. |
| [FAQ](faq.md) | Short answers to common questions. |
| [Glossary](glossary.md) | The words this manual uses. |
| [Blocks of watering](blocks.md) | Not in this release: how a night's watering is laid out in blocks, with a short gap between zones and the long wait after each block. |
| [How a short night is split](short-nights.md) | Not in this release: how a night with too little water is shared between zones, and what a zone's weight does. |
| [Not yet](not-yet.md) | What is planned or proposed but not in this release. |

## Where else to look

- [FEATURES.md](../FEATURES.md): every feature with its rules, settings and tests.
- [DECISIONS.md](../DECISIONS.md): the night as yes/no trees, matched to the trace.
- [DESIGN.md](../DESIGN.md) and [ARCHITECTURE.md](../ARCHITECTURE.md): for people changing the code.
