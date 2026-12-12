// Regenerates README screenshots from a running, seeded stack (run simulate.py first so there is data):
//   CREDS_FILE=../.demo-credentials npx playwright test --config playwright.screens.config.ts
import { test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

const creds = JSON.parse(readFileSync(process.env.CREDS_FILE ?? "../.demo-credentials", "utf8"));
const out = (n: string) => `${process.env.SCREENSHOTS_DIR ?? "../docs/screenshots"}/${n}.png`;
const settle = (page: Page, ms = 2500) => page.waitForTimeout(ms);

test("capture README screenshots", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@opsmind.local");
  await page.getByLabel("Password").fill(creds.admin_password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/overview/);
  await settle(page, 3500);
  await page.screenshot({ path: out("01-overview-dark") });

  await page.getByRole("button", { name: "Toggle theme" }).click();
  await settle(page, 800);
  await page.screenshot({ path: out("02-overview-light") });
  await page.getByRole("button", { name: "Toggle theme" }).click();

  await page.goto("/servers");
  await page.locator('tbody a[href^="/servers/"]', { hasText: "web-01" }).click();
  await page.waitForURL(/\/servers\/[a-f0-9]+/);
  await settle(page, 3500);
  await page.screenshot({ path: out("03-server-detail") });

  await page.goto("/incidents");
  await page.locator("tbody a", { hasText: "memory" }).first().click();
  await page.getByRole("heading", { name: "AI diagnosis" }).waitFor();
  await settle(page);
  await page.screenshot({ path: out("04-incident-diagnosis") });

  await page.goto("/assistant");
  await page.getByLabel("Message").fill("What happened during the last incident?");
  await page.getByRole("button", { name: "Send" }).click();
  await page
    .getByTestId("msg-assistant")
    .last()
    .getByText(/deterministic-rules|Sources/)
    .first()
    .waitFor({ timeout: 30_000 });
  await settle(page, 1500);
  await page.screenshot({ path: out("05-ai-assistant") });

  await page.goto("/service-map");
  await settle(page, 3000);
  await page.screenshot({ path: out("06-service-map") });

  await page.goto("/ml");
  await settle(page, 3000);
  await page.screenshot({ path: out("07-ml-analytics") });

  await page.goto("/settings");
  await page.getByRole("tab", { name: "System" }).click();
  await page.getByRole("heading", { name: "Organization job queue" }).waitFor();
  await settle(page, 800);
  await page.screenshot({ path: out("08-analysis-queue") });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/overview");
  await page.getByRole("heading", { name: "Infrastructure overview" }).waitFor();
  await settle(page, 1000);
  await page.screenshot({ path: out("09-overview-mobile") });
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("dialog", { name: "Main navigation" }).waitFor();
  await page.screenshot({ path: out("10-navigation-mobile") });
});
