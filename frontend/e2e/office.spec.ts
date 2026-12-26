/** Running an analysis in the office (#152), with the made-up API. */
import { expect, test, type Page } from '@playwright/test';
import { problems } from './axe';
import { FakeApi, visit } from './api';

const DONE = ['filings', 'business', 'value', 'figures', 'report'].map(
  (name) => [name, 'done'] as [never, 'done']
);

async function open(page: Page, set?: (api: FakeApi) => void): Promise<FakeApi> {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  set?.(api);
  await visit(page, '/office');
  await page.locator('[data-layout]').waitFor();
  return api;
}

async function ask(page: Page, ticker = 'aapl') {
  await page.getByLabel('Which company?').fill(ticker);
  await page.getByRole('button', { name: 'Start' }).click();
}

const status = (page: Page) => page.getByRole('status').filter({ hasText: /\S/ }).first();
const replay = (page: Page) => page.getByText('Replay: this step has already ended');
const place = (page: Page, id: string) => page.locator(`[data-place="${id}"]`);
const step = (page: Page, who: string) => page.locator('ol li').filter({ hasText: who });

/** The places whose name says that someone is working. */
const working = (page: Page) =>
  page
    .locator('[data-place]')
    .evaluateAll((all) =>
      all.filter((one) => one.getAttribute('aria-label')!.endsWith('Working')).map((one) => one.getAttribute('data-place'))
    );

test('a new report: the real wait is live, and what ended meanwhile is a labelled replay', async ({
  page,
}) => {
  const api = await open(page, (fake) => {
    fake.checks = [
      { status: 'gathering_data', steps: [['filings', 'working']] },
      { status: 'complete', steps: DONE },
    ];
  });
  await ask(page);

  // The SEC's wait is real, so it is not a replay and cannot be skipped.
  await expect(status(page)).toHaveText('AAPL: Records clerk: Getting the filings from the SEC.');
  await expect(replay(page)).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Skip the replay' })).toHaveCount(0);
  expect(await working(page)).toEqual(['records']);
  await expect(page.getByRole('button', { name: 'Working…' })).toBeDisabled();

  // The rest ended between two checks, so each is shown again, one at a time.
  await expect(status(page)).toHaveText('AAPL: Business analyst: Rating the business.', {
    timeout: 10_000,
  });
  await expect(replay(page)).toBeVisible();
  expect(await working(page)).toEqual(['business']);
  // The text says what is true: everything has ended.
  for (const who of ['Records clerk', 'Business analyst', 'Writer']) {
    await expect(step(page, who)).toContainText('Done');
  }
  await expect(page.getByRole('link', { name: 'Open the report' })).toHaveCount(0);
  await expect(status(page)).toHaveText('AAPL: Valuation analyst: Estimating its value.');

  await page.getByRole('button', { name: 'Skip the replay' }).click();
  await expect(status(page)).toHaveText('AAPL: Your report is ready.');
  await expect(replay(page)).toHaveCount(0);
  expect(await working(page)).toEqual([]);
  for (const who of ['Records clerk', 'Business analyst', 'Writer']) {
    await expect(step(page, who)).toContainText('Done');
  }
  // It does not leave the office by itself.
  expect(new URL(page.url()).pathname).toBe('/office');
  await page.getByRole('link', { name: 'Open the report' }).click();
  await expect(page).toHaveURL(/\/office\/report\/7$/);
  api.expectNothingUnexpected();
});

test('a report already on file: nobody pretends to work', async ({ page }) => {
  const api = await open(page, (fake) => (fake.onFile = true));
  await ask(page);
  await expect(status(page)).toContainText('We already had a report on AAPL');
  await expect(step(page, 'Records clerk')).toContainText('Not needed');
  await expect(replay(page)).toHaveCount(0);
  expect(await working(page)).toEqual([]);
  await expect(page.getByRole('link', { name: 'Open the report' })).toBeVisible();
  expect(api.requests.filter((name) => name === 'GET /analysis/5')).toEqual([]);
  api.expectNothingUnexpected();
});

