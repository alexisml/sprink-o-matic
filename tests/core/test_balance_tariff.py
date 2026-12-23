import dataclasses
import math
import random

import pytest
from sprink_o_matic.core import balance, codec, tariff
from sprink_o_matic.core.model import PRICE_MAX, Tariff

# ---- balance ----------------------------------------------------------------------------

def test_hour_adds_loss_and_takes_rain(settings):
    z = settings.zone("lawn")
    assert balance.hour(4.0, z, et0_mm=0.5, rain_mm=0.0) == pytest.approx(4.35)
    assert balance.hour(4.0, z, et0_mm=0.5, rain_mm=1.0) == pytest.approx(3.35)


def test_hour_is_clamped(settings):
    z = settings.zone("lawn")
    assert balance.hour(24.9, z, et0_mm=1, rain_mm=0) == z.cap_mm
    assert balance.hour(0.0, z, et0_mm=0, rain_mm=30) == -z.surplus_mm


def test_a_watering_credits_only_its_own_zone(settings):
    out = balance.credit({"lawn": 10.0, "verge": 10.0}, settings, "verge", 2000)    # 10 mm on 200 m2
    assert out == {"lawn": 10.0, "verge": pytest.approx(0.0)}


@pytest.mark.parametrize("key", ["overspray_to", "overspray_pct"])
def test_the_overspray_settings_are_refused_like_any_unknown_key(key):
    """Removed by the owner (D-60, Q-10), with no migration (D-59)."""
    from sprink_o_matic.core.model import Settings

    from tests.conftest import GENERIC

    with pytest.raises(ValueError, match=key):
        Settings.from_dict({**GENERIC, "zones": [{**GENERIC["zones"][0], key: "lawn"}, *GENERIC["zones"][1:]]})


def test_credit_cannot_pass_surplus(settings):
    out = balance.credit({"lawn": 2.0}, settings, "lawn", 300 * 10)
    assert out["lawn"] == -3.0


def test_rain_increment():
    assert balance.rain_increment(2.0, 3.5) == 1.5
    assert balance.rain_increment(7.0, 0.4) == 0.4          # midnight reset
    assert balance.rain_increment(None, 1.0) is None


# ---- tariff (made-up prices) --------------------------------------------------------------

def test_flat_steps(settings):
    t = settings.tariff
    assert tariff.charge(0, t) == 150
    assert tariff.charge(5, t) == 150
    assert tariff.charge(5.01, t) == 200
    assert tariff.charge(10, t) == 200


def test_blocks_below_whole_block_go_block_by_block(settings):
    assert tariff.charge(12, settings.tariff) == 200 + 2 * 10


def test_whole_block_reading(settings):
    t = settings.tariff
    # 22: every m3 over 15 at the 20-25 price (40)
    assert tariff.charge(22, t) == 200 + 5 * 10 + 7 * 40
    bloques = tariff.Tariff(t.fixed, t.flat, t.blocks, None)
    assert tariff.charge(22, bloques) == 200 + 5 * 10 + 5 * 30 + 2 * 40


def test_charge_never_falls(settings):
    xs = [i / 20 for i in range(0, 1400)]
    v = [tariff.charge(x, settings.tariff) for x in xs]
    assert all(b >= a for a, b in zip(v, v[1:]))


def test_extra_is_at_the_margin(settings):
    t = settings.tariff
    assert tariff.extra(20, 10, t) == tariff.charge(20, t) - tariff.charge(10, t)
    assert tariff.extra(5, 9, t) == tariff.charge(5, t) - tariff.charge(0, t)     # drift: house 0


@pytest.mark.parametrize("house,used,money", [(4, 0, 0), (10, 0, 300), (10, 3, 500), (11.5, 8, 2000), (14, 0, 50)])
def test_affordable_is_the_edge(settings, house, used, money):
    t = settings.tariff
    a = tariff.m3_affordable(house, used, money, t)
    base = tariff.charge(house, t)
    if tariff.charge(house + used, t) - base > money:
        assert a == 0
        return
    assert tariff.charge(house + used + a, t) - base <= money + 1e-9
    assert tariff.charge(house + used + a + 0.002, t) - base > money


def test_affordable_zero_when_already_over(settings):
    assert tariff.m3_affordable(10, 20, 10, settings.tariff) == 0


def test_a_tariff_that_ends_goes_on_at_its_last_price(settings):
    """The form refuses one; a stored one must still never stop a night."""
    assert tariff.charge(12, tariff.Tariff(0, (), ((10, 1),), None)) == 12
    assert tariff.charge(12, tariff.Tariff(0, (), ((10, 1),), 5)) == 12
    assert tariff.charge(12, tariff.Tariff(3, ((10, 50),), (), None)) == 53         # no price at all: no more to pay
    assert tariff.charge(12, tariff.Tariff(3, ((10, 50),), (), 5)) == 53


INF = float("inf")


