"""The valves we opened, watched until they are seen closed (after the gate, L2): a valve of ours that is on
with no pass of ours running is switched off, again every 30 seconds for 2 minutes, then left with an alert."""
import datetime as dt

from sprink_o_matic.core import guard as G
from sprink_o_matic.core.night import CLOSE_GRACE, CLOSE_RETRY, CLOSE_RETRY_FOR, OPEN_TIMEOUT, Close

T0 = dt.datetime(2027, 1, 21, 0, 5, tzinfo=dt.UTC)
S = dt.timedelta(seconds=1)
MIN = dt.timedelta(minutes=1)


def run(ours, on=frozenset(), off=frozenset(), night_zone=None, now=T0):
    return G.step(ours, open_valves=on, closed_valves=off, night_zone=night_zone, now=now)


def test_a_valve_we_open_is_ours_until_seen_closed():
    ours = G.opened({}, "lawn", 1, T0, minutes=60)
    assert ours == {"lawn": G.Ours(1, T0, T0 + OPEN_TIMEOUT + 60 * MIN + CLOSE_GRACE)}
    ours, closes = run(ours, on={1}, night_zone="lawn", now=T0 + 60 * S)
    assert closes == [] and ours["lawn"].seen_on
    ours, closes = run(ours, off={1}, now=T0 + 600 * S)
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
    assert ours == {} and closes == [] and G.unclosed(ours) == []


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


def test_seen_closed_is_let_go_at_once_and_for_good():
    ours, _ = run(G.opened({}, "lawn", 1, T0, minutes=5), on={1}, night_zone="lawn", now=T0 + MIN)
    ours, _ = run(ours, off={1}, now=T0 + 2 * MIN)
    assert ours == {}
    ours, closes = run(ours, on={1}, now=T0 + 2 * MIN + S)              # the owner opens it right after
    assert ours == {} and closes == []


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
