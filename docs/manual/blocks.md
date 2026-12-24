# Blocks of watering

This page explains how a night's watering is laid out in blocks ([F-204](../features/planned-night.md#f-204-blocks-of-continuous-watering-up-to-a-maximum), [F-205](../features/planned-night.md#f-205-full-blocks-first)). It came with release 2026.12.1; 2026.12.0 followed every run, of any zone, with the soak pause, and never chained zones.

## The idea

Your pump and tank care how long water flows **in one go**, not which valve it flows through. So the limit is on a **block**: continuous watering, by one zone or several, up to a maximum you set.

- **Blocks are always filled up to the maximum** before stopping.
- **Inside a block**, when one zone is done, its valve closes, there is a **short gap** (30 seconds by default, set in seconds), and the next zone opens.
- **The maximum counts watering only.** The gaps don't count toward it: the limit is there for the tank and the pump, and no water flows during a gap.
- **Choosing the gap:** many pumps keep running for some seconds after a valve closes. A gap shorter than that keeps the pump running through the zone change; a longer one lets it stop and start again.
- **After a block** comes the **long wait**: the soak pause, or the tank refilling, whichever is longer. The soak counts the block's watering minutes (`soak_factor` × the block).
- **The order:** the zones' minutes are laid end to end, the driest zone first (its dryness times its weight; ties in the settings' order). A zone's minutes stay together: it finishes before the next zone starts, and may carry over into the next block. The trace's `order` step lists the order and the blocks the night expects, calm and the tank allowing.

## A worked example

Tonight Lawn needs 25 minutes and Verge 12 minutes; Lawn is the drier, so it goes first. The block maximum is 15 minutes, the gap 30 seconds, and the soak pause 30 minutes. The window opens at 00:05.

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
- The gap is timed to the second. The night looks at the time once a minute, so a block starts at its first look after the long wait: a real night's times can be up to a minute later than these.

## What the maximum is not

- **It isn't per valve.** Two zones can share a block. Each zone runs only once in a block, though.
- **It is the only limit on a run.** Your controller's own per-run limit doesn't shorten it. If your controller has one, that is yours to set: keep it at least a minute above the block maximum, or the controller may close a valve early (an alert says so).
- The settings are `waits.block_max_min` and `waits.zone_gap_s` ([setup](setup.md#waits-when-the-night-waits)).

## Choosing the numbers

- **Block maximum:** what your pump and tank handle in one go. With a tank, the block's water should fit in what the tank holds above its reserve; otherwise each block waits for the tank. A new install starts at 15 minutes; set your own.
- **Gap:** at least your controller's own delay between zones, or its pump or master-valve delay, if it has one. Otherwise the controller may hold back or refuse the next zone.
- **Soak pause:** it comes after a block, not after every run ([setup](setup.md#waits-when-the-night-waits)).

## Suggested longest runs, by soil

**On the Waits page: not in 2026.12.4 yet.** Water given faster than the soil takes it in runs off. These are typical longest runs before a pause, on flat ground, for spray heads that give about 38 mm of water an hour and rotors that give about 25. Make them shorter on slopes. A university leaflet gives shorter runs on clay (5 minutes for spray heads, 7 for rotors), so a clay garden may want those. Pause 30 to 60 minutes between runs, at least 60 on clay.

| Soil | Spray heads | Rotors |
|---|---|---|
| Clay | 6–8 min | about 13 min |
| Clay loam | about 12 min | about 19 min |
| Loam | about 15 min | about 27 min |
| Sandy loam | about 18 min | about 33 min |
| Sand | about 26 min | about 60 min |

Set the garden's soil (Site), and a zone's own soil and sprinkler type if you like, and the Waits page shows each zone's figures. A zone's own rate is its flow in L/min × 60 ÷ its area in m²: 10 L/min on 40 m² is 15 mm an hour. Well below the rate above, a run can be much longer; above it, make it shorter. They are only suggestions: you set the block maximum and the soak yourself. The sources are in [F-235](../features/planned-inputs.md#f-235-soil-type-and-sprinkler-type-for-suggestions-only).

<a id="built-as-proposed-still-open"></a>

## The details

The rules behind the above (DESIGN.md Q-52, Q-58, Q-60 to Q-64):

- **The order** is the driest zone first (Q-52), its dryness times its [weight](short-nights.md).
- **Too little of the block left** for the next zone's shortest run: the block ends early and that zone opens the next block (Q-62).
- **The tank:** while it refills, a block starts only when all its runs fit above the reserve; with no refill coming, a shorter block if at least one shortest run fits. At a zone change, a next run the tank can't hold ends the block (Q-63).
- **Wind (when it holds every zone left for the block), rain, a pause or wait switch, or someone else watering, seen when the gap ends:** the block ends there, and the long wait counts from the last valve's close (Q-64).
- **Another valve opening during a gap** stops the night in Live (D-53): nothing of ours is open, and nothing more opens. In Dry run it waits like any other watering (it ends the block).
- **A run closed before its end** (the controller's own run limit, or by hand; Q-96, D-60): the minutes it was open are booked, an alert says so until the next night, and the block goes on with the next zone after the gap; the zone's rest comes in a later block.
- **In Live**, the gap starts when our valve reports closed; a valve that doesn't is switched off again every 30 seconds for 2 minutes, then the night stops (D-54).
- **The default** block maximum is 15 minutes (Q-58).
