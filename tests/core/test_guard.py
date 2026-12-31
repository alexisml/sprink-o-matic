"""The valves we opened, watched until they are seen closed (after the gate, L2): a valve of ours that is on
with no pass of ours running is switched off, again every 30 seconds for 2 minutes, then left with an alert."""
import datetime as dt

from sprink_o_matic.core import guard as G
from sprink_o_matic.core.night import CLOSE_GRACE, CLOSE_RETRY, CLOSE_RETRY_FOR, CLOSED_FOR, OPEN_TIMEOUT, Close

T0 = dt.datetime(2027, 1, 21, 0, 5, tzinfo=dt.UTC)
S = dt.timedelta(seconds=1)
MIN = dt.timedelta(minutes=1)


def run(ours, on=frozenset(), off=frozenset(), night_zone=None, now=T0):
    return G.step(ours, open_valves=on, closed_valves=off, night_zone=night_zone, now=now)


def test_a_valve_we_open_is_ours_until_seen_closed():
    ours = G.opened({}, "lawn", 1, T0, minutes=60)
    assert ours == {"lawn": G.Ours(1, T0, T0 + OPEN_TIMEOUT + 60 * MIN + CLOSE_GRACE,
                                   late_until=T0 + 60 * MIN + G.LATE_MARGIN)}
    ours, closes = run(ours, on={1}, night_zone="lawn", now=T0 + 60 * S)
    assert closes == [] and ours["lawn"].seen_on
    ours, closes = run(ours, off={1}, now=T0 + 600 * S)
    assert ours["lawn"].off_since == T0 + 600 * S and closes == [] and G.wake_at(ours) == T0 + 660 * S
    ours, closes = run(ours, off={1}, now=T0 + 660 * S)
    assert ours == {} and closes == []


def test_the_night_s_own_pass_is_left_to_the_night():
    ours = G.opened({}, "lawn", 1, T0, minutes=60)
    for s in range(0, 900, 30):
        ours, closes = run(ours, on={1}, night_zone="lawn", now=T0 + s * S)
        assert closes == []
    assert G.wake_at(ours) is None


def test_a_valve_of_ours_on_with_no_pass_is_closed_retried_then_left_with_an_alert():
    ours = G.opened({}, "lawn", 1, T0, minutes=60)
    sent = []
    t = T0 + 300 * S
    while t <= T0 + 300 * S + CLOSE_RETRY_FOR + 90 * S:
        ours, closes = run(ours, on={1}, now=t)
        sent += [(t, c) for c in closes]
        t += 10 * S
    assert [c for _, c in sent] == [Close("lawn", 1)] * 5
    assert [b - a for (a, _), (b, _) in zip(sent, sent[1:])] == [CLOSE_RETRY] * 4
    assert G.unclosed(ours) == ["lawn"]
    ours, closes = run(ours, off={1}, now=t)
    assert closes == [] and G.unclosed(ours) == []
    assert run(ours, off={1}, now=t + CLOSED_FOR) == ({}, [])


def test_a_valve_that_opens_late_after_the_night_gave_up_is_closed():
    """The night stopped 'did not open'; the valve then opens: it is ours, and closed."""
    ours = G.opened({}, "lawn", 1, T0, minutes=60)
    ours, closes = run(ours, off={1}, now=T0 + 180 * S)                  # never seen on: still ours
    assert "lawn" in ours and closes == []
    ours, closes = run(ours, on={1}, now=T0 + 1800 * S)
    assert closes == [Close("lawn", 1)]


def test_unknown_is_not_closed():
    """Unreachable: the valve reads neither on nor off; ours stays ours, nothing is sent, and when it comes
    back on it is closed."""
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=60), on={1}, night_zone="lawn", now=T0 + 60 * S)
    ours, closes = run(ours, now=T0 + 1200 * S)
    assert "lawn" in ours and closes == []
    ours, closes = run(ours, on={1}, now=T0 + 1800 * S)
    assert closes == [Close("lawn", 1)]


