/** The pricing page in the office (#156). Its plans and checkout are classic's own. */
import { expect, test } from '@playwright/test';
import { chooseInterface, FakeApi, visit } from './api';

test('the pricing page is in the office, with both plans and what each has', async ({ page }) => {
  const api = await FakeApi.start(page);
  await visit(page, '/pricing');
  await expect(page.locator('h1')).toHaveText('Pricing');
  await expect(page.getByRole('heading', { name: 'Free' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Premium' })).toBeVisible();
  await expect(page.getByText('$20')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Get started' })).toHaveAttribute('href', '/register');
  const reports = page.getByRole('table', { name: /Stock Analysis/ });
  await expect(reports.getByRole('row', { name: /Stock Analysis Reports 3\/day Unlimited/ })).toBeVisible();

  // Signed out, Subscribe asks them to log in first.
  await page.getByRole('button', { name: 'Subscribe' }).click();
  await expect(page.getByText('Please log in to subscribe.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Classic view' })).toBeVisible();
  api.expectNothingUnexpected();
});

test('signed in, Subscribe opens the page that the server names', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await page.route('**/api/v1/stripe/create-checkout-session', (route) =>
    route.fulfill({ json: { url: '/pricing?paying=yes' } })
  );
  await visit(page, '/pricing');
  await expect(page.getByRole('link', { name: 'Back to the office' })).toHaveAttribute('href', '/office');
  await page.getByRole('button', { name: 'Subscribe' }).click();
  await expect(page).toHaveURL(/\/pricing\?paying=yes$/);
  api.expectNothingUnexpected();
});

test('in classic, the pricing page keeps its own look', async ({ page }) => {
  const api = await FakeApi.start(page);
  await chooseInterface(page, 'classic');
  await visit(page, '/pricing');
  await expect(page.locator('h1')).toHaveText('Plans for every Investor');
  await expect(page.getByRole('link', { name: 'Office view' })).toBeVisible();
  api.expectNothingUnexpected();
});
