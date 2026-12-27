/** What stays on the page, and what must not, as data is loaded again. */
import { expect, test, type Locator, type Page, type Route } from '@playwright/test';
import { EMAIL, PASSWORD, chooseInterface, FakeApi, visit } from './api';

async function signIn(page: Page) {
  await chooseInterface(page, 'classic');
  await page.getByLabel('Email').fill(EMAIL);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.locator('button[type=submit]').click();
  await page.waitForURL('**/dashboard');
}

test('the next user on the same tab never sees the last one\'s holdings', async ({ page }) => {
  const api = await FakeApi.start(page);
  api.allowSignIn();
  await visit(page, '/login');
  await signIn(page);
  await page.getByRole('link', { name: 'Portfolio' }).click();
  const holding = page.getByRole('heading', { name: 'AAPL' });
  await expect(holding).toBeVisible();
  // Lost if the page reloads, which would clear its memory and prove nothing.
  await page.evaluate(() => Object.assign(window, { sameTab: true }));

  await page.getByRole('button', { name: 'Log Out' }).click();
  await page.waitForURL(/\/login/); // with where they were, to return to
  api.userId = 2;
  const release = api.hold('GET /portfolio/');
  await signIn(page);
  await page.getByRole('link', { name: 'Portfolio' }).click();
  await page.waitForURL('**/portfolio');
  await expect(page.getByText('Loading…')).toBeVisible();
  await expect(holding).toHaveCount(0);

  release();
  await expect(page.getByText('You have no holdings yet')).toBeVisible();
  await expect(holding).toHaveCount(0);
  expect(await page.evaluate(() => 'sameTab' in window)).toBe(true);
  api.expectNothingUnexpected();
});

test('deleted prices go, even if the rating cannot be loaded again', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await visit(page, '/rating/AAPL');
  await expect(page.getByText('Your call')).toBeVisible();

  api.failing.set('GET /ratings/AAPL', 500);
  page.on('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Delete my prices' }).click();
  await expect(page.getByText('Your call')).toHaveCount(0);
  await expect(page.getByText('$250')).toHaveCount(0);
  await expect(page.getByText('could not be deleted')).toHaveCount(0); // they were
  await expect(page.getByRole('heading', { name: 'Business' })).toBeVisible();
  expect(api.requests).toContain('DELETE /ratings/AAPL/price');
  api.expectNothingUnexpected();
});

test('starting an analysis before the history loads does not lose it', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  api.checks = ['analyzing'];
  api.earlier = [
    {
      id: 2, ticker: 'KO', status: 'complete', user_id: 1, report_id: 7,
      created_at: '2026-05-01T12:00:00Z',
    },
  ];
  const release = api.hold('GET /analysis/');
  await visit(page, '/dashboard');
  await page.getByPlaceholder('e.g., AAPL or BRK.B').fill('AAPL');
  await page.getByRole('button', { name: 'Analyze' }).click();
  await expect(page.getByRole('status')).toContainText('AAPL: analysing the figures');
  release();
  await expect(page.getByText('KO', { exact: true })).toBeVisible();
  await expect(page.getByText('AAPL', { exact: true })).toHaveCount(1);
  api.expectNothingUnexpected();
});

test('a history that cannot be loaded says so, and can be tried again', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  api.earlier = [
    {
      id: 2, ticker: 'KO', status: 'complete', user_id: 1, report_id: 7,
      created_at: '2026-05-01T12:00:00Z',
    },
  ];
  api.failing.set('GET /analysis/', 500);
  await visit(page, '/dashboard');
  await expect(page.getByText('An error.')).toBeVisible();
  api.failing.clear();
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText('KO', { exact: true })).toBeVisible();
});

/** Does something else with the JavaScript that draws the charts. */
async function onCharts(page: Page, act: (route: Route, send: () => Promise<void>) => unknown) {
  let found = 0;
  await page.route('**/_next/static/chunks/**', async (route) => {
    const response = await route.fetch();
    const send = () => route.fulfill({ response });
    // By what is in it, because its name changes with every build.
    if (!(await response.text()).includes('recharts-surface')) return send();
    found += 1;
    await act(route, send);
  });
  return () => found;
}

test('a report can be read while its charts are still loading', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  let release!: () => void;
  const released = new Promise<void>((resolve) => (release = resolve));
  const found = await onCharts(page, (_route, send) => released.then(send));

  await visit(page, '/report/7');
  await expect(page.getByRole('heading', { name: 'AAPL report' })).toBeVisible();
  await expect(page.getByText('Loading the charts…')).toBeVisible();
  await expect(page.getByRole('link', { name: 'How reports are made' })).toHaveAttribute('href', '/methodology');
  // It is counted once its contents are read, which can be after the page shows this.
  await expect.poll(found).toBeGreaterThan(0);

  release();
  await expect(page.locator('#viz-price svg.recharts-surface')).toBeVisible();
  await expect(page.getByText('Loading the charts…')).toHaveCount(0);
  api.expectNothingUnexpected();
});

