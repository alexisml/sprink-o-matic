# FAQ

**Will it water my garden?**
Yes, in Live, once an administrator selects it. Off and Dry run never open a valve. The project is still in development: read the [warning](index.md) first.

**How does Live open and close a valve?**
If the zone has a run-time number (the controller's own run time for that zone, in minutes, given on the zone's page), it sets it to the pass's minutes rounded up, then switches the zone's valve on; the controller's timer closes it. Closing is switching the valve off. Without a run-time number it switches the valve off at the pass's end. See [In Live](controller.md#in-live).

**Can it notify me?**
Everything it does is an event on Home Assistant's bus; the blueprint in this repository sends the ones you pick with the actions you pick. In Live, it can also send one plain-text safety message itself. See [Events](events.md).

**How do I try it safely?**
Stay out of Live: set it up, watch the deficits and the plans, and run dry-run nights to see what it would do next to what your controller does.

**Does it send anything to the internet?**
No. It reads your Home Assistant entities and the recorder. The forecast comes from your weather entity, through Home Assistant.

**Which controllers does it work with?**
Any whose zones appear in Home Assistant as switches that are on while the valve is open. Their per-run limit, as a number entity, is optional. See [Your controller's limits](controller.md).

**How many zones can I have?**
The code sets no limit. Zones water one at a time, the driest first, so many zones need a long window.

**I'm in the northern hemisphere.**
Set `budget.summer_months` to your summer months (for example `[5, 6, 7, 8, 9]`); the default suits the south. Everything else works the same.

**I have no tank, I water from the mains.**
Leave the water supply **unlimited**, the default. There is then no tank count and no wait for one ([`tank`](setup.md#tank-the-tank-the-water-comes-from)).

**I have a water meter.**
Pick its sensors with the inputs, and the litres are measured ([Water meters](setup.md#water-meters)). Each zone still needs an `estimate_lpm`: a meter reading over a few minutes of one zone is a good way to get it.

**Can it water in the evening, or by day?**
Yes. The window is yours to choose: each edge is a clock time, or sunrise or sunset with an offset, and it may run across midnight ([setup](setup.md#window-when-the-night-may-water), [F-220](../features/planned-night.md#f-220-the-irrigation-window-of-my-choice)).

**Can it water twice a day?**
Not by itself: there is one window a day, and a zone that got a minimum dose rests the next night, unless you set `rest_nights` to 0 ([F-005](../features/watering.md#f-005-not-two-nights-running)). You can water again by hand with [Force irrigate](force.md), up to each zone's maximum dose.

**Why didn't a zone water last night?**
Its verdict is in the Last night sensor, and the reasoning in its `trace` ([The debug trace](trace.md)).

**What does YOLO do?**
It lifts every money limit, and nothing else: the due mark, the waits and the absolute maximum per night still apply. A binary sensor shows when it is on.

**Do I need to restart Home Assistant after changing a setting?**
No. Saving in **Configure** or in the panel's settings reloads the integration.

**Which languages does it speak?**
English and Spanish, for entity names and sentences. Other languages show English. One part is in English only for now: in **Configure**, the detailed reason a value is refused (such as `tariff.blocks: each row's upper limit above the one before`). The short reason beside the field, and the panel's settings, are in your language.

**Where does it keep its data?**
In `config/.storage/sprink_o_matic.<entry id>`, as JSON. Settings live in the integration's options. **Download diagnostics** gives you both.

**I just installed it. Why do the zones already show a deficit?**
A new install starts the soil full 30 days ago and replays the recorder's history from then ([F-010](../features/watering.md#f-010-new-install-spin-up)).