def test_a_valve_never_seen_open_is_ours_only_until_its_pass_could_have_ended():
    """G1: an Open that didn't take is ours until OPEN_TIMEOUT + the pass's minutes + CLOSE_GRACE (or the
    window's end, if sooner); a late opener inside that is closed, the owner's own watering after it never."""
    ours = G.opened({}, "lawn", 1, T0, minutes=10)
    assert ours["lawn"].until == T0 + OPEN_TIMEOUT + 10 * MIN + CLOSE_GRACE
    ours, closes = run(ours, on={1}, now=T0 + 13 * MIN)                  # late, but inside: ours, closed
    assert closes == [Close("lawn", 1)]
    ours = G.opened({}, "lawn", 1, T0, minutes=10)
    ours, closes = run(ours, off={1}, now=T0 + 14 * MIN + S)
    assert ours == {} and closes == []
    ours = G.opened({}, "lawn", 1, T0, minutes=10)                        # gone even while it reads on:
    ours, closes = run(ours, on={1}, now=T0 + 14 * MIN + S)               # by then it is the owner's
    assert ours == {} and closes == []


def test_the_window_s_end_ends_it_sooner():
    ours = G.opened({}, "lawn", 1, T0, minutes=60, window_end=T0 + 20 * MIN)
    assert ours["lawn"].until == T0 + 20 * MIN
    ours, closes = run(ours, on={1}, now=T0 + 20 * MIN + S)
    assert ours == {} and closes == []


def test_a_valve_seen_open_stays_ours_until_seen_closed_however_long():
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=5), on={1}, night_zone="lawn", now=T0 + MIN)
    ours, closes = run(ours, now=T0 + 600 * MIN)                          # unreadable for hours
    assert "lawn" in ours and closes == []
    ours, closes = run(ours, on={1}, now=T0 + 601 * MIN)
    assert closes == [Close("lawn", 1)]


def test_a_valve_that_stayed_closed_is_let_go_for_good():
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=5), on={1}, night_zone="lawn", now=T0 + MIN)
    ours, _ = run(ours, off={1}, now=T0 + 2 * MIN)
    ours, closes = run(ours, on={1}, now=T0 + 2 * MIN + CLOSED_FOR)     # the owner opens it, right then
    assert ours == {} and closes == []


def test_off_for_a_moment_is_not_closed():
    """A report that goes off and on again is one run: the valve stays ours, and is closed once no pass runs on it."""
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=5), on={1}, night_zone="lawn", now=T0 + MIN)
    ours, _ = run(ours, off={1}, now=T0 + 2 * MIN)
    ours, closes = run(ours, on={1}, now=T0 + 2 * MIN + CLOSED_FOR - S)
    assert closes == [Close("lawn", 1)] and ours["lawn"].off_since is None
    ours, _ = run(ours, off={1}, now=T0 + 4 * MIN)                       # after our own Close too
    ours, closes = run(ours, on={1}, now=T0 + 4 * MIN + S)
    assert closes == [Close("lawn", 1)]


def test_a_valve_is_not_let_go_while_the_night_tends_it():
    """The night decides when its pass is over; until then nothing wakes the guard for it either."""
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=5), on={1}, night_zone="lawn", now=T0 + MIN)
    ours, _ = run(ours, off={1}, night_zone="lawn", now=T0 + 2 * MIN)
    ours, _ = run(ours, off={1}, night_zone="lawn", now=T0 + 4 * MIN)
    assert "lawn" in ours and G.wake_at(ours, "lawn") is None and G.wake_at(ours) == T0 + 2 * MIN + CLOSED_FOR
    assert run(ours, on={1}, night_zone="lawn", now=T0 + 4 * MIN + S)[0]["lawn"].off_since is None
    assert run(ours, off={1}, now=T0 + 4 * MIN + S)[0] == {}


def test_off_then_unread_does_not_say_it_stayed_off():
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=5), on={1}, night_zone="lawn", now=T0 + MIN)
    ours, _ = run(ours, off={1}, now=T0 + 2 * MIN)
    ours, _ = run(ours, now=T0 + 2 * MIN + S)
    ours, closes = run(ours, on={1}, now=T0 + 30 * MIN)
    assert closes == [Close("lawn", 1)]
    ours, _ = run(ours, off={1}, now=T0 + 31 * MIN)                      # nor does a store loaded again
    assert G.loaded(ours, T0 + 60 * MIN)["lawn"].off_since is None


def test_a_valve_is_known_by_the_entity_we_opened():
    """Read and closed by the entity we opened, so a zone given another valve since, or removed, still has
    ours closed and never the new one."""
    ours = G.opened({}, "lawn", 1, T0, minutes=5, entity="switch.old")
    ours, closes = run(ours, on={"switch.old"}, now=T0 + MIN)
    assert closes == [Close("lawn", 1)] and ours["lawn"].entity == "switch.old"


