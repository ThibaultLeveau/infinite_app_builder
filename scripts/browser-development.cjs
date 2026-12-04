/* Disposable PostgreSQL + synthetic providers; no worker starts provider development. */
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
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    // Earlier connection journeys intentionally disconnected Codex; verify it again.
    await page.goto(`${base}/settings/connect/codex`);
    await page.getByRole('button', {name:'Sign in with ChatGPT', exact:true}).click();
    await page.getByRole('button', {name:'Test a response', exact:true}).waitFor();
    await page.getByRole('button', {name:'Test a response', exact:true}).click();
    await page.getByText('A real model response was verified.', {exact:true}).waitFor();
    const projects = await (await page.request.get(`${base}/api/v1/projects`)).json();
    const project = projects.find(p => p.name.startsWith('L'.repeat(87)));
    assert(project);
    const connections = await (await page.request.get(`${base}/api/v1/connections`)).json();
    const ssh = connections.connections.find(c => c.kind === 'ssh');
    const url = `${base}/projects/${project.id}/development`;
    await page.goto(url);
    assert.equal(await page.getByLabel('Reasoning effort', {exact:true}).inputValue(), 'xhigh');
    assert.equal(await page.getByLabel('Maximum reported tokens per cycle').count(), 0);
    const timeout = page.getByLabel('Codex response timeout (minutes, optional)', {exact:true});
    assert.equal(await timeout.inputValue(), '');
    await page.getByLabel('Application folder on the SSH server').fill(ssh.config.base_path + '/browser-game');
    await page.getByLabel('Local application port').fill('18997');
    const parallel = page.getByLabel('Simultaneous developers');
    assert.equal(await parallel.getAttribute('max'), '3');
    await parallel.fill('4');
    assert.equal(await parallel.evaluate(el => el.checkValidity()), false);
    await parallel.fill('3');
    await page.getByLabel('Seconds between completed cycles').fill('0');
    await page.getByLabel('Public HTTPS address').fill('https://synthetic.example.invalid');
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({width,height:1000});
      const effort = page.getByLabel('Reasoning effort', {exact:true});
      await effort.focus();
      assert(await effort.evaluate(el => el === document.activeElement));
      await page.keyboard.press('ArrowUp');
      await page.keyboard.press('ArrowDown');
      assert.equal(await effort.inputValue(), 'xhigh');
      await timeout.focus();
      assert(await timeout.evaluate(el => el === document.activeElement));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/development-settings-${width}.png`,fullPage:true,animations:'disabled'});
    }
    const saved = page.waitForResponse(r => r.url() === url && r.request().method() === 'POST');
    await page.getByRole('button', {name:'Save deployment settings'}).click();
    assert.equal((await saved).status(), 303, await page.locator('body').innerText());
    await page.waitForURL(/saved=1/);
    assert.equal(await timeout.inputValue(), '');
    await timeout.fill('45');
    await page.getByRole('button', {name:'Save deployment settings'}).click();
    await page.waitForURL(/saved=1/);
    await page.reload();
    assert.equal(await timeout.inputValue(), '45');
    // Bypass browser validation once to verify server errors preserve the input.
    await timeout.fill('0');
    await page.locator('form').filter({has:timeout}).evaluate(el => el.noValidate = true);
    const invalid = page.waitForResponse(r => r.url() === url && r.request().method() === 'POST');
    await page.getByRole('button', {name:'Save deployment settings'}).click();
    assert.equal((await invalid).status(), 422);
    assert.equal(await timeout.inputValue(), '0');
    await timeout.fill('');
    await page.getByRole('button', {name:'Save deployment settings'}).click();
    await page.waitForURL(/saved=1/);
    await page.reload();
    assert.equal(await timeout.inputValue(), '');
    await page.getByRole('button', {name:'Start workflow', exact:true}).click();
    await page.getByRole('button', {name:'Pause workflow', exact:true}).waitFor();
    let response = await (await page.request.get(`${base}/api/v1/projects/${project.id}/development`)).json();
    assert.equal(response.loop.state, 'running');
    assert.equal(response.loop.config.parallel_developers, 3);
    assert.equal(response.loop.config.reasoning_effort, 'xhigh');
    assert.equal(response.loop.config.max_tokens, null);
    assert.equal(response.loop.config.codex_timeout_minutes, null);
    assert((await page.locator('body').innerText()).includes('Codex timeout: Disabled'));
    assert.equal(response.loop.config.cycle_delay_seconds, 0);
    assert.equal(response.cycles.length, 0, 'HTTP must not schedule provider work');
    const fixture = spawnSync('uv', ['run', '--locked', 'python', 'tests/fixtures/development-browser.py', project.id],
      {encoding:'utf8', timeout:15000});
    assert.equal(fixture.status, 0, fixture.stderr);
    await page.getByText('Synthetic completed improvement', {exact:true}).waitFor();
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({width,height:1000});
      await page.goto(url);
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      assert(await page.locator('.topbar').evaluate(el => el.getBoundingClientRect().height < 100));
      await page.locator('#workflow-node-verify').click();
      const evidence = page.getByText('Verification evidence', {exact:true});
      await evidence.focus();
      await page.keyboard.press('Enter');
      await page.getByText('Synthetic browser-only evidence.', {exact:true}).waitFor();
      await page.evaluate(() => window.scrollTo(0,0));
      await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/development-${width}.png`,fullPage:true,animations:'disabled'});
      if(width === 320) {
        await page.getByRole('button', {name:'Open navigation'}).click();
        await page.keyboard.press('Escape');
        assert.equal(await page.getByRole('button', {name:'Open navigation'}).getAttribute('aria-expanded'), 'false');
      }
    }
    await page.getByRole('button', {name:'Pause workflow', exact:true}).click();
    await page.getByRole('button', {name:'Resume workflow', exact:true}).click();
    await page.getByRole('button', {name:'Stop workflow', exact:true}).click();
    await page.getByRole('button', {name:'Start workflow', exact:true}).waitFor();
    response = await (await page.request.get(`${base}/api/v1/projects/${project.id}/development`)).json();
    assert.equal(response.loop.state, 'stopped');
    assert.equal(response.cycles[0].tokens, 1234);
    const noJS = await browser.newContext({javaScriptEnabled:false, viewport:{width:320,height:900}});
    const plain = await noJS.newPage();
    await plain.goto(url);
    await plain.getByLabel('Codex response timeout (minutes, optional)', {exact:true}).fill('30');
    await plain.getByLabel('Maximum model calls per cycle').fill('21');
    await plain.getByLabel('Reasoning effort', {exact:true}).selectOption('high');
    await plain.getByRole('button', {name:'Save deployment settings'}).click();
    await plain.waitForURL(/saved=1/);
    assert.equal(await plain.getByLabel('Maximum model calls per cycle').inputValue(), '21');
    assert.equal(await plain.getByLabel('Reasoning effort', {exact:true}).inputValue(), 'high');
    assert.equal(await plain.getByLabel('Codex response timeout (minutes, optional)', {exact:true}).inputValue(), '30');
    await plain.getByLabel('Codex response timeout (minutes, optional)', {exact:true}).fill('');
    await plain.getByRole('button', {name:'Save deployment settings'}).click();
    await plain.waitForURL(/saved=1/);
    await plain.reload();
    assert.equal(await plain.getByLabel('Codex response timeout (minutes, optional)', {exact:true}).inputValue(), '');
    await noJS.close();
    await page.goto(url);
    await page.getByRole('button', {name:'Start workflow', exact:true}).click();
    const exhausted = spawnSync('uv', ['run', '--locked', 'python', 'tests/fixtures/development-browser.py', project.id, 'exhausted'],
      {encoding:'utf8', timeout:15000});
    assert.equal(exhausted.status, 0, exhausted.stderr);
    for (const width of [1440, 768, 320]) {
      await page.setViewportSize({width,height:1000});
      await page.goto(url);
      const retry = page.getByRole('button', {name:'Continue saved candidate', exact:true});
      await retry.focus();
      assert(await retry.evaluate(el => el === document.activeElement && el.getBoundingClientRect().height >= 44));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/continue-candidate-${width}.png`,fullPage:true,animations:'disabled'});
    }
    await page.keyboard.press('Enter');
    await page.getByRole('button', {name:'Pause workflow', exact:true}).waitFor();
    response = await (await page.request.get(`${base}/api/v1/projects/${project.id}/development`)).json();
    assert.equal(response.loop.state, 'running');
    assert.equal(response.cycles.length, 2, 'The HTTP action records intent; only the worker starts the new cycle');
    assert.equal(response.cycles[0].context.continuation_requested, true);
    assert.equal(response.cycles[0].tokens, 1234);
    await page.getByRole('button', {name:'Stop workflow', exact:true}).click();
    await page.getByRole('button', {name:'Start workflow', exact:true}).click();
    const budget = spawnSync('uv', ['run', '--locked', 'python', 'tests/fixtures/development-browser.py', project.id, 'budget-empty'],
      {encoding:'utf8', timeout:15000});
    assert.equal(budget.status, 0, budget.stderr);
    for (const width of [1440, 768, 320]) {
      await page.setViewportSize({width,height:1000});
      await page.goto(url);
      assert.equal(await page.getByRole('button', {name:'Reconcile interrupted stage', exact:true}).count(), 0);
      assert.equal(await page.getByRole('button', {name:'Continue saved candidate', exact:true}).count(), 0);
      const progress = await page.locator('#loop-status-heading').locator('..').locator('..').innerText();
      assert(progress.includes('Stop and start a fresh cycle.'));
      assert(!progress.includes('Operator decisions changed.'));
      await page.getByText('Cycle details & usage', {exact:true}).click();
      assert((await page.locator('body').innerText()).includes('10,000,015 reported tokens (no limit)'));
      const stop = page.getByRole('button', {name:'Stop workflow', exact:true});
      await stop.focus();
      assert(await stop.evaluate(el => el === document.activeElement));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/budget-exhausted-${width}.png`,fullPage:true,animations:'disabled'});
    }
    const removeLimits = page.getByRole('button', {name:'Remove cycle limits', exact:true});
    await removeLimits.focus();
    await page.keyboard.press('Enter');
    await page.getByRole('button', {name:'Reconcile interrupted stage', exact:true}).waitFor();
    response = await (await page.request.get(`${base}/api/v1/projects/${project.id}/development`)).json();
    assert.equal(response.loop.state, 'attention', 'Removing limits must not silently restart');
    assert.equal(response.loop.config.unlimited, true);
    assert.equal(response.cycles[0].deadline, null);
    assert.equal(response.cycles[0].model_call_limit, 0);
    assert.equal(response.cycles[0].attempt_limit, 0);
    assert.equal(response.cycles[0].tokens, 10000015);
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({width,height:1000});
      await page.goto(url);
      const reconcile = page.getByRole('button', {name:'Reconcile interrupted stage', exact:true});
      await reconcile.focus();
      assert(await reconcile.evaluate(el => el === document.activeElement));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path:`${process.env.DEVLOOP_SCREENSHOTS}/unlimited-cycle-${width}.png`,fullPage:true,animations:'disabled'});
    }
    await page.keyboard.press('Enter');
    await page.getByRole('button', {name:'Pause workflow', exact:true}).waitFor();
    response = await (await page.request.get(`${base}/api/v1/projects/${project.id}/development`)).json();
    assert.equal(response.cycles[0].state, 'running');
    assert.equal(response.cycles[0].tokens, 10000015);
    await page.getByRole('button', {name:'Stop workflow', exact:true}).click();
    await page.getByRole('button', {name:'Start workflow', exact:true}).waitFor();
    const unlimited = page.getByLabel('No time or usage limits for this project');
    assert(await unlimited.isChecked());
    assert.deepEqual(errors, []);
    console.log('Development configuration, start/pause/resume/stop, retained candidate continuation, durable evidence, keyboard and 320/768/1440px journeys passed, including no-JS save.');
  } finally { await browser.close(); }
})().catch(error => {console.error(error);process.exitCode=1;});
