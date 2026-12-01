import { defineConfig, devices } from "@playwright/test";

const baseURL = process.env.IMGOPT_E2E_BASE_URL ?? "http://localhost:8080";

export default defineConfig({
  testDir: "./specs",
  timeout: 240_000,
  expect: { timeout: 180_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI
    ? [["github"], ["html", { open: "never" }]]
    : [["list"]],
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
