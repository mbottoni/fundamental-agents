/** The plan and subscriptions on the Account page. */
import { expect, test, type Page } from '@playwright/test';
import type { AccountSubscription, SubscriptionView } from '../src/types';
import { FakeApi, visit } from './api';
import { problems } from './axe';

const END = '2027-01-05T12:00:00Z';

/** The account page under test. Both interfaces have one (#155). */
let ACCOUNT = '/account';

async function open(page: Page, subscription: AccountSubscription): Promise<FakeApi> {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  api.subscription = subscription;
  await visit(page, ACCOUNT);
  await expect(plan(page)).toContainText(subscription.plan === 'premium' ? 'Premium' : 'Free');
  return api;
}

const plan = (page: Page) =>
  page.locator('section', { has: page.getByRole('heading', { name: 'Your plan' }) });
const manage = (page: Page) => plan(page).getByRole('button');
const one = (status: string, end: string | null = END): SubscriptionView => ({
  status,
  period_end: end,
});

for (const where of ['/account', '/office/account']) {
  test.describe(where, () => {
    test.beforeEach(() => {
      ACCOUNT = where;
    });

    test('a free account has no button, only a link to what Premium has', async ({ page }) => {
      const api = await open(page, { plan: 'free', by_address: false, pages: [] });
      await expect(plan(page).getByRole('link', { name: 'See what Premium has' })).toBeVisible();
      await expect(manage(page)).toHaveCount(0);
      await expect(plan(page)).not.toContainText('Stripe');
      api.expectNothingUnexpected();
    });

    test('Premium without a payment never looks like something being charged', async ({ page }) => {
      const api = await open(page, { plan: 'premium', by_address: true, pages: [] });
      await expect(plan(page)).toContainText('You were given Premium, so there is no payment for it.');
      await expect(manage(page)).toHaveCount(0);
      await expect(plan(page)).not.toContainText('Paid');
      api.expectNothingUnexpected();
    });

    test('Premium we cannot explain is not said to be free', async ({ page }) => {
      const api = await open(page, { plan: 'premium', by_address: false, pages: [] });
      await expect(plan(page)).toContainText('We have no subscription on record for it.');
      await expect(plan(page)).not.toContainText(/given|no payment/);
      api.expectNothingUnexpected();
    });

    test('being given Premium does not hide a subscription that is charged', async ({ page }) => {
      const api = await open(page, {
        plan: 'premium', by_address: true,
        pages: [{ subscription: 4, subscriptions: [one('active')] }],
      });
      await expect(plan(page)).toContainText('you also have a subscription, which can still be charged');
      await expect(plan(page)).not.toContainText('there is no payment for it');
      await expect(manage(page)).toHaveText('Manage my subscription');
      api.expectNothingUnexpected();
    });

    for (const [status, text, dated] of [
      ['active', 'Active. Paid until', true],
      ['trialing', 'Free trial until', true],
      ['past_due', 'A payment is late', false],
      ['unpaid', 'Payments have failed', false],
      ['paused', 'This subscription is paused', false],
      ['incomplete', 'The first payment has not gone through', false],
      ['one added later', 'We cannot show how this subscription is doing', false],
    ] as const) {
      test(`a subscription that is "${status}" says so, and its date only if it is right`, async ({
        page,
      }) => {
        const api = await open(page, {
          plan: dated ? 'premium' : 'free', by_address: false,
          pages: [{ subscription: 4, subscriptions: [one(status)] }],
        });
        await expect(plan(page)).toContainText(text);
        // Otherwise it can be the end of a period that nobody has paid for.
        if (dated) await expect(plan(page)).toContainText('2027');
        else await expect(plan(page)).not.toContainText('2027');
        await expect(plan(page)).not.toContainText(/next payment|renews/i);
        await expect(plan(page).getByRole('link')).toHaveCount(0); // not an offer to pay again
        api.expectNothingUnexpected();
      });
    }

    test('each of two customers has its own page, and paying twice is made clear', async ({ page }) => {
      const api = await open(page, {
        plan: 'premium', by_address: false,
        pages: [
          { subscription: 4, subscriptions: [one('active'), one('paused', null)] },
          { subscription: 9, subscriptions: [one('trialing', null)] },
        ],
      });
      await expect(plan(page)).toContainText('You have 3 subscriptions, and each one can be charged.');
      for (const text of ['1. Active.', '2. This subscription is paused', '3. Free trial.']) {
        await expect(plan(page).getByText(text)).toBeVisible();
      }
      await expect(manage(page)).toHaveText([
        'Manage my subscription (page 1 of 2)',
        'Manage my subscription (page 2 of 2)',
      ]);
      expect(await problems(page)).toEqual([]);

      await manage(page).nth(1).click();
      await page.waitForURL(/from=stripe/);
      expect(api.portals).toEqual([{ subscription: 9 }]);
      api.expectNothingUnexpected();
    });

    test('past payments can be seen after a subscription ends', async ({ page }) => {
      const api = await open(page, {
        plan: 'free', by_address: false, pages: [{ subscription: null, subscriptions: [] }],
      });
      await expect(plan(page)).toContainText('Your subscription has ended.');
      await expect(plan(page).getByRole('link', { name: 'See what Premium has' })).toBeVisible();
      await expect(manage(page)).toHaveText('See my past payments');
      await manage(page).click();
      await page.waitForURL(/from=stripe/);
      expect(api.portals).toEqual([{ subscription: null }]);
      api.expectNothingUnexpected();
    });

    test('a page that cannot be opened says so, and can be tried again', async ({ page }) => {
      const api = await open(page, {
        plan: 'premium', by_address: false,
        pages: [{ subscription: 4, subscriptions: [one('active')] }],
      });
      api.failing.set('POST /stripe/portal-session', 502);
      await manage(page).click();
      await expect(plan(page).getByRole('alert')).toHaveText('An error.');
      await expect(page).toHaveURL(/\/account$/);

      api.failing.clear();
      await manage(page).click();
      await page.waitForURL(/from=stripe/);
      api.expectNothingUnexpected();
    });

    test('the button works again when the browser brings the page back', async ({ page }) => {
      const api = await open(page, {
        plan: 'premium', by_address: false,
        pages: [{ subscription: 4, subscriptions: [one('active')] }],
      });
      // As the page is left, on its way to Stripe's. A real "Back" may load it again.
      api.hold('POST /stripe/portal-session');
      await manage(page).click();
      await expect(manage(page)).toHaveText('Opening…');
      await expect(manage(page)).toBeDisabled();
      await page.evaluate(() =>
        window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
      );
      await expect(manage(page)).toHaveText('Manage my subscription');
      await expect(manage(page)).toBeEnabled();
      api.expectNothingUnexpected();
    });

    test('a plan that cannot be loaded does not hide the rest of the page', async ({ page }) => {
      const api = await FakeApi.start(page);
      await api.signIn(page);
      api.failing.set('GET /stripe/subscription', 500);
      await visit(page, ACCOUNT);
      await expect(plan(page).getByRole('button', { name: 'Try again' })).toBeVisible();
      // Nor look like an account with no plan.
      await expect(plan(page)).not.toContainText(/Free|Premium/);
      await expect(page.getByRole('button', { name: 'Change password' })).toBeVisible();

      api.failing.clear();
      await plan(page).getByRole('button', { name: 'Try again' }).click();
      await expect(plan(page)).toContainText('Free');
      api.expectNothingUnexpected();
    });
  });
}
