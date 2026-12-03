/* Real workflow journeys; use only the disposable loopback preview described in browser-check.cjs. */
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const base = process.env.DEVLOOP_BROWSER_URL;
if (
  !base ||
  !["127.0.0.1", "localhost"].includes(new URL(base).hostname) ||
  process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA !== "1"
) {
  throw new Error("Use an explicitly authorized disposable loopback preview.");
}
const screenshots = process.env.DEVLOOP_SCREENSHOTS || "/tmp/devloop-browser";
(async () => {
  await fs.mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
  });
  try {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 1000 },
    });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(`${base}/projects/new`);
    await page
      .getByLabel("Project name", { exact: true })
      .fill(`Workflow browser fixture ${Date.now()}`);
    await page.locator('#repository option[value="synthetic/target"]').waitFor({state:'attached'});
    await page.locator('#directory option[value="/srv/synthetic"]').waitFor({state:'attached'});
    await page.getByLabel('Select a repository',{exact:true}).selectOption('synthetic/target');
    await page.getByLabel('Select a folder',{exact:true}).selectOption('/srv/synthetic');
    await page
      .getByRole("button", { name: "Create project", exact: true })
      .click();
    await page.waitForURL(/\/projects\/[0-9a-f-]{36}$/);
    const projectUrl = page.url();
    await page.goto(`${projectUrl}/workflows`);
    await page
      .getByText("Your first loop starts here.", { exact: true })
      .waitFor();
    await page.screenshot({
      path: `${screenshots}/workflow-empty.png`,
      fullPage: true,
    });
    await page
      .getByRole("link", { name: "Create a fixture run", exact: true })
      .click();
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.waitForTimeout(250); // Allow the responsive navigation transition to settle.
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        true,
        `Form overflow at ${width}`,
      );
    }
    await page.getByLabel("Run name").fill("Build a reliable task workflow");
    await page
      .getByRole("button", { name: "Start fixture run", exact: true })
      .click();
    await page.waitForURL(/\/runs\/[0-9a-f-]{36}$/);
    const runUrl = page.url();
    const runId = runUrl.split("/").at(-1);
    const snapshot = async () =>
      await (await context.request.get(`${base}/api/v1/runs/${runId}`)).json();
    await page
      .getByRole("button", { name: "Pause scheduling", exact: true })
      .click();
    await page.waitForURL(runUrl);
    await page.locator("#run-state").filter({ hasText: "Paused" }).waitFor();
    await page.reload();
    assert.equal((await snapshot()).run.state, "paused");
    await page
      .getByRole("button", { name: "Resume scheduling", exact: true })
      .click();
    await page.waitForURL(runUrl);
    await page.waitForFunction(
      () => document.querySelectorAll(".graph-node").length >= 10,
    );
    await page.screenshot({
      path: `${screenshots}/workflow-live.png`,
      fullPage: false,
    });
    await page.getByLabel("Follow activity", { exact: true }).uncheck();
    const node = page.locator(".graph-node").first();
    await node.focus();
    await page.keyboard.press("Enter");
    assert.equal(await node.getAttribute("aria-pressed"), "true");
    await page.keyboard.press("ArrowRight");
    assert.equal(
      await page
        .locator(".graph-node")
        .nth(1)
        .evaluate((e) => e === document.activeElement),
      true,
    );
    await page.getByRole("button", { name: "Fit", exact: true }).click();
    assert.ok(parseInt(await page.locator("#graph-zoom").textContent()) < 100);
    await page.getByRole("button", { name: "Zoom in", exact: true }).click();
    await page.getByRole("button", { name: "100%", exact: true }).click();
    assert.equal(await page.locator("#graph-zoom").textContent(), "100%");
    await context.setOffline(true);
    await page
      .locator("#connection-state")
      .filter({ hasText: "Disconnected" })
      .waitFor({ timeout: 15000 });
    assert.ok(await page.locator(".graph-node").count());
    await context.setOffline(false);
    await page
      .locator("#connection-state")
      .filter({ hasText: "Live" })
      .waitFor({ timeout: 15000 });
    await page
      .locator("#run-state")
      .filter({ hasText: "Succeeded" })
      .waitFor({ timeout: 120000 });
    const done = await snapshot();
    assert.ok(done.nodes.some((n) => n.iteration === 2));
    assert.ok(
      done.nodes.some((n) => n.role === "verify" && n.state === "failed"),
    );
    assert.equal(done.publication.simulated, true);
    await page
      .getByRole("button", { name: "Simulated draft PR · iteration 1" })
      .click();
    await page.getByText("Inspect the real Git diff", { exact: true }).click();
    await page
      .locator("#node-detail pre")
      .filter({ hasText: "write_text" })
      .waitFor();
    const diffSummary = page.getByText("Inspect the real Git diff", {
      exact: true,
    });
    await diffSummary.focus();
    await page.waitForTimeout(1700);
    assert.equal(
      await diffSummary.evaluate((e) => e === document.activeElement),
      true,
      "Polling must preserve evidence keyboard focus",
    );
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.waitForTimeout(250);
      await page.evaluate(() => scrollTo(0, 0));
      assert.ok(
        await page
          .locator(".current-location")
          .evaluate((e) => e.getBoundingClientRect().height < 30),
        "Breadcrumb should remain on one line",
      );
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        true,
        `Graph overflow at ${width}`,
      );
      await page.screenshot({
        path: `${screenshots}/workflow-${width}.png`,
        fullPage: true,
        animations: "disabled",
      });
    }
    await page.setViewportSize({ width: 320, height: 900 });
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page.keyboard.press("Escape");
    assert.equal(
      await page
        .getByRole("button", { name: "Open navigation" })
        .evaluate((e) => e === document.activeElement),
      true,
    );
    await page.emulateMedia({ reducedMotion: "reduce" });
    assert.equal(
      await page
        .locator(".flow-edge")
        .first()
        .evaluate((e) => getComputedStyle(e).animationName),
      "none",
    );
    await page.goto(`${projectUrl}/workflows/new`);
    await page
      .getByRole("button", { name: "Start fixture run", exact: true })
      .click();
    await page.waitForURL(/\/runs\/[0-9a-f-]{36}$/);
    await page.getByRole("button", { name: "Cancel run", exact: true }).click();
    await page
      .locator("#run-state")
      .filter({ hasText: "Cancelled" })
      .waitFor({ timeout: 30000 });
    await page.goto(`${projectUrl}/workflows/new`);
    await page.getByLabel("Verification scenario").selectOption("failure");
    await page.getByLabel("Maximum iterations per task").fill("1");
    await page
      .getByRole("button", { name: "Start fixture run", exact: true })
      .click();
    await page.waitForURL(/\/runs\/[0-9a-f-]{36}$/);
    await page
      .locator("#run-state")
      .filter({ hasText: "Exhausted" })
      .waitFor({ timeout: 60000 });
    await page.goto(`${base}/workflows/capacity`);
    await page.getByLabel("Maximum occupied execution slots").fill("3");
    await page
      .getByRole("button", { name: "Save concurrency limit", exact: true })
      .click();
    await page.waitForURL(/saved=true/);
    await page.reload();
    assert.equal(
      await page.getByLabel("Maximum occupied execution slots").inputValue(),
      "3",
    );
    assert.deepEqual(errors, []);
    console.log(
      "PASS workflow browser: actual fixture, pause/resume/reload, live iterations, offline recovery, keyboard evidence, zoom, cancel, exhaustion, concurrency save, 320/768/1440 layouts and reduced motion.",
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
