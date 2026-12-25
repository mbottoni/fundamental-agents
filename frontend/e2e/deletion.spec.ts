/** Deleting an account, with a made-up API. */
import { expect, test, type Page } from '@playwright/test';
import { EMAIL, PASSWORD, chooseInterface, FakeApi, visit } from './api';

const DELETE = 'POST /auth/delete-account';

/** The account page under test. Both interfaces have one (#155). */
let ACCOUNT = '/account';

/** To the account page from the dashboard, without loading the page again. */
async function toAccount(page: Page) {
  if (ACCOUNT === '/account') {
    await page.getByRole('link', { name: 'Account', exact: true }).click();
  } else {
    await page.evaluate(
      (to) => (window as unknown as { next: { router: { push: (p: string) => void } } }).next.router.push(to),
      ACCOUNT
    );
  }
  await page.waitForURL(`**${ACCOUNT}`);
}

async function openForm(page: Page): Promise<FakeApi> {
  const api = await FakeApi.start(page);
  api.allowSignIn();
  const classic = ACCOUNT === '/account';
  await chooseInterface(page, classic ? 'classic' : 'office');
  await visit(page, '/login');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.locator('button[type=submit]').click();
  await page.waitForURL(classic ? '**/dashboard' : '**/office');
  await toAccount(page);
  await page.getByRole('button', { name: 'Delete my account' }).click();
  return api;
}

const card = (page: Page) =>
  page.locator('section', { has: page.getByRole('heading', { name: 'Delete your account' }) });
const field = (page: Page) => card(page).getByLabel('Your password, to confirm');
const submit = (page: Page) => card(page).getByRole('button', { name: 'Delete permanently' });
const tokens = (page: Page) =>
  page.evaluate(() => [localStorage.getItem('token'), localStorage.getItem('refresh_token')]);

for (const where of ['/account', '/office/account']) {
  test.describe(where, () => {
    test.beforeEach(() => {
      ACCOUNT = where;
    });

    test('it says what happens, and opening the form or changing your mind deletes nothing', async ({
      page,
    }) => {
      const api = await openForm(page);
      for (const text of [
        'This cannot be undone.', 'download your data first', 'no automatic refund',
        'your account is not deleted', 'Stripe keeps its own payment records',
        'normally within 60 days',
      ]) {
        await expect(card(page)).toContainText(text);
      }
      await expect(field(page)).toBeFocused();
      await field(page).fill(PASSWORD);
      await card(page).getByRole('button', { name: 'Keep my account' }).click();
      await expect(field(page)).toHaveCount(0);

      // The password is not kept, and the form cannot be sent without one.
      await card(page).getByRole('button', { name: 'Delete my account' }).click();
      await expect(field(page)).toHaveValue('');
      await submit(page).click();
      await expect(field(page)).toBeFocused();
      expect(api.requests).not.toContain(DELETE);
      api.expectNothingUnexpected();
    });

    test('it signs this browser out, and loads the site again to clear its memory', async ({ page }) => {
      const api = await openForm(page);
      await page.evaluate(() => Object.assign(window, { sameMemory: true }));
      await field(page).fill(PASSWORD);
      await submit(page).click();
      await page.waitForURL('**/account-deleted');
      await expect(page.getByRole('heading', { name: 'Your account has been deleted' })).toBeVisible();
      expect(await tokens(page)).toEqual([null, null]);
      expect(await page.evaluate(() => 'sameMemory' in window)).toBe(false);
      expect(api.requests.filter((name) => name === DELETE)).toHaveLength(1);
      // Going back does not show the account again.
      await page.goBack();
      await expect(page.getByText(`Signed in as ${EMAIL}`)).toHaveCount(0);
      api.expectNothingUnexpected();
    });

    test('a wrong password deletes nothing, signs nobody out, and can be tried again', async ({
      page,
    }) => {
      const api = await openForm(page);
      const before = await tokens(page);
      await field(page).fill('WrongPass123');
      await submit(page).click();
      await expect(card(page).getByRole('alert')).toHaveText('Your password is not correct.');
      await expect(field(page)).toHaveValue('');
      expect(await tokens(page)).toEqual(before);
      await expect(page).toHaveURL(/\/account$/);

      await field(page).fill(PASSWORD);
      await submit(page).click();
      await page.waitForURL('**/account-deleted');
      api.expectNothingUnexpected();
    });

    test('it cannot be sent twice, or left, while it is being done', async ({ page }) => {
      const api = await openForm(page);
      const release = api.hold(DELETE);
      await field(page).fill(PASSWORD);
      await submit(page).click();
      await expect(card(page).getByRole('status')).toContainText('Please keep this page open.');
      for (const name of ['Deleting…', 'Keep my account']) {
        await expect(card(page).getByRole('button', { name })).toBeDisabled();
      }
      await expect(field(page)).toBeDisabled();
      release();
      await page.waitForURL('**/account-deleted');
      expect(api.requests.filter((name) => name === DELETE)).toHaveLength(1);
      api.expectNothingUnexpected();
    });

    test('when Stripe does not confirm, it says what the API says', async ({ page }) => {
      const api = await openForm(page);
      const before = await tokens(page);
      api.failing.set(DELETE, 502);
      await field(page).fill(PASSWORD);
      await submit(page).click();
      await expect(card(page).getByRole('alert')).toHaveText('An error.');
      expect(await tokens(page)).toEqual(before);
      await expect(page).toHaveURL(/\/account$/);
      api.expectNothingUnexpected();
    });

    for (const problem of ['cannot connect', 500, 503, 504, 'a 502 from the proxy'] as const) {
      test(`it does not guess whether it worked: ${problem}`, async ({ page }) => {
        const api = await openForm(page);
        const before = await tokens(page);
        if (problem === 'cannot connect') api.unreachable.add(DELETE);
        else if (typeof problem === 'number') api.failing.set(DELETE, problem);
        else {
          api.failing.set(DELETE, 502);
          api.withoutMessage.add(DELETE);
        }
        await field(page).fill(PASSWORD);
        await submit(page).click();
        await expect(card(page).getByRole('alert')).toContainText(
          'We could not tell whether your account was deleted.'
        );
        expect(await tokens(page)).toEqual(before);
        await expect(page).toHaveURL(/\/account$/);
        expect(api.requests.filter((name) => name === DELETE)).toHaveLength(1); // not sent again
        api.expectNothingUnexpected();
      });
    }
  });
}