test('a failure is shown at the desk where it happened, with the reason', async ({ page }) => {
  const api = await open(page, (fake) => {
    fake.checks = [{ status: 'failed', steps: [['filings', 'done'], ['business', 'failed']] }];
  });
  await ask(page);
  await expect(status(page)).toHaveText('AAPL: No statements were found.', { timeout: 10_000 });
  await expect(place(page, 'business')).toHaveAccessibleName(
    'Business: Business analyst. Has a problem'
  );
  await expect(step(page, 'Business analyst')).toContainText('Problem');
  await expect(step(page, 'Valuation analyst')).toContainText('Waiting');
  // Once, not also under the form.
  await expect(page.getByText('No statements were found.')).toHaveCount(1);
  await expect(page.getByRole('button', { name: 'Start' })).toBeEnabled();
  api.expectNothingUnexpected();
});

test('a try that will be tried again says so, and goes on', async ({ page }) => {
  const api = await open(page, (fake) => {
    fake.checks = [
      // One try has failed, and none has started since.
      { status: 'pending', steps: [], attempts: 1 },
      { status: 'gathering_data', steps: [['filings', 'working']], attempts: 2 },
    ];
  });
  await ask(page);
  await expect(status(page)).toHaveText(
    'AAPL: Something went wrong, so it is waiting to be tried again.'
  );
  expect(await working(page)).toEqual([]);
  await expect(status(page)).toContainText('Records clerk', { timeout: 10_000 });
  api.expectNothingUnexpected();
});

test('opened during an analysis, it shows where it is, without a replay or a locked desk', async ({
  page,
}) => {
  const api = await open(page, (fake) => {
    fake.checks = [{ status: 'analyzing', steps: [['filings', 'done'], ['business', 'working']] }];
  });
  await ask(page);
  await expect(status(page)).toContainText('Business analyst', { timeout: 10_000 });

  // Everything the page says from now on, to be sure that it never replays.
  await page.addInitScript(() => {
    const said: string[] = [];
    (window as unknown as { said: string[] }).said = said;
    new MutationObserver(() => {
      document.querySelectorAll('[role="status"]').forEach((one) => said.push(one.textContent ?? ''));
    }).observe(document, { subtree: true, childList: true, characterData: true });
  });
  const checks = api.waits.length;
  await page.reload();
  await expect(status(page)).toHaveText('AAPL: Business analyst: Rating the business.');
  await page.waitForTimeout(2_000); // longer than a replay
  const said = await page.evaluate(() => (window as unknown as { said: string[] }).said);
  expect(said.join(' ')).not.toMatch(/Records clerk|Replay/);
  await expect(replay(page)).toHaveCount(0);
  // At once: the first check after opening the page does not wait.
  expect(api.waits[checks]).toBeNull();
  await expect(page.getByRole('button', { name: 'Start' })).toBeEnabled();
  await expect(step(page, 'Records clerk')).toContainText('Done');
  api.expectNothingUnexpected();
});

test('a check that fails for now changes nothing', async ({ page }) => {
  const api = await open(page, (fake) => {
    fake.checks = [502, { status: 'complete', steps: DONE }];
  });
  await ask(page);
  await page.getByRole('button', { name: 'Skip the replay' }).click({ timeout: 15_000 });
  await expect(status(page)).toHaveText('AAPL: Your report is ready.');
  api.expectNothingUnexpected();
});

test('a lost connection is said once, and the office carries on when it is back', async ({
  page,
}) => {
  const api = await open(page, (fake) => {
    fake.checks = [
      { status: 'gathering_data', steps: [['filings', 'working']] },
      502,
      504,
      { status: 'analyzing', steps: [['filings', 'done'], ['business', 'working']] },
    ];
  });
  const lost = page.getByText('The connection to the site was lost');
  await ask(page);
  await expect(status(page)).toContainText('Records clerk');
  await expect(lost).toBeVisible({ timeout: 10_000 });
  // What it last knew stays, and it says that it may be out of date.
  await expect(status(page)).toContainText('Records clerk');
  await expect(lost).toHaveCount(0, { timeout: 15_000 });
  await expect(status(page)).toContainText('Business analyst');
  api.expectNothingUnexpected();
});

// The server's own words for each, from the records clerk's step.
for (const [problem, message] of [
  ['the SEC does not answer', "The SEC's filings could not be loaded just now. Please try again later."],
  ['filings are not set up', 'Company filings are not set up on this site, so it cannot make reports.'],
  ['a company has no filings', "No usable annual statements were found at the SEC for 'AAPL'. Check the ticker symbol."],
] as const) {
  test(`when ${problem}, the records clerk says so`, async ({ page }) => {
    const api = await open(page, (fake) => {
      fake.checks = [{ status: 'failed', steps: [['filings', 'failed']], message }];
    });
    await ask(page);
    await expect(status(page)).toHaveText(`AAPL: ${message}`, { timeout: 10_000 });
    await expect(place(page, 'records')).toHaveAccessibleName(
      'Records: Records clerk. Has a problem'
    );
    expect(await working(page)).toEqual([]);
    await expect(step(page, 'Business analyst')).toContainText('Waiting');
    api.expectNothingUnexpected();
  });
}

