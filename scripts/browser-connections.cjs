/* Synthetic provider E2E; run with tests/fixtures/connection-browser.py on its disposable DB. */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.DEVLOOP_BROWSER_URL;
if (base !== 'http://127.0.0.1:18719' || process.env.DEVLOOP_BROWSER_ALLOW_TEST_DATA !== '1') {
  throw new Error('Use only the guarded disposable connection browser harness.');
}
const directory = process.env.DEVLOOP_SCREENSHOTS || '/tmp/devloop-9-screenshots';
(async () => {
  await fs.mkdir(directory, {recursive:true});
  const fixture = JSON.parse(await fs.readFile(process.env.DEVLOOP_BROWSER_FIXTURE, 'utf8'));
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined});
  let page;
  try {
    const context = await browser.newContext({viewport:{width:1440,height:1000}});
    page = await context.newPage();
    const errors = [];
    page.setDefaultTimeout(45000);
    page.on('pageerror', e => errors.push(e.message));
    // Simulate only the provider-owned browser authorization, retaining real DevLoop forms/queue.
    await context.route('https://github.com/**', async route => {
      const request = route.request();
      const state = new URL(request.url()).searchParams.get('state');
      if (state) {
        // Validate the actual browser POST: a redirect-only stub hid GitHub's rejection.
        assert.equal(request.method(), 'POST');
        assert.match(request.headers()['content-type'], /^application\/x-www-form-urlencoded/);
        const manifest = JSON.parse(new URLSearchParams(request.postData()).get('manifest'));
        assert.equal(manifest.url, base);
        assert.deepEqual(manifest.hook_attributes, {url:base, active:false});
        assert.equal(manifest.redirect_url, `${base}/settings/connect/github/return`);
        assert.deepEqual(manifest.default_events, []);
        assert.equal(manifest.public, false);
        assert.deepEqual(manifest.default_permissions, {contents:'write', issues:'write', pull_requests:'write', metadata:'read', repository_creation:'write', checks:'read', statuses:'read'});
      }
      await route.fulfill({status:302, headers:{location:state
        ? `${base}/settings/connect/github/return?code=synthetic-browser-code&state=${state}`
        : `${base}/settings/connect/github`}});
    });
    await page.goto(`${base}/settings`);
    await page.getByRole('link',{name:'Set up GitHub',exact:true}).click();
    await page.getByRole('button',{name:'Connect GitHub',exact:true}).click();
    try { await page.getByRole('button',{name:'Continue on GitHub',exact:true}).waitFor(); } catch (e) {
      await page.screenshot({animations:'disabled',path:`${directory}/failure.png`,fullPage:true});
      console.error(await page.locator('body').innerText());
      throw e;
    }
    await page.reload();
    const oldRegistration = await page.locator('form[action^="https://github.com/"]').getAttribute('action');
    await page.locator('.disconnect-details summary').click();
    for (const width of [320,768,1440]) {
      await page.setViewportSize({width,height:900});
      await page.waitForFunction(()=>document.documentElement.scrollWidth <= innerWidth);
      await page.keyboard.press('Tab');
      await page.getByRole('button',{name:'Restart GitHub setup',exact:true}).focus();
      assert.ok(await page.getByRole('button',{name:'Restart GitHub setup',exact:true}).evaluate(e=>e.matches(':focus-visible')));
      await page.screenshot({animations:'disabled',path:`${directory}/github-registration-${width}.png`,fullPage:true});
    }
    await page.getByRole('button',{name:'Restart GitHub setup',exact:true}).click();
    await page.getByRole('button',{name:'Continue on GitHub',exact:true}).waitFor();
    assert.notEqual(await page.locator('form[action^="https://github.com/"]').getAttribute('action'), oldRegistration);
    await page.getByRole('button',{name:'Continue on GitHub',exact:true}).click();
    await page.getByRole('button',{name:'Finish connecting GitHub',exact:true}).click();
    await page.getByRole('button',{name:'I installed it · check access',exact:true}).waitFor();
    await page.getByRole('button',{name:'I installed it · check access',exact:true}).click();
    await page.getByLabel('Repository',{exact:true}).waitFor();
    await page.getByLabel('Repository',{exact:true}).selectOption('synthetic/target');
    await page.getByRole('button',{name:'Verify repository',exact:true}).click();
    await page.getByRole('button',{name:'Verify repository',exact:true}).waitFor();
    await page.reload();
    assert.equal(await page.getByLabel('Repository',{exact:true}).inputValue(),'synthetic/target');
    await page.screenshot({animations:'disabled',path:`${directory}/github-verified.png`,fullPage:true});
    await page.getByRole('link',{name:'Open GitHub publishing',exact:true}).click();
    await page.getByRole('link',{name:'New issue',exact:true}).click();
    await page.getByLabel('Title',{exact:true}).fill('Synthetic browser issue');
    await page.getByLabel('Description',{exact:true}).fill('Reviewed in a real browser with a synthetic GitHub transport.');
    await page.getByRole('button',{name:'Review request',exact:true}).click();
    await page.getByText('Saved for review',{exact:true}).waitFor();
    for (const width of [320,768,1440]) {
      await page.setViewportSize({width,height:900});
      await page.waitForFunction(()=>document.documentElement.scrollWidth <= innerWidth);
      await page.screenshot({animations:'disabled',path:`${directory}/issue-review-${width}.png`,fullPage:true});
    }
    await page.getByRole('button',{name:'Create issue on GitHub',exact:true}).focus();
    await page.keyboard.press('Enter');
    await page.getByRole('link',{name:'Open issue on GitHub',exact:true}).waitFor();
    await page.reload();
    await page.getByText('Published',{exact:true}).waitFor();
    await page.goto(`${base}/github/new?kind=pull_request`);
    await page.getByLabel('Title',{exact:true}).fill('Synthetic browser PR');
    await page.getByLabel('File path',{exact:true}).fill('../blocked');
    await page.getByLabel('Complete file contents',{exact:true}).fill('  unchanged whitespace\n');
    await page.getByRole('button',{name:'Review request',exact:true}).click();
    await page.getByText('Check the title, file path and content limits.',{exact:false}).waitFor();
    assert.equal(await page.getByLabel('Complete file contents',{exact:true}).inputValue(),'  unchanged whitespace\n');
    await page.getByLabel('File path',{exact:true}).fill('docs/example.md');
    await page.getByRole('button',{name:'Review request',exact:true}).click();
    for (const width of [320,768,1440]) {
      await page.setViewportSize({width,height:900});
      await page.waitForFunction(()=>document.documentElement.scrollWidth <= innerWidth);
      await page.screenshot({animations:'disabled',path:`${directory}/pr-review-${width}.png`,fullPage:true});
    }
    await page.getByRole('button',{name:'Create commit and draft PR',exact:true}).click();
    await page.getByRole('link',{name:'Open pull request on GitHub',exact:true}).waitFor();
    await page.goto(`${base}/settings/connect/github`);
    await page.getByRole('link',{name:'Continue to Codex',exact:true}).click();
    await page.getByRole('button',{name:'Sign in with ChatGPT',exact:true}).click();
    await page.locator('#device-code').waitFor();
    await page.screenshot({animations:'disabled',path:`${directory}/codex-device.png`,fullPage:true});
    await page.getByRole('button',{name:'Test a response',exact:true}).waitFor();
    await page.getByRole('button',{name:'Test a response',exact:true}).click();
    await page.getByText('A real model response was verified.',{exact:true}).waitFor();
    await page.getByRole('link',{name:'Continue to Remote SSH',exact:true}).click();
    await page.getByLabel('Server address',{exact:true}).fill('synthetic.example.invalid');
    await page.getByLabel('SSH user',{exact:true}).fill('synthetic');
    await page.getByLabel('Workspace directory',{exact:true}).fill('/srv/synthetic');
    await page.getByRole('button',{name:'Create connection key',exact:true}).click();
    await page.getByRole('button',{name:'Copy command',exact:true}).waitFor();
    await page.reload();
    assert.equal(await page.getByLabel('Server address',{exact:true}).inputValue(),'synthetic.example.invalid');
    await page.getByLabel('Server fingerprint',{exact:true}).fill('SHA256:'+'A'.repeat(43));
    await page.getByRole('button',{name:'Verify SSH connection',exact:true}).click();
    await page.getByText('Host fingerprint does not match.',{exact:false}).waitFor();
    await page.getByLabel('Server fingerprint',{exact:true}).fill(fixture.fingerprint);
    await page.getByLabel('SSH user',{exact:true}).fill('unauthorized');
    await page.getByRole('button',{name:'Verify SSH connection',exact:true}).click();
    await page.getByText("The server rejected DevLoop's SSH key.",{exact:false}).waitFor();
    await page.reload();
    assert.equal(await page.getByLabel('SSH user',{exact:true}).inputValue(),'unauthorized');
    assert.ok((await page.locator('#ssh-command').innerText()).includes("printf '\\n%s\\n'"));
    for (const width of [320,768,1440]) {
      await page.setViewportSize({width,height:900});
      await page.waitForFunction(()=>document.documentElement.scrollWidth <= innerWidth);
      await page.keyboard.press('Tab');
      await page.getByRole('button',{name:'Copy command',exact:true}).focus();
      assert.ok(await page.getByRole('button',{name:'Copy command',exact:true}).evaluate(e=>e.matches(':focus-visible')));
      await page.screenshot({animations:'disabled',path:`${directory}/ssh-auth-error-${width}.png`,fullPage:true});
    }
    await page.getByLabel('SSH user',{exact:true}).fill('synthetic');
    await page.getByRole('button',{name:'Verify SSH connection',exact:true}).click();
    await page.getByText('Key authentication',{exact:true}).waitFor();
    assert.equal(await page.locator('#ssh-command').count(),0);
    // A later rejection must restore instructions and hide stale successful checks.
    await page.getByLabel('SSH user',{exact:true}).fill('unauthorized');
    await page.getByRole('button',{name:'Verify SSH connection',exact:true}).click();
    await page.getByText("The server rejected DevLoop's SSH key.",{exact:false}).waitFor();
    await page.getByRole('button',{name:'Copy command',exact:true}).waitFor();
    assert.equal(await page.locator('.verified-checks').count(),0);
    await page.getByLabel('SSH user',{exact:true}).fill('synthetic');
    await page.getByRole('button',{name:'Verify SSH connection',exact:true}).click();
    await page.getByText('Key authentication',{exact:true}).waitFor();
    for (const width of [320,768,1440]) {
      await page.setViewportSize({width,height:900});
      for (const step of ['github','codex','ssh','review']) {
        await page.goto(step === 'review' ? `${base}/settings` : `${base}/settings/connect/${step}`);
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),`${step} overflow at ${width}`);
        const duplicates = await page.evaluate(()=>{
          const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);
          return ids.filter((id,i)=>ids.indexOf(id)!==i);
        });
        assert.deepEqual(duplicates,[]);
        await page.screenshot({animations:'disabled',path:`${directory}/${step}-${width}.png`,fullPage:true});
      }
    }
    await page.setViewportSize({width:320,height:900});
    await page.goto(`${base}/settings/connect/ssh`);
    await page.getByRole('button',{name:'Open navigation',exact:true}).click();
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('[data-sidebar-open]').getAttribute('aria-expanded'),'false');
    await page.getByLabel('Server address',{exact:true}).focus();
    assert.ok(await page.getByLabel('Server address',{exact:true}).evaluate(e=>e.matches(':focus-visible')));
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.locator('.disconnect-details summary').click();
    await page.getByRole('button',{name:'Disconnect Remote SSH',exact:true}).click();
    await page.getByText('Disconnected. Remove the devloop-connection key',{exact:false}).waitFor();
    await page.reload();
    assert.equal(await page.locator('.connection-status .badge').textContent(),'Not connected');
    // Status outages are visible; recovery resumes polling without a false connected result.
    await page.goto(`${base}/settings/connect/codex`);
    await page.locator('.disconnect-details summary').click();
    await page.getByRole('button',{name:'Disconnect Codex',exact:true}).click();
    await page.getByRole('button',{name:'Sign in with ChatGPT',exact:true}).waitFor();
    await page.route('**/api/v1/connections', route=>route.abort());
    await page.getByRole('button',{name:'Sign in with ChatGPT',exact:true}).click();
    await page.getByText('Updates disconnected. Retrying automatically…',{exact:true}).waitFor();
    await page.unroute('**/api/v1/connections');
    await page.getByRole('button',{name:'Cancel this step',exact:true}).click();
    await page.getByText('Sign-in cancelled. You can connect again.',{exact:true}).waitFor();
    assert.deepEqual(errors,[]);
    console.log('PASS connection browser: GitHub callback/repository, Codex device/response, SSH mismatch/retry, reload, disconnect/cancel, polling recovery, keyboard, reduced motion and 320/768/1440 layouts');
  } catch (error) {
    if (page) {
      await page.screenshot({animations:'disabled',path:`${directory}/failure.png`,fullPage:true});
      console.error(await page.locator('body').innerText());
      console.error(await (await page.request.get(`${base}/api/v1/connections`)).text());
    }
    throw error;
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
