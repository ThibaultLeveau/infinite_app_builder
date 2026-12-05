/* Persistent priority journeys against the disposable browser fixture only. */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.DEVLOOP_BROWSER_URL;
assert.equal(base, 'http://127.0.0.1:18719');
assert.equal(process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA, '1');
const dir = process.env.DEVLOOP_SCREENSHOTS || '/tmp/devloop-browser';
(async () => {
  await fs.mkdir(dir, {recursive:true});
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined});
  const page = await browser.newPage({viewport:{width:1440,height:1000}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  try {
    const projects = await (await page.request.get(base+'/api/v1/projects')).json();
    const project = projects.find(p => p.repository === 'synthetic/target');
    const url = `${base}/projects/${project.id}`;
    const input = p => p.getByLabel('Priorité pour la prochaine boucle', {exact:true});
    const button = p => p.getByRole('button', {name:'Enregistrer la priorité', exact:true});
    async function save(p, value) {
      await input(p).fill(value);
      await button(p).click();
      await p.waitForURL(/priority_saved=true/);
      await p.getByText('Priorité enregistrée.', {exact:true}).waitFor();
    }
    await page.goto(url);
    await page.getByText('Aucune priorité en attente.', {exact:true}).waitFor();
    const topic = 'Ajouter une course à deux joueurs\nAvec un classement à la fin.';
    await save(page, topic);
    await page.reload();
    assert.equal(await input(page).inputValue(), topic);
    await page.getByRole('button', {name:'Marche', exact:true}).click();
    await page.getByRole('button', {name:'Arrêt', exact:true}).waitFor();
    await save(page, topic+'\nPrévoir une revanche.');
    assert.equal(await page.getByRole('button', {name:'Arrêt', exact:true}).count(), 1);
    await page.getByRole('button', {name:'Arrêt', exact:true}).click();
    await page.getByRole('button', {name:'Marche', exact:true}).waitFor();

    const other = await browser.newPage();
    await other.goto(url);
    // Polling follows persisted state only while the edit form is pristine.
    await save(other, 'Une autre priorité');
    await page.bringToFront();
    await page.waitForFunction(() => document.querySelector('#priority').value === 'Une autre priorité');
    await input(page).fill('Mon brouillon conservé');
    const version = await page.locator('[data-loop-priority] input[name=version]').inputValue();
    await save(other, 'Priorité enregistrée dans un autre onglet');
    await page.bringToFront();
    await page.waitForFunction(() => document.querySelector('[data-pending-priority]').textContent === 'Priorité enregistrée dans un autre onglet');
    assert.equal(await input(page).inputValue(), 'Mon brouillon conservé');
    assert.equal(await page.locator('[data-loop-priority] input[name=version]').inputValue(), version);
    await button(page).click();
    await page.getByRole('alert').waitFor();
    assert.equal(await input(page).inputValue(), 'Mon brouillon conservé');
    await page.screenshot({path:`${dir}/priority-conflict.png`, fullPage:true});
    await page.goto(url);
    await save(page, '');
    await page.getByText('Aucune priorité en attente.', {exact:true}).waitFor();
    await other.close();

    // Native forms work without JavaScript, and stored markup remains plain text.
    const plain = await browser.newPage({javaScriptEnabled:false, viewport:{width:320,height:900}});
    await plain.goto(url);
    await save(plain, '<script>window.priorityInjected = true</script>\nUne course');
    await plain.reload();
    assert.equal(await plain.locator('script:not([src])').count(), 0);
    assert.match(await input(plain).inputValue(), /<script>/);
    await save(plain, '');
    await plain.close();

    await page.goto(url);
    await save(page, topic);
    for (const width of [320,768,1440]) {
      await page.setViewportSize({width,height:1000});
      await page.goto(url);
      await input(page).focus();
      assert(await input(page).evaluate(e => e.matches(':focus-visible')));
      await page.keyboard.press('Tab');
      assert(await button(page).evaluate(e => e === document.activeElement && e.matches(':focus-visible')));
      assert(await button(page).evaluate(e => e.getBoundingClientRect().height >= 44));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path:`${dir}/priority-${width}.png`, fullPage:true});
      await input(page).fill('é'.repeat(4000));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (width === 320) {
        await page.getByRole('button', {name:'Open navigation',exact:true}).click();
        await page.keyboard.press('Escape');
        assert(await page.locator('[data-sidebar-open]').evaluate(e => e === document.activeElement));
      }
    }
    assert.deepEqual(errors, []);
    console.log('PASS priority: save/replace/clear/reload, enabled project, pristine polling, preserved draft/conflict, no-JS, escaping, keyboard and 320/768/1440 layouts');
  } catch (e) {
    await page.screenshot({path:`${dir}/priority-failure.png`, fullPage:true});
    throw e;
  } finally { await browser.close(); }
})().catch(e => {console.error(e);process.exit(1);});
