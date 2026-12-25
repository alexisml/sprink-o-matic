# Passes and rests

This page explains how a night's watering is laid out in passes, with a rest after each ([F-204](../features/planned-night.md#f-204-blocks-of-continuous-watering-up-to-a-maximum), [F-205](../features/planned-night.md#f-205-full-blocks-first)). It came with release 2026.12.1; 2026.12.0 followed every run, of any zone, with the soak pause, and never chained zones.

**Not in 2026.12.6 yet: these words.** Up to 2026.12.6 the settings and the messages said "block" for a pass, "soak" for the rest after it, and "run" for some of both. The settings' keys keep those names (`waits.block_max_min`, `waits.soak_min`), and nothing about the watering changed.

## The idea

Your pump and tank care how long water flows **in one go**, not which valve it flows through. So the limit is on a **pass**: the watering between two rests, by one zone or several one after another, up to a maximum you set. Each zone waters once in a pass.

- **Passes are always filled up to the maximum** before stopping.
- **Inside a pass**, when one zone is done, its valve closes, there is a **short gap** (30 seconds by default, set in seconds), and the next zone opens.
- **The maximum counts watering only.** The gaps don't count toward it: the limit is there for the tank and the pump, and no water flows during a gap.
- **Choosing the gap:** many pumps keep running for some seconds after a valve closes. A gap shorter than that keeps the pump running through the zone change; a longer one lets it stop and start again.
- **After a pass** comes the **long wait**: the rest, or the tank refilling, whichever is longer. The rest counts the pass's watering minutes (`soak_factor` × the pass).
- **The order:** the zones' minutes are laid end to end, the driest zone first (its deficit times its importance; ties in the settings' order). A zone's minutes stay together: it finishes before the next zone starts, and may carry over into the next pass. The trace's `order` step lists the order and the passes the night expects, calm and the tank allowing.

## A worked example

Tonight Lawn needs 25 minutes and Verge 12 minutes; Lawn is the drier, so it goes first. The longest pass is 15 minutes, the gap 30 seconds, and the rest 30 minutes. The window opens at 00:05.

```text
00:05  ├─ Pass 1 ──────────────┤
       Lawn 15 min
00:20                           long wait, 30 min
00:50  ├─ Pass 2 ──────────────┤
       Lawn 10 min · gap 30 s · Verge 5 min
01:05:30                        long wait, 30 min
01:35:30 ├─ Pass 3 ────┤
       Verge 7 min
01:42:30 done
```

- Lawn's 25 minutes are 15 in the first pass and 10 in the second.
- Verge starts in the second pass, as soon as Lawn is done, and finishes in the third.
- Each zone still gets a long wait between two runs of its own, so the water soaks in.
- The gap is timed to the second. The night looks at the time once a minute, so a pass starts at its first look after the long wait: a real night's times can be up to a minute later than these.

## What the maximum is not

- **It isn't per valve.** Two zones can share a pass.
- **It is the only limit on a run.** Your controller's own per-run limit doesn't shorten it. If your controller has one, that is yours to set: keep it at least a minute above the longest pass, or the controller may close a valve early (an alert says so).
- The settings are `waits.block_max_min` and `waits.zone_gap_s` ([setup](setup.md#waits-when-the-night-waits)).

## Choosing the numbers

- **Longest pass without a rest:** what your pump and tank handle in one go. With a tank, the pass's water should fit in what the tank holds above its reserve; otherwise each pass waits for the tank. A new install starts at 15 minutes; set your own.
- **Gap:** at least your controller's own delay between zones, or its pump or master-valve delay, if it has one. Otherwise the controller may hold back or refuse the next zone.
- **The rest:** it comes after a pass, not after every zone ([setup](setup.md#waits-when-the-night-waits)).

## Suggested longest passes, by soil

The Waits page shows these too. Water given faster than the soil takes it in runs off. These are typical longest passes before a rest, on flat ground, for spray heads that give about 38 mm of water an hour and rotors that give about 25. Make them shorter on slopes. A university leaflet gives shorter ones on clay (5 minutes for spray heads, 7 for rotors), so a clay garden may want those. Rest 30 to 60 minutes between passes, at least 60 on clay.

| Soil | Spray heads | Rotors |
|---|---|---|
| Clay | 6–8 min | about 13 min |
| Clay loam | about 12 min | about 19 min |
| Loam | about 15 min | about 27 min |
| Sandy loam | about 18 min | about 33 min |
| Sand | about 26 min | about 60 min |

Set the garden's soil (Site), and a zone's own soil and sprinkler type if you like, and the Waits page shows each zone's figures. A zone's own rate is its flow in L/min × 60 ÷ its area in m²: 10 L/min on 40 m² is 15 mm an hour. Well below the rate above, a pass can be much longer; above it, make it shorter. They are only suggestions: you set the longest pass and the rest yourself. The sources are in [F-235](../features/planned-inputs.md#f-235-soil-type-and-sprinkler-type-for-suggestions-only).

<a id="built-as-proposed-still-open"></a>

## The details

The rules behind the above (DESIGN.md Q-52, Q-58, Q-60 to Q-64):

- **The order** is the driest zone first (Q-52), its deficit times its [importance](short-nights.md).
- **Too little of the pass left** for the next zone's shortest pass: the pass ends early and that zone opens the next one (Q-62).
- **The tank:** while it refills, a pass starts only when all of it fits above the reserve; with no refill coming, a shorter one if at least a shortest pass fits. At a zone change, a next zone's part that the tank can't hold ends the pass (Q-63).
- **Wind (when it holds every zone left for the pass), rain, a pause or wait switch, or someone else watering, seen when the gap ends:** the pass ends there, and the long wait counts from the last valve's close (Q-64).
- **Another valve opening during a gap** stops the night in Live (D-53): nothing of ours is open, and nothing more opens. In Dry run it waits like any other watering (it ends the pass).
- **A run closed before its end** (the controller's own run limit, or by hand; Q-96, D-60): the minutes it was open are booked, an alert says so until the next night, and the pass goes on with the next zone after the gap; what the zone is still owed comes in a later pass.
- **In Live**, the gap starts when our valve reports closed; a valve that doesn't is switched off again every 30 seconds for 2 minutes, then the night stops (D-54).
- **The default** longest pass is 15 minutes (Q-58).
