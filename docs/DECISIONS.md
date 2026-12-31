# How Sprink-O-Matic decides: the decision tree

A plain yes/no walk through one night, as the code on `main` does it. What isn't in the latest release says **not in 2026.12.10 yet**. It uses the code's words: a *block* here is a *pass* on screen, a zone's *weight* its *importance* ([D-74](DESIGN.md#d-74-the-words-of-the-settings-pass-importance-and-about)).

- Each box is one question. Its tag `‹check · F-nnn›` gives the name the debug trace uses for that step and the feature in [FEATURES.md](FEATURES.md).
- "Trace" means the `trace` attribute on `sensor.sprink_o_matic_summary` and `sensor.sprink_o_matic_last_night`.
- Settings are named in [FEATURES.md](FEATURES.md) with their defaults; this page gives only the questions.

> **Hand-written for now.** These trees were drawn by reading `core/planner.py` (`_zone`) and `core/night.py` (`step`, `_wait`, `_next_watering`). They can drift from the code. [Keeping this page in step with the code](#keeping-this-page-in-step-with-the-code) proposes generating them from the code's own check tables.

## 1. The whole night, top level

```mermaid
flowchart TD
  A([Window start, default 00:05; a missed one is begun late]) --> M{Is the mode Off?<br/>‹window · F-080›}
  M -- yes --> OFF[Decide each zone and show it.<br/>Nothing is owed, nothing runs.]
  M -- no --> Z[For each zone: water tonight?<br/>see tree 2]
  Z --> O{Does any zone owe water?}
  O -- no --> DONE([Night done: nothing owed ‹end›])
  O -- yes --> L[Every minute until done:<br/>see tree 3]
  L --> END([Night ends: done, stopped, or window closed ‹end›])
  OFF --> X([Next night])
  DONE --> X
  END --> R[Last-night sensor and logbook ‹F-091, F-093›]
```

Dry run and Live (F-082) follow the same tree; only what "open a pass" does differs (tree 5).

For the whole night, the trace records:
- `objectives`: the due marks, dose bands and money limits;
- `limit`: tonight's limit and what set it (F-200);
- `allot`: how the night is split between the zones (F-201);
- `weather`: rain known, forecast, extreme;
- `fallback`: the inputs that can't be read, and what is used instead (F-224);
- `window`: from when until when, and what set each edge (F-220);
- `order`: the zones' order and the blocks expected (F-204).

## 2. One zone: does it water tonight, and how much?

Every question is asked, even after one says no. The first "stop" decides, and the later ones show in the trace as "would …" (F-092).

```mermaid
flowchart TD
  S([Zone]) --> P{Is the zone paused?<br/>‹paused · F-009›}
  P -- yes --> V1[Not tonight: paused]
  P -- no --> K{Is 'skip tonight' on?<br/>‹skip_tonight · F-009›}
  K -- yes --> V2[Not tonight: skipped]
  K -- no --> D{Is its dryness known?<br/>‹deficit · F-002›}
  D -- no --> V3[Not tonight: no deficit yet]
  D -- yes --> RK{Are the rain totals known?<br/>or: its soil probes alone say it is due (F-221)<br/>or: extreme dry spell and this is the watched zone<br/>‹rain_known · F-008, F-066›}
  RK -- no --> V4[Not tonight: no rain data]
  RK -- yes --> PA[Only with budget.spread pacing: does the money pay<br/>the waterings the month asks? If not, raise tonight's due mark, up to the floor<br/>‹pace · F-064›]
  PA --> DU{Is it as dry as its due mark?<br/>‹due · F-004›}
  DU -- no --> V5[Not tonight: not needed yet]
  DU -- yes --> LN{Was it watered within its rest nights,<br/>and not cut short that time (F-207)?<br/>‹last_night · F-005›}
  LN -- yes --> V6[Not tonight: watered last night, or resting]
  LN -- no --> SO{Is the soil sensor at or over its wet mark?<br/>‹soil · F-006›}
  SO -- yes --> V7[Not tonight: soil still wet]
  SO -- no --> RF{Is enough rain forecast, and not held too many nights already?<br/>‹rain_forecast · F-007›}
  RF -- yes --> V8[Not tonight: rain expected]
  RF -- no --> DO[Dose = dryness, kept between min and max dose<br/>‹dose · F-020›]
  DO --> MO{Does the month's money pay at least a minimum dose?<br/>‹money · F-063› ‹skipped in No limit · F-065›}
  MO -- no --> V9[Not tonight: the budget doesn't reach]
  MO -- yes --> SP{Is it as dry as the raised due mark?<br/>‹spacing · F-064›}
  SP -- no --> V10[Not tonight: spaced out]
  SP -- yes --> SZ[Litres = dose, cut to the money left<br/>‹size · F-063›]
  SZ --> FL{Is its flow known?<br/>‹flow · F-021›}
  FL -- no --> V11[Not tonight: no flow known]
  FL -- yes --> W([Water: owes these litres tonight<br/>‹if_watered shows its passes · F-030›])
```

Two things the tree doesn't show:
- **One pool:** the month's money is one pool for every zone (F-202). When the zones that pass want more than the night can give, the split decides each one's part ([below](#the-split-which-zones-join-and-how-much-each-gets)).
- **Dryness:** in a zone with soil probes, it is the balance blended with the probes (F-221); the trace's `dryness` step shows both. Missing rain figures don't hold a zone whose soil probes count and alone say it is due (Q-90).
- **A forced watering** (F-233) skips the rest nights, the soil, the rain forecast and the money, and takes its own dose.
- **No limit:** the `money` and `spacing` questions always answer "yes".

## 3. Every minute of the night

```mermaid
flowchart TD
  T([Minute tick]) --> MC{Did the mode change, or turn Off?}
  MC -- yes --> C1([Stop: the mode changed ‹end · F-054›])
  MC -- no --> F{Is the controller unreachable for 15 min or a second time,<br/>a valve stuck, or its daily limit reached?<br/>‹end · F-050›}
  F -- yes --> C2([Stop with that reason, close our valve])
  F -- no --> RUN{Is one of our passes running?}
  RUN -- yes --> TE[Look after it: see tree 5]
  TE --> T
  RUN -- no --> LO[Does any zone have less left than one minimum pass?<br/>If so, that zone is done ‹remainder · F-032›]
  LO --> WE{Is the window over, or is nothing owed?}
  WE -- nothing owed --> C3([Done ‹end›])
  WE -- window over --> C4([Stop: the window closed with water still owed ‹end · F-001›])
  WE -- neither --> WT{Any reason to wait?<br/>see tree 4}
  WT -- yes --> WAIT[Wait this minute, count it under the first reason]
  WAIT --> T
  WT -- no --> NX[Next pass: see tree 5]
  NX --> T
```

## 4. Is there a reason to wait?

The first "yes" is the reason counted. The trace also lists the other reasons that were true at the same time (F-041).

```mermaid
flowchart TD
  Q([Before a pass, or when the gap between two zones ends]) --> W1{Still inside the pause after the last block?<br/>‹soak · F-033›}
  W1 -- yes --> R1[Wait: soaking in]
  W1 -- no --> W2{Is a valve open that this night didn't open?<br/>‹busy · F-039›}
  W2 -- yes --> R2[Wait: someone else is watering]
  W2 -- no --> W3{Is a 'pause while on' entity on,<br/>or was it on in the last few minutes?<br/>‹pause · F-037›}
  W3 -- yes --> R3[Wait: paused while in use]
  W3 -- no --> W4{Is a 'wait while on' entity on?<br/>‹hold · F-038›}
  W4 -- yes --> R4[Wait: in use]
  W4 -- no --> W5{Is rain measured now? With a raining flag set, the flag must be on too<br/>‹rain · F-036›}
  W5 -- yes --> R5[Wait: raining]
  W5 -- no --> W6{Is the wind or gust unknown, or over the limit<br/>of every zone that could go next?<br/>‹wind · F-035›}
  W6 -- yes --> R6[Wait: wind]
  W6 -- no --> GO([No reason: go to the next pass])
```

The tank is checked as part of the pass itself (tree 5), so it comes last. While the controller can't be reached (F-050), the night waits for that, whatever else is true. A forced watering doesn't wait for rain or wind (F-233).

## 5. The next pass: which zone, how many minutes, then what wait

```mermaid
flowchart TD
  N([Next pass]) --> Z1[Zone = the driest that still owes water, by weight × dryness ‹F-031›]
  Z1 --> FL{Is its flow known?}
  FL -- no --> DR[That zone is done for tonight ‹no_flow · F-021›]
  FL -- yes --> FP[A full pass = what it owes, at most<br/>what is left of the block maximum ‹F-030, F-204›]
  FP --> TK{No tank, or does it hold the whole block above its reserve?<br/>‹tank · F-034, F-227›}
  TK -- yes --> MN
  TK -- no --> TF{Is it refilling, or is there less than a minimum pass?}
  TF -- yes --> TW[Wait: tank ‹tank›]
  TF -- no --> TA[Take what the tank has] --> MN
  MN[Minutes = whole minutes of that, at most the time left in the window ‹pass›]
  MN --> TM{At least a minimum pass?}
  TM -- no --> NT([Stop: no time left in the window ‹end · F-001›])
  TM -- yes --> OP[Open the pass: Dry run logs 'would open',<br/>Live asks the actuator ‹pass · F-081, F-082›]
  OP --> EN{Pass ended?<br/>Dry run: by the clock. Live: the valve reports closed.<br/>A 'pause while on' entity ends it early ‹pause · F-037›}
  EN --> BK[Book it, it counts toward what is owed ‹F-024›]
  BK --> MB{Is block time left, and another zone owed?}
  MB -- yes --> GP[Short gap, then the next zone ‹F-204›]
  MB -- no --> PZ[Pause after the block = the longer of the minimum<br/>and factor × its watering minutes ‹soak · F-033›]
```

The trace's `pass` step names what limited each pass: what was owed, the run maximum, the tank, or the window.

A tank is optional since F-227 (2026.12.4); before, there is always one.

In Live only (F-051, F-052, F-211):
- if the valve hasn't reported open within 2 minutes, the night stops;
- if it is still open past its end (2 minutes past, with a run-time number), it is asked to close every 30 seconds for 2 minutes, then the night stops;
- if another valve opens during our pass or in the gap between two zones, the night stops.

---

<a id="variant-design-e-core-decided-not-built"></a>

## The split and the blocks (design E)

How tree 2's zones share a night, and how tree 5's passes make blocks. The blocks came with 2026.12.1, the split with 2026.12.3 (F-200–F-207; [DESIGN.md D-23](DESIGN.md#d-23-zone-split-priority-and-night-cap-design-e-core-decided), [D-58](DESIGN.md#d-58-design-es-open-details-settled-the-limit-in-litres-an-absolute-maximum-the-minimum-part-rounding-rest-after-a-cut-night-extreme-and-the-advice)).

### The split: which zones join, and how much each gets

```mermaid
flowchart TD
  S([Window start]) --> Z[Tree 2 for every zone, money from one pool ‹F-202›]
  Z --> OP{Does at least one zone pass every question?}
  OP -- no --> NO([No watering tonight])
  OP -- yes --> J{For each other zone: does it pass every question except 'due',<br/>and is it at least the join threshold (80%) of its due mark dry?<br/>‹join · F-203›}
  J -- yes --> IN[It joins]
  J -- no --> OUT[It stays out]
  IN --> NEED
  OUT --> NEED
  NEED[Each zone's need = its dose in mm,<br/>at most the zone's own maximum per night, if set]
  NEED --> LIM[Tonight's limit in litres = the smallest of: the calculated limit<br/>even night + the smaller of 20% and 20 min of the weighted mean flow,<br/>the money left, and the absolute maximum ‹limit · F-200›]
  LIM --> EN{Do all the needs fit tonight's limit?}
  EN -- yes --> ALL([Every zone gets its need])
  EN -- no --> WF[Weighted water-filling: find the lowest level L that fits.<br/>Each zone gets its dryness minus L ÷ its weight,<br/>between 0 and its need ‹allot · F-201›]
  WF --> MP{Is a zone's part under its minimum dose?}
  MP -- yes --> EVERY{Is every part under its minimum dose?}
  EVERY -- yes --> KEEP[All water; a part under one minimum pass drops ‹F-201, D-58›]
  KEEP --> RND
  EVERY -- no --> DROP[The smallest part drops out, find L again.<br/>The last zone left takes what there is, if at least a minimum pass ‹F-201›]
  MP -- no --> RND[Round down to whole minutes; spare minutes go one by one<br/>to the zone with the highest weight × remaining dryness]
  DROP --> MP
  RND --> GIVE([Each zone gets its part])
```

### The blocks

```mermaid
flowchart TD
  N([Next block]) --> O[Lay tonight's minutes end to end, one zone after another.<br/>The order: the highest weighted remaining dryness first, Q-52]
  O --> B[Block = up to the block maximum of watering, full-first ‹F-204, F-205›]
  B --> T{Does the whole block fit the tank above its reserve?<br/>‹tank · F-034›}
  T -- no, refilling --> WT[Wait for the tank]
  WT --> T
  T -- yes --> R[Next zone's run: at most what is left of the block,<br/>and at most what the zone is owed]
  R --> SR{Is that run at least the shortest run?}
  SR -- no --> END
  SR -- yes --> RUN[Run it]
  RUN --> MORE{Is block time left and another zone owed?}
  MORE -- yes --> GAP[Close, short gap in seconds ‹gap · F-204›]
  GAP --> W{Any reason to wait? tree 4}
  W -- yes --> END
  W -- no --> R
  MORE -- no --> END[Block ends: the long wait, the soak or the tank, whichever is longer ‹F-033›]
```

Example with Lawn (100 m², 40 L/min) and Verge (40 m², 20 L/min), both 14 mm dry, a 36-minute limit and a 14-minute block maximum. The gaps don't count toward the block maximum (D-43):

| Weights | Split | Blocks | Ends |
|---|---|---|---|
| 2 : 1 | Lawn 25, Verge 11 | 1: Lawn 14 · 2: Lawn 11, gap, Verge 3 · 3: Verge 8 | Lawn 4.0 mm, Verge 8.5 mm |
| Equal | Lawn 20, Verge 16 | 1: Lawn 14 · 2: Lawn 6, gap, Verge 8 · 3: Verge 8 | Lawn 6.0 mm, Verge 6.0 mm |

More examples, and the methods that were rejected, are in [FEATURES.md F-201](features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling).

---

## Keeping this page in step with the code

### Can the trees be generated from the code today?

**Partly, with no code change.**

**Planner (tree 2).** A small tool under `tools/` could run `planner.decide` on a made-up night where nothing stops a zone. The trace then lists every check in order, with its name and its `rule` text. That gives the boxes and their order, straight from the code.

What it can't get is the "no" outcome of each check (which verdict it leads to). That appears in the trace only for the check that decides. One run per check, each built to make that check stop, would fill it in, but building those inputs by hand is test-like work that can itself drift.

**Night (trees 3–5).** `night._wait` builds its list of waits inside the function, with the live values filled in. It returns only the first one that applies, so a tool can't list them all without a code change. The stops and the pass sizing are plain `if`s, with no table to read.

**Verdict:** a reliable generator needs a small code change. **Not made** (it was written in a documentation-only change).

### The change (proposal, not done)

1. **`core/planner.py`:** lift each check's fixed parts into one table at the top of the module:
   ```python
   CHECKS = (Check("paused", Why.PAUSED, "the zone is not paused", "F-009"), ...)
   ```
   `_zone` keeps the conditions and texts, and refers to the table by name. About 40 lines change. Decisions stay identical, checked as before by comparing old and new `_zone` outputs on random cases.
2. **`core/night.py`:** the same for the waits:
   ```python
   WAITS = ((Wait.SOAK, "after each pass: …", "F-033"), ...)
   ```
   About 15 lines. Same check.
3. **`tools/decision_tree.py`** (new, about 100 lines): renders trees 2 and 4 as Mermaid from `CHECKS` and `WAITS` and writes them between `<!-- generated:start -->` / `<!-- generated:end -->` markers in this file. Trees 1, 3 and 5 stay hand-written: they are control flow, not tables, and change rarely.
4. **Trace:** carry the feature id in the trace's `rules` dict (`{"due": {"rule": "...", "feature": "F-004"}}`), so the dashboard can link a step to its feature. About 10 lines in `trace.py`.

**Size:** about 165 lines including tests, 2 to 3 new tests. No behaviour change.

### A sync test (proposal, not written)

In the style of `tests/test_source_rules.py`:

```python
def test_feature_ids_and_checks_stay_in_sync():
    features = set(re.findall(r"^### (F-\d{3})", (DOCS / "FEATURES.md").read_text(), re.M))
    # 1. every check and wait in the code names a feature that exists
    for c in planner.CHECKS + night.WAITS:
        assert c.feature in features, c
    # 2. every trace check name mentioned in FEATURES.md exists in the code
    named = set(re.findall(r"trace `(\w+)`", (DOCS / "FEATURES.md").read_text()))
    assert named <= {c.name for c in planner.CHECKS} | {str(w) for w, *_ in night.WAITS} | NIGHT_LEVEL
    # 3. the generated trees in DECISIONS.md match the tool's output
    assert decision_tree.render() == generated_section(DOCS / "DECISIONS.md")
    # 4. every tests/... name cited in FEATURES.md exists
```

Part 4 exists: `tests/test_docs.py` checks each `file.py::test_name` cited in the docs, with their links and statuses.
