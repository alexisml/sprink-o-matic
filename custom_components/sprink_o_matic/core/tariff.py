"""What water costs, and what irrigation adds to the bill.

Generic over `model.Tariff`; the actual prices are configuration. The
irrigation's cost is always at the margin:

    extra = charge(total) - charge(total - irrigation)

because every litre, house or irrigation, passes the same meter.
"""
from __future__ import annotations

import math

from .model import Tariff


def charge(m3: float, t: Tariff) -> float:
    """The month's water charge for `m3` on the meter, rounded to cents."""
    x = max(float(m3), 0.0)
    floor = 0.0
    for upper, flat_charge in t.flat:
        if x <= upper:
            return round(t.fixed + flat_charge, 2)
        floor = upper
    v = t.flat[-1][1] if t.flat else 0.0
    whole = t.whole_block_from
    if whole is None or x <= whole:
        return round(t.fixed + (v + _by_block(x, floor, t.blocks)), 2)   # the macro's order: cents agree
    # the dearer reading: up to `whole` block by block, every m3 above it at
    # the price of the block the total reached
    price = next((p for upper, p in t.blocks if x <= upper), _last(t))
    return round(t.fixed + (v + _by_block(whole, floor, t.blocks) + (x - whole) * price), 2)


def _last(t: Tariff) -> float:
    """The price above the last block. The form refuses a tariff that ends; one stored without its open
    block goes on at its last price (0 without any), so it never stops a night."""
    return t.blocks[-1][1] if t.blocks else 0.0


def _by_block(x: float, floor: float, blocks: tuple[tuple[float, float], ...]) -> float:
    v, lo = 0.0, floor
    for upper, price in blocks[:-1]:
        v += max(min(x, upper) - lo, 0.0) * price
        lo = upper
    return v + max(x - lo, 0.0) * blocks[-1][1] if blocks else v       # the last one has no end


def extra(total_m3: float, irrigation_m3: float, t: Tariff) -> float:
    """What irrigation adds to the month's bill. Irrigation beyond the meter
    total (bookkeeping drift) leaves the house at 0."""
    total = max(total_m3, 0.0)
    house = max(total - max(irrigation_m3, 0.0), 0.0)
    return round(charge(total, t) - charge(house, t), 2)


def added(house_m3: float, irrigation_m3: float, litres: float, t: Tariff) -> float:
    """What `litres` more irrigation adds to a month whose house used `house_m3` and irrigation
    `irrigation_m3` so far: the one rule for the cost of a watering, a plan or a booking."""
    more = litres / 1000
    return extra(house_m3 + irrigation_m3 + more, irrigation_m3 + more, t) - extra(house_m3 + irrigation_m3,
                                                                                 irrigation_m3, t)


MOST_M3 = 1e6                       # a month: money that pays more than this pays any amount


def m3_affordable(house_m3: float, irrigation_m3: float, budget: float, t: Tariff) -> float:
    """The most extra irrigation (m3) that keeps irrigation's cost for the
    month within `budget`: the largest a >= 0 with
        charge(house + irrigation + x) - charge(house) <= budget
    for every x up to a. 0 when the irrigation already used costs more.
    Rounded down to litres. inf when the money pays any amount: all the
    water that follows is free, or the budget is beyond any use.

    Between two steps of the tariff the charge never falls, so the first
    stretch whose end isn't paid holds the answer, and bisection finds it.
    """
    house, used = max(house_m3, 0.0), max(irrigation_m3, 0.0)
    base = charge(house, t)

    def paid(more: float) -> bool:
        return charge(house + used + more, t) - base <= budget

    if not paid(0.0):
        return 0.0
    edges = {upper - house - used for upper, _ in (*t.flat, *t.blocks)}
    lo = 0.0
    for hi in [*sorted(e for e in edges if 0 < e < MOST_M3), MOST_M3]:
        if not paid(hi):
            break
        lo = hi
    else:
        return math.inf
    for _ in range(60):
        mid = (lo + hi) / 2
        if paid(mid):
            lo = mid
        else:
            hi = mid
    return int(lo * 1000) / 1000
