/* Invoked by test-browser-connections.sh against its disposable synthetic workspace. */
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const base = process.env.DEVLOOP_BROWSER_URL;
if (!base || !["127.0.0.1", "localhost"].includes(new URL(base).hostname) ||
    process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA !== "1") {
  throw new Error("Use only the disposable loopback browser harness.");
}
const screenshots = process.env.DEVLOOP_SCREENSHOTS || "/tmp/devloop-browser";
(async () => {
  await fs.mkdir(screenshots, {recursive: true});
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const projects = await (await page.request.get(`${base}/api/v1/projects`)).json();
    const project = projects.find(item => item.name.startsWith("L".repeat(87)));
    assert.ok(project, "Create synthetic workspace through browser-check.cjs first");
    const loop = `${base}/projects/${project.id}/loop`;
    const api = `${base}/api/v1/projects/${project.id}/loop`;
    const catalogUrl = `${base}/workflow-templates?project_id=${project.id}`;
    const templates = await (await page.request.get(`${base}/api/v1/workflow-templates`)).json();
    const original = await (await page.request.get(api)).json();
    for (const template of templates) {
      await page.goto(catalogUrl);
      await page.locator(`#${template.id}`).getByRole("link", {name: /^Configure/}).click();
      assert.equal(await page.getByLabel("Template", {exact: true}).inputValue(), template.id);
      assert.equal(await page.getByLabel("Loop instruction").inputValue(), original.instruction);
      assert.equal(await page.getByLabel("Interval in minutes").inputValue(), "45");
      await page.getByLabel("Application objective").fill(`Synthetic objective for ${template.name}`);
      await page.getByRole("button", {name: "Save loop settings"}).click();
      await page.waitForURL(/saved=true/);
      await page.reload();
      assert.equal(await page.getByLabel("Template", {exact: true}).inputValue(), template.id);
      const saved = await (await page.request.get(api)).json();
      assert.equal(saved.template_id, template.id);
      assert.equal(saved.objective, `Synthetic objective for ${template.name}`);
      assert.equal(saved.execution_enabled, false);
    }
    await page.goto(loop + "?template=continuous_improvement");
    await page.getByLabel("Application objective").fill("   ");
    await page.getByRole("button", {name: "Save loop settings"}).click();
    await page.getByRole("alert").filter({hasText: "application objective is required"}).waitFor();
    assert.equal(await page.getByLabel("Template", {exact: true}).inputValue(), "continuous_improvement");
    await page.getByLabel("Application objective").fill("Make synthetic daily tasks easier to finish.");
    await page.getByRole("button", {name: "Save loop settings"}).click();
    await page.waitForURL(/saved=true/);
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({width, height: 1000});
      for (const [label, url] of [["catalog", catalogUrl], ["loop", loop]]) {
        await page.goto(url);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${label} overflows at ${width}`);
        assert.ok(await page.locator(".topbar").evaluate(el => el.getBoundingClientRect().height < 100), `${label} breadcrumb wraps at ${width}`);
        await page.screenshot({path: `${screenshots}/templates-${label}-${width}.png`, fullPage: true});
      }
      const preview = page.locator('[data-template-preview="continuous_improvement"]');
      const summary = preview.locator("summary");
      await summary.focus();
      await page.keyboard.press("Enter");
      assert.equal(await preview.locator("details").getAttribute("open"), "");
      assert.equal(await preview.locator(".template-stages li").count(), 12);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path: `${screenshots}/templates-steps-${width}.png`, fullPage: true});
      if (width === 320) {
        await page.getByRole("button", {name: "Open navigation"}).click();
        await page.keyboard.press("Escape");
        assert.equal(await page.getByRole("button", {name: "Open navigation"}).getAttribute("aria-expanded"), "false");
      }
    }
    const noJS = await browser.newContext({javaScriptEnabled: false, viewport: {width: 320, height: 1000}});
    const plain = await noJS.newPage();
    await plain.goto(loop + "?template=bug_repair");
    await plain.getByLabel("Application objective").fill("Synthetic repair without JavaScript");
    await plain.getByRole("button", {name: "Save loop settings"}).click();
    await plain.waitForURL(/saved=true/);
    assert.equal(await plain.getByLabel("Template", {exact: true}).inputValue(), "bug_repair");
    assert.ok(await plain.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await noJS.close();
    assert.deepEqual(errors, []);
    console.log("Five template saves/reloads, validation, keyboard and 320/768/1440px journeys passed, including no-JS save.");
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
