import {defineConfig, devices} from "@playwright/test";

// The built panel in a real browser, on the recorded scenes (tests/fixtures/panel), with a stand-in for
// Home Assistant's `hass` object. Build first: `npm run build`.
export default defineConfig({
  testDir: "test",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: process.env.CI ? [["list"], ["junit", {outputFile: "test-results/junit.xml"}]] : "list",
  use: {...devices["Desktop Chrome"]},
  // With copies of Home Assistant's elements (test/elements.ts), and with the panel's stand-ins for them.
  // `real` is the panel in a real Home Assistant, and only when asked for (test/real.spec.ts).
  projects: process.env.HA_URL ? [{name: "real", testMatch: "real.spec.ts"}]
    : ["elements", "plain"].map((name) => ({name, testIgnore: "real.spec.ts"})),
});
