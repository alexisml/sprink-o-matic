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
});
