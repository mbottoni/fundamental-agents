/** The terms, privacy and method pages, and the notice on reports (#46). */
import { expect, test } from '@playwright/test';
import { chooseInterface, FakeApi } from './api';

for (const ui of ['office', 'classic'] as const) {
  test(`the three pages link to each other, and register links to two (${ui})`, async ({ page }) => {
    const api = await FakeApi.start(page);
    await chooseInterface(page, ui);
    await page.goto('/terms');
    await expect(page.locator('h1')).toHaveText('Terms of use');
    await expect(page.getByRole('heading', { name: 'Not investment advice' })).toBeVisible();
    await page.getByRole('link', { name: 'Privacy' }).click();
    await expect(page.locator('h1')).toHaveText('Privacy');
    await expect(page.getByText('Card details go to Stripe')).toBeVisible();
    await page.getByRole('link', { name: 'How reports are made' }).click();
    await expect(page.locator('h1')).toHaveText('How reports are made');
    await expect(page.getByText(/never holds a price or a call/)).toBeVisible();

    await page.goto('/register');
    await expect(page.getByRole('link', { name: 'terms', exact: true })).toHaveAttribute('href', '/terms');
    await expect(page.getByRole('link', { name: 'privacy', exact: true })).toHaveAttribute('href', '/privacy');
    for (const path of ['/', '/pricing']) {
      await page.goto(path);
      for (const name of ['Terms', 'Privacy', 'How reports are made']) {
        await expect(page.getByRole('link', { name, exact: true })).toBeVisible();
      }
    }
    api.expectNothingUnexpected();
  });
}
