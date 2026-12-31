# Sprink-O-Matic documentation

| Doc | What it is | Read it when |
|---|---|---|
| [manual/](manual/index.md) | The user manual: install, setup with every setting, modes, entities, messages, the trace, the controller's limits, dashboards, troubleshooting, FAQ, glossary. For people who run Home Assistant, not programmers. | You want to install, set up or use it. |
| [AI-INSTRUCTIONS.md](AI-INSTRUCTIONS.md) | Goals for a user's own AI assistant: set up, simulate the user's past, recommend settings and hardware, with outside references for gardening. Every name in it is checked against the code by a test. | You want an assistant to help set it up, or you change a name it uses. |
| [FEATURES.md](FEATURES.md) and [features/](features/watering.md) | Every feature with a stable id (`F-nnn`). FEATURES.md is the entry point: the index with each feature's status and link, the counts and the roadmap. The bodies are in one file per area under `features/`: the want, the rules ("when …, then …"), status, settings, where it shows, and its tests. Its legend says what each status means. | You want to know what it does, or you are about to change something. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components and boundaries, data flow, state and storage, what runs when, entities, errors and restarts, the dry-run/live seam. | You are about to change code. |
| [DESIGN.md](DESIGN.md) | Decisions (`D-nn`) with the options weighed and rejected, open questions (`Q-nn`), code-vs-doc disagreements (`X-nn`), and a dated changelog. | You wonder why something is the way it is, or want to propose a change. |
| [UX.md](UX.md) | The panel's UX protocol: the rules its pages follow, which of Home Assistant's elements they use, and what happens when one is missing. | You are about to change the panel. |
| [DECISIONS.md](DECISIONS.md) | The night as yes/no trees, each box tagged with its trace check and feature id. | You want to follow one night by hand, or read a trace. |

These docs describe `main`. What is on `main` but not in the latest release is marked **not in 2026.12.10 yet**, and [FEATURES.md](FEATURES.md) says which release has each feature. Install and configuration are in the [main README](../README.md).

## Keeping them current

When something changes, update the docs in the same change:

| When you … | Update |
|---|---|
| add a feature | A new `F-nnn` in its area's file under `features/`: the next free number in its area, never a reused one. Add it to the index in FEATURES.md, with its link, with status, settings, where it shows and its tests. |
| ship a version | Search the docs for "not in" followed by the last release: each becomes true, so its marker goes and its status becomes "Shipped x.y.z". Then the index counts, [Not yet](manual/not-yet.md), the changelog in DESIGN.md and the release named on the manual's first page. Commit it on the `release/vX` branch of the version bump: `tests/test_docs.py` fails there until this is done. A pre-release (`x.y.zbN`) needs none of it: the markers keep naming the last release. |
| change behaviour | The feature's rules; the matching tree in DECISIONS.md; the D-entry in DESIGN.md if the reason changed (add to it, don't rewrite the history). |
| add, rename or reorder a trace check or a wait | The feature's "Shows in" (under `features/`), and DECISIONS.md trees 2 or 4. Once the generator exists, run it instead. |
| add a test for a feature | Its "Tests" line. |
| decide an open question | Move it from DESIGN.md "Open questions" into a D-entry; update the feature's status. |
| drop a feature | Mark it **Dropped** with the date and the reason. Keep the id. |
| find a doc that disagrees with the code | Add an `X-nn` row in DESIGN.md, then fix the doc. |
| change the panel | [UX.md](UX.md): check the change against its rules, and change the rule first if it must differ. |
| add entities, state or a module | ARCHITECTURE.md. |
| rename or remove a setting, input, entity, action, action field, event or report part | AI-INSTRUCTIONS.md too, if it names it: `tests/ha/test_ai_instructions.py` fails until it does. |
| change a safety rule in AI-INSTRUCTIONS.md (its rules, Goal 2, the tank row) | `tests/fixtures/ai_instructions_safety.txt` too, verbatim, after review: the test compares them exactly. |
| change anything a user sees or sets (a setting, its default or check, an entity or attribute, a message, a mode, a wait, a stop) | The manual page that describes it (`docs/manual/`). Facts there come from the code of the release it names; rules are linked to FEATURES.md by id, not repeated. What is merged but not released carries the marker "Not in x.y.z yet", with the latest release. Work not built goes only on the "Not yet" page. |

**The manual is also the future website** (MkDocs). Keep its pages plain Markdown, and link only to files inside `docs/` with relative links; anything outside `docs/` (the README, the license) by its full GitHub URL.

**Keep house-specific values, names and places out.** Examples use neutral zone names (*Lawn*, *Verge*) and made-up numbers. Ids are never reused; missing numbers are retired.
