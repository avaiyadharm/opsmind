import { expect, test } from "@playwright/test";

const replayUrl = process.env.REPLAY_BASE_URL;
test.skip(!replayUrl, "Run scripts/test_demo.sh for the static replay checks");

test("explore a scenario, evidence, and model results without an account", async ({ page }) => {
  const unexpected: string[] = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (request.method() !== "GET" || !["/", "/demo.js", "/demo.css", "/snapshot.json", "/opsmind-logo.png", "/icon.png"].includes(pathname)) {
      unexpected.push(pathname);
    }
  });
  await page.goto(replayUrl!);
  await expect(page.getByText(/Recorded synthetic infrastructure/)).toBeVisible();
  const host = page.getByLabel("Simulated host");
  await host.selectOption("worker-01");
  await expect(page.getByRole("heading", { name: "Top processes" })).toBeVisible();
  await page.getByRole("button", { name: "Replay CPU spike" }).click();
  await expect(host).toHaveValue("web-01");
  await expect(page.getByRole("status")).toContainText(/CPU 9\d\.\d%/, { timeout: 10_000 });
  await expect(page.getByRole("heading", { name: "Evidence references" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Declared dependencies" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Model evaluation" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Recorded job status" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry", exact: false })).toHaveCount(0);
  await page.getByRole("button", { name: "Reset view" }).click();
  await expect(page.getByRole("button", { name: "Replay CPU spike" })).toBeVisible();
  expect(unexpected).toEqual([]);
});

test("mobile visitors can use the replay and mutation routes are unavailable", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(replayUrl!);
  await expect(page.getByRole("heading", { name: "CPU history" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  for (const path of ["/api/v1/agents/register", "/api/v1/knowledge/documents", "/api/v1/system/queue/ai/example/replay"]) {
    expect((await request.get(new URL(path, replayUrl).href)).status()).toBe(404);
    expect((await request.post(new URL(path, replayUrl).href)).ok()).toBe(false);
  }
});
