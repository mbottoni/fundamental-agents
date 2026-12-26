/** The home page in the office, with its made-up demo (#156). */
import { expect, test } from '@playwright/test';
import { chooseInterface, FakeApi, visit } from './api';

test('the home page is the office, and its demo is labelled as made up', async ({ page }) => {
  const api = await FakeApi.start(page);
  await visit(page, '/');
  await expect(page.locator('h1')).toHaveText('StockAnalyzer');
  await expect(page.getByText(/A demo, with a made-up company called Example Co\./)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Start now for free' })).toHaveAttribute(
    'href', '/register'
  );
  // It moves on by itself, and stops when paused.
  const sentence = page.locator('#demo-now');
  const first = await sentence.innerText();
  await expect(sentence).not.toHaveText(first, { timeout: 5_000 });
  await page.getByRole('button', { name: 'Pause the demo' }).click();
  const paused = await sentence.innerText();
  await page.waitForTimeout(2_500);
  await expect(sentence).toHaveText(paused);
  await expect(page.getByRole('button', { name: 'Play the demo' })).toBeVisible();
  api.expectNothingUnexpected();
});

test('with reduced motion the demo is still until someone plays it', async ({ browser }) => {
  const context = await browser.newContext({ reducedMotion: 'reduce', baseURL: 'http://localhost:3210' });
  const page = await context.newPage();
  const api = await FakeApi.start(page);
  await visit(page, '/');
  await expect(page.getByText('Receptionist: Taking the request for Example Co.')).toBeVisible();
  await page.waitForTimeout(2_500);
  await expect(page.getByText('Receptionist: Taking the request for Example Co.')).toBeVisible();
  await page.getByRole('button', { name: 'Play the demo' }).click();
  await expect(page.getByText('Records clerk: Getting the filings from the SEC.')).toBeVisible();
  api.expectNothingUnexpected();
  await context.close();
});

test('each place in the demo says what it is for', async ({ page }) => {
  const api = await FakeApi.start(page);
  await visit(page, '/');
  await page.locator('[data-place="value"]').click();
  const window = page.getByRole('dialog', { name: 'Valuation analyst' });
  await expect(window).toContainText('discounted cash flow');
  await page.keyboard.press('Escape');
  await expect(window).toHaveCount(0);
  await page.locator('[data-place="board"]').click();
  await expect(page.getByRole('dialog', { name: 'Alerts' })).toContainText(
    'New reports do not raise any.'
  );
  api.expectNothingUnexpected();
});

test('the home page switches to classic and back', async ({ page }) => {
  const api = await FakeApi.start(page);
  await visit(page, '/');
  await page.getByRole('link', { name: 'Classic view' }).click();
  await expect(page).toHaveURL('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Company reports\s*from SEC filings/);
  await expect(page.getByText('Example Co.')).toHaveCount(0);
  await page.getByRole('link', { name: 'Office view' }).click();
  await expect(page.getByText(/made-up company called Example Co\./)).toBeVisible();
  api.expectNothingUnexpected();
});

test('classic visitors keep today’s home page', async ({ page }) => {
  await FakeApi.start(page);
  await chooseInterface(page, 'classic');
  await visit(page, '/');
  await expect(page.getByRole('link', { name: 'Stock Screener' }).first()).toBeVisible();
});
