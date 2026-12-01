/** The office prototype (#147). It asks no server for anything. */
import { expect, test, type Page } from '@playwright/test';
import { problems } from './axe';

const STEPS = ['Records clerk', 'Business analyst', 'Valuation analyst', 'Numbers analyst', 'Writer'];
const PLACES = [
  'Front desk', 'Records', 'Business', 'Value', 'Numbers', 'Writer', 'Your desk', 'Files', 'Alerts',
  'Account',
];

async function open(page: Page): Promise<string[]> {
  const wrong: string[] = [];
  page.on('pageerror', (error) => wrong.push(error.message));
  page.on('console', (message) => message.type() === 'error' && wrong.push(message.text()));
  page.on('request', (request) => request.url().includes('/api/') && wrong.push(request.url()));
  await page.goto('/office-prototype');
  await expect(page.locator('[data-layout]')).toBeVisible();
  return wrong;
}

const desk = (page: Page, id: string) => page.locator(`[data-place="${id}"]`);
const status = (page: Page) => page.getByRole('status');
const states = (page: Page) =>
  page.locator('ol li').evaluateAll((all) => all.map((li) => li.getAttribute('data-state')));

async function start(page: Page, which?: string) {
  if (which) await page.getByLabel(which).check();
  await page.getByLabel('Which company?').fill(' demo ');
  await page.getByRole('button', { name: 'Start', exact: true }).click();
}

/** What is drawn now, to see whether it changes. */
const picture = (page: Page) =>
  page.locator('canvas').evaluate((canvas: HTMLCanvasElement) => canvas.toDataURL());

test('a request becomes a report, one person at a time', async ({ page }) => {
  const wrong = await open(page);
  await expect(page.getByText('are all made up')).toBeVisible();
  await start(page);
  await expect(page.getByRole('button', { name: 'Working…' })).toBeDisabled();

  for (let i = 0; i < STEPS.length; i += 1) {
    await expect(status(page)).toContainText(`${STEPS[i]}:`, { timeout: 10_000 });
    const now = await states(page);
    expect(now.filter((state) => state === 'working')).toHaveLength(1);
    expect(now[i]).toBe('working');
    // Only the wait for the SEC is not a replay.
    await expect(page.getByText('Replay: slowed down')).toHaveCount(i === 0 ? 0 : 1);
    await expect(page.getByRole('button', { name: 'Skip to the report' })).toHaveCount(i === 0 ? 0 : 1);
    await expect(page.getByRole('button', { name: 'Open the report' })).toHaveCount(0);
  }
  await expect(status(page)).toHaveText('Your report is ready.');
  expect(await states(page)).toEqual(STEPS.map(() => 'done'));

  const button = page.getByRole('button', { name: 'Open the report' });
  await button.click();
  const report = page.getByRole('dialog', { name: 'Report' });
  await expect(report).toContainText('This company and all its figures are made up.');
  await expect(report).toContainText('This is not financial advice.');
  await expect(report.getByRole('row')).toHaveCount(6);
  await page.keyboard.press('Escape');
  await expect(report).toHaveCount(0);
  await expect(button).toBeFocused();
  expect(wrong).toEqual([]);
});

test('skipping a replay opens the report straight away', async ({ page }) => {
  const wrong = await open(page);
  await start(page);
  await page.getByRole('button', { name: 'Skip to the report' }).click({ timeout: 10_000 });
  await expect(page.getByRole('dialog', { name: 'Report' })).toBeVisible();
  await page.getByRole('button', { name: 'Close' }).click();
  expect(await states(page)).toEqual(STEPS.map(() => 'done'));
  // The replay it skipped must not go on.
  await page.waitForTimeout(3000);
  await expect(status(page)).toHaveText('Your report is ready.');
  expect(wrong).toEqual([]);
});

test('nobody works on a report that is already on file', async ({ page }) => {
  const wrong = await open(page);
  await start(page, 'A report already on file');
  await expect(status(page)).toContainText('We already have this report');
  expect(await states(page)).toEqual(STEPS.map(() => 'notNeeded'));
  await page.getByRole('button', { name: 'Open the report' }).click();
  await expect(page.getByRole('dialog', { name: 'Report' })).toBeVisible();
  expect(wrong).toEqual([]);
});

test('a failure is shown where it happened, and can be tried again', async ({ page }) => {
  const wrong = await open(page);
  await start(page, 'The SEC does not answer');
  await expect(status(page)).toContainText('did not answer', { timeout: 10_000 });
  expect(await states(page)).toEqual(['problem', ...STEPS.slice(1).map(() => 'notStarted')]);
  await expect(page.getByRole('button', { name: 'Open the report' })).toHaveCount(0);
  await expect(desk(page, 'records')).toHaveAccessibleName('Records clerk, problem');

  await start(page, 'A new report');
  await expect(status(page)).toContainText('Records clerk:', { timeout: 10_000 });
  expect(wrong).toEqual([]);
});

test('another company is refused, because only one is made up', async ({ page }) => {
  const wrong = await open(page);
  const field = page.getByLabel('Which company?');
  await field.fill('KO');
  await field.press('Enter');
  await expect(page.locator('form').getByRole('alert')).toContainText('has only one company');
  await expect(field).toHaveAttribute('aria-invalid', 'true');
  await expect(status(page)).toContainText('The office is ready');
  expect(wrong).toEqual([]);
});

