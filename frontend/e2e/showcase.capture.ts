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
          : "left:260px;right:380px;bottom:72px;height:max-content;padding:10px 18px;border:1px solid #334155;border-radius:10px;background:#111827f5;");
      const label = document.createElement("div");
      label.style.cssText = "color:#93c5fd;font-size:16px;letter-spacing:.08em;font-weight:700;text-transform:uppercase";
      label.textContent = "OpsMind  ·  Simulated infrastructure";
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

test("record the current application on the synthetic showcase stack", async ({ browser, baseURL }) => {
  const output = process.env.DEMO_CAPTURE_DIR;
  const credentialsFile = process.env.CREDS_FILE;
  test.skip(!output || !credentialsFile, "Run scripts/record_showcase.sh");
  if (!output || !credentialsFile || !baseURL) throw new Error("Showcase configuration is missing");
  test.setTimeout(290_000);
  const credentials = JSON.parse(readFileSync(credentialsFile, "utf8"));
  const auth = await browser.newContext({ baseURL, viewport });
  const login = await auth.newPage();
  await login.goto("/login");
  await login.getByLabel("Email").fill("admin@opsmind.local");
  await login.getByLabel("Password").fill(credentials.admin_password);
  const loginResponse = login.waitForResponse((r) => r.url().endsWith("/api/v1/auth/login"));
  await login.getByRole("button", { name: "Sign in" }).click();
  const response = await loginResponse;
  expect(response.ok()).toBeTruthy();
  const { access_token } = await response.json();
  const servers = await auth.request.get("/api/v1/servers?limit=50", {
    headers: { Authorization: `Bearer ${access_token}` },
  });
  expect(servers.ok()).toBeTruthy();
  const inventory = await servers.json();
  if (inventory.items.length !== 4 || inventory.total !== 4 || !inventory.items.every((host: { is_simulated: boolean }) => host.is_simulated)) {
    throw new Error("Expected an isolated inventory of four simulated hosts before recording");
  }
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
  const shot = async (name: string) => {
    await page.evaluate(() => document.getElementById("opsmind-recording-caption")?.remove());
    await page.screenshot({ path: join(output, "screenshots", name + ".png"), animations: "disabled" });
    console.log("Captured", name);
  };
  const scene = async (title: string, detail: string, duration: number) => {
    await caption(page, title, detail);
    await page.waitForTimeout(duration);
  };
  const open = async (path: string, title: string) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: title, exact: true }).first()).toBeVisible({ timeout: 15_000 });
  };
  const ask = async (question: string, source: RegExp) => {
    const input = page.getByLabel("Message");
    await input.fill(question);
    const response = page.waitForResponse((r) => r.url().includes("/api/v1/ai/chat") && r.request().method() === "POST");
    await input.press("Enter");
    expect((await response).ok()).toBeTruthy();
    const answer = page.getByTestId("msg-assistant").last();
    await expect(answer).toContainText(source, { timeout: 50_000 });
    await expect(answer.getByRole("status")).toHaveCount(0);
    console.log("Verified chat reply from", source.source);
    return answer;
  };
  try {
    let metricFrames = 0;
    page.on("websocket", (ws) => {
      if (!ws.url().includes("/ws/live")) return;
      ws.on("framereceived", ({ payload }) => {
        if (payload.toString().includes('"metrics.ingested"')) metricFrames++;
      });
    });
    await open("/overview", "Infrastructure overview");
    await expect(page.getByTestId("ws-status")).toContainText("Live");
    await expect(page.getByText("Fleet resource utilization")).toBeVisible();
    await expect.poll(() => metricFrames, { timeout: 20_000 }).toBeGreaterThan(1);
    console.log("Received", metricFrames, "telemetry WebSocket messages");
    await shot("01-overview-dark");
    await caption(page, "OpsMind", "AI-powered infrastructure intelligence", true);
    await page.waitForTimeout(6_000);
    await scene("Infrastructure overview", "Four simulated Linux hosts report through the authenticated telemetry stream.", 11_000);

    await open("/servers", "Servers");
    const host = page.locator('tbody a[href^="/servers/"]', { hasText: "web-01" });
    await expect(host).toBeVisible();
    await shot("02-server-inventory");
    await scene("Server inventory", "Inspect the latest CPU, memory and disk measurements for each enrolled host.", 5_000);
    await host.click();
    await expect(page.getByText("CPU utilization", { exact: true })).toBeVisible();
    await shot("03-server-detail");
    await scene("Host telemetry", "CPU and memory history, disks, network rates and process snapshots.", 7_000);

    await open("/metrics", "Live metrics");
    await expect(page.getByLabel("Server").locator("option", { hasText: "web-01" })).toBeAttached();
    await page.getByLabel("Server").selectOption({ label: "web-01 (simulated)" });
    await page.waitForTimeout(1300);
    await shot("04-live-metrics");
    await scene("Live metrics", "Select a host to examine recorded resource trends while new samples arrive.", 6_000);
    await open("/processes", "Process explorer");
    await expect(page.locator("tbody tr").first()).toBeVisible();
    await shot("05-processes");
    await scene("Process explorer", "Inspect the latest read-only process snapshots.", 5_000);
    await open("/logs", "Log explorer");
    await page.waitForTimeout(1200);
    await shot("06-logs");
    await scene("Log explorer", "Browse recorded simulated application events.", 5_000);

    await open("/incidents", "Incidents");
    const incident = page.locator("tbody tr").filter({ hasText: "web-01" }).filter({ hasText: /cpu/i }).getByRole("link").first();
    await expect(incident).toBeVisible({ timeout: 33_000 });
    await shot("07-incidents");
    await scene("Detected CPU anomaly", "The seeded simulator sent a CPU spike and the analysis worker opened this incident.", 7_000);
    await incident.click();
    await expect(page.getByText("Observed facts", { exact: true })).toBeVisible({ timeout: 30_000 });
    await page.getByText("Observed facts", { exact: true }).scrollIntoViewIfNeeded();
    await shot("08-incident-diagnosis");
    await scene("Incident investigation", "Observed facts are listed separately from rule-generated hypotheses and advisory next steps.", 10_000);

    await open("/assistant", "AI assistant");
    await caption(page, "Conversational AI", "Ollama generates the explanation and uses the preceding turn for the follow-up.");
    await ask("How does backpressure protect a busy queue?", /ollama:qwen/i);
    await ask("Give a one-sentence example involving an image-processing queue.", /ollama:qwen/i);
    const ranked = await ask("Which server has the highest CPU usage?", /\[M1\]/);
    await ranked.getByText(/Sources \(/).click();
    await shot("09-ai-assistant");
    await scene("A cited live observation", "OpsMind answers the CPU ranking from authorized telemetry and shows its source.", 8_000);

    await open("/knowledge", "Knowledge base");
    await page.getByLabel("Search knowledge").fill("CPU saturation");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.getByText(/embedder.*reranker/)).toBeVisible();
    await expect(page.getByText("No matching chunks.")).toHaveCount(0);
    await shot("10-knowledge-base");
    await scene("Knowledge retrieval", "Hybrid retrieval ranks actual indexed runbook passages and displays their source.", 8_000);

    await open("/service-map", "Service map");
    await expect(page.getByText("api-service", { exact: true }).first()).toBeVisible();
    await shot("11-service-map");
    await scene("Service dependencies", "A declared graph maps the synthetic fleet to applications and data services.", 6_000);
    await open("/ml", "ML analytics");
    await expect(page.getByText(/Anomaly detector comparison/).first()).toBeVisible();
    await shot("12-ml-analytics");
    await scene("Model evaluation", "The comparison displays measured results from the synthetic evaluation pipeline.", 7_000);
    await open("/settings", "Settings");
    await page.waitForTimeout(900);
    await shot("13-settings");
    await page.getByRole("tab", { name: "System" }).click();
    await expect(page.getByRole("heading", { name: "Organization job queue" })).toBeVisible();
    await shot("14-job-management");
    await scene("Background processing", "Inspect organization job counts for metrics, document indexing and diagnosis.", 6_000);

    await open("/overview", "Infrastructure overview");
    await page.getByRole("button", { name: "Toggle theme" }).click();
    await shot("15-overview-light");
    await scene("Light theme", "The same infrastructure workspace is also available in light mode.", 5_000);
    await caption(page, "OpsMind", "Explore the source at github.com/avaiyadharm/opsmind", true);
    await page.waitForTimeout(7_000);
    const mobileContext = await browser.newContext({
      baseURL,
      storageState: await recording.storageState(),
      colorScheme: "light",
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
    });
    try {
      const mobile = await mobileContext.newPage();
      await mobile.goto("/overview");
      await expect(mobile.getByRole("heading", { name: "Infrastructure overview" })).toBeVisible();
      await mobile.screenshot({ path: join(output, "screenshots", "16-overview-mobile.png"), animations: "disabled" });
      console.log("Captured 16-overview-mobile");
    } finally {
      await mobileContext.close();
    }
  } finally {
    await recording.close();
  }
  if (!video) throw new Error("Chromium did not record the application");
  await video.saveAs(join(output, "dashboard.webm"));
});
