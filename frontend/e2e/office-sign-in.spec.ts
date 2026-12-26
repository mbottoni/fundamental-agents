/** Signing up and in, in the office (#156). What the forms do is classic's own. */
import { expect, test } from '@playwright/test';
import { chooseInterface, EMAIL, FakeApi, LINK_TOKEN, PASSWORD, visit } from './api';

test('in the office, signing up then in opens the office', async ({ page }) => {
  const api = await FakeApi.start(page);
  await visit(page, '/register');
  await expect(page.locator('h1')).toHaveText('Sign up');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password', { exact: true }).fill('short');
  await page.getByLabel('Confirm Password').fill('short');
  await page.getByRole('button', { name: 'Create Account' }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'Password must be at least 8 characters long.' })).toBeVisible();

  await page.getByLabel('Password', { exact: true }).fill(PASSWORD);
  await page.getByLabel('Confirm Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Create Account' }).click();
  await page.waitForURL('**/login');
  await expect(page.locator('h1')).toHaveText('Sign in');

  // Password managers look for these.
  await expect(page.getByLabel('Email')).toHaveAttribute('autocomplete', 'email');
  await expect(page.getByLabel('Password')).toHaveAttribute('autocomplete', 'current-password');
  await page.getByLabel('Password').fill('wrong-password');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByRole('button', { name: 'Sign In' }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'Incorrect email or password.' })).toBeVisible();
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign In' }).click();
  await page.waitForURL('**/office');
  api.expectNothingUnexpected();
});

test('in classic, the sign-in pages keep their own look', async ({ page }) => {
  const api = await FakeApi.start(page);
  await chooseInterface(page, 'classic');
  await visit(page, '/login');
  await expect(page.locator('h1')).toHaveText('Welcome back');
  await expect(page.getByRole('link', { name: 'Office view' })).toBeVisible();
  await visit(page, '/register');
  await expect(page.locator('h1')).toHaveText('Create your account');
  api.expectNothingUnexpected();
});

test('in the office, a reset link sets a new password, and a bad one says so', async ({ page }) => {
  const api = await FakeApi.start(page);
  await visit(page, `/reset-password?token=${LINK_TOKEN}`);
  await expect(page.locator('h1')).toHaveText('New password');
  await page.getByLabel('New Password').fill('NewPass12345');
  await page.getByLabel('Confirm Password').fill('NewPass12345');
  await page.getByRole('button', { name: 'Reset Password' }).click();
  await expect(page.getByText('Your password has been reset successfully.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Sign In' })).toHaveAttribute('href', '/login');

  await visit(page, '/reset-password?token=used');
  await page.getByLabel('New Password').fill('NewPass12345');
  await page.getByLabel('Confirm Password').fill('NewPass12345');
  await page.getByRole('button', { name: 'Reset Password' }).click();
  await expect(page.getByText('This reset link is invalid, has expired or has already been used.')).toBeVisible();

  await visit(page, '/reset-password');
  await expect(page.getByRole('link', { name: 'Request a new reset link' })).toBeVisible();
  api.expectNothingUnexpected();
});

test('in the office, asking for a reset link and verifying an address', async ({ page }) => {
  const api = await FakeApi.start(page);
  await page.route('**/api/v1/auth/forgot-password', (route) => route.fulfill({ json: { message: 'Sent.' } }));
  await visit(page, '/forgot-password');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByRole('button', { name: 'Send Reset Link' }).click();
  await expect(page.getByText(`If an account exists with ${EMAIL}, a reset link has been sent.`)).toBeVisible();

  await visit(page, `/verify-email?token=${LINK_TOKEN}`);
  await expect(page.locator('h1')).toHaveText('Email Verified!');
  await expect(page.getByRole('link', { name: 'Go to the office' })).toHaveAttribute('href', '/office');
  await visit(page, '/verify-email?token=old');
  await expect(page.locator('h1')).toHaveText('Verification Failed');
  api.expectNothingUnexpected();
});
