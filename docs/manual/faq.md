# FAQ

**Will it water my garden?**
Not in this release. It offers Off and Dry run only, and nothing in it can open a valve. See [Not yet](not-yet.md). **Not in 2026.12.0 yet:** in Live it does, once an administrator selects Live.

**How does Live open and close a valve?**
**Not in 2026.12.0 yet.** If the zone has a run-time number (the controller's own run time for that zone, in minutes, given on the zone's page), it sets it to the pass's minutes rounded up, then switches the zone's valve on; the controller's timer closes it. Closing is switching the valve off. Without a run-time number it switches the valve off at the pass's end. See [In Live](controller.md#in-live).

**Can it notify me?**
**Not in 2026.12.0 yet.** Everything it does is an event on Home Assistant's bus; the blueprint in this repository sends the ones you pick with the actions you pick. In Live, it can also send one plain-text safety message itself. See [Events](events.md).

**Then what is it for, today?**
To try it safely: set it up, watch the deficits and the plans, and run dry-run nights to see what it would do next to what your controller does.

**Does it send anything to the internet?**
No. It reads your Home Assistant entities and the recorder. The forecast comes from your weather entity, through Home Assistant.

**Which controllers does it work with?**
Any whose zones appear in Home Assistant as switches that are on while the valve is open, with their per-run limit as a number entity (**Not in 2026.12.0 yet:** optional; 2026.12.0 needs it). See [Your controller's limits](controller.md).

**How many zones can I have?**
The code sets no limit. Zones water one at a time, in the order you list them, so many zones need a long window.

**I'm in the northern hemisphere.**
Set `budget.summer_months` to your summer months (for example `[5, 6, 7, 8, 9]`); the default suits the south. Everything else works the same.

**I have no tank, I water from the mains.**
There is no "no tank" setting. See the workaround under [`tank`](setup.md#tank-the-tank-the-water-comes-from).

**I have a water meter.**
It isn't used yet. Give each zone an `estimate_lpm` instead (a meter reading over a few minutes of one zone is a good way to get it).

**Can it water in the evening, or by day?**
Not in this release. The window must start and end on the same calendar day, and it always ends before that day's sunrise (less `before_sunrise_min`). A window that starts after sunrise, or crosses midnight, never waters. **Not in 2026.12.0 yet:** the window of your choice is built for the next release: each edge a clock time or a sunrise or sunset with an offset, across midnight too ([setup](setup.md#window-when-the-night-may-water), [F-220](../features/planned-night.md#f-220-the-irrigation-window-of-my-choice-decided-d-25-d-40)).

**Can it water twice a day?**
No. There is one window a day, and a zone that got a minimum dose one day is skipped the next night ([F-005](../features/watering.md#f-005-not-two-nights-running)).

**Why didn't a zone water last night?**
Its verdict is in the Last night sensor, and the reasoning in its `trace` ([The debug trace](trace.md)).

**What does YOLO do?**
It lifts every money limit, and nothing else: the due mark, the waits and the controller's limits still apply. A binary sensor shows when it is on.

**Do I need to restart Home Assistant after changing a setting?**
No. Saving in **Configure** reloads the integration.

**Which languages does it speak?**
English and Spanish, for entity names and sentences. Other languages show English.

**Where does it keep its data?**
In `config/.storage/sprink_o_matic.<entry id>`, as JSON. Settings live in the integration's options. **Download diagnostics** gives you both.

**I just installed it. Why do the zones already show a deficit?**
A new install starts the soil full 30 days ago and replays the recorder's history from then ([F-010](../features/watering.md#f-010-new-install-spin-up)).