@pytest.mark.parametrize(("blocks", "whole", "money", "m3"), [
    (((INF, 0),), None, 0, INF),                                   # free water: any amount, even with no money
    (((15, 10), (INF, 0)), None, 50, INF),                         # the last block is free and the money gets there
    (((15, 10), (INF, 0)), None, 49, 4.9),                         # ... and doesn't
    (((15, 0), (INF, 10)), None, 0, 5),                            # the first m3 free
    (((15, 10), (30, 0), (INF, 10)), None, 50, 20),                # a free block in the middle
    (((15, 10), (30, 50), (INF, 0)), 15, 300, 10),                 # past 30 m3 all is free again, but not up to it
    (((INF, 1e-9),), None, 100, INF),                              # as good as free
    (((INF, 10),), None, 1e12, INF),                               # more than anyone can use
])
def test_affordable_where_some_water_is_free(blocks, whole, money, m3):
    """The house at 10 m3. The most that can be added without ever passing the money on the way."""
    assert tariff.m3_affordable(10, 0, money, tariff.Tariff(100, (), blocks, whole)) == pytest.approx(m3, abs=0.0011)


def test_whole_block_from_inside_a_block():
    t = tariff.Tariff(0, (), ((10, 1), (float("inf"), 2)), 5)
    assert tariff.charge(4, t) == 4
    assert tariff.charge(12, t) == 5 + 7 * 2           # up to 5 at 1, all 7 above at 2
    assert tariff.charge(8, t) == 5 + 3 * 1


def test_affordable_stops_at_a_dear_flat_step_before_a_cheap_one():
    """The house at 2 m3; the flat step up to 10 m3 isn't paid, though the one after it would be."""
    t = tariff.Tariff(0, ((5, 50), (10, 200), (20, 50)), ((INF, 0),), None)
    assert tariff.m3_affordable(2, 0, 100, t) == pytest.approx(3, abs=0.0011)


@pytest.mark.parametrize("stored", [INF, None, 1e300, math.nan, -1])
def test_a_stored_price_that_is_no_price_is_lost(stored):
    """The form took an infinite one; the store writes it as null, so it comes back as None."""
    t = codec.load(Tariff, {"fixed": stored, "flat": [[5, stored]], "blocks": [["inf", stored]]})
    assert (t.fixed, t.flat, t.blocks) == (None, ((5, None),), ((INF, None),))
    assert t.lost == ("fixed", "flat 5", "blocks inf")
    assert not Tariff(0, ((5, 0),), ((INF, PRICE_MAX),)).lost


LOST_FLAT = Tariff(100, ((5, None), (10, 100)), ((15, 10), (INF, 70)), 15)


@pytest.mark.parametrize("budget", [0, 3000, 1e12])
def test_a_house_in_a_step_whose_price_is_lost_pays_for_no_irrigation(budget):
    """Its own bill isn't known, so neither is what irrigation adds, though the bill past the step is."""
    assert tariff.charge(3, LOST_FLAT) is None and tariff.charge(8, LOST_FLAT) == 200
    assert tariff.extra(8, 5, LOST_FLAT) is None and tariff.added(3, 0, 5000, LOST_FLAT) is None
    assert tariff.m3_affordable(3, 0, budget, LOST_FLAT) == 0
    assert tariff.extra(12, 5, LOST_FLAT) == 20                              # the house past it: all known
    assert tariff.extra(3, 0, LOST_FLAT) == 0                                # no irrigation costs nothing, always


@pytest.mark.parametrize("t", [Tariff(None, (), ((INF, 1),)), Tariff(0, ((5, 50), (10, None)), ((INF, 1),))])
def test_a_lost_fixed_price_or_last_flat_step_leaves_every_bill_past_it_unknown(t):
    assert tariff.charge(12, t) is None and tariff.m3_affordable(12, 0, 1e6, t) == 0


def test_the_end_of_a_lost_block_is_priced_as_that_block(settings):
    """2.2 + 4.1 + (25 - 2.2 - 4.1) is a hair above 25 in floats: priced as the next block, the whole lost block
    would be skipped."""
    t = dataclasses.replace(settings.tariff, blocks=tuple(
        (u, None if u == 25 else p) for u, p in settings.tariff.blocks))
    assert tariff.m3_affordable(2.2, 4.1, 2550, t) == 13.7
    dear = Tariff(0, (), ((25, 2000), (INF, 1)), 5)
    total = 2.2 + 4.1 + (25 - 2.2 - 4.1)
    assert total > 25 and tariff.charge(total, dear) == tariff.charge(25, dear)


@pytest.mark.parametrize("seed", range(4))
def test_the_bill_for_what_is_affordable_never_passes_the_money(seed):
    """With any floats, near the limits too: the last litre goes when rounding would put it past them."""
    rng = random.Random(seed)
    for _ in range(3000):
        limits = sorted(rng.choice([rng.uniform(3, 40), rng.randint(20, 400) / 10]) for _ in range(3))
        t = Tariff(0, (), (*((u, rng.choice([None, 0, 1, 50, 1000, 1e9])) for u in limits), (INF, rng.choice([0, 1]))),
                   rng.choice([None, limits[0]]))
        used, budget = rng.uniform(0, 3), rng.choice([0, 100, 2550])
        house = max(rng.choice([rng.uniform(0, 20), limits[0] - used - rng.randint(0, 4000) / 1000
                                + rng.choice([0, 5e-7, -5e-7])]), 0)
        got = tariff.m3_affordable(house, used, budget, t)
        if 0 < got < INF:
            assert round(tariff.charge(house + used + got, t) - tariff.charge(house, t), 2) <= budget, (t, house, used)


