/* Real forms against the disposable workspace, never personal project data. */
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.DEVLOOP_BROWSER_URL;
if (!base || new URL(base).hostname !== '127.0.0.1' || process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA !== '1') {
  throw new Error('Use only the disposable loopback browser harness.');
}
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const projects = await (await page.request.get(`${base}/api/v1/projects`)).json();
    const project = projects.find(p => p.name.startsWith('L'.repeat(87)));
    assert(project);
    const api = `${base}/api/v1/projects/${project.id}/decisions`;
    const before = await (await page.request.get(api)).json();
    await page.goto(`${base}/projects/${project.id}/chats/new`);
    assert(await page.getByLabel('Save as a project decision').isChecked());
    await page.getByLabel('Your first message').fill('Use a third-person 3D garden with a following camera and warm lighting.');
    await page.getByRole('button', {name:'Start chat', exact:true}).click();
    await page.waitForURL(/\/chats\/[0-9a-f-]+$/);
    const chatURL = page.url();
    await page.getByText('Project decision ·', {exact:false}).waitFor();
    let saved = await (await page.request.get(api)).json();
    assert.equal(saved.version, before.version + 1);
    assert(saved.markdown.includes('third-person 3D garden'));
    const toggle = page.getByLabel('Save as a project decision');
    await toggle.focus();
    await page.keyboard.press('Space');
    assert(!(await toggle.isChecked()));
    await page.getByLabel('Add a message').fill('A private planning note, not a direction.');
    await page.getByRole('button', {name:'Save message', exact:true}).click();
    await page.getByText('Saved note ·', {exact:false}).waitFor();
    saved = await (await page.request.get(api)).json();
    assert.equal(saved.version, before.version + 1);
    assert(!saved.document.includes('private planning note'));
    const decisionsURL = `${base}/projects/${project.id}/decisions`;
    await page.goto(decisionsURL);
    const stale = await browser.newPage();
    await stale.goto(decisionsURL);
    await page.getByLabel(/Current decisions/).fill('Third-person 3D garden. Follow the player. Warm light, detailed trees and a visible mower.');
    await page.getByRole('button', {name:'Save decisions', exact:true}).click();
    await page.waitForURL(/saved=1/);
    assert.equal((await (await page.request.get(api)).json()).version, before.version + 2);
    await stale.getByLabel(/Current decisions/).fill('Stale replacement must not win');
    const conflict = stale.waitForResponse(r => r.url() === decisionsURL && r.request().method() === 'POST');
    await stale.getByRole('button', {name:'Save decisions', exact:true}).click();
    assert.equal((await conflict).status(), 409);
    assert.equal(await stale.getByLabel(/Current decisions/).inputValue(), 'Stale replacement must not win');
    await stale.close();
    const markdown = await page.request.get(api + '.md');
    assert.equal(markdown.status(), 200);
    assert((await markdown.text()).includes('Follow the player'));
    assert(markdown.headers()['content-disposition'].includes('DECISIONS.md'));
    for (const width of [320,768,1440]) {
      await page.setViewportSize({width,height:900});
      for (const [name,url] of [['decisions',decisionsURL],['decision-chat',chatURL]]) {
        await page.goto(url);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        assert(await page.locator('.topbar').evaluate(el => el.getBoundingClientRect().height < 100));
        const control = page.getByRole('button', {name:name === 'decisions' ? 'Save decisions' : 'Save message', exact:true});
        await control.focus();
        assert(await control.evaluate(el => getComputedStyle(el).outlineStyle !== 'none'));
        await page.evaluate(() => window.scrollTo(0,0));
        await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/${name}-${width}.png`,fullPage:true,animations:'disabled'});
        if(width === 320) {
          await page.getByRole('button', {name:'Open navigation'}).click();
          await page.keyboard.press('Escape');
          assert.equal(await page.getByRole('button', {name:'Open navigation'}).getAttribute('aria-expanded'), 'false');
        }
      }
    }
    const noJS = await browser.newContext({javaScriptEnabled:false,viewport:{width:320,height:900}});
    const plain = await noJS.newPage();
    await plain.goto(chatURL);
    await plain.getByLabel('Add a message').fill('Keep touch controls accessible on mobile.');
    await plain.getByRole('button', {name:'Save message',exact:true}).click();
    assert((await (await plain.request.get(api)).json()).document.includes('Keep touch controls'));
    await noJS.close();
    assert.deepEqual(errors, []);
    console.log('Conversation decisions, note opt-out, Markdown download, consolidation, stale-save protection, no-JS, keyboard and 320/768/1440px journeys passed.');
  } finally { await browser.close(); }
})().catch(error => {console.error(error);process.exitCode=1;});