test('every place works with the keyboard, and from the menu', async ({ page }) => {
  const wrong = await open(page);
  const buttons = page.locator('[data-place]');
  expect(await buttons.allInnerTexts()).toEqual(PLACES);
  for (let i = 0; i < PLACES.length; i += 1) {
    await buttons.nth(i).focus();
    await page.keyboard.press('Enter');
    const shown = page.getByRole('dialog');
    await expect(shown).toBeVisible();
    // The keyboard stays inside, so the page behind cannot be used by mistake.
    for (let tab = 0; tab < 4; tab += 1) {
      await page.keyboard.press('Tab');
      const outside = await page.evaluate(() => {
        const at = document.activeElement;
        return at !== document.body && !at?.closest('dialog');
      });
      expect(outside).toBe(false);
    }
    await page.keyboard.press('Escape');
    await expect(shown).toHaveCount(0);
    await expect(buttons.nth(i)).toBeFocused();
  }

  const menu = page.locator('summary');
  await menu.focus();
  await page.keyboard.press('Enter');
  const items = page.getByRole('navigation', { name: 'Menu' }).getByRole('button');
  await expect(items).toHaveCount(PLACES.length);
  await items.filter({ hasText: 'Your desk' }).click();
  await expect(page.getByRole('dialog', { name: 'Your desk' })).toContainText('Only you can see them.');
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
  await expect(items.first()).toBeHidden();
  expect(wrong).toEqual([]);
});

test('the picture moves, until still pictures are chosen', async ({ page }) => {
  const wrong = await open(page);
  const first = await picture(page);
  await expect.poll(() => picture(page)).not.toBe(first);

  await page.getByLabel('Still pictures').check();
  await page.waitForTimeout(300);
  const still = await picture(page);
  await page.waitForTimeout(1500);
  expect(await picture(page)).toBe(still);

  // It still shows what is happening.
  await start(page);
  await expect(status(page)).toContainText('Records clerk:', { timeout: 10_000 });
  await expect.poll(() => picture(page)).not.toBe(still);
  expect(wrong).toEqual([]);
});

test.describe('on a device that asks for less motion', () => {
  test.use({ contextOptions: { reducedMotion: 'reduce' } });

  test('nothing moves, and the choice says why', async ({ page }) => {
    const wrong = await open(page);
    const choice = page.getByLabel('Still pictures (your device asks for less motion)');
    await expect(choice).toBeChecked();
    await expect(choice).toBeDisabled();
    await page.waitForTimeout(300);
    const still = await picture(page);
    await page.waitForTimeout(1500);
    expect(await picture(page)).toBe(still);

    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await expect.poll(() => picture(page)).not.toBe(still);
    expect(wrong).toEqual([]);
  });
});

test('everything but the picture works without it', async ({ page }) => {
  await page.addInitScript(() => {
    HTMLCanvasElement.prototype.getContext = () => null;
  });
  const wrong = await open(page);
  await start(page, 'A report already on file');
  await expect(status(page)).toContainText('We already have this report');
  await desk(page, 'mine').click();
  await expect(page.getByRole('dialog', { name: 'Your desk' })).toBeVisible();
  expect(wrong).toEqual([]);
});

for (const [width, density] of [[320, 2], [360, 3], [390, 3], [768, 2], [1024, 1], [1280, 2], [1920, 1]]) {
  test(`it fits, and its pixels are sharp, at ${width} pixels (${density}x)`, async ({ browser }) => {
    const context = await browser.newContext({
      viewport: { width, height: 900 },
      deviceScaleFactor: density,
      baseURL: 'http://localhost:3210',
    });
    const page = await context.newPage();
    const wrong = await open(page);
    // Not `innerWidth`: a phone's browser makes that larger, to fit a page
    // that is too wide.
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);

    const scene = page.locator('[data-layout]');
    await expect(scene).toHaveAttribute('data-layout', width < 680 ? 'phone' : 'wide');
    const [shown, own] = await page
      .locator('canvas')
      .evaluate((c: HTMLCanvasElement) => [c.getBoundingClientRect().width, c.width]);
    const scale = (shown * density) / own;
    expect(Math.abs(scale - Math.round(scale))).toBeLessThan(0.01);

    for (const place of await page.locator('[data-place]').all()) {
      const box = (await place.boundingBox())!;
      expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(width < 350 ? 40 : 44);
      const label = (await place.locator('span').boundingBox())!;
      expect(label.x).toBeGreaterThanOrEqual(0);
      expect(label.x + label.width).toBeLessThanOrEqual(width);
    }
    expect(wrong).toEqual([]);
    await context.close();
  });
}

for (const mood of ['Cosy', 'Neon night', '90s office']) {
  test(`axe finds no problems in the ${mood} mood`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const wrong = await open(page);
    await page.getByLabel(mood).check();
    expect(await problems(page)).toEqual([]);

    await start(page);
    await expect(status(page)).toContainText('Business analyst:', { timeout: 10_000 });
    expect(await problems(page)).toEqual([]);
    await page.getByRole('button', { name: 'Skip to the report' }).click();
    expect(await problems(page)).toEqual([]);
    await page.keyboard.press('Escape');

    await page.getByLabel('The SEC does not answer').check();
    await start(page);
    await expect(status(page)).toContainText('did not answer', { timeout: 10_000 });
    expect(await problems(page)).toEqual([]);
    expect(wrong).toEqual([]);
  });
}