def test_the_wake_is_the_next_ask_or_the_give_up():
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=60), on={1}, now=T0 + 300 * S)
    assert G.wake_at(ours) == T0 + 300 * S + CLOSE_RETRY
    for s in (30, 60, 90, 120):
        ours, _ = run(ours, on={1}, now=T0 + (300 + s) * S)
    assert G.wake_at(ours) == T0 + 300 * S + CLOSE_RETRY_FOR + CLOSE_RETRY      # given up then
    ours, closes = run(ours, on={1}, now=G.wake_at(ours))
    assert closes == [] and G.unclosed(ours) == ["lawn"] and G.wake_at(ours) is None


def test_once_the_night_takes_it_back_its_retries_start_over():
    ours, closes = run(G.opened({}, "lawn", 1, T0, minutes=60), on={1}, now=T0 + 300 * S)
    assert closes
    ours, closes = run(ours, on={1}, night_zone="lawn", now=T0 + 310 * S)
    assert closes == [] and ours["lawn"].closing_since is None


def test_a_valve_the_night_gave_up_on_is_not_asked_again():
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=60), on={1}, night_zone="lawn", now=T0 + 60 * S)
    ours = G.given_up(ours, "lawn")
    ours, closes = run(ours, on={1}, now=T0 + 900 * S)
    assert closes == [] and G.unclosed(ours) == ["lawn"] and G.wake_at(ours) is None


def test_a_valve_left_open_that_goes_unknown_and_comes_back_on_is_asked_again():
    """The controller unreachable after we gave up, then back with the valve still running."""
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=60), on={1}, night_zone="lawn", now=T0 + 60 * S)
    ours = G.given_up(ours, "lawn")
    ours, closes = run(ours, now=T0 + 600 * S)
    assert closes == [] and G.unclosed(ours) == []
    ours, closes = run(ours, on={1}, now=T0 + 1200 * S)
    assert closes == [Close("lawn", 1)]


def test_an_old_store_s_valve_never_seen_on_ends_its_hold_at_load():
    """A store saved before the hold existed: a valve never seen on has no end time; loaded, it gets now."""
    old = {"lawn": G.Ours(1, T0), "verge": G.Ours(2, T0, seen_on=True)}
    now = T0 + 5 * MIN
    loaded = G.loaded(old, now)
    assert loaded["lawn"].until == now and loaded["verge"].until is None
    ours, closes = run(loaded, on={1}, now=now + S)
    assert "lawn" not in ours and closes == []


# ---- an open of ours still outstanding (D-66) ---------------------------------------------------------------------

def follow(ours, late, on=frozenset(), off=frozenset(), now=T0, gone=frozenset()):
    after, closes = run(ours, on=on, off=off, now=now)
    return after, G.outstanding(late, ours, after, open_valves=on, closed_valves=off, gone=gone, now=now), closes


def given_up_unseen(limit_min=15.0):
    """The hold of a 10-minute pass has ended, its valve never seen on."""
    ours = G.opened({}, "lawn", 1, T0, minutes=10, entity="switch.a", limit_min=limit_min)
    return follow(ours, {}, off={"switch.a"}, now=T0 + 14 * MIN)


def test_a_pass_given_up_unseen_leaves_its_open_outstanding():
    """Its late opening is ours to pay, and is not switched off: by then it may be the owner's hand (D-53)."""
    ours, late, _ = given_up_unseen()
    assert ours == {} and late == {"switch.a": G.Late(T0, T0 + 15 * MIN + G.LATE_MARGIN)}
    assert G.is_ours(ours, late, "switch.a", "lawn") and not G.is_ours(ours, late, "switch.b", "lawn")
    ours, late, closes = follow(ours, late, on={"switch.a"}, now=T0 + 25 * MIN)
    assert closes == [] and late["switch.a"].seen_on
    ours, late, _ = follow(ours, late, now=T0 + 300 * MIN)                       # can't be read: still ours
    assert late["switch.a"].seen_on
    _, late, _ = follow(ours, late, off={"switch.a"}, now=T0 + 301 * MIN)
    assert follow(ours, late, on={"switch.a"}, now=T0 + 301 * MIN + S)[1]["switch.a"].off_since is None  # a moment
    assert follow(ours, late, off={"switch.a"}, now=T0 + 301 * MIN + CLOSED_FOR)[1] == {}


def test_an_outstanding_open_of_an_entity_that_is_gone_ends_at_its_bound():
    ours, late, _ = given_up_unseen()
    _, late, _ = follow(ours, late, on={"switch.a"}, now=T0 + 25 * MIN)
    end = T0 + 15 * MIN + G.LATE_MARGIN
    _, late, _ = follow(ours, late, gone={"switch.a"}, now=end - S)
    assert late and follow(ours, late, now=end)[1] and follow(ours, late, gone={"switch.a"}, now=end)[1] == {}


