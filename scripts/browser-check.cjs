/* Run against a disposable loopback preview only:
 * DEVLOOP_BROWSER_URL=http://127.0.0.1:8013 DEVLOOP_BROWSER_ALLOW_TEST_DATA=1 \
 * PLAYWRIGHT_MODULE=/path/to/node_modules/playwright node scripts/browser-check.cjs
 * Optional: DEVLOOP_SCREENSHOTS=/tmp/devloop-browser, CHROMIUM_EXECUTABLE=/path/to/chrome.
 */
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const base = process.env.DEVLOOP_BROWSER_URL;
if (
  !base ||
  !["127.0.0.1", "localhost"].includes(new URL(base).hostname) ||
  process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA !== "1"
) {
  throw new Error(
    "Use an explicitly authorized disposable loopback preview; this journey creates synthetic records.",
  );
}
const screenshots = process.env.DEVLOOP_SCREENSHOTS || "/tmp/devloop-browser";
(async () => {
  await fs.mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
  });
  try {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 1000 },
    });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(base);
    await page.screenshot({
      path: `${screenshots}/workspace.png`,
      fullPage: true,
    });
    await page.goto(`${base}/projects/new`);
    await page
      .getByLabel("Project name", { exact: true })
      .fill(`Fixture workspace ${Date.now()}`);
    await page
      .getByLabel("Description")
      .fill(
        "A small, thoughtful space to explore the next version of our product.",
      );
    await page
      .getByLabel("GitHub repository")
      .fill("example/workspace-fixture");
    await page
      .getByRole("button", { name: "Create project", exact: true })
      .click();
    await page.waitForURL(/\/projects\/[0-9a-f-]{36}$/);
    const projectUrl = page.url();
    await page.getByRole("link", { name: "New folder", exact: true }).click();
    await page.getByLabel("Folder name").fill("Product");
    await page.getByRole("button", { name: "Create folder" }).click();
    await page.waitForURL(/\?folder=/);
    await page.getByRole("link", { name: "New chat", exact: true }).click();
    await page
      .getByLabel("Your first message")
      .fill(
        "Let’s plan the first iteration. Keep the scope small, with a clear outcome.",
      );
    await page.getByRole("button", { name: "Start chat" }).click();
    await page.waitForURL(/\/chats\/[0-9a-f-]{36}$/);
    const chatUrl = page.url();
    await page
      .getByLabel("Add a message")
      .fill("Start with a simple project page and one useful conversation.");
    await page.getByRole("button", { name: "Save message" }).click();
    await page.waitForLoadState("networkidle");
    await page.reload();
    assert.equal(await page.locator(".message.user").count(), 2);
    await page.screenshot({ path: `${screenshots}/chat.png`, fullPage: true });
    await page
      .getByRole("link", { name: "Conversation settings", exact: true })
      .click();
    await page
      .getByLabel("Title", { exact: true })
      .fill("Plan the first iteration");
    await page.getByRole("button", { name: "Save conversation" }).click();
    await page.waitForURL(chatUrl);
    await page.goto(`${projectUrl}/loop`);
    await page
      .getByLabel("Loop instruction")
      .fill("Make one small, tested improvement per iteration.");
    await page.getByLabel("Preferred cadence").selectOption("interval");
    await page.getByLabel("Interval in minutes").fill("45");
    await page.getByLabel("Maximum iterations per run").fill("4");
    await page.getByRole("button", { name: "Save loop settings" }).click();
    await page.waitForURL(/saved=true/);
    await page.reload();
    assert.equal(
      await page.getByLabel("Interval in minutes").inputValue(),
      "45",
    );
    await page.screenshot({ path: `${screenshots}/loop.png`, fullPage: true });
    await page.goto(`${base}/settings`);
    await page.locator("#github summary").click();
    await page.getByLabel("Default owner or organization").fill("example");
    await page.locator("#github-credential").fill("GITHUB_FIXTURE_TOKEN");
    await page.getByRole("button", { name: "Save GitHub profile" }).click();
    await page.waitForURL(/saved=true#github/);
    await page.locator("#codex summary").click();
    await page.getByLabel("Model", { exact: true }).fill("fixture-model");
    await page.getByLabel("Reasoning effort").selectOption("high");
    await page.getByRole("button", { name: "Save Codex profile" }).click();
    await page.waitForURL(/saved=true#codex/);
    await page.locator("#ssh summary").click();
    await page
      .getByLabel("Host", { exact: true })
      .fill("fixture.example.invalid");
    await page.getByLabel("SSH user").fill("fixture");
    await page.getByLabel("Workspace directory").fill("/srv/fixtures");
    await page.getByRole("button", { name: "Save SSH profile" }).click();
    await page.waitForURL(/saved=true#ssh/);
    await page.locator("#ssh summary").click();
    await page.screenshot({
      path: `${screenshots}/settings.png`,
      fullPage: true,
    });
    // Server validation preserves non-secret input when a duplicate is submitted.
    await page.goto(`${projectUrl}/folders/new`);
    await page.getByLabel("Folder name").fill("Product");
    await page.getByRole("button", { name: "Create folder" }).click();
    await page.getByRole("alert").waitFor();
    assert.equal(await page.getByLabel("Folder name").inputValue(), "Product");
    // Boundary-length user text must not break narrow layouts.
    await page.goto(`${projectUrl}/settings`);
    await page
      .getByLabel("Project name", { exact: true })
      .fill("L".repeat(87) + Date.now());
    await page.getByLabel("Description").fill("D".repeat(2000));
    await page
      .getByRole("button", { name: "Save project", exact: true })
      .click();
    await page.waitForURL(/saved=true/);
    await page.goto(`${projectUrl}/folders/new`);
    await page.getByLabel("Folder name").fill("F".repeat(100));
    await page.getByRole("button", { name: "Create folder" }).click();
    await page.waitForURL(/\?folder=/);
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      for (const path of [
        projectUrl,
        chatUrl,
        `${projectUrl}/loop`,
        `${base}/settings`,
        `${base}/documentation/usage/`,
      ]) {
        await page.goto(path);
        assert.equal(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
          true,
          `Overflow: ${width}px ${path}`,
        );
        const duplicateIds = await page.evaluate(() => {
          const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
          return ids.filter((id, i) => ids.indexOf(id) !== i);
        });
        assert.deepEqual(duplicateIds, [], `Duplicate IDs on ${path}`);
      }
      if (width === 320) {
        await page.goto(chatUrl);
        await page.getByRole("button", { name: "Open navigation" }).click();
        assert.equal(
          await page
            .locator("[data-sidebar-open]")
            .getAttribute("aria-expanded"),
          "true",
        );
        await page.keyboard.press("Escape");
        assert.equal(
          await page
            .locator("[data-sidebar-open]")
            .getAttribute("aria-expanded"),
          "false",
        );
        assert.equal(
          await page
            .getByRole("button", { name: "Open navigation" })
            .evaluate((el) => el === document.activeElement),
          true,
        );
        await page.screenshot({
          path: `${screenshots}/mobile-chat.png`,
          fullPage: true,
        });
      }
    }
    await page.goto(`${base}/documentation/`);
    await page.getByRole("button", { name: "Search documentation" }).click();
    await page.getByRole("searchbox").fill("credential");
    await page.locator("#search-results a").first().waitFor();
    assert.ok(await page.locator("#search-results a").count());
    await page.keyboard.press("Escape");
    await page.goto(`${base}/documentation/usage/`);
    await page.screenshot({
      path: `${screenshots}/documentation.png`,
      fullPage: false,
    });
    assert.deepEqual(errors, []);
    console.log(
      "PASS browser: create project/folder/chat; append/reload/rename; save 3 profiles and loop; validation; 320/768/1440 layouts; keyboard navigation; documentation search.",
    );
    console.log(`Screenshots: ${screenshots}`);
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
