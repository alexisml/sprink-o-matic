# How a short night is split

> **Not in release 2026.12.0; built, not released yet.** This page explains how a short night is shared between zones, and what each zone's **weight** setting does. The method was decided by the owner on 2026-12-17 ([F-201](../features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling-decided-in-part-d-27-d-29-d-30)); rounding and the smallest watering worth doing on 2026-12-19 (D-58). Today's release waters the zones one after the other, in the order of your settings.

## When this matters

Most nights there is enough. Every zone that needs water gets all of its dose, and **the weights do nothing**.

A night is **short** when the zones together need more than the night can give. What a night can give is the smallest of:

- tonight's limit, which is worked out from the money left this month ([F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget-decided-in-part-d-28));
- the money left;
- the absolute maximum per night, and a zone's own maximum when set;
- your controller's daily limits (not counted yet);
- the time in the window, and the water in the tank (these are still checked pass by pass, during the night).

Only then does the split below decide who gets what.

## The idea: fill the driest first

Think of each zone's **dryness** (its deficit, in millimetres) as a hole to fill.

1. The driest zone is watered first, until it is no drier than the next one.
2. Then both are watered together, so they stay level.
3. This goes on until tonight's water runs out. With equal weights, the zones end the night **equally dry**.

This is called *water-filling*: like pouring water into a row of pits of different depths, the deepest fills first, and once the levels meet they rise together.

A zone never gets more than its normal dose, however much is left. A zone that needs less leaves the rest to the others.

## A worked example

Two zones, Lawn and Verge:

- Lawn is **12 mm** dry, and its sprinklers need 2.5 minutes for each mm.
- Verge is **8 mm** dry, and needs 2 minutes for each mm.
- Their doses would take 25 and 16 minutes, 41 in all. Tonight there are **36 minutes**.

Each █ is about 1 mm of dryness:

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

## What a weight does

A **weight** says how much a zone matters when the water is short. Every zone's weight is **1** unless you change it.

On a short night, the zones end with their remaining dryness in **inverse proportion to their weight**:

- **A weight of 2** means the zone ends about **half as dry** as a zone with weight 1.
- Weights 3 and 1: the second ends 3 × as dry as the first.
- Equal weights, whatever the number (1 and 1, or 5 and 5), share alike.

Example: Lawn and Verge are both **14 mm** dry, and there are 36 minutes.

```text
Equal weights (1 and 1)
  Lawn   ██████          6.0 mm   (20 minutes)
  Verge  ██████          6.0 mm   (16 minutes)

Lawn weight 2, Verge weight 1
  Lawn   ████            4.0 mm   (25 minutes)
  Verge  ████████▌       8.5 mm   (11 minutes)
```

With weight 2, Lawn ends half as dry as Verge: about 4.2 mm against 8.3 mm before rounding to whole minutes.

## What a weight doesn't do

- **It isn't an order.** A zone with a higher weight isn't watered "first, and the rest if anything is left". A much drier zone with a lower weight still gets water. For example, with Lawn at weight 2 only 9 mm dry and Verge at weight 1 but 14 mm dry, a 30-minute night gives Verge 7.5 mm and Lawn 6 mm.
- **It doesn't matter on a night with enough water.** Every zone gets its dose.
- **It doesn't make a zone water more often,** or change its dose. It only shares a short night.
- **It isn't a share of the money.** All zones spend from one monthly budget.

This is why the setting is called *weight*. It was first called *priority*, but "priority" sounds like a strict order. A strict order was rejected because it can leave the other zone dry night after night.

## A part too small to be worth it

When a zone's part of a short night would be less than its minimum dose, it gets nothing tonight. Its part goes to the others, so the pump isn't started for a watering too small to count. It stays the driest, so it comes first on the next night. (Proposed: the exact threshold is still open.)

## Choosing weights

- Leave every weight at **1** unless one zone really matters more. Equal weights keep the zones equally dry.
- Use **2** for a zone you want kept noticeably wetter than the others when water is short, such as a new lawn or a vegetable bed.
- Large differences (10 against 1) leave the other zones very dry on short nights.

## Where to see it

The plan and the debug trace will show, for each zone on a short night, its dryness, its weight, the minutes and mm it gets, and what it ends with ([F-201](../features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling-decided-in-part-d-27-d-29-d-30), proposed).
