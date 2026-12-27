// T17.2. Stall one identity refresh. Only the app's own timeout may clear the view.
const { chromium, expect } = require('@playwright/test');
const assert = require('node:assert/strict');

async function run() {
  const port = Number(process.argv[2]);
  assert(Number.isInteger(port) && port > 0 && port < 65536);
  const origin = 'http://127.0.0.1:' + port;
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_BIN, headless: true, args: ['--no-proxy-server']
  });
  try {
    const page = await browser.newPage({ serviceWorkers: 'block' });
    let current = 'a';
    let hold = false;
    let stalled;
    let started;
    const identity = '/api/v1/me/mailbox';
    await page.route('**/*', async route => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.origin !== origin) return route.abort();
      if (hold && url.pathname === identity) {
        // No response or injected abort. Chromium will cancel the pending request.
        started = performance.now();
        stalled = route;
        hold = false;
        return;
      }
      const headers = req.headers();
      headers['x-auth-user'] = 'local-' + current;
      headers['x-auth-email'] = current + '@example.test';
      headers['x-auth-email-verified'] = 'true';
      return route.continue({ headers });
    });
    await page.goto(origin, { waitUntil: 'networkidle' });
    const rows = page.locator('.email-item');
    const detail = page.locator('#emailDetail');
    const active = page.locator('#personalMailboxStatus');
    await expect(rows).toHaveCount(1);
    await expect(rows).toContainText(['SIM-Timeout-a']);
    await rows.locator('.email-item-open').click();
    await expect(detail).toContainText('SIM-Timeout-a');
    await expect(active).toBeHidden();
    await page.locator('#autoRefreshToggle').click();
    await expect(page.locator('#autoRefreshToggle')).toHaveAttribute('aria-pressed', 'false');
    current = 'b';
    hold = true;
    const refresh = page.locator('#refreshBtn');
    await refresh.click();
    await expect(active).toBeVisible({ timeout: 20000 });
    assert(stalled);
    const wait_ms = Math.round(performance.now() - started);
    assert(wait_ms >= 9000 && wait_ms <= 20000);
    await expect(rows).toHaveCount(0);
    await expect(detail).not.toContainText('SIM-Timeout-a');
    await refresh.click();
    await expect(rows).toHaveCount(1);
    await expect(rows).toContainText(['SIM-Timeout-b']);
    await expect(detail).not.toContainText('SIM-Timeout-a');
    await rows.locator('.email-item-open').click();
    await expect(detail).toContainText('SIM-Timeout-b');
    await expect(active).toBeHidden();
    await expect(page.locator('body')).not.toContainText('SIM-Timeout-a');
    return { wait_ms, cleared: true, switched: true, recovered: true };
  } finally {
    await browser.close();
  }
}

run().then(result => process.stdout.write(JSON.stringify(result))).catch(() => {
  process.stderr.write('Local browser timeout verification failed.\n');
  process.exitCode = 1;
});