def test_a_renamed_valve_is_followed():
    ours = G.opened({}, "lawn", 1, T0, minutes=10, entity="switch.a")
    _, late, _ = given_up_unseen()
    ours, late = G.renamed(ours, late, "switch.a", "switch.b")
    assert ours["lawn"].entity == "switch.b" and list(late) == ["switch.b"]
    assert G.renamed(ours, late, "switch.x", "switch.y") == (ours, late)


def test_an_outstanding_open_ends_past_what_the_controller_lets_a_run_last():
    ours, late, _ = given_up_unseen(limit_min=30.0)
    end = T0 + 30 * MIN + G.LATE_MARGIN
    assert follow(ours, late, off={"switch.a"}, now=end - S)[1] == late
    assert follow(ours, late, on={"switch.a"}, now=end)[1] == {}


def test_the_bound_is_never_shorter_than_the_pass():
    ours = G.opened({}, "lawn", 1, T0, minutes=40, entity="switch.a", limit_min=15.0)
    assert ours["lawn"].late_until == T0 + 40 * MIN + G.LATE_MARGIN


def test_a_valve_seen_closed_leaves_nothing_outstanding():
    ours = G.opened({}, "lawn", 1, T0, minutes=10, entity="switch.a")
    ours, late, _ = follow(ours, {}, on={"switch.a"}, now=T0 + MIN)
    assert late == {}
    ours, late, _ = follow(ours, late, off={"switch.a"}, now=T0 + 10 * MIN)
    assert follow(ours, late, off={"switch.a"}, now=T0 + 10 * MIN + CLOSED_FOR)[:2] == ({}, {})


def test_the_next_open_of_the_same_valve_takes_over():
    _, late, _ = given_up_unseen()
    ours = G.opened({}, "verge", 1, T0 + 20 * MIN, minutes=10, entity="switch.a")
    assert follow(ours, late, on={"switch.a"}, now=T0 + 21 * MIN)[1] == {}


def test_whose_a_valve_is_goes_by_the_valve_not_the_zone():
    """The zones' valves swapped in the settings since."""
    ours = G.opened({}, "lawn", 1, T0, minutes=10, entity="switch.a")
    assert G.is_ours(ours, {}, "switch.a", "verge") and not G.is_ours(ours, {}, "switch.b", "lawn")
    old = G.opened({}, "lawn", 1, T0, minutes=10)                               # an old store names no entity
    assert G.is_ours(old, {}, "switch.a", "lawn") and not G.is_ours(old, {}, "switch.a", "verge")


def test_without_the_watch_every_valve_of_ours_closes_while_a_run_of_ours_can_last():
    """Whoever tends it, at every try; not one that reads off, nor past the longest run the controller allows."""
    ours = G.opened(G.opened({}, "lawn", 1, T0, minutes=10, limit_min=15.0), "verge", 2, T0, minutes=10, limit_min=15.0)
    assert G.unwatched(ours, closed_valves=frozenset({2}), now=T0) == [Close("lawn", 1)]
    until = T0 + dt.timedelta(minutes=15) + G.LATE_MARGIN
    assert len(G.unwatched(ours, closed_valves=frozenset(), now=until - dt.timedelta(seconds=1))) == 2
    assert G.unwatched(ours, closed_valves=frozenset(), now=until) == []


def test_a_valve_of_a_zone_gone_from_the_settings_holds_the_others_while_it_may_water():
    """D-92: until it closes; one that can't be read, only for as long as its run could last."""
    ours = G.opened(G.opened({}, "lawn", 1, T0, minutes=10), "verge", 2, T0, minutes=10)
    until, hour = ours["lawn"].until, dt.timedelta(hours=1)
    held = lambda now=T0, on=(), off=(), zones=("verge",): G.orphans(  # noqa: E731
        ours, {*zones}, open_valves=frozenset(on), closed_valves=frozenset(off), now=now)
    assert held(on=[1, 2]) == {1} and held(until, on=[1]) == {1}
    assert held(off=[1]) == frozenset() == held(on=[1], zones=("lawn", "verge"))
    assert held() == {1} == held(until - dt.timedelta(seconds=1)) and held(until) == held(until + hour) == frozenset()
    old = {"lawn": G.Ours(1, T0)}                                       # with no end known, it holds only while on
    assert G.orphans(old, set(), open_valves=frozenset(), closed_valves=frozenset(), now=T0) == frozenset()
