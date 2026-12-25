/** Your desk in the office (#154): private prices, holdings and calls. */
import { expect, test, type Page } from '@playwright/test';
import { EMAIL, FakeApi, PASSWORD, visit } from './api';

/** Moves within the page, so that what it has in memory stays. */
const goTo = (page: Page, path: string) =>
  page.evaluate(
    (to) => (window as unknown as { next: { router: { push: (p: string) => void } } }).next.router.push(to),
    path
  );

test('the next user on the same tab never sees the last one\'s holdings', async ({ page }) => {
  const api = await FakeApi.start(page);
  api.allowSignIn();
  await api.signIn(page);
  await visit(page, '/office/desk');
  const holding = page.getByRole('heading', { name: 'AAPL' });
  await expect(holding).toBeVisible();
  await page.evaluate(() => Object.assign(window, { sameTab: true }));

  await page.getByRole('button', { name: 'Log Out' }).click();
  await page.waitForURL(/\/login/);
  api.userId = 2;
  const release = api.hold('GET /portfolio/');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.locator('button[type=submit]').click();
  await page.waitForURL('**/office');
  await goTo(page, '/office/desk');
  await page.waitForURL('**/office/desk');
  await expect(page.getByText('Loading…')).toBeVisible();
  await expect(holding).toHaveCount(0);

  release();
  await expect(page.getByText('You have no holdings yet')).toBeVisible();
  await expect(holding).toHaveCount(0);
  expect(await page.evaluate(() => 'sameTab' in window)).toBe(true);
  api.expectNothingUnexpected();
});

test('deleted prices go at once, even if the rating cannot be loaded again', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await visit(page, '/office/rating/AAPL');
  await expect(page.getByText('Your call')).toBeVisible();

  api.failing.set('GET /ratings/AAPL', 500);
  page.on('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Delete my prices' }).click();
  await expect(page.getByText('Your call')).toHaveCount(0);
  await expect(page.getByText('$250')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Business' })).toBeVisible();
  expect(api.requests).toContain('DELETE /ratings/AAPL/price');
  api.expectNothingUnexpected();
});

test('the desk has the portfolio and the ratings, and says that it is private', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await visit(page, '/office');
  await page.locator('[data-place="mine"]').click();
  await expect(page).toHaveURL(/\/office\/desk$/);
  await expect(page.getByText('Only you can see what is at your desk.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'AAPL' })).toBeVisible();
  await expect(page.getByText(/left out/i).first()).toBeVisible();

  await page.getByRole('tab', { name: 'Ratings' }).click();
  await page.getByLabel('Ticker').fill('aapl');
  await page.getByLabel('Ticker').press('Enter');
  await expect(page).toHaveURL(/\/office\/rating\/AAPL$/);
  await expect(page.getByText('Your call')).toBeVisible();
  await expect(page.getByText('has not been tested against later returns')).toBeVisible();
  await page.getByRole('link', { name: 'Your desk' }).click();
  await expect(page).toHaveURL(/\/office\/desk$/);
  api.expectNothingUnexpected();
});

for (const [where, path] of [['the office', '/office/rating/AAPL'], ['classic', '/rating/AAPL']]) {
  test(`a price typed for one company is not kept for the next, in ${where}`, async ({ page }) => {
    const api = await FakeApi.start(page);
    await api.signIn(page);
    await visit(page, path);
    const price = page.getByLabel('Price per share, in US dollars');
    await price.fill('123.45');
    await page.getByLabel('Ticker').fill('msft');
    await page.getByLabel('Ticker').press('Enter');
    await expect(page).toHaveURL(/\/MSFT$/);
    await expect(page.getByRole('heading', { name: /MSFT rating/i })).toBeVisible();
    await expect(price).toHaveValue('');
    expect(api.requests.filter((name) => name.startsWith('PUT') || name.startsWith('POST'))).toEqual([]);
    api.expectNothingUnexpected();
  });
}

test('the classic pages are still there, at the same addresses', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await visit(page, '/portfolio');
  await expect(page.getByRole('heading', { name: 'Your portfolio' })).toBeVisible();
  await visit(page, '/rating/AAPL');
  await expect(page.getByText('Your call')).toBeVisible();
  await expect(page.getByText('Reports still use the old score')).toHaveCount(0);
  api.expectNothingUnexpected();
});
