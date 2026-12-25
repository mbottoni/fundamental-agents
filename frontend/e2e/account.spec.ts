/** Changing a password, signing out everywhere, and reaching the page. */
import { readFile } from 'node:fs/promises';
import { expect, test, type Page } from '@playwright/test';
import { EMAIL, PASSWORD, chooseInterface, FakeApi, visit } from './api';

const NEW_PASSWORD = 'Different456';

/** The account page under test. Both interfaces have one (#155). */
let ACCOUNT = '/account';

/** To the account page from the dashboard, without loading the page again. */
async function toAccount(page: Page) {
  if (ACCOUNT === '/account') {
    await page.getByRole('link', { name: 'Account', exact: true }).click();
  } else {
    await page.evaluate(
      (to) => (window as unknown as { next: { router: { push: (p: string) => void } } }).next.router.push(to),
      ACCOUNT
    );
  }
  await page.waitForURL(`**${ACCOUNT}`);
}

async function openAccount(page: Page): Promise<FakeApi> {
  const api = await FakeApi.start(page);
  api.allowSignIn();
  const classic = ACCOUNT === '/account';
  await chooseInterface(page, classic ? 'classic' : 'office');
  await visit(page, '/login');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.locator('button[type=submit]').click();
  await page.waitForURL(classic ? '**/dashboard' : '**/office');
  await toAccount(page);
  await expect(page.getByText(`Signed in as ${EMAIL}`)).toBeVisible();
  return api;
}

async function changePassword(page: Page, current: string, confirm = NEW_PASSWORD) {
  await page.getByLabel('Current password').fill(current);
  await page.getByLabel('New password', { exact: true }).fill(NEW_PASSWORD);
  await page.getByLabel('New password again').fill(confirm);
  await page.getByRole('button', { name: 'Change password' }).click();
}

