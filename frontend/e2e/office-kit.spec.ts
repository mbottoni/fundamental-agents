/** The office's interface kit, on the page that shows every part of it (#151). */
import { expect, test, type Page } from '@playwright/test';
import { problems } from './axe';

async function open(page: Page): Promise<string[]> {
  const wrong: string[] = [];
  page.on('pageerror', (error) => wrong.push(error.message));
  page.on('console', (message) => message.type() === 'error' && wrong.push(message.text()));
  await page.goto('/office/kit');
  await page.locator('h1').waitFor();
  return wrong;
}

const isInside = (page: Page) =>
  page.evaluate(() => {
    const at = document.activeElement;
    // The browser's own buttons are a stop too, and there the page has none.
    return at === document.body || !!at?.closest('dialog');
  });

test('a window keeps the keyboard, and gives it back to what opened it', async ({ page }) => {
  const wrong = await open(page);
  const opener = page.getByRole('button', { name: 'Open a short window' });
  const shown = page.getByRole('dialog', { name: 'Your desk' });

  for (const close of ['Escape', 'button', 'outside']) {
    await opener.focus();
    await page.keyboard.press('Enter');
    await expect(shown).toBeVisible();
    for (let i = 0; i < 6; i += 1) {
      expect(await isInside(page)).toBe(true);
      await page.keyboard.press('Tab');
    }
    if (close === 'Escape') await page.keyboard.press('Escape');
    else if (close === 'button') await shown.getByRole('button', { name: 'Close' }).click();
    else await page.mouse.click(3, 3);
    await expect(shown).toHaveCount(0);
    await expect(opener).toBeFocused();
  }

  // A click inside does not close it.
  await opener.click();
  await shown.getByText('Only you can see').click();
  await expect(shown).toBeVisible();
  expect(wrong).toEqual([]);
});

// 640 by 360 is a 1280 by 720 window at 200%, and 320 by 256 is one at 400%.
for (const [width, height] of [[1280, 720], [640, 360], [390, 844], [320, 256]]) {
  test(`everything fits, and a long window scrolls, at ${width} by ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    const wrong = await open(page);
    const pageWidth = () => page.evaluate(() => document.documentElement.scrollWidth);
    expect(await pageWidth()).toBeLessThanOrEqual(width);

    await page.getByRole('button', { name: 'Open a long window' }).click();
    const shown = page.getByRole('dialog', { name: 'Report' });
    const close = shown.getByRole('button', { name: 'Close' });
    await expect(close).toBeInViewport({ ratio: 1 });
    await shown.getByRole('group').focus();
    await page.keyboard.press('End');
    await expect(shown.getByText('The end.')).toBeInViewport({ ratio: 1 });
    expect(await pageWidth()).toBeLessThanOrEqual(width);
    await page.keyboard.press('Escape');

    // A date stays on one line.
    const date = page.getByRole('rowheader', { name: '2025-12-31' });
    const lines = await date.evaluate((cell) => {
      const range = document.createRange();
      range.selectNodeContents(cell);
      return range.getClientRects().length;
    });
    expect(lines).toBe(1);

    await page.locator('summary').click();
    // With a gap of the page's colour around it, on top of what is below.
    const gap = await page.getByRole('navigation').locator('ul').evaluate((list) => {
      const colour = getComputedStyle(list.closest('nav')!).getPropertyValue('--page');
      document.body.style.color = colour;
      const page = getComputedStyle(document.body).color;
      document.body.style.color = '';
      return getComputedStyle(list).boxShadow.includes(`${page} 0px 0px 0px 8px`);
    });
    expect(gap).toBe(true);
    for (const link of await page.getByRole('navigation').getByRole('link').all()) {
      const box = (await link.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
    }
    expect(wrong).toEqual([]);
  });
}

test('the menu closes with Escape, when the keyboard leaves, and after a choice', async ({
  page,
}) => {
  const wrong = await open(page);
  const menu = page.locator('summary');
  const links = page.getByRole('navigation', { name: 'Menu' }).getByRole('link');

  await menu.focus();
  await page.keyboard.press('Enter');
  await expect(links).toHaveCount(3);
  await page.keyboard.press('Tab');
  await expect(links.first()).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
  await expect(links).toHaveCount(0);

  await page.keyboard.press('Enter');
  for (let i = 0; i < 4; i += 1) await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: 'Primary' })).toBeFocused();
  await expect(links).toHaveCount(0);

  await menu.click();
  await links.getByText('Office art').click();
  await expect(page).toHaveURL(/\/office\/art$/);
  await expect(links).toHaveCount(0);
  expect(wrong).toEqual([]);
});

test('buttons, tabs, links and fields are large enough to tap', async ({ page }) => {
  const wrong = await open(page);
  await page.locator('summary').click();
  const controls = page.locator('main button, main input, main summary, main nav a');
  expect(await controls.count()).toBeGreaterThan(15);
  for (const control of await controls.all()) {
    const box = (await control.boundingBox())!;
    expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44);
  }
  expect(wrong).toEqual([]);
});

test('trying again asks again', async ({ page }) => {
  const wrong = await open(page);
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText('Tried again: 1')).toBeVisible();
  expect(wrong).toEqual([]);
});

test.describe('without motion', () => {
  test.use({ contextOptions: { reducedMotion: 'reduce' } });

  test('axe finds no problems with the menu or a window open', async ({ page }) => {
    const wrong = await open(page);
    await page.locator('summary').click();
    expect(await problems(page)).toEqual([]);
    await page.locator('summary').click();
    for (const name of ['Open a short window', 'Open a long window']) {
      await page.getByRole('button', { name }).click();
      expect(await problems(page)).toEqual([]);
      await page.keyboard.press('Escape');
      await expect(page.getByRole('dialog')).toHaveCount(0);
    }
    expect(wrong).toEqual([]);
  });
});
