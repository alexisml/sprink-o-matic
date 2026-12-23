"""The month's summary (F-234) in Home Assistant: sent as an event at its moment, once; over a restart; and
what the runtime counts for it. What it says is core/test_recap.py's."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic.core import recap
from custom_components.sprink_o_matic.core.messages import Message

from .harness import World

LAST = dt.datetime(2027, 1, 31, 23, 0)
MIDDLE = dt.datetime(2027, 1, 15, 23, 0)


def summaries(world: World) -> list[dict]:
    return [e for e in world.events if e["type"] == "summary"]


async def test_the_months_end_goes_out_once_at_nine(hass: HomeAssistant, world: World, options, sent):
    options["entities"]["notify"] = {"action": "notify.sprinklers_test"}
    await world.install(options, at=LAST)
    world.rt.state = dataclasses.replace(world.rt.state, deficits=dict.fromkeys(world.rt.state.deficits, 30.0))
    await world.until(dt.time(8, 59))
    assert summaries(world) == []
    await world.until(dt.time(9, 1))
    (e,) = summaries(world)
    assert (e["mode"], e["period"], e["start"], e["end"]) == ("dry_run", "end", "2027-01-31", "2027-01-31")
    assert e["text"].startswith("Irrigation from January 31 to January 31.") and e["text"] in world.log
    assert sent == []                                       # an event, never the safety message
    await world.restart(5)
    await world.minutes(5)
    assert len(summaries(world)) == 1


@pytest.mark.parametrize(("choice", "sent_"), [("off", 0), ("month_end", 0), ("mid_and_month_end", 1)])
async def test_the_middle_only_when_asked_and_its_moment_is_used_up(hass: HomeAssistant, world: World, options,
                                                                    choice, sent_):
    options["settings"]["notices"] = {"summary": choice}
    await world.install(options, at=MIDDLE)
    await world.until(dt.time(9, 1))
    assert [e["period"] for e in summaries(world)] == ["mid"] * sent_
    assert world.rt.state.recap.now.mid_used


async def test_one_missed_goes_when_home_assistant_is_back(hass: HomeAssistant, world: World, options):
    await world.install(options, at=LAST)
    await world.minutes(1)
    await world.restart(12 * 60)
    await world.minutes(2)
    assert [e["period"] for e in summaries(world)] == ["end"]


async def test_one_with_an_alert_it_has_no_name_for_goes_out_all_the_same(hass: HomeAssistant, world: World, options,
                                                                          caplog):
    await world.install(options, at=LAST)
    await world.minutes(1)
    t = world.rt.state.recap
    world.rt.state = dataclasses.replace(world.rt.state, recap=dataclasses.replace(
        t, now=dataclasses.replace(t.now, alerts={"alert.moles_at_work": 1, "alert.tank_assumed": 1})))
    await world.until(dt.time(9, 5))
    (e,) = summaries(world)
    assert "Alerts: moles at work; the tank in fallback mode, counted by its fill rate." in e["text"]
    assert caplog.text.count("no name for: alert.moles_at_work") == 1


async def test_one_that_fails_is_tried_again_and_stops_nothing_else(hass: HomeAssistant, world: World, options,
                                                                    monkeypatch, caplog):
    await world.install(options, at=LAST)
    await world.minutes(1)
    t = world.rt.state.recap
    world.rt.state = dataclasses.replace(world.rt.state, recap=dataclasses.replace(
        t, now=dataclasses.replace(t.now, alerts={"alert.moles_at_work": 1})))

    def broken(*_):
        raise KeyError("recap.odd")
    with monkeypatch.context() as m:
        m.setattr(recap, "event", broken)
        await world.until(dt.time(9, 4))
        assert summaries(world) == [] and world.rt.state.recap.ended is not None
        assert caplog.text.count("the month's summary failed") == 1
        assert caplog.text.count("no name for: alert.moles_at_work") == 1           # not at every try
        m.setattr(world.rt, "alert_message", lambda: Message("alert.probes_lost", {"zones": "Lawn"}))
        await world.minutes(1)
        assert world.rt.state.recap.now.alerts.get("alert.probes_lost") == 1            # the minute's later steps go on
    caplog.clear()                                          # what it logged on purpose
    await world.minutes(2)
    assert [e["period"] for e in summaries(world)] == ["end"] and world.rt.state.recap.ended is None


async def test_one_the_logbook_fails_still_went_and_goes_once(hass: HomeAssistant, world: World, options, monkeypatch,
                                                              caplog):
    await world.install(options, at=LAST)
    await world.until(dt.time(8, 59))

    def broken(_msg):
        raise OSError
    monkeypatch.setattr(world.rt, "log", broken)
    await world.minutes(5)
    assert len(summaries(world)) == 1 and world.rt.state.recap.ended is None
    assert caplog.text.count("but not to the logbook") == 1
    caplog.clear()                                          # what it logged on purpose


async def test_none_goes_while_home_assistant_is_starting(hass: HomeAssistant, world: World, options):
    await world.install(options, at=LAST)
    await world.minutes(1)
    world.rt._on_started = lambda: None
    await world.until(dt.time(9, 3))
    assert summaries(world) == [] and world.rt.state.recap.ended is None
    world.rt._on_started = None
    await world.minutes(1)
    assert [e["period"] for e in summaries(world)] == ["end"]


async def test_off_all_month_says_nothing(hass: HomeAssistant, world: World, options):
    await world.install(options, at=LAST, mode="off")
    await world.until(dt.time(9, 1))
    assert summaries(world) == [] and world.rt.state.recap.ended is None


async def test_a_night_cut_and_an_alert_are_counted(hass: HomeAssistant, world: World, options, monkeypatch):
    await world.install(options, at=dt.datetime(2027, 1, 20, 23, 0))
    await world.minutes(1)
    world.rt.state = dataclasses.replace(world.rt.state, deficits=dict.fromkeys(world.rt.state.deficits, 30.0))
    await world.until(dt.time(3, 0))
    assert world.rt.state.night.night == dt.date(2027, 1, 21) and world.rt.state.recap.now.stopped == {}
    await world.press("button.sprink_o_matic_cut")
    await hass.async_block_till_done()
    t: recap.Tally = world.rt.state.recap.now
    assert t.stopped == {"cut": 1} and t.since == dt.date(2027, 1, 20)
    monkeypatch.setattr(world.rt, "alert_message", lambda: Message("alert.probes_lost", {"zones": "Lawn"}))
    await world.minutes(2)
    assert world.rt.state.recap.now.alerts.get("alert.probes_lost") == 1


@pytest.mark.need
async def test_the_day_the_money_went_and_the_coverage_are_kept(hass: HomeAssistant, world: World, options):
    options["settings"]["budget"] |= {"summer": 40}
    await world.install(options, at=dt.datetime(2027, 1, 27, 23, 0))
    st = world.rt.state
    world.rt.state = dataclasses.replace(st, gone=dataclasses.replace(
        st.gone, month=dt.date(2027, 1, 1), at=dt.datetime(2027, 1, 28, 1, 0, tzinfo=dt.UTC)))
    await world.minutes(4)
    t = world.rt.state.recap.now
    assert t.gone_at == dt.date(2027, 1, 27)                                # the local day
    assert t.pct == world.rt.need.projected.pct < 100 and t.paper == world.rt.need.paper is not None     # a dry run
