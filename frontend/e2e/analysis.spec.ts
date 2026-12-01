/** Signing up, running an analysis and reading its report. */
import { expect, test, type Page } from '@playwright/test';
import { EMAIL, FakeApi, PASSWORD } from './api';

async function analyse(page: Page) {
  await page.getByPlaceholder('e.g., AAPL or BRK.B').fill('aapl');
  await page.getByRole('button', { name: 'Analyze' }).click();
  await expect(page.getByText('Analysis in progress')).toBeVisible();
}

test('from signing up to reading a report', async ({ page }) => {
  const api = await FakeApi.start(page);
  // The 502 is what a deploy looks like. The analysis carries on without it.
  api.checks = ['gathering_data', 502, 'generating_report', 'complete'];

  await page.goto('/register');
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

  await page.waitForURL('**/report/7', { timeout: 40_000 });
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
  expect(api.requests.filter((name) => name === 'GET /analysis/5')).toHaveLength(4);
  api.expectNothingUnexpected();
});

test('an analysis that fails says why, and another can be started', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  api.checks = ['failed'];
  await page.goto('/dashboard');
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
  await page.goto('/dashboard');
  await analyse(page);
  await expect(page.getByText('An error occurred while checking')).toBeVisible({
    timeout: 15_000,
  });
  await page.waitForTimeout(6_000); // longer than the wait between checks
  expect(api.requests.filter((name) => name === 'GET /analysis/5')).toHaveLength(1);
});
