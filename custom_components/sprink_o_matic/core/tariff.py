"""What water costs, and what irrigation adds to the bill.

Generic over `model.Tariff`; the actual prices are configuration. The
irrigation's cost is always at the margin:

    extra = charge(total) - charge(total - irrigation)

because every litre, house or irrigation, passes the same meter.
"""
from __future__ import annotations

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
    price = next((p for upper, p in t.blocks if x <= upper), None)
    if price is None:
        raise ValueError("tariff has no block for this volume (last upper must be inf)")
    return round(t.fixed + (v + _by_block(whole, floor, t.blocks) + (x - whole) * price), 2)


def _by_block(x: float, floor: float, blocks: tuple[tuple[float, float], ...]) -> float:
    if x > blocks[-1][0]:
        raise ValueError("tariff has no block for this volume (last upper must be inf)")
    v, lo = 0.0, floor
    for upper, price in blocks:
        v += max(min(x, upper) - lo, 0.0) * price
        lo = upper
    return v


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


def m3_affordable(house_m3: float, irrigation_m3: float, budget: float, t: Tariff) -> float:
    """The most extra irrigation (m3) that keeps irrigation's cost for the
    month within `budget`: the largest a >= 0 with
        charge(house + irrigation + a) - charge(house) <= budget.
    0 when the irrigation already used costs more. Rounded down to litres.

    The charge never falls as volume grows, so bisection finds the edge.
    """
    house, used = max(house_m3, 0.0), max(irrigation_m3, 0.0)
    base = charge(house, t)
    if charge(house + used, t) - base > budget:
        return 0.0
    lo, hi = 0.0, 1.0
    while charge(house + used + hi, t) - base <= budget:
        lo, hi = hi, hi * 2
        if hi > 1e6:
            return float("inf")
    for _ in range(40):
        mid = (lo + hi) / 2
        if charge(house + used + mid, t) - base <= budget:
            lo = mid
        else:
            hi = mid
    return int(lo * 1000) / 1000
