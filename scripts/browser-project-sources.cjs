/* Synthetic provider journeys; run through test-browser-connections.sh only. */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.DEVLOOP_BROWSER_URL;
assert.equal(new URL(base).hostname, '127.0.0.1');
assert.equal(process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA, '1');
const dir = process.env.DEVLOOP_SCREENSHOTS || '/tmp/devloop-14-screenshots';
(async () => {
  await fs.mkdir(dir, {recursive:true});
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined});
  const page = await browser.newPage({viewport:{width:1440,height:1000}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  try {
    await page.goto(`${base}/projects/new`);
    await page.getByText('Connect your tools first',{exact:true}).waitFor();
    assert.ok(await page.getByRole('button',{name:'Créer le projet',exact:true}).isDisabled());
    await page.screenshot({path:`${dir}/project-needs-connections.png`,fullPage:true});
    await page.goto(`${base}/settings/connect/ssh`);
    const fixture = JSON.parse(await fs.readFile(process.env.DEVLOOP_BROWSER_FIXTURE,'utf8'));
    await page.getByLabel('Server address',{exact:true}).fill('synthetic.example.invalid');
    await page.getByLabel('SSH user',{exact:true}).fill('synthetic');
    await page.getByLabel('Workspace directory',{exact:true}).fill('/srv/synthetic');
    if (await page.getByRole('button',{name:'Create connection key',exact:true}).count()) {
      await page.getByRole('button',{name:'Create connection key',exact:true}).click();
      await page.getByRole('button',{name:'Copy command',exact:true}).waitFor();
    }
    await page.getByLabel('Server fingerprint',{exact:true}).fill(fixture.fingerprint);
    await page.getByRole('button',{name:'Verify SSH connection',exact:true}).click();
    await page.getByText('Key authentication',{exact:true}).waitFor();
    async function loaded() {
      await page.locator('#repository option[value="synthetic/target"]').waitFor({state:'attached'});
      await page.locator('#directory option[value="/srv/synthetic"]').waitFor({state:'attached'});
      await page.waitForFunction(()=>[...document.querySelectorAll('[data-picker]')].every(e=>e.getAttribute('aria-busy')==='false'));
    }
    await page.goto(`${base}/projects/new`); await loaded();
    await page.getByLabel('Nom du projet',{exact:true}).fill(`Picker journey ${Date.now()}`);
    await page.getByLabel('Search repositories',{exact:true}).fill('no-match');
    assert.equal(await page.locator('#repository option').count(),1);
    await page.getByLabel('Search repositories',{exact:true}).fill('TARGET');
    await page.getByLabel('Select a repository',{exact:true}).selectOption('synthetic/target');
    await page.getByLabel('Select a folder',{exact:true}).selectOption('/srv/synthetic/project with spaces');
    await page.getByRole('button',{name:'Browse selected folder',exact:true}).click();
    await page.getByRole('button',{name:'Parent folder',exact:true}).waitFor();
    await page.getByRole('button',{name:'Parent folder',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('[data-source-action="parent"]').hidden);
    await page.getByLabel('Select a folder',{exact:true}).selectOption('/srv/synthetic/project with spaces');
    for (const width of [320,768,1440]) {
      await page.setViewportSize({width,height:1000});
      await page.emulateMedia({reducedMotion:'reduce'});
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
      await page.getByLabel('Search repositories',{exact:true}).focus();
      assert.ok(await page.getByLabel('Search repositories',{exact:true}).evaluate(e=>e.matches(':focus-visible')));
      await page.evaluate(()=>window.scrollTo(0,0));
      await page.screenshot({path:`${dir}/project-picker-${width}.png`,fullPage:true,animations:'disabled'});
    }
    await page.getByLabel('Objectif',{exact:true}).fill('Un jardin jouable');
    await page.getByLabel('Adresse HTTPS de l’application',{exact:true}).fill('https://synthetic.example.invalid');
    await page.getByLabel('Port local du serveur statique',{exact:true}).fill('18998');
    await page.getByRole('button',{name:'Créer le projet',exact:true}).click();
    await page.waitForURL(/\/projects\/[0-9a-f-]{36}$/);
    await page.getByRole('link', {name:'Configurer',exact:true}).click();
    assert.ok((await page.locator('body').innerText()).includes('/srv/synthetic/project with spaces'));
    await page.reload();
    assert.ok((await page.locator('body').innerText()).includes('synthetic/target'));
    await page.goto(`${base}/projects/new`); await loaded();
    await page.getByLabel('Nom du projet',{exact:true}).fill(`New repository journey ${Date.now()}`);
    await page.getByLabel('Select a folder',{exact:true}).selectOption('/srv/synthetic');
    await page.locator('[data-new-repository] summary').click();
    const repository = `browser-project-${Date.now()}`;
    await page.getByLabel('Repository name',{exact:true}).fill(repository);
    await page.getByLabel('Visibility',{exact:true}).selectOption('public');
    await page.getByRole('button',{name:'Create repository',exact:true}).click();
    await page.getByText('Repository created.',{exact:true}).waitFor();
    assert.equal(await page.getByLabel('Select a repository',{exact:true}).inputValue(),`synthetic/${repository}`);
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.screenshot({path:`${dir}/project-created-repository.png`,fullPage:true});
    await page.getByLabel('Objectif',{exact:true}).fill('Un jardin jouable');
    await page.getByLabel('Adresse HTTPS de l’application',{exact:true}).fill('https://synthetic.example.invalid');
    await page.getByLabel('Port local du serveur statique',{exact:true}).fill('18998');
    await page.getByRole('button',{name:'Créer le projet',exact:true}).click();
    await page.waitForURL(/\/projects\/[0-9a-f-]{36}$/);
    // Network failures are visible and retry preserves the typed project name.
    await page.goto(`${base}/projects/new`); await loaded();
    await page.getByLabel('Nom du projet',{exact:true}).fill('Preserved on error');
    await page.route('**/api/v1/project-sources', route=>route.abort());
    await page.getByRole('button',{name:'Refresh repositories',exact:true}).click();
    await page.getByText('Failed to fetch',{exact:true}).waitFor();
    await page.unroute('**/api/v1/project-sources');
    assert.equal(await page.getByLabel('Nom du projet',{exact:true}).inputValue(),'Preserved on error');
    await page.getByRole('button',{name:'Refresh repositories',exact:true}).click(); await loaded();
    // Plain HTML can queue discovery, refresh results and create the project too.
    const plain = await browser.newPage({javaScriptEnabled:false,viewport:{width:320,height:1000}});
    await plain.goto(`${base}/projects/new`);
    await plain.getByLabel('Nom du projet',{exact:true}).fill(`No JS ${Date.now()}`);
    await plain.getByRole('button',{name:'Refresh repositories',exact:true}).click();
    await plain.getByRole('button',{name:'Browse selected folder',exact:true}).click();
    for (let i=0;i<20;i++) {
      await plain.getByRole('button',{name:'Show source results',exact:true}).click();
      if (await plain.locator('#repository option[value="synthetic/target"]').count() && await plain.locator('#directory option[value="/srv/synthetic"]').count()) break;
      await plain.waitForTimeout(500);
    }
    await plain.getByLabel('Select a folder',{exact:true}).selectOption('/srv/synthetic/project with spaces');
    await plain.getByRole('button',{name:'Browse selected folder',exact:true}).click();
    for (let i=0;i<20;i++) {
      await plain.getByRole('button',{name:'Show source results',exact:true}).click();
      if (await plain.getByRole('button',{name:'Parent folder',exact:true}).isVisible()) break;
      await plain.waitForTimeout(500);
    }
    await plain.getByRole('button',{name:'Parent folder',exact:true}).click();
    for (let i=0;i<20;i++) {
      await plain.getByRole('button',{name:'Show source results',exact:true}).click();
      if (await plain.locator('#directory option[value="/srv/synthetic"]').count()) break;
      await plain.waitForTimeout(500);
    }
    await plain.getByLabel('Select a repository',{exact:true}).selectOption('synthetic/target');
    await plain.getByLabel('Select a folder',{exact:true}).selectOption('/srv/synthetic');
    await plain.getByLabel('Objectif',{exact:true}).fill('Un autre jardin');
    await plain.getByLabel('Adresse HTTPS de l’application',{exact:true}).fill('https://synthetic.example.invalid');
    await plain.getByLabel('Port local du serveur statique',{exact:true}).fill('18999');
    await plain.getByRole('button',{name:'Créer le projet',exact:true}).click();
    await plain.getByRole('alert').waitFor();
    assert.equal(await plain.getByLabel('Objectif',{exact:true}).inputValue(),'Un autre jardin');
    await plain.close();
    assert.deepEqual(errors,[]);
    console.log('PASS project sources: mandatory setup, dynamic search, folder navigation, public repository creation, saved targets, network recovery, no-JS form, focus and 320/768/1440 layouts');
  } catch (e) {
    await page.screenshot({path:`${dir}/project-failure.png`,fullPage:true});
    console.error(await page.locator('body').innerText()); throw e;
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exit(1);});
