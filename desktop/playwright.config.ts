import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests/e2e",
  // The first Vite source load includes cold module transforms on Windows.
  timeout: 60000,
  workers: 1,
  reporter: process.env.RENPYLENS_PLAYWRIGHT_REPORT
    ? [["list"], ["json", { outputFile: process.env.RENPYLENS_PLAYWRIGHT_REPORT }]]
    : "list",
  use: {
    baseURL: "http://127.0.0.1:1421",
    viewport: { width: 960, height: 680 },
    channel: "msedge",
    headless: true,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  outputDir: process.env.RENPYLENS_PLAYWRIGHT_OUTPUT || "../.codex/artifacts/refactor-browser-results",
  webServer: {
    command: "node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 1421 --strictPort",
    url: "http://127.0.0.1:1421",
    reuseExistingServer: false,
  },
});
