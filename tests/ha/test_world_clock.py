"""The test world's clock: each step waits for the work it starts, however slowly the recorder answers."""
import threading

from custom_components.sprink_o_matic import history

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
