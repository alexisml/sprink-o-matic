import math

import pytest
from sprink_o_matic.core import balance, tariff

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


def test_tariff_without_an_open_last_block_fails(settings):
    t = tariff.Tariff(0, (), ((10, 1),), None)
    with pytest.raises(ValueError):
        tariff.charge(11, t)
    assert math.isinf(tariff.m3_affordable(0, 0, 1e12, settings.tariff))


def test_whole_block_from_inside_a_block():
    t = tariff.Tariff(0, (), ((10, 1), (float("inf"), 2)), 5)
    assert tariff.charge(4, t) == 4
    assert tariff.charge(12, t) == 5 + 7 * 2           # up to 5 at 1, all 7 above at 2
    assert tariff.charge(8, t) == 5 + 3 * 1


def test_what_more_water_adds_to_the_bill(settings):
    """The one rule for the cost of more water: the tariff's extra with it, less without it."""
    t = settings.tariff
    assert tariff.added(10, 2, 3000, t) == pytest.approx(tariff.extra(15, 5, t) - tariff.extra(12, 2, t))
    assert tariff.added(10, 2, 0, t) == 0
