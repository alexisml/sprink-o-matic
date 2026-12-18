# Blocks of watering

> **Not in release 2026.12.0.** This page explains how a night's watering will be laid out in blocks. The idea was decided by the owner on 2026-12-17 ([F-204](../features/planned-night.md#f-204-blocks-of-continuous-watering-up-to-a-maximum-decided-in-part-d-31-d-32-d-42-d-43), [F-205](../features/planned-night.md#f-205-full-blocks-first-decided-d-32)). Several details are still proposed and may change. Today's release follows every run, of any zone, with the soak pause, and never chains zones.

## The idea

Your pump and tank care how long water flows **in one go**, not which valve it flows through. So the limit is on a **block**: continuous watering, by one zone or several, up to a maximum you set.

- **Blocks are always filled up to the maximum** before stopping.
- **Inside a block**, when one zone is done, its valve closes, there is a **short gap** (30 seconds by default, set in seconds), and the next zone opens.
- **The maximum counts watering only.** The gaps don't count toward it: the limit is there for the tank and the pump, and no water flows during a gap.
- **Choosing the gap:** many pumps keep running for some seconds after a valve closes. A gap shorter than that keeps the pump running through the zone change; a longer one lets it stop and start again.
- **After a block** comes the **long wait**: the soak pause, or the tank refilling, whichever is longer.

## A worked example

Tonight Lawn needs 25 minutes and Verge 12 minutes. The block maximum is 15 minutes, the gap 30 seconds, and the soak pause 30 minutes. The window opens at 00:05.

```text
00:05  ├─ Block 1 ─────────────┤
       Lawn 15 min
00:20                           long wait, 30 min
00:50  ├─ Block 2 ─────────────┤
       Lawn 10 min · gap 30 s · Verge 5 min
01:05:30                        long wait, 30 min
01:35:30 ├─ Block 3 ───┤
       Verge 7 min
01:42:30 done
```

- Lawn's 25 minutes are 15 in the first block and 10 in the second.
- Verge starts in the second block, as soon as Lawn is done, and finishes in the third.
- Each zone still gets a long wait between two runs of its own, so the water soaks in.

## What the maximum is not

- **It isn't per valve.** Two zones can share a block. Each zone runs only once in a block, though.
- **It is the only limit on a run.** Your controller's own per-run limit doesn't shorten it. If your controller has one, that is yours to set: keep it at least a minute above the block maximum, or the controller may close a valve early (an alert says so).
- **Not in 2026.12.0 yet:** **the setting already exists:** `waits.block_max_min` bounds each pass, though blocks aren't built yet ([setup](setup.md#waits-when-the-night-waits)).

## Choosing the numbers

- **Block maximum:** what your pump and tank handle in one go. With a tank, the block's water should fit in what the tank holds above its reserve; otherwise each block waits for the tank. A new install starts at 15 minutes (proposed); set your own.
- **Gap:** at least your controller's own delay between zones, or its pump or master-valve delay, if it has one. Otherwise the controller may hold back or refuse the next zone.
- **Soak pause:** as today ([setup](setup.md)). It now comes after a block instead of after every run.

## Still open

These are proposed and waiting for a decision (DESIGN.md Q-57 to Q-67):

- what happens when the end of a block leaves too little time for the next zone's shortest run;
- what wind, rain or a pause switch seen during a gap does;
- what happens when another valve opens during a gap;
- the default for the block maximum.
