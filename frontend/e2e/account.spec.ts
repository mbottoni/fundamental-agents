/** Changing a password, signing out everywhere, and reaching the page. */
import { expect, test, type Page } from '@playwright/test';
import { EMAIL, FakeApi, PASSWORD } from './api';

const NEW_PASSWORD = 'Different456';

async function openAccount(page: Page): Promise<FakeApi> {
  const api = await FakeApi.start(page);
  api.allowSignIn();
  await page.goto('/login');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.locator('button[type=submit]').click();
  await page.waitForURL('**/dashboard');
  await page.getByRole('link', { name: 'Account', exact: true }).click();
  await page.waitForURL('**/account');
  await expect(page.getByText(`Signed in as ${EMAIL}`)).toBeVisible();
  return api;
}

async function changePassword(page: Page, current: string, confirm = NEW_PASSWORD) {
  await page.getByLabel('Current password').fill(current);
  await page.getByLabel('New password', { exact: true }).fill(NEW_PASSWORD);
  await page.getByLabel('New password again').fill(confirm);
  await page.getByRole('button', { name: 'Change password' }).click();
}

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

for (const width of [360, 390, 768, 1024, 1100, 1279, 1280, 1300, 1440]) {
  test(`the whole menu can be reached at ${width} pixels`, async ({ page }) => {
    const api = await FakeApi.start(page);
    await api.signIn(page);
    await page.setViewportSize({ width, height: 800 });
    await page.goto('/account');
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
