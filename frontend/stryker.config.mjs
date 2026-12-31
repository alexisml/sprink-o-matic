// Mutation testing of the panel: scripts/mutate.py runs it (CONTRIBUTING.md), from the repository's root, since the
// tests read its fixtures. The panel is built once with every mutant in it; test/harness.ts turns on the one asked for.
// One mutant at a time. WORKERS and SPECS are its options: so many tests at a time; with SPECS, only those tests.
const {WORKERS = 2, SPECS} = process.env;
const test = `npx playwright test -x --reporter=line --workers=${WORKERS} --timeout=30000 --output=test-results/$$`;
const tests = SPECS ? `${test} ${SPECS}` : `${test} home.spec.ts && ${test}`;

export default {
  testRunner: "command",
  // The first run has no mutant on, and is the one that builds: Stryker's own `buildCommand` comes before the sandbox
  // has node_modules. If the mutants aren't in what was built that run fails, and nothing is reported as surviving.
  commandRunner: {command: `cd frontend && { [ -n "$__STRYKER_ACTIVE_MUTANT__" ] || npm run build; } && ` +
    `grep -q activeMutant ../custom_components/sprink_o_matic/panel/panel.js && ${tests}`},
  ignorePatterns: ["/*", "!/frontend", "/frontend/test-results", "!/custom_components", "!/tests", "/tests/*", "!/tests/fixtures"],
  concurrency: 1,
  timeoutMS: 600_000,   // Playwright ends a page that hangs; a slow run isn't a mutant found
  reporters: ["clear-text", "progress-append-only", "json"],
  jsonReporter: {fileName: "frontend/test-results/mutation.json"},
};
