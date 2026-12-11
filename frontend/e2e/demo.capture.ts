import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const viewport = { width: 1920, height: 1080 };

async function caption(page: Page, title: string, detail: string, cover = false) {
  await page.evaluate(
    ({ title, detail, cover }) => {
      document.getElementById("opsmind-recording-caption")?.remove();
      const overlay = document.createElement("div");
      overlay.id = "opsmind-recording-caption";
      overlay.style.cssText =
        "position:fixed;z-index:2147483647;pointer-events:none;color:#f8fafc;font-family:system-ui,sans-serif;" +
        (cover
          ? "inset:0;display:flex;flex-direction:column;justify-content:center;padding:10%;background:#111827ed;"
          : "left:250px;right:28px;bottom:24px;padding:15px 23px;border:1px solid #334155;border-radius:10px;background:#111827f5;");
      const label = document.createElement("div");
      label.style.cssText = "color:#93c5fd;font-size:16px;letter-spacing:.08em;font-weight:700;text-transform:uppercase";
      label.textContent = "OpsMind V4  ·  Simulated infrastructure";
      const heading = document.createElement("div");
      heading.style.cssText = cover ? "font-size:72px;font-weight:700;margin:18px 0 10px;" : "font-size:25px;font-weight:650;";
      heading.textContent = title;
      const sub = document.createElement("div");
      sub.style.cssText = cover ? "font-size:30px;color:#cbd5e1;" : "font-size:18px;color:#cbd5e1;";
      sub.textContent = detail;
      overlay.append(label, heading, sub);
      document.body.append(overlay);
    },
    { title, detail, cover },
  );
}

test("record the synthetic infrastructure walkthrough", async ({ browser, baseURL }) => {
  const output = process.env.DEMO_CAPTURE_DIR;
  const credentialsFile = process.env.CREDS_FILE;
  test.skip(!output || !credentialsFile, "Run scripts/record_demo.sh to capture the demonstration");
  if (!output || !credentialsFile || !baseURL) throw new Error("Recording requires an isolated stack");
  test.setTimeout(170_000);

  // Login uses a separate, unrecorded context. Only the authenticated app page is retained.
  const credentials = JSON.parse(readFileSync(credentialsFile, "utf8"));
  const auth = await browser.newContext({ baseURL, viewport });
  const login = await auth.newPage();
  await login.goto("/login");
  await login.getByLabel("Email").fill("admin@opsmind.local");
  await login.getByLabel("Password").fill(credentials.admin_password);
  await login.getByRole("button", { name: "Sign in" }).click();
  await expect(login).toHaveURL(/\/overview/);
  const storageState = await auth.storageState();
  await auth.close();

  const recording = await browser.newContext({
    baseURL,
    viewport,
    storageState,
    colorScheme: "dark",
    recordVideo: { dir: output, size: viewport },
  });
  const page = await recording.newPage();
  const video = page.video();
  try {
    await page.goto("/overview");
    await expect(page.getByTestId("ws-status")).toContainText("Live", { timeout: 15_000 });
    await expect(page.getByText("Fleet resource utilization")).toBeVisible();
    await page.screenshot({ path: join(output, "opsmind-demo-thumbnail.png") });
    await caption(page, "OpsMind", "Monitor infrastructure. Detect anomalies. Investigate incidents with evidence.", true);
    await page.waitForTimeout(5_500);
    await caption(page, "Infrastructure overview", "Four simulated Linux hosts update the dashboard through an authenticated WebSocket.");
    await page.waitForTimeout(9_000);

    await page.goto("/servers");
    await page.locator('tbody a[href^="/servers/"]', { hasText: "web-01" }).click();
    await expect(page.getByRole("heading", { name: "web-01" })).toBeVisible();
    await expect(page.getByText("CPU utilization", { exact: true })).toBeVisible();
    await caption(page, "Server telemetry", "CPU, memory, disk and network histories share the same stream as process snapshots.");
    await page.waitForTimeout(5_000);
    await page.getByText("Top processes", { exact: true }).scrollIntoViewIfNeeded();
    await caption(page, "Process monitoring", "Concurrent collectors and a bounded offline buffer keep host data flowing through brief outages.");
    await page.waitForTimeout(5_000);

    await page.goto("/incidents");
    await caption(page, "Synthetic CPU spike", "The simulator sends a CPU spike on web-01. The analysis worker creates an incident from those samples.");
    const incident = page.locator("tbody tr").filter({ hasText: "web-01" }).filter({ hasText: /CPU/i }).getByRole("link").first();
    await expect(incident).toBeVisible({ timeout: 28_000 });
    await page.waitForTimeout(7_000);
    await incident.click();
    await expect(page.getByRole("heading", { name: "AI diagnosis" })).toBeVisible();
    await expect(page.getByText("Observed facts", { exact: true })).toBeVisible({ timeout: 20_000 });
    await caption(
      page,
      "Evidence-backed diagnosis",
      "Deterministic rules assemble observations and cited hypotheses. An operator reviews each recommendation.",
    );
    await page.waitForTimeout(8_000);
    await page.getByText("Potential root causes (hypotheses)", { exact: true }).scrollIntoViewIfNeeded();
    await caption(page, "Observations and hypotheses", "Metrics, processes and runbooks supply evidence. Qualitative confidence is advisory.");
    await page.waitForTimeout(6_000);

    await page.goto("/assistant");
    await page.getByLabel("Message").fill("What documentation is relevant to high CPU utilization?");
    await page.getByRole("button", { name: "Send" }).click();
    const answer = page.getByTestId("msg-assistant").last();
    await expect(answer).toContainText(/Sources|Documentation/, { timeout: 20_000 });
    await caption(page, "Hybrid retrieval", "This run uses BM25 and hashing vectors. The assistant returns source references alongside its response.");
    await page.waitForTimeout(9_000);

    await page.goto("/service-map");
    await expect(page.getByRole("heading", { name: "Service map" })).toBeVisible();
    await caption(page, "Declared service dependencies", "The map shows which services depend on a host or component affected by an incident.");
    await page.waitForTimeout(5_000);
    await page.goto("/ml");
    await expect(page.getByText("Anomaly detector comparison", { exact: false }).first()).toBeVisible();
    await caption(page, "Measured model analytics", "Training and evaluation are reproducible. Saved detector checkpoints restore bounded per-host state.");
    await page.waitForTimeout(5_000);
    await page.goto("/settings");
    await page.getByRole("tab", { name: "System" }).click();
    await expect(page.getByRole("heading", { name: "Organization job queue" })).toBeVisible();
    await caption(page, "Durable processing", "Transactional outboxes retain job intent. Admins inspect the queue and can retry failed AI jobs.");
    await page.waitForTimeout(6_000);

    await page.goto("/overview");
    await expect(page.getByRole("heading", { name: "Infrastructure overview" })).toBeVisible();
    await caption(page, "OpsMind V4", "Full-stack AIOps engineering platform  ·  github.com/avaiyadharm/opsmind", true);
    await page.waitForTimeout(6_000);
    await page.evaluate(() => document.getElementById("opsmind-recording-caption")?.remove());
    await page.waitForTimeout(2_000);
  } finally {
    await recording.close();
  }
  if (!video) throw new Error("Chromium did not record the app");
  await video.saveAs(join(output, "dashboard.webm"));
});
