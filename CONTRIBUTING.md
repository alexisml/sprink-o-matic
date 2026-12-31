# Contributing to Sprink-O-Matic

Thank you for your interest in contributing! This document explains how to get started, what to expect, and how to make your contribution a success.

Sprink-O-Matic is in development (see the notice in the [README](README.md)), so expect things to move.

Please read the [Code of Conduct](CODE_OF_CONDUCT.md) before participating.

---

## Ways to contribute

- **Bug reports** — open an issue using the Bug Report template
- **Feature requests** — open an issue using the Feature Request template
- **Code contributions** — fork the repo, make your changes, and open a pull request
- **Documentation improvements** — fix typos, clarify explanations, add examples
- **Security disclosures** — see [SECURITY.md](SECURITY.md)

---

## Reporting bugs

Use the **Bug Report** issue template. Include the Mode, the integration and Home Assistant versions, and the trace or diagnostics if you can. **Issues are public:** remove entity ids, your site's latitude and longitude, your tariff and anything else that identifies your home first.

---

## Development setup

[uv](https://docs.astral.sh/uv/) installs Python and the pinned packages from `uv.lock`:

```bash
uv sync --group dev --group ha
uv run pytest                       # everything
```

`-n auto` runs the tests on every core (pytest-xdist, which the `ha` group brings), as CI does: a few minutes instead of many. CI also splits the tests over four runners: `--shard 0/4` to `--shard 3/4` runs one runner's part. Each test has its own Home Assistant and its own config folder, so the order doesn't matter. A listener a test adds to the event bus must be a `@callback`: Home Assistant runs a plain function as an executor job, which can be late when every core is busy.

The `ha` group brings Home Assistant for the HA-side tests. **The full run, the one CI does, needs it:** without it, `uv run pytest` passes but skips every HA-side test, so a change to the HA layer looks green when it isn't. Sync with `--group ha` before you trust a run, and check that no tests were skipped.

Whole nights and runs of nights are tested end to end in `tests/ha/test_e2e.py`. They use the harness in `tests/ha/harness.py`, a made-up world around the integration:
- the station: its sensors every minute and its hourly statistics;
- the forecast;
- a fake controller: valves, its run limit, online, a stuck valve, a daily cap, the last run's minutes;
- time, moved a minute at a time with the frozen clock.

Each part is a value or a function of the time, so a scenario sets only what it is about. The `world` fixture gives an uninstalled world (`await world.install(options)`), and `house` gives one installed in Dry run at 23:00, before a night.

`install` also takes what a house may differ in: `limit=` the controller's run limit (`None`: it never reports one), `tank_full=False` (Tank full never pressed), `language=` Home Assistant's language. `world.go_live(disobeys)` offers Live for one test, with a stand-in for the valve driver, which isn't built yet: each valve opens for the asked minutes and the controller's timer closes it, unless `disobeys` says that zone's valve ignores `"open"` or `"close"`. `tests/ha/test_e2e_risks.py` uses these for the behaviours with the most at stake (valves, soak, tank, window end, money, language).

`world.restart(down_min)` restarts Home Assistant with a time down. `await world.sim_inputs()` gives the same world to the simulator, its station hours from the runtime's own reader. `tests/ha/test_golden.py` uses it to check that nights through Home Assistant and through `core/sim` give the same passes and leave the same state (the month's turn, the tank, the extreme counter); a scenario may set its own install (`INSTALL`) and what its whole run must show (`RUN_SHOWS`). If you change the order of the day or what the HA layer reads, that test tells you whether the simulator still follows.

---

## Making changes

1. Fork the repository and create a branch from `main`.
2. Make your changes with accompanying tests.
3. Run the tests, lint and spell check (see below).
4. Update the docs as [docs/README.md](docs/README.md) "Keeping them current" asks.
5. Open a pull request against `main`.

---

## Code rules

`tests/test_source_rules.py` enforces most of these:

