import { defineConfig, devices } from "@playwright/test";

/**
 * E2E runs against the Vite dev server with the mock API (VITE_USE_MOCKS=true), so it needs no
 * backend. Screenshots go to e2e/screenshots/ for visual review; they show MOCK data and must
 * never be used as project results (DASHBOARD.md §4).
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:5174",
    viewport: { width: 1512, height: 982 },
    colorScheme: "dark",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1512, height: 982 } },
    },
  ],
  webServer: {
    command: "npx vite --port 5174 --strictPort --bypass-lock",
    url: "http://localhost:5174",
    env: { VITE_USE_MOCKS: "true" },
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
