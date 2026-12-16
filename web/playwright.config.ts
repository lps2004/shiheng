import { defineConfig } from "@playwright/test";

/**
 * Browser-level UI E2E for shiheng.
 *
 * Requires a running stack (docker compose up -d --build, web on :5174).
 * Locally on Windows we reuse the installed Edge via PLAYWRIGHT_CHANNEL=msedge
 * (no browser download); in CI run `npx playwright install chromium`.
 */
const channel = process.env.PLAYWRIGHT_CHANNEL;

export default defineConfig({
  testDir: "./e2e",
  timeout: 150_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.SHIHENG_UI_BASE_URL ?? "http://localhost:5174",
    headless: true,
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    ...(channel ? { channel } : {}),
  },
});