- `core/` is plain Python: no Home Assistant imports and no I/O, so every rule can be tested without HA. It never reads the clock: the time is passed in.
- Every rule lives in `core/` and has a unit test there. The Home Assistant layer only reads inputs, keeps time and acts; a rule found in `runtime.py` or `inputs.py` is a bug.
- Each change also gets at least one test through the Home Assistant test instance (`tests/ha/`).
- Only `actuator.py` may move a valve and only `notifier.py` may send a message; `inputs.py` may read the forecast. Nothing else calls a service.
- Code is English. Other languages are data: `translations/<lang>.json` for entities, `messages/<lang>.json` for sentences.
- Every entity has a translation in every language.
- No house-specific values in code: places, tariff, zone sizes, money, the tank and entity ids come from the options.
- The version lives only in `manifest.json`, and `scripts/bump_version.py` writes it.
- Test docstrings describe behaviour, not implementation. Remove dead code before opening a PR.

---

## Running CI checks locally

All CI checks run automatically on every PR. You can run them locally before pushing:

```bash
uv run ruff check .                 # lint
uv run codespell                    # spelling

# Secret scanning (requires gitleaks installed separately)
gitleaks detect --source . --config .gitleaks.toml
```

### The panel

The panel is in `frontend/`, and follows [docs/UX.md](docs/UX.md).

```bash
cd frontend
npm ci
npx playwright install chromium
npm run typecheck
npm run build                       # the tests run the built file
npm test                            # with copies of Home Assistant's elements, and without them
```

The copies in `test/elements.ts` say what the panel relies on. To check that against the real ones, run a **test** Home Assistant with the integration, a zone and a tank set up, and the panel built, and give a long-lived token of one of its administrators:

```bash
HA_URL=http://localhost:8123 HA_TOKEN=… npm run test:real
```

It saves nothing, but don't point it at a Home Assistant that waters a garden. CI doesn't run it: run it when `src/ha.ts` or `test/elements.ts` changes, before a release, and when a new Home Assistant comes out, against the oldest version supported and the newest.

### Mutation testing

Coverage says that a line ran, not that a test would notice it broken. `scripts/mutate.py` breaks each line your branch changes, in small ways, one at a time, and lists the breakages that no test sees:

```bash
uv run python scripts/mutate.py          # the core's and the panel's lines changed since origin/main
uv run python scripts/mutate.py --help   # one of the two, whole files, another base, fewer tests
```

**On a Mac, run the panel's with `--container`,** with Docker running. Each browser started on macOS leaves a few ports taken in its window server until you log out, and a run starts thousands: enough of them end the session. In the container it starts none on the Mac. It fetches Playwright's image (about 1 GB) the first time.

Kill each survivor with a test, or be sure that it changes nothing a person or a caller can see. It takes minutes for a few lines and much longer with `--whole`: a mutant that survives has run every test. It runs two tests at a time, so that the machine can still be used; `--workers` gives it more. It fetches its tools when it runs (Stryker by `npx`, cosmic-ray by `uvx`); nothing else needs them, and CI doesn't run it. The two tests that read the panel's source, `elements.spec.ts`'s, don't run then, as the tool rewrites it: a line that names a Home Assistant element is held by them in the ordinary run. The core's tool doesn't break texts: the recorded words and the translations' tests hold those.

---

## Pull request guidelines

- Keep PRs focused: one logical change per PR.
- Link any related issues in the PR description.
- Fill in the pull request template fully.
- All CI checks must pass before a PR can be merged.
- PRs that introduce new behavior must include tests.

---

## Releases

Versions are CalVer, `YYYY.M.N`, held only in `manifest.json`. The maintainer runs **Create Release PR**, which opens a "Bump version to X" pull request; merging it tags `vX` and publishes the release with the zip HACS installs. A pre-release on a branch is the next version plus `bK` (`2026.12.1b0`), so Home Assistant accepts it.
