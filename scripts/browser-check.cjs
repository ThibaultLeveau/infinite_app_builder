/* Real HTML forms and responsive journeys, disposable fixture only. */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base=process.env.DEVLOOP_BROWSER_URL;
assert.equal(base,'http://127.0.0.1:18719');
assert.equal(process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA,'1');
const dir=process.env.DEVLOOP_SCREENSHOTS || '/tmp/devloop-browser';
(async()=>{
  await fs.mkdir(dir,{recursive:true});
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined});
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  try {
    const projects=await(await page.request.get(base+'/api/v1/projects')).json();
    const project=projects.find(p=>p.repository==='synthetic/target');
    assert(project);
    const url=`${base}/projects/${project.id}`;
    await page.goto(url);
    assert.equal(await page.locator('[data-loop-switch] button').count(),1);
    await page.getByRole('button',{name:'Marche',exact:true}).click();
    // The earlier connection journey deliberately disconnected Codex.
    await page.getByRole('alert').waitFor();
    assert.match(await page.getByRole('alert').innerText(),/CODEX/);
    assert.equal(await page.getByRole('button',{name:'Marche',exact:true}).count(),1);
    await page.goto(base+'/settings/connect/codex');
    await page.getByRole('button',{name:'Sign in with ChatGPT',exact:true}).click();
    await page.getByRole('button',{name:'Test a response',exact:true}).waitFor({timeout:45000});
    await page.goto(url);
    await page.getByRole('button',{name:'Marche',exact:true}).click();
    await page.getByRole('button',{name:'Arrêt',exact:true}).waitFor();
    await page.reload();
    await page.getByRole('button',{name:'Arrêt',exact:true}).click();
    await page.getByRole('button',{name:'Marche',exact:true}).waitFor();
    const saved=await(await page.request.get(base+`/api/v1/projects/${project.id}`)).json();
    assert.equal(saved.enabled,false);
    await page.getByRole('link',{name:'Configurer',exact:true}).click();
    await page.getByLabel('Nom du projet',{exact:true}).fill('L'.repeat(100));
    await page.getByLabel('Objectif',{exact:true}).fill('Un jardin en 3D avec une tondeuse. '+ 'D'.repeat(2000));
    await page.getByRole('button',{name:'Enregistrer',exact:true}).click();
    await page.waitForURL(/saved=true/);
    await page.reload();
    assert.equal(await page.getByLabel('Nom du projet',{exact:true}).inputValue(),'L'.repeat(100));
    for(const width of [320,768,1440]) {
      await page.setViewportSize({width,height:900});
      for(const path of [url,url+'/settings',base+'/',base+'/settings',base+'/documentation/usage/']) {
        await page.goto(path);
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`Overflow ${width} ${path}`);
        const duplicates=await page.evaluate(()=>{const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);return ids.filter((id,i)=>ids.indexOf(id)!==i)});
        assert.deepEqual(duplicates,[]);
      }
      await page.goto(url);
      const button=page.getByRole('button',{name:'Marche',exact:true});
      await button.focus();
      assert(await button.evaluate(e=>e.matches(':focus-visible')));
      await page.screenshot({path:`${dir}/goal-${width}.png`,fullPage:true});
      if(width===320) {
        await page.getByRole('button',{name:'Open navigation',exact:true}).click();
        await page.keyboard.press('Escape');
        assert.equal(await page.locator('[data-sidebar-open]').getAttribute('aria-expanded'),'false');
        assert(await page.locator('[data-sidebar-open]').evaluate(e=>e===document.activeElement));
      }
    }
    await page.goto(url);
    await page.route('**/projects/*/progress',route=>route.abort());
    await page.locator('[data-stale]').waitFor();
    await page.unroute('**/projects/*/progress');
    await page.waitForFunction(()=>!document.querySelector('[data-stale]'));
    await page.goto(base+'/documentation/');
    await page.getByRole('button',{name:'Search documentation'}).click();
    await page.getByRole('searchbox').fill('credential');
    await page.locator('#search-results a').first().waitFor();
    await page.keyboard.press('Escape');
    await page.goto(url+'/settings');
    await page.getByLabel('Nom du projet',{exact:true}).fill('Mon jardin');
    await page.getByLabel('Objectif',{exact:true}).fill('Un jeu en 3D où un homme conduit une tondeuse dans son jardin.');
    await page.getByRole('button',{name:'Enregistrer',exact:true}).click();
    for (const width of [320,768,1440]) {
      await page.setViewportSize({width,height:900});
      await page.goto(url);
      await page.screenshot({path:`${dir}/goal-normal-${width}.png`,fullPage:true});
    }
    assert.deepEqual(errors,[]);
    console.log('PASS single-loop browser: unavailable/start/stop/reload, saved objective, one switch, focus, Escape, 320/768/1440, polling recovery and docs search');
  } catch(e) {await page.screenshot({path:dir+'/goal-failure.png',fullPage:true});throw e;}
  finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
