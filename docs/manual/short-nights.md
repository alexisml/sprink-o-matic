# How a short night is split

This page explains how a short night is shared between zones, and what each zone's **importance** does ([F-201](../features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling)). It came with release 2026.12.3; before, zones were watered one after the other until the water ran out.

## When this matters

Most nights there is enough. Every zone that needs water gets all of its dose, and **the zones' importance does nothing**.

A night is **short** when the zones together need more than the night can give. What a night can give is the smallest of:

- tonight's limit, which is worked out from the money left this month ([F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget));
- the money left;
- the absolute maximum per night, and a zone's own maximum when set;
- the time in the window, and the water in the tank (these are still checked pass by pass, during the night).

Only then does the split below decide who gets what.

## The idea: fill the driest first

Think of each zone's **water deficit** (in millimetres) as a hole to fill.

1. The driest zone is watered first, until it is no drier than the next one.
2. Then both are watered together, so they stay level.
3. This goes on until tonight's water runs out. With equal importance, the zones end the night **equally dry**.

This is called *water-filling*: like pouring water into a row of pits of different depths, the deepest fills first, and once the levels meet they rise together.

A zone never gets more than its normal dose, however much is left. A zone that needs less leaves the rest to the others.

## A worked example

Two zones, Lawn and Verge:

- Lawn is **12 mm** dry, and its sprinklers need 2.5 minutes for each mm.
- Verge is **8 mm** dry, and needs 2 minutes for each mm.
- Their doses would take 25 and 16 minutes, 41 in all. Tonight there are **36 minutes**.

Each █ is about 1 mm of deficit:

```text
Before the night
  Lawn   ████████████   12 mm
  Verge  ████████        8 mm

After the first 10 minutes, all of them on Lawn: Lawn is now level with Verge
  Lawn   ████████        8 mm
  Verge  ████████        8 mm

After the other 26 minutes, shared so both stay level
  Lawn   ██              2.4 mm   (24 minutes in all)
  Verge  ██              2.0 mm   (12 minutes in all)
```

Both end about 2 mm dry. They would be exactly level, 2.2 mm each, but watering comes in whole minutes, and the spare minute went to the zone that was then drier.

The zones get **the same depth, not the same minutes**. Lawn's sprinklers are slower per mm, so it needs more minutes for the same mm.

## What a zone's importance does

**Zone importance** (`weight` in the YAML) says how much a zone matters when the water is short. It is **1** for every zone unless you change it. Up to 2026.12.6 it was called *Weight*: the new name isn't in 2026.12.6 yet.

On a short night, the zones end with their remaining deficit in **inverse proportion to their importance**:

- **An importance of 2** means the zone ends about **half as dry** as a zone with 1.
- With 3 and 1, the second ends 3 × as dry as the first.
- Equal numbers, whatever they are (1 and 1, or 5 and 5), share alike.

Example: Lawn and Verge are both **14 mm** dry, and there are 36 minutes.

```text
Equal importance (1 and 1)
  Lawn   ██████          6.0 mm   (20 minutes)
  Verge  ██████          6.0 mm   (16 minutes)

Lawn 2, Verge 1
  Lawn   ████            4.0 mm   (25 minutes)
  Verge  ████████▌       8.5 mm   (11 minutes)
```

With 2, Lawn ends half as dry as Verge: about 4.2 mm against 8.3 mm before rounding to whole minutes.

## What it doesn't do

- **It isn't an order.** A zone with more importance isn't watered "first, and the rest if anything is left". A much drier zone with less importance still gets water. For example, with Lawn at 2 but only 9 mm dry, and Verge at 1 but 14 mm dry, a 30-minute night gives Verge 7.5 mm and Lawn 6 mm.
- **It doesn't matter on a night with enough water.** Every zone gets its dose.
- **It doesn't make a zone water more often,** or change its dose. It only shares a short night.
- **It isn't a share of the money.** All zones spend from one monthly budget.

This is why the setting isn't called *priority*, which sounds like a strict order. It does count in the order: the zone with the largest deficit times importance waters first, so at the same deficit the more important one does. A strict order was rejected because it can leave the other zone dry night after night.

## A part too small to be worth it

When a zone's part of a short night would be less than its minimum dose, it gets nothing tonight. Its part goes to the others, so the pump isn't started for a watering too small to count. It stays the driest, so it comes first on the next night.

## Choosing the importance

- Leave every zone at **1** unless one really matters more. Equal importance keeps the zones equally dry.
- Use **2** for a zone you want kept noticeably wetter than the others when water is short, such as a new lawn or a vegetable bed.
- Large differences (10 against 1) leave the other zones very dry on short nights.

## Where to see it

- **The debug trace:** its `allot` step has the level of the night and, for each zone, the litres, minutes and mm it gets, what it is left with and what bound it; a zone on a short night also has a `part` step ([The debug trace](trace.md)).
- **The panel:** the zones' importance and the last short night, on its first page ([The panel](panel.md)). A repair suggests more importance when short nights keep leaving a zone drier than the others ([Repairs](messages.md#repairs)).
