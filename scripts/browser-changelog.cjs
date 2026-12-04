/* Real server-rendered journeys using only the disposable synthetic workspace. */
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.DEVLOOP_BROWSER_URL;
if (!base || new URL(base).hostname !== '127.0.0.1' || process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA !== '1') {
  throw new Error('Use only the disposable loopback browser harness.');
}
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage();
    const projects = await (await page.request.get(`${base}/api/v1/projects`)).json();
    const project = projects.find(p => p.name.startsWith('L'.repeat(87)));
    assert(project);
    const root = `${base}/projects/${project.id}`;
    const fixture = spawnSync('uv', ['run', '--locked', 'python', 'tests/fixtures/changelog-browser.py', project.id],
      {encoding:'utf8', timeout:15000});
    assert.equal(fixture.status, 0, fixture.stderr);
    const before = await (await page.request.get(`${base}/api/v1/projects/${project.id}/development`)).json();
    assert.equal(before.loop.state, 'stopped');
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({width,height:1000});
      await page.goto(root);
      assert.equal(await page.locator('.changelog-list article').count(), 3);
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      const link = page.getByRole('link', {name:'View changelog', exact:true});
      await link.focus();
      assert(await link.evaluate(el => el === document.activeElement));
      await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/project-updates-${width}.png`,animations:'disabled'});
      await page.keyboard.press('Enter');
      await page.waitForURL(root + '/changelog');
      assert.equal(await page.locator('.changelog-list article').count(), 20);
      const open = page.getByRole('link', {name:/Open application/}).first();
      assert.equal(await open.getAttribute('href'), 'https://synthetic.example.invalid');
      await open.focus();
      assert(await open.evaluate(el => el === document.activeElement && el.getBoundingClientRect().height >= 44));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/changelog-${width}.png`,animations:'disabled'});
      const older = page.getByRole('link', {name:'Older updates', exact:true});
      await older.focus();
      await page.keyboard.press('Enter');
      await page.waitForURL(/before=/);
      assert.equal(await page.locator('.changelog-list article').count(), 4);
      await page.reload();
      assert.equal(await page.locator('.changelog-list article').count(), 4);
      await page.getByRole('link', {name:'Latest updates', exact:true}).click();
      await page.waitForURL(root + '/changelog');
      if(width === 320) {
        await page.getByRole('button', {name:'Open navigation'}).click();
        await page.keyboard.press('Escape');
        assert.equal(await page.getByRole('button', {name:'Open navigation'}).getAttribute('aria-expanded'), 'false');
      }
    }
    const empty = projects.find(p => p.id !== project.id);
    assert(empty);
    await page.goto(`${base}/projects/${empty.id}/changelog`);
    await page.getByText('No delivered updates yet.', {exact:true}).waitFor();
    assert.equal(await page.locator('.changelog-list article').count(), 0);
    const noJS = await browser.newContext({javaScriptEnabled:false, viewport:{width:320,height:900}});
    const plain = await noJS.newPage();
    await plain.goto(root + '/changelog');
    await plain.getByRole('link', {name:'Older updates', exact:true}).click();
    await plain.waitForURL(/before=/);
    assert.equal(await plain.locator('.changelog-list article').count(), 4);
    assert(await plain.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await noJS.close();
    const after = await (await page.request.get(`${base}/api/v1/projects/${project.id}/development`)).json();
    assert.deepEqual(after, before, 'Reading history must not change workflow state or start work');
    console.log('Changelog overview, pagination/reload, empty state, unchanged loop, keyboard, 320/768/1440 layouts and no-JS history passed.');
  } finally { await browser.close(); }
})().catch(error => {console.error(error);process.exitCode=1;});
