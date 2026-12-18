"""The test world's clock: each step waits for the work it starts, however slowly the recorder answers."""
import asyncio
import datetime as dt
import threading

from custom_components.sprink_o_matic import history
from custom_components.sprink_o_matic.core.night import Phase

from .harness import World


async def test_a_step_of_time_waits_for_the_hourly_balance_however_slow_the_recorder(world: World, options,
                                                                                    monkeypatch):
    """Home Assistant runs a time-pattern listener's job as a background task, and the hourly balance reads
    the recorder on its own thread. The world's minutes must wait for it: a test that reads the state right
    after the hour must see that hour counted, on a busy machine too (this was a flaky test in CI)."""
    real = history.values

    async def slow(hass, *args):
        await hass.async_add_executor_job(threading.Event().wait, 0.2)    # real time: the recorder is busy
        return await real(hass, *args)

    await world.install(options)
    monkeypatch.setattr(history, "values", slow)
    before = world.rt.state.last_hour
    await world.minutes(75)                                    # 23:00-00:15: the balance at 00:12 adds 23:00
    assert world.rt.state.last_hour > before


async def test_the_night_steps_on_while_the_hourly_balance_is_still_reading(world: World, options, monkeypatch):
    """The balance at :12 waits on the recorder, and the night's minute steps don't wait for it. With the
    read held open, the night goes on; when the read answers, the balance counts the hour and keeps what
    the night did meanwhile."""
    await world.install(options)                              # 23:00; the night from 00:05
    await world.until(dt.time(0, 10))
    rt = world.rt
    assert rt.state.night.phase is Phase.WATERING, rt.state.night.phase
    reading, release = asyncio.Event(), asyncio.Event()
    real = history.values

    async def held(hass, *args):
        reading.set()
        await release.wait()
        return await real(hass, *args)
    monkeypatch.setattr(history, "values", held)
    last_hour = rt.state.last_hour
    delivered = sum(rt.state.night.delivered_l.values())

    try:                                                       # a failure must fail, not hang on the held read
        await world.minutes(10, background=False)             # to 00:20, the balance at 00:12 held
        assert reading.is_set() and rt.state.last_hour == last_hour
        during = rt.state.night
        assert sum(during.delivered_l.values()) > delivered   # the night went on
    finally:
        release.set()
    await world.minutes(1)                                    # the balance ends
    assert rt.state.last_hour > last_hour
    after = rt.state.night
    assert after.night == during.night and after.passes[:len(during.passes)] == during.passes
    assert all(after.delivered_l.get(z, 0) >= v for z, v in during.delivered_l.items())

    await world.until(dt.time(7, 30))                         # and the night ends as nights do
    assert rt.state.nights[-1].night == during.night and rt.state.night.phase is Phase.DONE
