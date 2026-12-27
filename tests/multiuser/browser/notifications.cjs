// T16.2. The owner sends only a local port and visible synthetic expectations via stdin.
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { chromium, expect } = require('@playwright/test');
const digest = bytes => createHash('sha256').update(bytes).digest('hex');

// Read the HTTP payload in the page. Some sandboxed browsers cancel native file saves.
async function fetchBytes(page, path) {
  const bytes = await page.evaluate(async url => {
    const response = await fetch(url, { redirect: 'error' });
    if (!response.ok) throw new Error('Missing browser payload');
    return Array.from(new Uint8Array(await response.arrayBuffer()));
  }, path);
  return Buffer.from(bytes);
}

async function inspect(page, origin, item) {
  const row = page.locator('.email-item').filter({
    has: page.getByText(item.subject, { exact: true })
  });
  await expect(row).toHaveAttribute('data-id', item.id);
  await expect(row.locator('.email-item-attachments')).toHaveCount(item.calendar ? 1 : 0);
  await row.locator('.email-item-open').click();
  await expect(page.locator('.email-detail-subject')).toHaveText(item.subject);
  const body = 'Agenda ' + item.subject;
  await expect(page.frameLocator('#emailViewportFrame iframe').locator('body')).toHaveText(body);
  await page.locator('#email-content-tab-text').click();
  await expect(page.locator('.email-detail-text')).toHaveText(body);

  const sourceURL = origin + '/api/v1/emails/' + encodeURIComponent(item.id) + '/source';
  const response = page.waitForResponse(r => r.url() === sourceURL && r.ok());
  await page.locator('#email-content-tab-source').click();
  const source = await (await response).body();
  assert.equal(digest(source), item.source);
  const panel = page.locator('.email-detail-source');
  await expect(panel).toBeVisible();
  assert.equal(await panel.textContent(), source.toString().replace(/\r\n/g, '\n'));

  const attachment = page.locator('.attachment-item-download');
  await expect(attachment).toHaveCount(item.calendar ? 1 : 0);
  if (!item.calendar) return null;
  await expect(page.locator('.attachment-item-name')).toHaveText(item.subject + '.ics');
  const target = new URL(await attachment.getAttribute('href'), origin);
  assert.equal(target.origin, origin);
  const path = target.pathname;
  assert.ok(path.startsWith('/api/v1/emails/' + encodeURIComponent(item.id) + '/attachments/'));
  const hash = digest(await fetchBytes(page, path));
  assert.equal(hash, item.calendar);
  return hash;
}

async function observe(browser, origin, user, items) {
  const context = await browser.newContext({ serviceWorkers: 'block' });
  try {
    let write = false;
    const page = await context.newPage();
    page.setDefaultTimeout(7000);
    // The same loopback identity applies to UI, attachment and ZIP requests.
    await context.route('**/*', route => {
      const req = route.request();
      if (new URL(req.url()).origin !== origin) return route.abort();
      if (req.method() !== 'GET') {
        write = true;
        return route.abort();
      }
      return route.continue({ headers: {
        ...req.headers(),
        'x-auth-user': user === 'SIM-A' ? 'local-a' : 'local-b',
        'x-auth-email': user === 'SIM-A' ? 'a2@example.test' : 'a@example.test',
        'x-auth-email-verified': 'true'
      } });
    });

    const mailbox = page.waitForResponse(r => r.url() === origin + '/api/v1/me/mailbox' && r.ok());
    const preview = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/emails/preview' && r.ok());
    await page.goto(origin);
    assert.equal((await (await mailbox).json()).delivery_state, 'bound');
    assert.equal((await (await preview).json()).total, items.length);
    const rows = page.locator('.email-item');
    await expect(rows).toHaveCount(items.length);
    const ids = await rows.evaluateAll(all => all.map(row => row.dataset.id).sort());
    assert.deepEqual(ids, items.map(item => item.id).sort());
    const read = await page.locator('.email-item:not(.unread)').evaluateAll(all => all.map(row => row.dataset.id).sort());
    const calendars = [];
    for (const item of items) {
      const hash = await inspect(page, origin, item);
      if (hash) calendars.push(hash);
    }
    await expect(page.locator('#mailExportFiltered')).toBeVisible();
    const archive = items.length ? (await fetchBytes(page, '/api/v1/emails/export')).toString('base64') : null;
    assert.equal(write, false);
    return { ids, read, calendars: calendars.sort(), archive };
  } finally {
    await context.close();
  }
}

(async () => {
  const { port, people } = JSON.parse(readFileSync(0, 'utf8'));
  assert.ok(Number.isInteger(port) && port > 0 && port <= 65535);
  const origin = 'http://127.0.0.1:' + port;
  const browser = await chromium.launch({
    headless: true, executablePath: process.env.CHROME_BIN, args: ['--no-proxy-server']
  });
  try {
    const result = {};
    for (const user of ['SIM-A', 'SIM-B']) result[user] = await observe(browser, origin, user, people[user]);
    // Private result for the owner only. ZIP contents and IDs are never included in public reports.
    process.stdout.write(JSON.stringify(result));
  } finally {
    await browser.close();
  }
})().catch(error => {
  const line = error.stack?.match(/notifications\.cjs:(\d+):/);
  console.error('SIM-01 browser check failed at line ' + (line?.[1] || 'unknown'));
  process.exitCode = 1;
});
