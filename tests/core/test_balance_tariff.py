import math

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


@pytest.mark.parametrize("stored", [INF, None, 1e300])
def test_a_stored_price_without_end_is_only_very_dear(stored):
    """The form took one; the store writes infinity as null, so it comes back as None."""
    t = codec.load(Tariff, {"fixed": stored, "flat": [[5, stored]], "blocks": [["inf", stored]]})
    assert t.fixed == PRICE_MAX and t.flat == ((5, PRICE_MAX),) and t.blocks == ((INF, PRICE_MAX),)
    assert math.isfinite(tariff.charge(1e6, t)) and tariff.m3_affordable(10, 0, 1e6, t) == 0


def test_what_more_water_adds_to_the_bill(settings):
    """The one rule for the cost of more water: the tariff's extra with it, less without it."""
    t = settings.tariff
    assert tariff.added(10, 2, 3000, t) == pytest.approx(tariff.extra(15, 5, t) - tariff.extra(12, 2, t))
    assert tariff.added(10, 2, 0, t) == 0
