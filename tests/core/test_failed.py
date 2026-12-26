"""What a night that failed says (F-236): which cause it is, and when it goes."""
import datetime as dt

from custom_components.sprink_o_matic.core import codec, events, failed, messages
from custom_components.sprink_o_matic.core.messages import Message, Name
from custom_components.sprink_o_matic.core.night import NightState, Phase, Stop

NIGHT = dt.date(2027, 1, 21)


def caught(f, *a) -> Exception:
    try:
        f(*a)
    except Exception as err:
        return err
    raise AssertionError("it raises")


def test_the_cause_is_the_error_s_type_and_the_function_that_raised_it():
    def one(x):
        return x * 1.5

    def two(x):
        return x * 1.5
    assert failed.cause(caught(one, None)) == failed.cause(caught(one, None)) == "TypeError in test_failed.py one"
    assert len({failed.cause(caught(f, v)) for f, v in ((one, None), (two, None))}) == 2
    assert failed.cause(ValueError("never raised")) == "ValueError"


def failure(night=NIGHT, kind=failed.START, err=None) -> failed.Failure:
    return failed.failure(kind, night, err or ValueError("secret words"))


def test_it_says_why_in_words_and_never_an_exception_s():
    said = messages.render(failed.message(failure()))
    assert "2027-01-21" in said and "Home Assistant's log" in said and "secret" not in said


def test_the_same_cause_on_another_night_is_the_same():
    later = NIGHT + dt.timedelta(days=1)
    assert failed.same(failure(), failure(later)) and not failed.same(None, failure())
    assert not failed.same(failure(), failure(err=TypeError()))
    assert failed.same(failure(), failure(later, kind=failed.GO_ON))


def ended(night, passes=1, stopped=None, phase=Phase.DONE) -> NightState:
    return NightState(night=night, phase=phase, stopped=stopped, passes=(None,) * passes)


def test_a_night_that_didnt_start_is_over_at_a_step_one_that_broke_once_a_night_watered_with_none_failed():
    later = NIGHT + dt.timedelta(days=1)
    assert failed.over(failure(), ended(later, passes=0, phase=Phase.WAITING))
    broke = failure(kind=failed.GO_ON)
    assert failed.over(broke, ended(later))
    assert not failed.over(broke, ended(NIGHT))                              # the night it failed in
    assert not failed.over(broke, ended(later, phase=Phase.WAITING))
    assert not failed.over(broke, ended(later, passes=0))                    # it only waited: nothing is proved
    again = failed.again(broke, later)
    assert again.night == NIGHT and not failed.over(again, ended(later)) and failed.same(broke, again)


def test_another_kind_of_failure_is_announced_and_the_same_words_are_not():
    a, b = failed.message(failure()), failed.message(failure(kind=failed.GO_ON))
    assert events.alert(a, failed.message(failure(err=TypeError()))) == []
    assert [e.type for e in events.alert(a, b)] == ["alert_off", "alert_on"]
    gaps = [Message("alert.station_gaps", {"hours": n, "inputs": "x"}) for n in (7, 8)]
    assert events.alert(*gaps) == []                          # another alert with other figures is no change


def test_the_end_of_a_night_that_broke_sends_nothing_more():
    end = events.Event("night_ended", {"stopped": Stop.FAILED, "normal": events.normal_end(Stop.FAILED)})
    assert not end.data["normal"] and events.safety(end, set(), NIGHT) is None


def test_a_failure_stored_by_an_earlier_release_is_told_as_it_was():
    why = {"$message": "failed.settings", "params": {"settings": "budget.summer: required"}}
    f = codec.load(failed.Failure, {"night": "2027-01-21", "kind": failed.START, "cause": "TypeError", "why": why,
                                    "page": "budget?show=budget_summer"}, strict=False)
    assert "budget.summer: required" in messages.render(failed.message(f))


def test_a_name_in_a_stored_message_comes_back():
    m = Message("problem", {"path": "x", "reason": Name("options.error.y")})
    assert codec.load(Message, codec.dump(m)) == m
