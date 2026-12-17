# Sprink-O-Matic documentation

| Doc | What it is | Read it when |
|---|---|---|
| [FEATURES.md](FEATURES.md) | Every feature with a stable id (`F-nnn`): the want, the rules ("when …, then …"), status, settings, where it shows, and its tests. Proposed and parked items are kept apart from shipped ones. | You want to know what it does, or you are about to change something. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components and boundaries, data flow, state and storage, what runs when, entities, errors and restarts, the dry-run/live seam. | You are about to change code. |
| [DESIGN.md](DESIGN.md) | Decisions (`D-nn`) with the options weighed and rejected, open questions (`Q-nn`), code-vs-doc disagreements (`X-nn`), and a dated changelog. | You wonder why something is the way it is, or want to propose a change. |
| [DECISIONS.md](DECISIONS.md) | The night as yes/no trees, each box tagged with its trace check and feature id. Design E is shown apart, as a proposal. | You want to follow one night by hand, or read a trace. |

These docs describe **2026.12.0**, the first public release (the same code as 0.6.0, the last build before it). Install and configuration are in the [main README](../README.md).

## Keeping them current

When something changes, update the docs in the same change:

| When you … | Update |
|---|---|
| add a feature | A new `F-nnn` in FEATURES.md: the next free number in its area, never a reused one. Add it to the index, with status, settings, where it shows and its tests. |
| ship a version | Each touched feature's status ("Shipped x.y.z"); the index counts; the changelog in DESIGN.md. |
| change behaviour | The feature's rules; the matching tree in DECISIONS.md; the D-entry in DESIGN.md if the reason changed (add to it, don't rewrite the history). |
| add, rename or reorder a trace check or a wait | FEATURES.md "Shows in", and DECISIONS.md trees 2 or 4. Once the generator exists, run it instead. |
| add a test for a feature | Its "Tests" line. |
| decide an open question | Move it from DESIGN.md "Open questions" into a D-entry; update the feature's status. |
| drop a feature | Mark it **Dropped** with the date and the reason. Keep the id. |
| find a doc that disagrees with the code | Add an `X-nn` row in DESIGN.md, then fix the doc. |
| add entities, state or a module | ARCHITECTURE.md. |

**Keep house-specific values, names and places out.** Examples use neutral zone names (*Lawn*, *Verge*) and made-up numbers. Ids are never reused; missing numbers are retired.
