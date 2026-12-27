/** Reports in the office (#153), with the made-up API. */
import { expect, test, type Page, type Route } from '@playwright/test';
import { FakeApi, secReport, visit } from './api';
import { problems } from './axe';

async function open(page: Page, id: string, set?: (api: FakeApi) => void): Promise<FakeApi> {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  set?.(api);
  await visit(page, `/office/report/${id}`);
  return api;
}

const article = (page: Page) => page.locator('article');

test('a new report opens directly, says who made each part, and has its charts', async ({ page }) => {
  const api = await open(page, '8');
  await expect(article(page)).toContainText('Losses Inc. (LOSS)');
  await expect(page.getByText('By the writer').first()).toBeVisible();
  await expect(page.getByText('This is an older report')).toHaveCount(0);
  await expect(page.getByText('This is not financial advice.').last()).toBeVisible();
  // At the top too, with how reports are made (#46).
  await expect(article(page).getByText(/not investment advice/).first()).toBeVisible();
  await expect(article(page).getByRole('link', { name: 'How reports are made' })).toHaveAttribute('href', '/methodology');
  await expect(page.locator('#viz-years svg.recharts-surface').first()).toBeVisible();
  await expect(page.locator('#viz-margins svg.recharts-surface').first()).toBeVisible();
  // -1.33T of 4.7T, the newest year first.
  await page.locator('#viz-margins').getByText('Show as a table').click();
  await expect(page.locator('#viz-margins table tbody tr').first()).toContainText('-28.3%');
  // The main figures at a glance, from the report's own data.
  const glance = page.getByRole('region', { name: 'At a glance' });
  await expect(glance).toContainText('Weak');
  await expect(glance).toContainText('Score 0.04');
  await expect(glance).toContainText('No estimateNegative cash flow.');
  await expect(glance).toContainText('JPY 4.7TYear ended 2025-12-31. Up 30.6% from the year before.');
  await expect(glance).toContainText('JPY 110BYear ended 2025-12-31. Up 22.2% from the year before.');
  await expect(glance).toContainText('One thing worth checking');
  await expect(glance).toContainText('It made a loss: net income was -JPY 1.33T.');
  await page.getByRole('navigation', { name: 'In this report' }).getByRole('link', { name: 'Charts' }).click();
  await expect(page).toHaveURL(/#charts$/);
  await page.reload();
  await expect(article(page)).toContainText('Losses Inc. (LOSS)');
  await page.getByRole('link', { name: 'Back to the office' }).click();
  await expect(page).toHaveURL(/\/office$/);
  api.expectNothingUnexpected();
});

test('an older report says that it is older, and names nobody', async ({ page }) => {
  const api = await open(page, '7');
  await expect(article(page)).toContainText('A sound company.');
  await expect(page.getByText('This is an older report')).toBeVisible();
  await expect(page.getByText(/^By the /)).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'At a glance' })).toHaveCount(0);
  await expect(page.locator('#viz-dividends svg.recharts-surface').first()).toBeVisible();
  api.expectNothingUnexpected();
});

test('printing leaves the office out, and keeps the report and its charts', async ({ page }) => {
  const api = await open(page, '8');
  await expect(page.locator('#viz-years svg.recharts-surface').first()).toBeVisible();
  await page.emulateMedia({ media: 'print' });
  await expect(page.getByRole('link', { name: 'Back to the office' })).toBeHidden();
  await expect(page.getByRole('button', { name: 'Print' })).toBeHidden();
  await expect(article(page)).toBeVisible();
  await expect(page.locator('#viz-years svg.recharts-surface').first()).toBeVisible();
  // White paper, not the office's dark page.
  const kit = page.locator('main').locator('xpath=..');
  expect(await kit.evaluate((one) => getComputedStyle(one).backgroundColor)).toBe('rgb(255, 255, 255)');
  await page.emulateMedia({ media: 'screen' });
  expect(await kit.evaluate((one) => getComputedStyle(one).backgroundColor)).toBe('rgb(47, 32, 48)');
  api.expectNothingUnexpected();
});

for (const [why, code] of [['does not exist', 404], ['belongs to someone else', 403]] as const) {
  test(`a report that ${why} says so, with a way back`, async ({ page }) => {
    const api = await open(page, '8', (fake) => fake.failing.set('GET /reports/8', code));
    await expect(page.getByText('An error.')).toBeVisible();
    await expect(article(page)).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Back to the office' })).toBeVisible();
    api.expectNothingUnexpected();
  });
}

test.describe('without motion', () => {
  test.use({ contextOptions: { reducedMotion: 'reduce' } });

  for (const id of ['7', '8']) {
    test(`axe finds no problems in report ${id}`, async ({ page }) => {
      const api = await open(page, id);
      await page.locator('svg.recharts-surface').first().waitFor();
      expect(await problems(page)).toEqual([]);
      api.expectNothingUnexpected();
    });
  }
});

test('a report whose checks found nothing says so, and one from before them says nothing', async ({ page }) => {
  const api = await open(page, '8');
  const answer = (checks: string[] | null) => (route: Route) =>
    route.fulfill({
      json: { ...secReport, chart_data: { ...secReport.chart_data, sec: { ...secReport.chart_data!.sec!, checks } } },
    });
  await page.route('**/api/v1/reports/8', answer([]));
  await page.reload();
  const glance = page.getByRole('region', { name: 'At a glance' });
  await expect(glance).toContainText('Nothing that the report’s checks look for was found.');
  await page.unroute('**/api/v1/reports/8');
  await page.route('**/api/v1/reports/8', answer(null));
  await page.reload();
  await expect(glance).toContainText('Weak');
  await expect(glance).not.toContainText('checks look for');
  await expect(glance).not.toContainText('worth checking');
  api.expectNothingUnexpected();
});

test('on a wide screen the list of sections stays in view and marks the one being read', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 700 });
  const api = await open(page, '8');
  const list = page.getByRole('navigation', { name: 'In this report' });
  await page.locator('#viz-years svg.recharts-surface').first().waitFor();
  await list.getByRole('link', { name: 'About This Report' }).click();
  await expect(list).toBeInViewport();
  await expect(list.getByRole('link', { name: 'About This Report' })).toHaveAttribute('aria-current', 'location');
  await expect(list.getByRole('link', { name: 'Summary' })).not.toHaveAttribute('aria-current');
  api.expectNothingUnexpected();
});
