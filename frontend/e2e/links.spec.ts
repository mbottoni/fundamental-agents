/** The links in emails. Their token is in the address, which only the browser reads. */
import { expect, test } from '@playwright/test';
import { EMAIL, FakeApi, LINK_TOKEN, visit } from './api';

const NEW_PASSWORD = 'BrandNew456';

test('a reset link sets a new password, which then signs in', async ({ page }) => {
  const api = await FakeApi.start(page);
  await visit(page, `/reset-password?token=${LINK_TOKEN}`);
  await page.getByLabel('New Password').fill(NEW_PASSWORD);
  await page.getByLabel('Confirm Password').fill('Different456');
  await page.locator('button[type=submit]').click();
  await expect(page.getByText('Passwords do not match.')).toBeVisible();
  expect(api.requests).not.toContain('POST /auth/reset-password');

  await page.getByLabel('Confirm Password').fill(NEW_PASSWORD);
  await page.locator('button[type=submit]').click();
  await expect(page.getByText('Your password has been reset')).toBeVisible();

  await page.getByRole('link', { name: 'Sign In' }).click();
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password').fill(NEW_PASSWORD);
  await page.locator('button[type=submit]').click();
  // The default interface (#158).
  await page.waitForURL('**/office');
  api.expectNothingUnexpected();
});

test('a reset link that has expired says so', async ({ page }) => {
  const api = await FakeApi.start(page);
  await visit(page, '/reset-password?token=expired');
  await page.getByLabel('New Password').fill(NEW_PASSWORD);
  await page.getByLabel('Confirm Password').fill(NEW_PASSWORD);
  await page.locator('button[type=submit]').click();
  await expect(page.getByText('This reset link is invalid, has expired or has already been used.')).toBeVisible();
  api.expectNothingUnexpected();
});

test('a reset page opened without a link offers a new one', async ({ page }) => {
  const api = await FakeApi.start(page);
  await visit(page, '/reset-password');
  await page.getByRole('link', { name: 'Request a new reset link' }).click();
  await page.waitForURL('**/forgot-password');
  api.expectNothingUnexpected();
});

for (const [name, query, message] of [
  ['verifies the address', `?token=${LINK_TOKEN}`, 'Your email has been verified!'],
  ['that has expired says so', '?token=expired', 'Invalid or expired verification link.'],
  ['without its token says so', '', 'Missing verification token.'],
]) {
  test(`a verification link ${name}`, async ({ page }) => {
    const api = await FakeApi.start(page);
    await visit(page, `/verify-email${query}`);
    await expect(page.getByText(message)).toBeVisible();
    api.expectNothingUnexpected();
  });
}
