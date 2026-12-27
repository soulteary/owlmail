// The Python owner only accepts fixed labels and never forwards secrets.
const { chromium, expect } = require('@playwright/test');
const assert = require('node:assert/strict');
const lines = require('node:readline').createInterface({ input: process.stdin });
const { once } = require('node:events');
const [cdp, multi, single] = process.argv.slice(2, 5).map(port => 'http://127.0.0.1:' + Number(port));
const explicitOnly = process.argv[6] === 'explicit-history';
const validationOnly = process.argv[5] === 'validation';
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

async function send(label) {
  const ready = once(lines, 'line');
  console.log('send ' + label);
  assert.equal((await ready)[0], 'ok');
}

async function standalone(page) {
  let received = false;
  const websocket = page.waitForEvent('websocket', { predicate: socket => socket.url().endsWith('/api/v1/ws') });
  await page.goto(single, { waitUntil: 'networkidle' });
  (await websocket).on('framereceived', () => { received = true; });
  await expect(page.locator('.email-item')).toHaveCount(0);
  await send('single');
  await expect(page.locator('.email-item')).toContainText('single', { timeout: 5000 });
  assert.ok(received);
  console.log('PASS standalone WebSocket frame and live inbox update');
}

async function personal(page, context) {
  const preview = '/api/v1/emails/preview';
  const items = page.locator('.email-item');
  const detail = page.locator('#emailDetail');
  const refresh = page.locator('#refreshBtn');
  const requests = [];
  const sockets = [];
  let statusChecks = 0;
  let fail = false;
  let user = 'alice';
  let verified = false;
  // Only this test browser supplies synthetic proxy identity. The production
  // CLI receives its ordinary HTTP requests and runs the real identity checks.
  await page.route('**/*', route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== multi) return route.abort();
    if (url.pathname === '/api/v1/me/mailbox') statusChecks++;
    if (url.pathname === preview) {
      requests.push(performance.now());
      if (fail) {
        fail = false;
        return route.abort('failed');
      }
    }
    const headers = request.headers();
    if (user) {
      headers['x-auth-user'] = user;
      headers['x-auth-email'] = user + '@example.test';
      headers['x-auth-email-verified'] = String(verified);
    }
    return route.continue({ headers });
  });
  page.on('websocket', socket => sockets.push(socket.url()));
  const hidden = () => page.evaluate(() => document.hidden);
  const front = async () => {
    await page.bringToFront();
    await expect.poll(hidden).toBe(false);
  };

  // Hold the real foreground check while observing the rendered page.
  // The DOM may retain the selection, but neither private region may paint.
  const held = [];
  const holdSettings = async abort => {
    await page.route(multi + '/api/v1/settings', async route => {
      await pause(400);
      held.push({ list: await items.first().isVisible(), detail: await detail.isVisible() });
      if (abort) await route.abort('failed');
      else await route.fallback();
    }, { times: 1 });
  };

  if (!explicitOnly) {
    await send('first');
    await send('other');
  }
  const unverified = page.waitForResponse(r => r.url() === multi + '/api/v1/me/mailbox');
  await page.goto(multi);
  assert.equal((await (await unverified).json()).delivery_state, 'verification_required');
  await expect(page.locator('#personalMailboxStatus')).toBeVisible();
  await expect(items).toHaveCount(0);
  verified = true;
  if (explicitOnly) {
    // Both test recipients must own their future routes before the two SMTP deliveries.
    for (const alias of ['bob', 'alice']) {
      user = alias;
      const box = page.waitForResponse(r => r.url() === multi + '/api/v1/me/mailbox');
      await page.goto(multi, { waitUntil: 'networkidle' });
      assert.equal((await (await box).json()).delivery_state, 'bound');
      await expect(items).toHaveCount(0);
    }
    await send('first');
    await send('other');
  }
  await refresh.click();
  await expect(items).toHaveCount(1);
  await expect(items).toContainText(['first']);
  await items.locator('.email-item-open').click();
  await expect(detail).toContainText('first');
  // Interrupt the first identity check after switching users. A fresh
  // document and a failed preview after successful validation are controls.
  const stale = [];
  for (const action of ['resume', 'poll', 'manual', 'reload', 'preview']) {
    let tab;
    if (action === 'resume') {
      tab = await context.newPage();
      await tab.bringToFront();
      await expect.poll(hidden).toBe(true);
    }
    const path = action === 'resume' ? '/api/v1/settings' : action === 'preview' ? preview : '/api/v1/me/mailbox';
    const interrupted = page.waitForEvent('requestfailed', {
      predicate: r => new URL(r.url()).pathname === path, timeout: 23000
    });
    if (action === 'resume') await holdSettings(true);
    else await page.route(url => url.pathname === path, route => route.abort('failed'), { times: 1 });
    user = 'bob';
    if (action === 'resume') await front();
    if (action === 'manual' || action === 'preview') await refresh.click();
    if (action === 'reload') await page.reload();
    await interrupted;
    await pause(1500);
    const listVisible = await items.first().isVisible() && (await items.allInnerTexts()).join('').includes('first');
    const detailVisible = await detail.isVisible() && (await detail.innerText()).includes('first');
    console.log(action + ' interrupted: previous list visible=' + listVisible + ', previous detail visible=' + detailVisible);
    if (listVisible || detailVisible) stale.push(action);
    if (tab) {
      await expect(refresh).toBeVisible();
      await expect(items.filter({ hasText: 'first' })).toHaveCount(0);
      await expect(detail).not.toContainText('first');
      await tab.close();
    }
    await page.goto(multi);
    await expect(items).toHaveCount(1);
    await expect(items).toContainText(['other']);
    await expect(detail).not.toContainText('first');
    user = 'alice';
    await page.goto(multi);
    await expect(items).toHaveCount(1);
    await expect(items).toContainText(['first']);
    await items.locator('.email-item-open').click();
    await expect(detail).toContainText('first');
  }
  assert.equal(stale.length, 0, 'previous account still visible after failed identity check');
  const alternate = await context.newPage();
  await alternate.bringToFront();
  await expect.poll(hidden).toBe(true);
  await holdSettings(false);
  const revalidated = page.waitForResponse(r => r.url() === multi + '/api/v1/settings' && r.ok());
  await front();
  await revalidated;
  await expect(items.first()).toBeVisible();
  await expect(detail).toBeVisible();
  await expect(detail).toContainText('first');
  assert.deepEqual(held, [{ list: false, detail: false }, { list: false, detail: false }]);
  await alternate.close();
  console.log('PASS hidden list and detail during both pending validations, cleared on interruption, restored same selection on success');
  console.log('PASS identity changes with interrupted validation and subsequent recovery');
  if (validationOnly) return;
  await send('second');
  await expect(items).toContainText(['second', 'first'], { timeout: 22000 });
  await expect(detail).toContainText('first');
  console.log('PASS verification required before claim, automatic delivery and preserved selection');

  const background = await context.newPage();
  await background.bringToFront();
  await expect.poll(hidden).toBe(true);
  const before = requests.length;
  const priorChecks = statusChecks;
  await page.evaluate(() => {
    window.uiHeartbeats = 0;
    window.uiHeartbeat = setInterval(() => { window.uiHeartbeats++; }, 1000);
  });
  await send('hidden');
  await pause(17000);
  assert.equal(await hidden(), true);
  assert.equal(requests.length, before);
  assert.equal(statusChecks, priorChecks);
  await expect(items).toHaveCount(2);
  const beats = await page.evaluate(() => {
    clearInterval(window.uiHeartbeat);
    return window.uiHeartbeats;
  });
  assert.ok(beats > 0);
  const started = performance.now();
  await front();
  await expect(items).toContainText(['hidden', 'second', 'first'], { timeout: 5000 });
  await expect(detail).toContainText('first');
  const resumed = Math.round(performance.now() - started);
  assert.ok(resumed < 5000);
  assert.equal(requests.length, before + 1);
  console.log('PASS hidden 17s, zero previews, heartbeats=' + beats + ', resume_ms=' + resumed);

  // Interrupt one scheduled preview request, keeping the same authenticated
  // identity. Observe the actual backoff and recovery without changing timers.
  const last = requests.at(-1);
  const interrupted = page.waitForEvent('requestfailed', {
    predicate: request => new URL(request.url()).pathname === preview, timeout: 22000
  });
  fail = true;
  await send('retry');
  await interrupted;
  const failed = requests.at(-1);
  const period = Math.round(failed - last);
  assert.ok(period >= 14900 && period < 21000, 'unexpected preview interval');
  await expect(items).toHaveCount(3);
  await expect(items).toContainText(['hidden', 'second', 'first']);
  await expect(detail).toContainText('first');
  await expect(items).toContainText(['retry', 'hidden', 'second', 'first'], { timeout: 40000 });
  await expect(items).toHaveCount(4);
  const backoff = Math.round(requests.at(-1) - failed);
  assert.ok(backoff >= 29900 && backoff < 39000, 'unexpected retry delay');
  console.log('PASS automatic preview interval_ms=' + period + ', injected network failure, retry_ms=' + backoff);

  // The first response on return must validate the new identity before any
  // previous selection can be used in Bob's mailbox.
  await background.bringToFront();
  await expect.poll(hidden).toBe(true);
  user = 'bob';
  await front();
  await expect(items).toHaveCount(1);
  await expect(items).toContainText(['other']);
  await expect(detail).not.toContainText('first');
  await items.locator('.email-item-open').click();
  await expect(detail).toContainText('other');
  const lost = page.waitForResponse(r => r.status() === 401 && r.url().startsWith(multi + '/api/'));
  user = '';
  await refresh.click();
  await lost;
  await expect(items).toHaveCount(0);
  await expect(detail).not.toContainText('other');
  await expect(page.locator('#sessionExpiredNotice')).toBeVisible();
  const expired = requests.length;
  const finalChecks = statusChecks;
  await pause(17000);
  assert.equal(requests.length, expired);
  assert.equal(statusChecks, finalChecks);
  await expect(items).toHaveCount(0);
  assert.equal(sockets.length, 0);
  console.log('PASS switched identity on resume, real 401 cleared view, no previews for 17s, no multiuser WebSocket');
}

(async () => {
  const browser = await chromium.connectOverCDP(cdp, { noDefaults: true, timeout: 15000 });
  try {
    console.log('Browser ' + browser.version());
    const context = browser.contexts()[0];
    const page = context.pages()[0] || await context.newPage();
    page.setDefaultTimeout(10000);
    if (!validationOnly) await standalone(page);
    await personal(page, context);
  } finally {
    await browser.close();
  }
})().catch(error => {
  const line = error.stack?.match(/check\.cjs:(\d+):/);
  console.error('Browser assertion failed at check.cjs line ' + (line?.[1] || 'unknown') + ' (' + error.name + ')');
  process.exitCode = 1;
}).finally(() => lines.close());
