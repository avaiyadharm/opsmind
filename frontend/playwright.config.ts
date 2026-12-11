import { defineConfig } from "@playwright/test";

// Runs against a live stack (backend :8000 + frontend :3000) seeded by scripts/seed.py.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: 0,
  use: { baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000", trace: "retain-on-failure", screenshot: "only-on-failure" },
});
