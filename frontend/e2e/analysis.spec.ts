/** Signing up, running an analysis and reading its report. */
import { expect, test, type Page } from '@playwright/test';
import { chooseInterface, EMAIL, FakeApi, PASSWORD, visit } from './api';

async function analyse(page: Page) {
  await page.getByPlaceholder('e.g., AAPL or BRK.B').fill('aapl');
  await page.getByRole('button', { name: 'Analyze' }).click();
}

test('from signing up to reading a report', async ({ page }) => {
  const api = await FakeApi.start(page);
  // The 502 is what a deploy looks like. The analysis carries on without it.
  api.checks = ['gathering_data', 502, 'generating_report', 'complete'];

  // In classic. Signing in opens the office otherwise (#158).
  await chooseInterface(page, 'classic');
  await visit(page, '/register');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password', { exact: true }).fill(PASSWORD);
  await page.getByLabel('Confirm Password').fill(PASSWORD);
  await page.locator('button[type=submit]').click();

  await page.waitForURL('**/login');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.locator('button[type=submit]').click();

  await page.waitForURL('**/dashboard');
  await expect(page.getByText('0/3 analyses used today')).toBeVisible();
  await analyse(page);
  const progress = page.getByRole('status');
  await expect(progress).toContainText('gathering data');
  await expect(page.getByPlaceholder('e.g., AAPL or BRK.B')).toBeDisabled();
  await expect(progress).toContainText('writing the report', { timeout: 20_000 });

  await page.waitForURL('**/report/7', { timeout: 20_000 });
  await expect(page.getByRole('heading', { name: 'AAPL report' })).toBeVisible();
  // A Markdown table, which showed as rows of pipes before remark-gfm.
  await expect(page.getByRole('cell', { name: '30.1' }).first()).toBeVisible();
  await expect(page.locator('#viz-price svg.recharts-surface')).toBeVisible();

  const prices = page.locator('#viz-price');
  await prices.getByText('Show as a table').click();
  await expect(prices.getByRole('row')).toHaveCount(253); // a year and the headings
  // Small segments used to show as $0.00B.
  const products = page.locator('#viz-rev-product');
  await products.getByText('Show as a table').click();
  await expect(products.getByRole('row', { name: /^Other/ })).toContainText('$200K');

  expect(api.requests.filter((name) => name === 'POST /analysis/')).toHaveLength(1);
  // The first check does not wait, so that a page opened during an analysis
  // is up to date at once.
  expect(api.waits).toEqual([null, 'gathering_data', 'gathering_data', 'generating_report']);
  api.expectNothingUnexpected();
});

test('an analysis that fails says why, and another can be started', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  api.checks = ['failed'];
  await visit(page, '/dashboard');
  await analyse(page);
  await expect(page.getByText('No statements were found.').first()).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByRole('button', { name: 'Analyze' })).toBeEnabled();
  api.expectNothingUnexpected();
});

test('an analysis that no longer exists is not checked over and over', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  api.checks = [404];
  await visit(page, '/dashboard');
  await analyse(page);
  await expect(page.getByText('An error occurred while checking')).toBeVisible({
    timeout: 15_000,
  });
  await page.waitForTimeout(6_000); // longer than the wait between checks
  expect(api.requests.filter((name) => name === 'GET /analysis/5')).toHaveLength(1);
});

test('an analysis is still followed after a reload, without getting in the way', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  api.checks = ['analyzing'];
  await visit(page, '/dashboard');
  await analyse(page);
  const progress = page.getByRole('status');
  await expect(progress).toContainText('analysing the figures');

  await page.reload();
  await expect(progress).toContainText('AAPL: analysing the figures');
  // A stuck analysis must not stop someone starting another.
  await expect(page.getByPlaceholder('e.g., AAPL or BRK.B')).toBeEnabled();

  api.checks = ['complete'];
  await expect(page.getByRole('link', { name: 'View Report' })).toBeVisible({ timeout: 15_000 });
  await expect(progress).toBeEmpty();
  // It finished, but nobody asked to leave the page.
  expect(new URL(page.url()).pathname).toBe('/dashboard');
  api.expectNothingUnexpected();
});

test('leaving the dashboard stops the checks', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  api.checks = ['analyzing'];
  await visit(page, '/dashboard');
  await analyse(page);
  await expect(page.getByRole('status')).toContainText('AAPL: analysing the figures');
  await page.getByRole('link', { name: 'Portfolio' }).click();
  await page.waitForURL('**/portfolio');
  const checks = api.waits.length;
  await page.waitForTimeout(6_000); // longer than the wait between checks
  expect(api.waits).toHaveLength(checks);
});
