/**
 * axe on the main pages, on a desktop and a phone.
 *
 * It finds problems such as faint text and missing labels. It cannot find
 * every problem, so it does not replace trying a page with a keyboard or a
 * screen reader.
 */
import { expect, test } from '@playwright/test';
import { chooseInterface, FakeApi, visit } from './api';
import { PAGES } from './pages';
import { problems } from './axe';

// Otherwise text could be checked part of the way through fading in.
test.use({ contextOptions: { reducedMotion: 'reduce' } });

for (const { path, name = path, ready, signedIn, ui, open } of PAGES) {
  test(`${name} has no problems axe can find`, async ({ page }) => {
    const api = await FakeApi.start(page);
    if (signedIn) await api.signIn(page);
    if (ui) await chooseInterface(page, ui);
    await visit(page, path);
    await page.locator(ready).first().waitFor();
    await open?.(page);

    expect(await problems(page)).toEqual([]);
    // A screen reader can go straight to it, so it must name this page.
    await expect(page.locator('h1')).toHaveCount(1);
    // Not `innerWidth`, which a phone's browser makes larger to fit the page.
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width, 'the whole page scrolls sideways').toBeLessThanOrEqual(
      page.viewportSize()!.width
    );
    api.expectNothingUnexpected();
  });
}

// The narrowest phones in use (#157). A text box's own width depends on the
// system's fonts, so a page that only just fits at 360 may not on CI's Linux.
for (const { path, name = path, ready, signedIn, ui, open } of PAGES) {
  test(`${name} fits a 320-pixel phone`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'phone', 'only on the phone');
    await page.setViewportSize({ width: 320, height: 800 });
    const api = await FakeApi.start(page);
    if (signedIn) await api.signIn(page);
    if (ui) await chooseInterface(page, ui);
    await visit(page, path);
    await page.locator(ready).first().waitFor();
    await open?.(page);

    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width, 'the whole page scrolls sideways').toBeLessThanOrEqual(320);
    // Something past the left edge does not make the page wider, and a control
    // can be cut off by a box that hides what overflows. Inside a box that
    // scrolls sideways, such as a wide table, it can still be reached.
    const outside = await page.evaluate(() =>
      Array.from(document.querySelectorAll('a, button, input, select, textarea, summary'))
        .filter((element) => {
          const box = element.getBoundingClientRect();
          if (box.width === 0 || box.height === 0) return false;
          if (box.left >= -0.5 && box.right <= 320.5) return false;
          for (let up = element.parentElement; up; up = up.parentElement) {
            if (['auto', 'scroll'].includes(getComputedStyle(up).overflowX)) return false;
          }
          return true;
        })
        .map((element) => element.outerHTML.slice(0, 120))
    );
    expect(outside, 'controls outside the screen').toEqual([]);
    api.expectNothingUnexpected();
  });
}

// A text box's own width depends on the system's fonts, so one that cannot
// shrink can fit at phone width here and be too wide on another system.
test('the Analyze button is not cut off on a narrow phone', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  const api = await FakeApi.start(page);
  await api.signIn(page);
  await visit(page, '/dashboard');
  const button = page.getByRole('button', { name: 'Analyze' });
  await expect(button).toBeInViewport({ ratio: 1 });
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(320);
  api.expectNothingUnexpected();
});

const SIGNED_OUT = ['/login', '/office/kit', '/office/scene'];
for (const path of [
  ...SIGNED_OUT,
  '/dashboard', '/screener', '/compare', '/portfolio', '/alerts', '/account',
  '/office', '/office/desk', '/office/account', '/office/alerts', '/office/report/8',
]) {
  test(`${path} shows where the keyboard is`, async ({ page }) => {
    const api = await FakeApi.start(page);
    if (!SIGNED_OUT.includes(path)) await api.signIn(page);
    await visit(page, path);
    // A report loads after the page, and has the most to reach.
    await page.locator(path.includes('/report/') ? 'summary' : 'main, form, h1').first().waitFor();

    const unclear: string[] = [];
    const reached = new Set<string>();
    for (let i = 0; i < 25; i += 1) {
      await page.keyboard.press('Tab');
      const found = await page.evaluate(() => {
        const element = document.activeElement;
        if (!element || element === document.body) return null;
        const style = getComputedStyle(element);
        // The browser's own outline is fine. Tailwind's `outline-none` is not
        // `none`, but a solid one that is see-through, so check its colour.
        const alpha = style.outlineColor.match(/^rgba\(.*,\s*([\d.]+)\)$/)?.[1];
        return {
          html: element.outerHTML.slice(0, 120),
          isClear:
            style.outlineStyle !== 'none' &&
            parseFloat(style.outlineWidth) >= 1 &&
            Number(alpha ?? 1) > 0.5,
        };
      });
      if (!found) continue;
      reached.add(found.html);
      if (!found.isClear) unclear.push(found.html);
    }
    expect(unclear).toEqual([]);
    expect(reached.size).toBeGreaterThan(3); // or this would check nothing
  });
}