test('every place works, and the menu reaches the classic pages', async ({ page }) => {
  const api = await open(page);
  await place(page, 'front').click();
  await expect(page.getByLabel('Which company?')).toBeFocused();
  await place(page, 'value').click();
  await expect(page.getByRole('dialog', { name: 'Valuation analyst' })).toContainText(
    'Estimating its value. Now: waiting.'
  );
  await page.keyboard.press('Escape');
  await place(page, 'cabinet').click();
  await expect(page.getByRole('dialog', { name: 'Files' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(place(page, 'mine')).toHaveAttribute('href', '/office/desk');
  await page.locator('summary').click();
  await page.getByRole('navigation').getByRole('link', { name: 'Classic view' }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  api.expectNothingUnexpected();
});

test('the filing cabinet lists analyses with their state and date, and marks older reports', async ({
  page,
}) => {
  const api = await open(page, (fake) => {
    fake.earlier = [
      { id: 3, ticker: 'KO', status: 'complete', user_id: 1, created_at: '2026-06-01T12:00:00Z', report_id: 8, report_is_older: false },
      { id: 2, ticker: 'PEP', status: 'complete', user_id: 1, created_at: '2026-05-01T12:00:00Z', report_id: 7, report_is_older: true },
      { id: 1, ticker: 'MNST', status: 'failed', user_id: 1, created_at: '2026-04-01T12:00:00Z', report_id: null },
    ];
  });
  await place(page, 'cabinet').click();
  const files = page.getByRole('dialog', { name: 'Files' });
  const rows = files.getByRole('listitem');
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(0)).toContainText('KO, done');
  await expect(rows.nth(0)).not.toContainText('older');
  await expect(rows.nth(1)).toContainText('An older report');
  await expect(rows.nth(2)).toContainText('MNST, failed');
  await expect(rows.nth(2).getByRole('link')).toHaveCount(0);
  await rows.nth(1).getByRole('link', { name: 'Open the report' }).click();
  await expect(page).toHaveURL(/\/office\/report\/7$/);
  api.expectNothingUnexpected();
});

test('the board says how many alerts are unread, and goes to them', async ({ page }) => {
  const api = await open(page);
  const board = place(page, 'board');
  await expect(board).toHaveAccessibleName(/^Alerts, \d+ unread$/);
  await board.click();
  await expect(page).toHaveURL(/\/office\/alerts$/);
  await expect(page.getByText('New analyses do not raise alerts.')).toBeVisible();
  await expect(page.getByText('AAPL passed your target.')).toBeVisible();
  await page.getByRole('link', { name: 'Back to the office' }).click();
  await place(page, 'account').click();
  await expect(page).toHaveURL(/\/office\/account$/);
  await expect(page.getByRole('heading', { name: 'Delete your account' })).toBeVisible();
  api.expectNothingUnexpected();
});

test('a ticker that cannot be right is refused before anything is asked', async ({ page }) => {
  const api = await open(page);
  await ask(page, '.');
  await expect(page.locator('form').getByRole('alert')).toHaveText(
    'Please enter a valid ticker symbol (e.g. AAPL, BRK.B).'
  );
  expect(api.requests).not.toContain('POST /analysis/');
  api.expectNothingUnexpected();
});

test.describe('without motion', () => {
  test.use({ contextOptions: { reducedMotion: 'reduce' } });

  test('axe finds no problems, before, during and after', async ({ page }) => {
    const api = await open(page, (fake) => {
      fake.checks = [
        { status: 'analyzing', steps: [['filings', 'done'], ['business', 'working']] },
        { status: 'failed', steps: [['filings', 'done'], ['business', 'failed']] },
      ];
    });
    expect(await problems(page)).toEqual([]);
    await ask(page);
    await expect(status(page)).toContainText('Business analyst', { timeout: 10_000 });
    expect(await problems(page)).toEqual([]);
    await expect(status(page)).toContainText('No statements', { timeout: 10_000 });
    expect(await problems(page)).toEqual([]);
    api.expectNothingUnexpected();
  });
});
