"""Blocks of continuous watering (F-204, D-32, D-43): how a night's minutes are laid out. The night and
the planner both size with `blocks.lay`, so these are the night's runs too."""
import pytest
from sprink_o_matic.core import blocks
from sprink_o_matic.core.blocks import Run


def minutes(laid):
    return [[(r.zone, r.minutes) for r in b] for b in laid]


def test_the_worked_example_full_first_zones_chained_a_zone_carried_over():
    """F-204's example: block maximum 15, Lawn owes 25 min and Verge 12."""
    laid = blocks.lay([("lawn", 25 * 20, 20.0), ("verge", 12 * 10, 10.0)], 15, 3)
    assert minutes(laid) == [[("lawn", 15)], [("lawn", 10), ("verge", 5)], [("verge", 7)]]
    assert [sum(r.minutes for r in b) for b in laid] == [15, 15, 7]


def test_a_zone_alone_is_cut_into_runs_up_to_the_maximum_and_a_short_tail_is_dropped():
    assert minutes(blocks.lay([("lawn", 1740, 25.0)], 14, 3)) == [[("lawn", 14)]] * 4 + [[("lawn", 13)]]
    laid = blocks.lay([("lawn", 15 * 10 + 25, 10.0)], 15, 3)               # 2.5 min left: under a run
    assert minutes(laid) == [[("lawn", 15)]]


def test_a_tail_shorter_than_a_run_ends_the_block_and_the_zone_opens_the_next():
    """Q-62: 13 min of Lawn leave 2 in the block, under the 3-min run: Verge waits for the next block."""
    laid = blocks.lay([("lawn", 130, 10.0), ("verge", 100, 10.0)], 15, 3)
    assert minutes(laid) == [[("lawn", 13)], [("verge", 10)]]


def test_each_zone_runs_once_in_a_block():
    """Q-61: a zone the tank cut short (still owed) can't run again in the same block."""
    laid = blocks.lay([("lawn", 100, 10.0)], 15, 3, used=4, done=("lawn",))
    assert minutes(laid) == [[], [("lawn", 10)]]


def test_a_block_under_way_goes_on_with_what_is_left_of_it():
    laid = blocks.lay([("verge", 120, 10.0)], 15, 3, used=10, done=("lawn",))
    assert minutes(laid) == [[("verge", 5)], [("verge", 7)]]


def test_the_gaps_dont_count_toward_the_maximum():
    """D-43: three zones of 5 min fill a 15-min block, whatever the gaps between them."""
    laid = blocks.lay([(z, 50, 10.0) for z in ("a", "b", "c")], 15, 3)
    assert minutes(laid) == [[("a", 5), ("b", 5), ("c", 5)]]


@pytest.mark.parametrize("owed", [[], [("lawn", 0.0, 10.0)], [("lawn", 100.0, 0.0)], [("lawn", 100.0, -1.0)],
                                  [("lawn", 20.0, 10.0)]])
def test_nothing_to_lay(owed):
    """Nothing owed, no flow, or less than one run: no block, and the loop ends."""
    assert blocks.lay(owed, 15, 3) == ()


def test_a_run_minimum_that_isnt_whole_still_ends():
    """2.5-min runs: 2.7 min owed floors to 2, under the minimum: dropped, not looped on."""
    assert blocks.lay([("lawn", 27.0, 10.0)], 15, 2.5) == ()
    assert minutes(blocks.lay([("lawn", 127.0, 10.0)], 15, 2.5)) == [[("lawn", 12)]]


@pytest.mark.parametrize("lpm", [1e-9, 5e-324])
def test_a_flow_far_too_small_lays_a_day_at_most(lpm):
    """No night is longer: without a bound, a mistyped flow lays runs without end."""
    runs = [r for b in blocks.lay([("lawn", 3000.0, lpm)], 14, 3) for r in b]
    assert 1430 <= sum(r.minutes for r in runs) <= 1440


def test_runs_carry_their_litres():
    (b,) = blocks.lay([("lawn", 75.0, 10.0)], 15, 3)
    assert b == (Run("lawn", 7, 70.0),)


def test_the_order_is_the_driest_first_ties_in_the_settings_order():
    """Q-52 as proposed: weighted remaining dryness first; every weight is 1 until design E."""
    assert blocks.order({"lawn": 8.0, "verge": 12.0, "bed": 8.0}) == ("verge", "lawn", "bed")
    assert blocks.order({"lawn": None, "verge": 3.0}) == ("verge", "lawn")
    assert blocks.order({}) == ()