for (const where of ['/account', '/office/account']) {
  test.describe(where, () => {
    test.beforeEach(() => {
      ACCOUNT = where;
    });

    test('changing a password keeps this device signed in', async ({ page }) => {
      const api = await openAccount(page);
      await changePassword(page, PASSWORD);
      await expect(page.getByRole('status')).toContainText('Your password has been changed.');
      await expect(page.getByLabel('Current password')).toHaveValue('');

      // With the new tokens: the old ones no longer work, even to get new ones.
      await page.reload();
      await expect(page.getByText(`Signed in as ${EMAIL}`)).toBeVisible();
      expect(api.requests).not.toContain('POST /auth/refresh');
      api.expectNothingUnexpected();
    });

    test('a mistake when changing a password does not sign anyone out', async ({ page }) => {
      const api = await openAccount(page);
      const alert = page.locator('form').getByRole('alert');
      await changePassword(page, PASSWORD, 'Mistyped789');
      await expect(alert).toHaveText('The new passwords do not match.');
      expect(api.requests).not.toContain('POST /auth/change-password');

      await changePassword(page, 'WrongPass123');
      await expect(alert).toHaveText('Your current password is not correct.');
      await page.reload();
      await expect(page.getByText(`Signed in as ${EMAIL}`)).toBeVisible();
      api.expectNothingUnexpected();
    });

    test('signing out of all devices includes this one, after asking', async ({ page }) => {
      const api = await openAccount(page);
      const button = page.getByRole('button', { name: 'Sign out of all devices' });
      page.once('dialog', (dialog) => dialog.dismiss());
      await button.click();
      expect(api.requests).not.toContain('POST /auth/sign-out-everywhere');

      page.once('dialog', (dialog) => dialog.accept());
      await button.click();
      await page.waitForURL(/\/login/);
      expect(await page.evaluate(() => localStorage.length)).toBe(0);
      expect(api.requests).not.toContain('POST /auth/log-out'); // it has already ended
      api.expectNothingUnexpected();
    });

    test('if signing out everywhere fails, the page says so and stays', async ({ page }) => {
      const api = await openAccount(page);
      api.failing.set('POST /auth/sign-out-everywhere', 500);
      page.once('dialog', (dialog) => dialog.accept());
      await page.getByRole('button', { name: 'Sign out of all devices' }).click();
      await expect(page.locator('section').getByRole('alert')).toHaveText('An error.');
      await expect(page).toHaveURL(/\/account$/);
      api.expectNothingUnexpected();
    });

    test('logging out ends the session on the server', async ({ page }) => {
      const api = await openAccount(page);
      const token = await page.evaluate(() => localStorage.getItem('refresh_token'));
      api.expireAccessToken(); // it needs only the refresh token
      expect(api.canRefresh(token)).toBe(true);
      await page.getByRole('button', { name: 'Log Out' }).click();
      await page.waitForURL(/\/login/);
      await expect.poll(() => count(api, 'POST /auth/log-out')).toBe(1);
      expect(api.canRefresh(token)).toBe(false);
      expect(count(api, 'POST /auth/refresh')).toBe(0);
      api.expectNothingUnexpected();
    });

    for (const problem of ['fails', 'cannot connect', 'gets no answer'] as const) {
      test(`logging out does not wait for the server, when that ${problem}`, async ({ page }) => {
        const api = await openAccount(page);
        if (problem === 'fails') api.failing.set('POST /auth/log-out', 500);
        else if (problem === 'cannot connect') api.unreachable.add('POST /auth/log-out');
        else api.hold('POST /auth/log-out');
        await page.getByRole('button', { name: 'Log Out' }).click();
        await page.waitForURL(/\/login/);
        await expect.poll(() => count(api, 'POST /auth/log-out')).toBe(1);
        await page.waitForTimeout(300); // time for an error nobody handles
        expect(await page.evaluate(() => localStorage.length)).toBe(0);
        api.expectNothingUnexpected();
      });
    }

    /** A second tab of the same browser, which shares the first one's tokens. */
    async function secondTab(page: Page, api: FakeApi): Promise<Page> {
      const other = await page.context().newPage();
      await api.alsoAnswer(other);
      await visit(other, ACCOUNT);
      await expect(other.getByText(`Signed in as ${EMAIL}`)).toBeVisible();
      return other;
    }

    const count = (api: FakeApi, name: string) => api.requests.filter((r) => r === name).length;

    test('two tabs that need a refresh at once share one, and both stay signed in', async ({ page }) => {
      const api = await openAccount(page);
      const tabs = [page, await secondTab(page, api)];
      api.expireAccessToken();
      const release = api.hold('POST /auth/refresh');
      const checked = count(api, 'GET /auth/me');
      await Promise.all(tabs.map((tab) => tab.reload()));
      await expect.poll(() => count(api, 'GET /auth/me')).toBeGreaterThanOrEqual(checked + 2);
      await expect.poll(() => count(api, 'POST /auth/refresh')).toBeGreaterThan(0);
      await page.waitForTimeout(500); // time for the other tab to send one too
      release();

      for (const tab of tabs) await expect(tab.getByText(`Signed in as ${EMAIL}`)).toBeVisible();
      expect(count(api, 'POST /auth/refresh')).toBe(1);
      api.expectNothingUnexpected();
    });

    test('changing a password does not sign out another tab that loads meanwhile', async ({ page }) => {
      const api = await openAccount(page);
      const other = await secondTab(page, api);
      // The old tokens have stopped working, and nobody has the new ones yet.
      const release = api.holdAnswer('POST /auth/change-password');
      await changePassword(page, PASSWORD);
      await expect.poll(() => count(api, 'POST /auth/change-password')).toBe(1);
      const checked = count(api, 'GET /auth/me');
      await other.reload();
      await expect.poll(() => count(api, 'GET /auth/me')).toBeGreaterThan(checked);
      await page.waitForTimeout(500); // time for it to try a refresh
      release();

      await expect(page.getByRole('status')).toContainText('Your password has been changed.');
      await expect(other.getByText(`Signed in as ${EMAIL}`)).toBeVisible();
      expect(count(api, 'POST /auth/refresh')).toBe(0);
      api.expectNothingUnexpected();
    });

    test('a password can be changed after the access token has run out', async ({ page }) => {
      const api = await openAccount(page);
      api.expireAccessToken();
      await changePassword(page, PASSWORD);
      await expect(page.getByRole('status')).toContainText('Your password has been changed.');
      expect(count(api, 'POST /auth/refresh')).toBe(1);
      api.expectNothingUnexpected();
    });

    test('the data can be downloaded, after a refresh if it needs one', async ({ page }) => {
      const api = await openAccount(page);
      api.expireAccessToken();
      const [download] = await Promise.all([
        page.waitForEvent('download'),
        page.getByRole('button', { name: 'Download my data' }).click(),
      ]);
      expect(download.suggestedFilename()).toMatch(/^stockanalyzer-data-\d{4}-\d{2}-\d{2}\.json$/);
      const saved = JSON.parse(await readFile(await download.path(), 'utf8'));
      expect(saved).toEqual({ account: { email: EMAIL }, holdings: [{ ticker: 'AAPL' }] });
      await expect(page.getByRole('status')).toContainText('Your data is ready.');
      expect(count(api, 'POST /auth/refresh')).toBe(1);
      api.expectNothingUnexpected();
    });

    test('a failed download saves no file, says so, and can be tried again', async ({ page }) => {
      const api = await openAccount(page);
      let downloads = 0;
      page.on('download', () => (downloads += 1));
      api.failing.set('GET /auth/export', 500);
      const button = page.getByRole('button', { name: 'Download my data' });
      await button.click();
      await expect(page.locator('section').getByRole('alert')).toHaveText(
        'Your data could not be downloaded. Please try again.'
      );
      await expect(page.getByRole('status')).toHaveCount(0);
      expect(downloads).toBe(0);

      api.failing.delete('GET /auth/export');
      await Promise.all([page.waitForEvent('download'), button.click()]);
      await expect(page.locator('section').getByRole('alert')).toHaveCount(0);
      api.expectNothingUnexpected();
    });
  });
}

for (const width of [360, 390, 768, 1024, 1100, 1279, 1280, 1300, 1440]) {
  test(`the whole menu can be reached at ${width} pixels`, async ({ page }) => {
    const api = await FakeApi.start(page);
    await api.signIn(page);
    await page.setViewportSize({ width, height: 800 });
    await visit(page, '/account');
    const logOut = page.getByRole('button', { name: 'Log Out' });
    await expect(logOut).toBeInViewport({ ratio: 1 });
    const account = page.getByRole('link', { name: 'Account', exact: true });
    await account.scrollIntoViewIfNeeded(); // on a phone, the links scroll sideways
    await expect(account).toBeInViewport({ ratio: 1 });
    const [a, b] = [await account.boundingBox(), await logOut.boundingBox()];
    const overlap = a!.x + a!.width > b!.x && a!.y + a!.height > b!.y && a!.y < b!.y + b!.height;
    expect(overlap, 'Account is under Log Out').toBe(false);
    api.expectNothingUnexpected();
  });
}