test('the charts start loading before the report arrives', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  const found = await onCharts(page, (_route, send) => send());
  const release = api.hold('GET /reports/7');
  await visit(page, '/report/7');
  await expect.poll(found).toBeGreaterThan(0);
  await expect(page.getByRole('heading', { name: 'AAPL report' })).toHaveCount(0);
  release();
  await expect(page.locator('#viz-price svg.recharts-surface')).toBeVisible();
});

test('a report stays readable when its charts cannot be loaded', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  let isGone = true; // as after a deploy that replaced the file
  await onCharts(page, (route, send) => (isGone ? route.fulfill({ status: 404 }) : send()));

  await visit(page, '/report/7');
  await expect(page.getByText('The charts could not be loaded.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'AAPL report' })).toBeVisible();

  isGone = false;
  await page.getByRole('button', { name: 'Reload the page' }).click();
  await expect(page.locator('#viz-price svg.recharts-surface')).toBeVisible();
  await expect(page.getByText('The charts could not be loaded.')).toHaveCount(0);
});

test('a report from SEC filings shows losses, gaps and its currency as they are', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await visit(page, '/report/8');
  const years = page.locator('#viz-years');
  const chart = (title: string) =>
    years.locator('div', { has: page.getByRole('heading', { name: title, exact: true }) }).last();

  // Two years end in 2022. A missing figure has no bar, not a bar of 0.
  await expect(chart('Revenue').locator('.recharts-bar-rectangle path')).toHaveCount(5);
  await expect(chart('Revenue')).toContainText('Jan 2022');
  await expect(chart('Revenue')).toContainText('Dec 2022');
  await expect(chart('Free cash flow').locator('.recharts-bar-rectangle path')).toHaveCount(4);
  await expect(chart('Free cash flow')).toContainText('Not available: Jan 2022');

  // With only losses, the scale must still include 0, or they look wrong.
  // The other scale has dates or names, so this can only be the one with numbers.
  const scale = (box: Locator) =>
    box.locator('.recharts-cartesian-axis-tick-value').allTextContents();
  await expect(chart('Net income')).toContainText('-JPY 1.33T');
  expect(await scale(chart('Net income'))).toContain('0');
  expect(await scale(page.locator('#viz-profitability'))).toContain('0%');
  // A line marks 0 as well, because a phone has no room for every number.
  await expect(page.locator('#viz-profitability .recharts-reference-line')).toHaveCount(1);
  await expect(page.locator('#viz-growth .recharts-reference-line')).toHaveCount(0);

  await expect(page.locator('#viz-growth')).toContainText('Not available: Net income, one year');
  await years.getByText('Show as a table').click();
  await expect(years.getByRole('row', { name: /^2022-01-01/ })).toContainText('Not available');
  await expect(page.locator('main')).not.toContainText('$');

  // Nothing from the older reports, such as a price or a call.
  for (const id of ['#viz-price', '#viz-scorecard', '#viz-risk', '#viz-dcf', '#viz-peers']) {
    await expect(page.locator(id)).toHaveCount(0);
  }
  await expect(page.getByText('Current Price')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Ratings page' })).toHaveAttribute(
    'href', '/rating/LOSS'
  );
  api.expectNothingUnexpected();
});

for (const [path, ui] of [['/', 'office'], ['/', 'classic'], ['/pricing', 'office'], ['/pricing', 'classic']] as const) {
  test(`${path}${ui ? ` in the ${ui}` : ''} promises only what a report has`, async ({ page }) => {
    await FakeApi.start(page);
    if (ui) await chooseInterface(page, ui);
    await visit(page, path);
    await expect(page.getByText(/SEC filings/i).first()).toBeVisible();
    // The Charts page still has the indicators, so its card may name them.
    const charts = page.getByRole('link', { name: /Interactive Charts/ });
    const card = (await charts.count()) ? await charts.first().innerText() : '';
    const text = (await page.locator('body').innerText()).replace(card, '');
    // Whole words, because "version" has "rsi" in it.
    expect(text).not.toMatch(
      /\b(RSI|MACD|Bollinger|Sharpe|VaR|Risk Assessment|Recommendation|Confidence|multi-agent|AI-powered|Institutional|Priority Processing|Email Support|StockAnalyzer AI)\b|\$189/i
    );
  });
}

test('saved price-target alerts are shown, but nobody is told to set a target', async ({ page }) => {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await visit(page, '/alerts');
  await expect(page.getByText('AAPL passed your target.')).toBeVisible();
  await expect(page.getByText('Price target', { exact: true })).toBeVisible();

  api.alerts = [];
  await page.reload();
  await expect(page.getByText('You have no alerts.')).toBeVisible();
  await expect(page.getByText(/price target/i)).toHaveCount(0);
  api.expectNothingUnexpected();
});
