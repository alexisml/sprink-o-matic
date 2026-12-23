"""What water costs, and what irrigation adds to the bill.

Generic over `model.Tariff`; the actual prices are configuration. The
irrigation's cost is always at the margin:

    extra = charge(total) - charge(total - irrigation)

because every litre, house or irrigation, passes the same meter. The rules:

- A bill that needs a lost price isn't known (None), and neither is any cost
  that needs that bill. What isn't known, the money doesn't pay.
- A month's m3 count to the millilitre, as do the tariff's limits. A sum such as
  house + irrigation carries a float's error, and a hair above a limit would be
  billed at the next step's price.
- Irrigation never costs less than nothing. A bill can really fall when the
  month passes into a cheaper block (`whole_block_from`): that is a saving on
  the house's water, not money for irrigation.
"""
from __future__ import annotations

import math
from typing import Iterable

from .model import Tariff


def _ml(m3: float) -> float:
    return round(m3, 6)


def charge(m3: float, t: Tariff) -> float | None:
    """The month's water charge for `m3` on the meter, rounded to cents; None when it needs a lost price."""
    x = _ml(max(float(m3), 0.0))
    if t.fixed is None:
        return None
    floor = 0.0
    for upper, flat_charge in t.flat:
        if x <= _ml(upper):
            return None if flat_charge is None else round(t.fixed + flat_charge, 2)
        floor = upper
    v = t.flat[-1][1] if t.flat else 0.0
    whole = None if t.whole_block_from is None else _ml(t.whole_block_from)
    if whole is None or x <= whole:
        used, over = _by_block(x, floor, t.blocks), 0.0
    else:
        # the dearer reading: up to `whole` block by block, every m3 above it at
        # the price of the block the total reached
        price = next((p for upper, p in t.blocks if x <= _ml(upper)), _last(t))
        used, over = _by_block(whole, floor, t.blocks), None if price is None else (x - whole) * price
    if v is None or used is None or over is None:
        return None
    return round(t.fixed + (v + used + over), 2)               # the macro's order: cents agree


def _last(t: Tariff) -> float | None:
    """The price above the last block. The form refuses a tariff that ends; one stored without its open
    block goes on at its last price (0 without any), so it never stops a night."""
    return t.blocks[-1][1] if t.blocks else 0.0


def _by_block(x: float, floor: float, blocks: tuple[tuple[float, float | None], ...]) -> float | None:
    v, lo = 0.0, _ml(floor)
    for i, (upper, price) in enumerate(blocks, 1):
        upper = _ml(upper)
        m3 = max((x if i == len(blocks) else min(x, upper)) - lo, 0.0)              # the last one has no end
        if m3 and price is None:
            return None
        v += m3 * price if m3 else 0.0
        lo = upper
    return v


def extra(total_m3: float, irrigation_m3: float, t: Tariff) -> float | None:
    """What irrigation adds to the month's bill, never under 0; None when either bill isn't known (none adds
    nothing to any bill). Irrigation beyond the meter total (bookkeeping drift) leaves the house at 0."""
    if irrigation_m3 <= 0:
        return 0.0
    total = max(total_m3, 0.0)
    house = max(total - max(irrigation_m3, 0.0), 0.0)
    whole, base = charge(total, t), charge(house, t)
    return None if whole is None or base is None else max(round(whole - base, 2), 0.0)


def added(house_m3: float, irrigation_m3: float, litres: float, t: Tariff) -> float | None:
    """What `litres` more irrigation adds to a month whose house used `house_m3` and irrigation
    `irrigation_m3` so far: the one rule for the cost of a watering, a plan or a booking."""
    more = litres / 1000
    after = extra(house_m3 + irrigation_m3 + more, irrigation_m3 + more, t)
    before = extra(house_m3 + irrigation_m3, irrigation_m3, t)
    return None if after is None or before is None else after - before


def total(costs: Iterable[float | None]) -> float | None:
    """Costs added up: not known when one of them isn't."""
    costs = list(costs)
    return None if None in costs else sum(costs)


MOST_M3 = 1e6                       # a month: money that pays more than this pays any amount


def m3_affordable(house_m3: float, irrigation_m3: float, budget: float, t: Tariff) -> float:
    """The most extra irrigation (m3) that keeps irrigation's cost for the
    month within `budget`: the largest a >= 0 with
        charge(house + irrigation + x) - charge(house) <= budget
    for every x up to a. 0 when the irrigation already used costs more,
    or what it costs isn't known.
    Rounded down to litres. inf when the money pays any amount: all the
    water that follows is free, or the budget is beyond any use.

    Between two of the tariff's limits the charge never falls, so the first
    stretch whose end isn't paid holds the answer, and bisection finds it. The
    walk is over the month's total, so each end is the limit itself, never one
    worked out from differences.
    """
    house = max(house_m3, 0.0)
    now = house + max(irrigation_m3, 0.0)
    base = charge(house, t)

    def paid(total_m3: float) -> bool:
        bill = charge(total_m3, t)
        return bill is not None and base is not None and round(bill - base, 2) <= budget

    if not paid(now):
        return 0.0
    most = now + MOST_M3
    lo = now
    for hi in [*sorted({u for u, _ in (*t.flat, *t.blocks) if now < u < most}), most]:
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
    litres = math.floor(_ml((lo - now) * 1000))
    if not paid(now + litres / 1000):                       # the last litre, when the millilitre rounds up
        litres = max(litres - 1, 0)
    return litres / 1000
