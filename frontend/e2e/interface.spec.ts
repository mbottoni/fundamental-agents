/**
 * The office is the default, and classic is one click away (#158). The choice
 * is kept in the browser, and both interfaces keep their addresses.
 */
import { expect, test, type Page } from '@playwright/test';
import { chooseInterface, EMAIL, FakeApi, PASSWORD } from './api';
import { UI_COOKIE } from '../src/lib/ui';

test.use({ contextOptions: { reducedMotion: 'reduce' } });

const saved = async (page: Page) =>
  (await page.context().cookies()).find((cookie) => cookie.name === UI_COOKIE)?.value;

test('the office is the default, and old classic links open the same page there', async ({
  page,
}) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  for (const [from, to] of [
    ['/dashboard', '/office'],
    ['/report/7', '/office/report/7'],
    ['/rating/AAPL', '/office/rating/AAPL'],
    ['/portfolio', '/office/desk'],
    ['/alerts', '/office/alerts'],
    ['/account?from=email', '/office/account?from=email'],
  ]) {
    await page.goto(from);
    await expect(page).toHaveURL(new RegExp(`${to.replace('?', '\\?')}$`));
  }
  // What only classic has stays open, in classic.
  await page.goto('/screener');
  await expect(page).toHaveURL(/\/screener$/);
  api.expectNothingUnexpected();
});

test('classic can be chosen and back, on the same page, and stays chosen', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await page.goto('/office/report/7');
  await page.getByRole('link', { name: 'Classic view' }).click();
  await expect(page).toHaveURL(/\/report\/7$/);
  // Classic's menu, which has the way back.
  await expect(page.getByRole('link', { name: 'Office view' })).toBeVisible();
  expect(await saved(page)).toBe('classic');

  await page.reload();
  await expect(page).toHaveURL(/\/report\/7$/);
  // An office address now opens classic, as a classic one opened the office.
  await page.goto('/office');
  await expect(page).toHaveURL(/\/dashboard$/);

  await page.getByRole('link', { name: 'Office view' }).click();
  await expect(page).toHaveURL(/\/office$/);
  expect(await saved(page)).toBe('office');
  // The token was kept: still signed in.
  await expect(page.getByLabel('Which company?')).toBeVisible();
  api.expectNothingUnexpected();
});

test('the account page says which one is shown, and changes it', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await page.goto('/office/account');
  await expect(page.getByText('This browser shows the office.')).toBeVisible();
  await page.getByRole('link', { name: 'Use the classic interface' }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByText('This browser shows the classic interface.')).toBeVisible();
  await page.getByRole('link', { name: 'Use the office' }).click();
  await expect(page).toHaveURL(/\/office\/account$/);
  api.expectNothingUnexpected();
});

test('signing out keeps the choice, and signing in opens it', async ({ page }) => {
  const api = await FakeApi.start(page);
  api.allowSignIn();
  await chooseInterface(page, 'classic');
  await page.goto('/login');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.locator('button[type=submit]').click();
  await page.waitForURL('**/dashboard');
  await page.getByRole('button', { name: 'Log Out' }).click();
  await page.waitForURL(/\/login/);
  expect(await saved(page)).toBe('classic');

  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.locator('button[type=submit]').click();
  await page.waitForURL('**/dashboard');
  api.expectNothingUnexpected();
});

test('a choice that cannot be read is the office', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  const url = test.info().project.use.baseURL!;
  await page.context().addCookies([{ name: UI_COOKIE, value: 'something else', url }]);
  await page.goto('/dashboard');
  await expect(page).toHaveURL(/\/office$/);
  api.expectNothingUnexpected();
});

test('a browser that keeps no cookies still gets the office, and nothing loops', async ({
  page,
}) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  // As if the browser refused the cookie: the same answer, without it.
  await page.route('**/interface/**', (route) =>
    route.fulfill({ status: 303, headers: { location: '/dashboard' } })
  );
  await page.goto('/office');
  await page.locator('summary').click();
  await page.getByRole('link', { name: 'Classic view' }).click();
  await expect(page).toHaveURL(/\/office$/);
  await expect(page.getByLabel('Which company?')).toBeVisible();
  api.expectNothingUnexpected();
});

test('the switch never sends anyone to another site', async ({ page }) => {
  for (const next of ['//example.com/', 'https://example.com/', '/\\example.com/']) {
    await page.goto(`/interface/classic?next=${encodeURIComponent(next)}`);
    expect(new URL(page.url()).host).toBe(new URL(test.info().project.use.baseURL!).host);
  }
});