@pytest.mark.parametrize("seed", range(40))
def test_affordable_is_never_more_than_a_walk_finds(seed):
    """On any tariff, falling and lost prices included: the money pays every amount up to the answer, the answer
    itself, and not a litre or two more."""
    rng = random.Random(seed)
    price = [None, 0, 0.5, 1, 10, 50, 1000]
    for _ in range(25):
        limits = sorted(rng.sample([n / 10 for n in range(20, 400)], 5))
        n = rng.randint(0, 2)
        t = Tariff(100, tuple((u, rng.choice([None, 0, 50, 100, 900])) for u in limits[:n]),
                   (*((u, rng.choice(price)) for u in limits[n:]), (INF, rng.choice(price))),
                   rng.choice([None, limits[n], rng.randint(1, 400) / 10]))
        house, used = rng.randint(0, 200) / 10, rng.randint(0, 80) / 10
        budget = rng.choice([0, 20, 100, 2550])
        base = tariff.charge(house, t)

        def paid(more: float) -> bool:
            bill = tariff.charge(house + used + more, t)
            return bill is not None and base is not None and round(bill - base, 2) <= budget

        got = tariff.m3_affordable(house, used, budget, t)
        top = min(got, 45.0)
        walked = [k / 50 for k in range(int(top * 50) + 1)] + [top] + [
            u - house - used for u in limits if 0 <= u - house - used <= top]
        assert got == 0 or all(paid(x) for x in walked), (t, house, used, budget, got)
        assert math.isinf(got) or got > 45 or not paid(got + 0.0021), (t, house, used, budget, got)


def test_the_known_blocks_before_a_lost_price_still_pay():
    t = Tariff(0, (), ((15, 10), (22, None), (INF, 40)))
    assert tariff.m3_affordable(10, 0, 1e6, t) == 5 and tariff.added(10, 0, 5000, t) == 50
    assert tariff.charge(16, t) is None and tariff.charge(30, t) is None
    whole = dataclasses.replace(t, whole_block_from=15)
    assert tariff.charge(30, whole) == 150 + 15 * 40 and tariff.charge(20, whole) is None


def test_irrigation_never_costs_less_than_nothing():
    """The bill can really fall when the month passes into a cheaper block billed whole: a saving on the
    house's water, not money for irrigation. And no lost price gives a cost at all."""
    t = Tariff(0, (), ((15, 10), (30, 50), (INF, 0)), 15)
    assert tariff.charge(31, t) < tariff.charge(26, t) and tariff.extra(31, 5, t) == 0
    pick = random.Random(7).choice
    for _ in range(5000):
        price = [None, 0, 1, 50, 400, 1e12]
        t = Tariff(pick(price), ((5, pick(price)), (10, pick(price))), ((15, pick(price)), (INF, pick(price))),
                   pick([None, 12, 15, 20]))
        cost = tariff.extra(pick([3, 8, 12, 40]), pick([0, 2, 7]), t)
        assert cost is None or cost >= 0
        assert t.lost or cost is not None


def test_what_more_water_adds_to_the_bill(settings):
    """The one rule for the cost of more water: the tariff's extra with it, less without it."""
    t = settings.tariff
    assert tariff.added(10, 2, 3000, t) == pytest.approx(tariff.extra(15, 5, t) - tariff.extra(12, 2, t))
    assert tariff.added(10, 2, 0, t) == 0


# ---- m3 to the millilitre (F-061) ------------------------------------------------------------------

def _blocks(*blocks, whole=None):
    return Tariff(fixed=0.0, flat=(), blocks=blocks, whole_block_from=whole)


def test_a_month_counts_to_the_millilitre_and_not_to_the_litre():
    t = _blocks((10.0, 0.0), (math.inf, 1000.0))
    assert tariff.charge(10.0004, t) == 0.4
    assert tariff.charge(10.0004, dataclasses.replace(t, blocks=((10.0004, 0.0), (math.inf, 1000.0)))) == 0


@pytest.mark.parametrize("whole", [10.0000001, 10.0000004])
def test_where_the_whole_block_begins_counts_to_the_millilitre_too(whole):
    """A hair above the block's end, as typed: the block after it is lost, and those litres aren't in it."""
    t = _blocks((10.0, 5.0), (15.0, None), (math.inf, 7.0), whole=whole)
    assert tariff.charge(20.0, t) == tariff.charge(20.0, dataclasses.replace(t, whole_block_from=10.0)) == 120
    dear = _blocks((10.0, 0.0), (math.inf, 9e8), whole=whole)
    assert tariff.m3_affordable(10.0, 0.0, 9e5, dear) == 0.001
    assert tariff.charge(10.001, dear) == 9e5
