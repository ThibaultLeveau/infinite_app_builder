/* Navigation journeys on the disposable synthetic workspace only. */
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.DEVLOOP_BROWSER_URL;
if (!base || new URL(base).hostname !== '127.0.0.1' || process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA !== '1') {
  throw new Error('Use only the disposable loopback browser harness.');
}
(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const projects = await (await page.request.get(`${base}/api/v1/projects`)).json();
    const project = projects.find(p => p.name.startsWith('L'.repeat(87)));
    assert(project);
    const root = `${base}/projects/${project.id}`;
    const stateURL = `${base}/api/v1/projects/${project.id}/development`;
    const before = await (await page.request.get(stateURL)).json();
    const destinations = [
      ['Overview', ''], ['Conversations', '/conversations'], ['Development', '/development'],
      ['Changelog', '/changelog'], ['Decisions', '/decisions'], ['Settings', '/settings'],
    ];
    const navigation = page.getByRole('navigation', {name:'Project navigation', exact:true});
    for (const width of [320, 768, 1440, 2180]) {
      await page.setViewportSize({width, height:1000});
      await page.goto(root);
      for (const [label, path] of destinations) {
        const link = navigation.getByRole('link', {name:label, exact:true});
        await link.focus();
        assert(await link.evaluate(el => el === document.activeElement && getComputedStyle(el).outlineStyle !== 'none'));
        await Promise.all([page.waitForEvent('domcontentloaded'), page.keyboard.press('Enter')]);
        await page.waitForURL(root + path);
        assert.equal(await navigation.locator('[aria-current]').count(), 1, `${label}: current section at ${width}px`);
        assert.equal(await navigation.locator('[aria-current]').innerText(), label);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${label}: overflow at ${width}`);
        assert(await navigation.evaluate(el => [...el.querySelectorAll('a')].every(a => {
          const box = a.getBoundingClientRect();
          return box.height >= 44 && box.left >= 0 && box.right <= innerWidth;
        })), 'All project links remain visible without horizontal scrolling');
      }
      for (const [path, selected] of [['/loop', 'Loop settings'], ['/workflows', 'Fixture runs'], ['/workflows/new', 'Fixture runs']]) {
        await page.goto(root + path);
        assert.equal(await navigation.locator('[aria-current]').innerText(), 'Settings');
        const settings = page.getByRole('navigation', {name:'Project settings', exact:true});
        assert.equal(await settings.locator('[aria-current]').innerText(), selected);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      }
      await page.goto(root + '/conversations');
      const folders = page.getByRole('navigation', {name:'Conversation folders'});
      await folders.getByRole('link', {name:'Product', exact:true}).click();
      await page.waitForURL(/conversations\?folder=/);
      assert.equal(await page.locator('#main .list-row').count(), 1);
      const filtered = page.url();
      await page.reload();
      assert.equal(await page.locator('#main .list-row').count(), 1);
      await page.goto(root + new URL(filtered).search);
      assert.equal(await navigation.locator('[aria-current]').innerText(), 'Conversations');
      assert.equal(await page.locator('#main .list-row').count(), 1, 'Legacy folder URLs retain their filter');
      await page.locator('#main .list-row').first().click();
      assert.equal(await navigation.locator('[aria-current]').innerText(), 'Conversations');
      assert.equal(await navigation.locator('[aria-current]').getAttribute('aria-current'), 'location');
      if (width === 320) {
        await page.getByRole('button', {name:'Open navigation'}).click();
        const sidebar = page.locator('#sidebar');
        assert(await sidebar.evaluate(el => el.contains(document.activeElement)));
        await page.keyboard.press('Shift+Tab');
        assert(await sidebar.evaluate(el => el.contains(document.activeElement)), 'Backward focus is contained');
        for (let i=0; i<30; i++) {
          await page.keyboard.press('Tab');
          assert(await sidebar.evaluate(el => el.contains(document.activeElement)), 'Forward focus is contained');
        }
        await page.keyboard.press('Escape');
        assert(await page.getByRole('button', {name:'Open navigation'}).evaluate(el => el === document.activeElement));
        assert(await sidebar.evaluate(el => el.inert));
      }
    }
    const noJS = await browser.newContext({javaScriptEnabled:false, viewport:{width:320,height:900}});
    const plain = await noJS.newPage();
    await plain.goto(root);
    await plain.getByRole('navigation', {name:'Project navigation'}).getByRole('link', {name:'Conversations',exact:true}).click();
    await plain.waitForURL(root + '/conversations');
    await plain.getByRole('navigation', {name:'Conversation folders'}).getByRole('link', {name:'Product',exact:true}).click();
    assert.equal(await plain.locator('#main .list-row').count(), 1);
    assert(await plain.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await noJS.close();
    assert.deepEqual(await (await page.request.get(stateURL)).json(), before, 'Navigation must never start or modify development');
    // Readable synthetic content for visual review, after boundary-length checks.
    await page.goto(root + '/settings');
    await page.getByLabel('Project name', {exact:true}).fill('Garden studio');
    await page.getByLabel('Description').fill('A playful garden to explore, build and make your own.');
    await page.getByRole('button', {name:'Save project',exact:true}).click();
    await page.waitForURL(/saved=true/);
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({width,height:1000});
      for (const [label,path] of [['overview',''],['conversations','/conversations'],['settings','/settings']]) {
        await page.goto(root + path);
        await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/navigation-${label}-${width}.png`,animations:'disabled'});
      }
      if (width === 320) {
        await page.getByRole('button', {name:'Open navigation'}).click();
        await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/navigation-menu-320.png`,animations:'disabled'});
        await page.keyboard.press('Escape');
      }
    }
    assert.deepEqual(errors, []);
    console.log('PASS navigation: all six sections, settings/fixture children, filtered/reloaded/legacy conversations, nested chat state, 320/768/1440/2180 layouts, focus containment/Escape, no-JS and unchanged development state.');
  } finally { await browser.close(); }
})().catch(error => {console.error(error);process.exitCode=1;});
