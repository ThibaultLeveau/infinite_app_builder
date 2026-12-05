// Trusted browser journey. Target code runs only in the isolated browser/container.
const { chromium } = require('/opt/browser/node_modules/playwright-core');
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

(async () => {
  const types = {'.html':'text/html', '.css':'text/css', '.js':'text/javascript',
    '.mjs':'text/javascript', '.json':'application/json', '.svg':'image/svg+xml'};
  const server = http.createServer((request, response) => {
    let name;
    try { name = decodeURIComponent(new URL(request.url, 'http://localhost').pathname); }
    catch { response.writeHead(400).end(); return; }
    const file = path.resolve('/work', '.' + (name === '/' ? '/index.html' : name));
    if (!file.startsWith('/work/') || !fs.existsSync(file) || !fs.lstatSync(file).isFile()) {
      response.writeHead(404).end(); return;
    }
    response.writeHead(200, {'Content-Type': types[path.extname(file)] || 'text/plain',
      'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff'});
    fs.createReadStream(file).pipe(response);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({executablePath:'/usr/bin/chromium',
    args:['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']});
  const images = [];
  try {
    for (const width of [320, 768, 1440]) {
      const context = await browser.newContext({viewport:{width,height:800},
        hasTouch: width === 320, serviceWorkers:'block'});
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      page.on('response', r => {if(r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`);});
      await context.route('**/*', route => {
        if (new URL(route.request().url()).origin === origin) return route.continue();
        errors.push('External resource requested');
        return route.abort();
      });
      const response = await page.goto(origin, {waitUntil:'networkidle', timeout:10000});
      assert.equal(response.status(), 200);
      await page.locator('main, [role="main"]').first().waitFor({state:'visible', timeout:3000});
      assert(await page.title(), 'A descriptive page title is required');
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
        'Page-level horizontal overflow');
      let focused = false;
      for (let i=0; i<10; i++) {
        await page.keyboard.press('Tab');
        focused = await page.evaluate(() => document.activeElement !== document.body &&
          document.activeElement.getBoundingClientRect().width > 0);
        if (focused) break;
      }
      assert(focused, 'No visible keyboard control');
      await page.keyboard.press('Enter');
      for (const key of ['ArrowUp', 'ArrowRight', 'ArrowDown', 'ArrowLeft', 'Space']) {
        await page.keyboard.press(key);
      }
      if(width === 320) {
        const control = page.locator('button').filter({visible:true}).first();
        // Software WebGL can delay an otherwise actionable control. This is a
        // functional release check, not a two-second device performance target.
        if(await control.count()) await control.tap({timeout:10000});
      }
      await page.waitForTimeout(300);
      assert.deepEqual(errors, [], 'Browser errors or unavailable resources');
      const jpeg = await page.screenshot({type:'jpeg', quality:40});
      images.push({capture:`generic-${width}`, image:'data:image/jpeg;base64,'+jpeg.toString('base64')});
      await context.close();
    }
    process.stdout.write(JSON.stringify({summary:'320, 768, 1440px: loads, local assets, main region, '
      + 'keyboard activation, arrow/space input, touch and no page overflow/errors.', images}));
  } finally {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => {console.error(String(error).slice(0,3000));process.exit(1);});
