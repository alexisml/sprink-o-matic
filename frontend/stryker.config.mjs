// Mutation testing of the panel: scripts/mutate.py runs it (CONTRIBUTING.md), from the repository's root, since the
// tests read its fixtures. The panel is built once with every mutant in it; test/harness.ts turns on the one asked for.
const test = "npx playwright test -x --reporter=line --workers=5 --timeout=12000 --output=test-results/$$";

export default {
  testRunner: "command",
  // The first run has no mutant on, and is the one that builds: Stryker's own `buildCommand` comes before the sandbox
  // has node_modules. If the mutants aren't in what was built that run fails, and nothing is reported as surviving.
  commandRunner: {command: `cd frontend && { [ -n "$__STRYKER_ACTIVE_MUTANT__" ] || npm run build; } && ` +
    `grep -q activeMutant ../custom_components/sprink_o_matic/panel/panel.js && ${test} home.spec.ts && ${test}`},
  ignorePatterns: ["/*", "!/frontend", "/frontend/test-results", "!/custom_components", "!/tests", "/tests/*", "!/tests/fixtures"],
  concurrency: 3,
  timeoutMS: 60_000,                       // Playwright ends a page that hangs; a slow run isn't a mutant found
  reporters: ["clear-text", "progress-append-only", "json"],
  jsonReporter: {fileName: "frontend/test-results/mutation.json"},
};
