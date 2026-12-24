"""What a night that failed says (F-236): which cause it is, the setting it names and its page, when it goes."""
import datetime as dt

import pytest

from custom_components.sprink_o_matic.core import codec, events, failed, messages
from custom_components.sprink_o_matic.core import fields as F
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


@pytest.mark.parametrize(("paths", "page"), [
    (["budget.summer"], "budget?show=budget_summer"),
    (["notices.weekly_at"], "budget?show=notices_weekly_at"),
    (["zones.lawn.kc"], "zones/lawn?show=kc"),
    (["zones.2.kc"], None),                                   # a zone named by its place has no page of its own
    (["waits"], "waits"),                                     # a whole section
    (["", "nothing.such", "waits.gust_kmh"], "waits?show=waits_gust_kmh"),       # the first that has one
    ([], None)])
def test_the_page_of_the_first_setting_that_has_one(paths, page):
    assert failed.page([F.Problem(p, "empty") for p in paths], ["lawn"]) == page


def failure(night=NIGHT, kind=failed.START, err=None, problems=()) -> failed.Failure:
    return failed.failure(kind, night, err or ValueError("secret words"), list(problems), ["lawn"])


def test_it_says_why_in_words_and_never_an_exception_s():
    f = failure(problems=[F.Problem("budget.summer", "required")])
    said = messages.render(failed.message(f))
    assert "2027-01-21" in said and "budget.summer: required" in said
    said = messages.render(failed.message(failure()))
    assert "Home Assistant's log" in said and "secret" not in said


def test_the_same_cause_on_another_night_is_the_same():
    later = NIGHT + dt.timedelta(days=1)
    assert failed.same(failure(), failure(later)) and not failed.same(None, failure())
    assert not failed.same(failure(), failure(err=TypeError()))
    assert failed.same(failure(), failure(later, kind=failed.GO_ON))
    assert not failed.same(failure(), failure(problems=[F.Problem("budget.summer", "required")]))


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


# ---- which setting is at fault: the step is tried again with the others mended -----------------------------------

DATA = {"budget": {"summer": None, "margin": None}, "notices": {"weekly_at": None}, "nothing": 1,
        "zones": [{"key": "lawn", "kc": None}]}
PROBLEMS = [F.Problem(p, "empty") for p in ("budget.summer", "budget.margin", "notices.weekly_at", "nothing",
                                            "zones.lawn.kc")]


def at_fault(run, data=DATA):
    return [p.path for p in failed.at_fault(data, PROBLEMS, run, caught(run, data))]


def test_the_setting_the_error_is_traced_to():
    before = F.copy(DATA)
    assert at_fault(lambda d: d["budget"]["summer"] * 2.0) == ["budget.summer"]
    assert at_fault(lambda d: d["zones"][0].get("kc", 0.7) * 2.0) == ["zones.lawn.kc"]
    assert at_fault(lambda d: 1 / ("nothing" not in d)) == ["nothing"]
    assert at_fault(lambda d: d["budget"]["summer"] * d["budget"].get("margin", 0.1)) == ["budget.summer",
                                                                                           "budget.margin"]
    assert before == DATA                                                    # tried on copies


def test_an_error_that_stays_with_all_of_them_mended_is_no_setting_s():
    assert at_fault(lambda d: 1 / 0) == []
    assert failed.at_fault(DATA, [], lambda d: 1 / 0, ZeroDivisionError()) == []


def test_an_error_that_doesnt_come_back_is_no_setting_s():
    assert failed.at_fault(DATA, PROBLEMS, lambda d: None, ValueError()) == []


def test_only_a_new_cause_is_announced_again():
    a, b = failed.message(failure()), failed.message(failure(problems=[F.Problem("budget.summer", "required")]))
    assert events.alert(a, a) == [] and [e.type for e in events.alert(a, b)] == ["alert_off", "alert_on"]
    gaps = [Message("alert.station_gaps", {"hours": n, "inputs": "x"}) for n in (7, 8)]
    assert events.alert(*gaps) == []                          # another alert with other figures is no change


def test_the_end_of_a_night_that_broke_sends_nothing_more():
    end = events.Event("night_ended", {"stopped": Stop.FAILED, "normal": events.normal_end(Stop.FAILED)})
    assert not end.data["normal"] and events.safety(end, set(), NIGHT) is None


def test_a_name_in_a_stored_message_comes_back():
    m = Message("problem", {"path": "x", "reason": Name("options.error.y")})
    assert codec.load(Message, codec.dump(m)) == m
