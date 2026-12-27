/**
 * The office with a keyboard only, and in forced colours (#157).
 *
 * axe on each page and window is in `accessibility.spec.ts` (`pages.ts`). These
 * check what axe cannot: that everything can be reached and used without a
 * mouse, and that nothing disappears when the system chooses the colours.
 */
import { expect, test, type Page } from '@playwright/test';
import { FakeApi, visit } from './api';

test.use({ contextOptions: { reducedMotion: 'reduce' } });

/** The accessible name of what the keyboard is on, roughly as a screen reader would say it. */
const focused = (page: Page) =>
  page.evaluate(() => {
    const element = document.activeElement as HTMLElement | null;
    if (!element || element === document.body) return '';
    const label = element.id ? document.querySelector(`label[for="${element.id}"]`) : null;
    return (
      element.getAttribute('aria-label') ??
      label?.textContent ??
      element.closest('label')?.textContent ??
      element.textContent ??
      ''
    ).trim();
  });

/** Presses Tab until the keyboard is on something with this name. */
async function tabTo(page: Page, name: string | RegExp, most = 40) {
  const seen: string[] = [];
  for (let i = 0; i < most; i += 1) {
    await page.keyboard.press('Tab');
    const now = await focused(page);
    if (typeof name === 'string' ? now === name : name.test(now)) return;
    seen.push(now);
  }
  throw new Error(`Tab never reached ${name}. It reached: ${seen.join(' | ')}`);
}

async function open(page: Page, set?: (api: FakeApi) => void): Promise<FakeApi> {
  const api = await FakeApi.start(page);
  await api.signIn(page);
  set?.(api);
  await visit(page, '/office');
  await page.locator('[data-layout]').waitFor();
  return api;
}

test('an analysis can be asked for, followed and read with a keyboard only', async ({ page }) => {
  const api = await open(page, (fake) => {
    fake.checks = [
      { status: 'gathering_data', steps: [['filings', 'working']] },
      {
        status: 'complete',
        steps: ['filings', 'business', 'value', 'figures', 'report'].map(
          (name) => [name, 'done'] as [never, 'done']
        ),
      },
    ];
  });
  await tabTo(page, 'Which company?');
  await page.keyboard.type('aapl');
  await page.keyboard.press('Enter');
  await expect(page.getByText('Replay: this step has already ended')).toBeVisible({
    timeout: 10_000,
  });

  await tabTo(page, 'Skip the replay');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('status').filter({ hasText: /\S/ }).first()).toHaveText(
    'AAPL: Your report is ready.'
  );
  await tabTo(page, 'Open the report');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/office\/report\/7$/);

  // One heading names the page: the report's own title, not the frame's as well.
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('AAPL report');
  await tabTo(page, 'Back to the office');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/office$/);
  api.expectNothingUnexpected();
});

test('every place can be reached with Tab, and a window gives the keyboard back', async ({
  page,
}) => {
  const api = await open(page);
  const names = await page
    .locator('[data-place]')
    .evaluateAll((all) => all.map((one) => one.getAttribute('aria-label')!));
  expect(names.length).toBeGreaterThan(5); // or this would check nothing
  for (const name of names) {
    await page.locator('body').focus();
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    await tabTo(page, name);
  }

  // The filing cabinet opens a window: the keyboard goes into it, and back.
  await page.locator('body').focus();
  await tabTo(page, /^Files/);
  await page.keyboard.press('Enter');
  const files = page.getByRole('dialog', { name: 'Files' });
  await expect(files).toBeVisible();
  expect(await files.evaluate((dialog) => dialog.contains(document.activeElement))).toBe(true);
  await page.keyboard.press('Escape');
  await expect(files).toHaveCount(0);
  expect(await focused(page)).toMatch(/^Files/);

  // So does a person's.
  await page.locator('[data-place="value"]').focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog', { name: 'Valuation analyst' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.locator('[data-place="value"]')).toBeFocused();
  api.expectNothingUnexpected();
});

test.describe('in forced colours', () => {
  test.use({ colorScheme: 'dark', contextOptions: { reducedMotion: 'reduce', forcedColors: 'active' } });

  // Backgrounds and shadows are not drawn there, and the kit's edges are shadows.
  for (const path of ['/office/kit', '/office']) {
    test(`${path}: every panel and button keeps an edge, and the keyboard stays visible`, async ({
      page,
    }) => {
      const api = await FakeApi.start(page);
      if (path === '/office') await api.signIn(page);
      await visit(page, path);
      await page.locator('h1, [data-layout]').first().waitFor();
      expect(await page.evaluate(() => matchMedia('(forced-colors: active)').matches)).toBe(true);

      const edgeless = await page
        .locator('[class*="kit_panel"], [class*="kit_button"], [class*="scene_label"]')
        .evaluateAll((all) =>
          all
            .filter((one) => one.getClientRects().length > 0)
            .filter((one) => parseFloat(getComputedStyle(one).borderTopWidth) < 1)
            .map((one) => one.outerHTML.slice(0, 100))
        );
      expect(edgeless).toEqual([]);
      expect(
        await page.locator('[class*="kit_panel"], [class*="kit_button"]').count()
      ).toBeGreaterThan(0);

      const unclear: string[] = [];
      for (let i = 0; i < 12; i += 1) {
        await page.keyboard.press('Tab');
        const found = await page.evaluate(() => {
          const element = document.activeElement;
          if (!element || element === document.body) return null;
          const style = getComputedStyle(element);
          const clear = style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 2;
          return clear ? null : element.outerHTML.slice(0, 100);
        });
        if (found) unclear.push(found);
      }
      expect(unclear).toEqual([]);
      api.expectNothingUnexpected();
    });
  }
});

/**
 * A browser's text size changes `rem`, not pixels, and zoom is not the same
 * thing: zoom also makes the page narrower. Doubling the root size is what the
 * largest text setting does.
 */
for (const [width, height] of [
  [1280, 900],
  [390, 844],
]) {
  test(`at ${width} pixels, twice the text size makes the office's text larger and nothing overlaps`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await open(page);
    const sizes = () =>
      page.evaluate(() => {
        const size = (selector: string) => {
          const element = document.querySelector(selector);
          return element ? element.getBoundingClientRect().height : 0;
        };
        return {
          label: size('[data-place] span'),
          field: parseFloat(getComputedStyle(document.querySelector('input')!).fontSize),
          title: size('h1 svg'),
        };
      });
    // With reduced motion, the site's own rule gives every change a very short
    // transition, and each element has its own, so turn them off.
    await page.addStyleTag({ content: '*, *::before, *::after { transition: none !important; }' });
    const before = await sizes();
    await page.evaluate(() => document.documentElement.style.setProperty('font-size', '200%'));
    const after = await sizes();
    expect(after.field).toBe(before.field * 2);
    // A title only shrinks to fit a narrow screen.
    expect(after.title).toBeGreaterThan(before.title * 1.3);
    // The picture's labels grow only where it has room for them.
    if (width > 1000) expect(after.label).toBeGreaterThan(before.label * 1.3);

    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    const overlaps = await page.evaluate(() => {
      const boxes = Array.from(document.querySelectorAll('[data-place] span')).map((label) => ({
        name: label.textContent,
        box: label.getBoundingClientRect(),
      }));
      return boxes.flatMap((a, i) =>
        boxes
          .slice(i + 1)
          .filter(
            ({ box: b }) =>
              a.box.left < b.right && b.left < a.box.right && a.box.top < b.bottom && b.top < a.box.bottom
          )
          .map((b) => `${a.name} and ${b.name}`)
      );
    });
    expect(overlaps).toEqual([]);
  });
}

// WCAG 2.5.8: at least 24 pixels to tap. A link inside a sentence is exempt.
test('on a phone, every control that stands alone is at least 24 pixels', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const api = await FakeApi.start(page);
  const pages: [string, string, boolean][] = [
    ['/', 'h1', false], ['/pricing', 'h1', false], ['/login', 'h1', false], ['/register', 'h1', false],
    ['/terms', 'h1', false], ['/office', 'form', true], ['/office/report/8', 'summary', true],
    ['/office/desk', 'h1', true], ['/office/account', 'h1', true], ['/office/alerts', 'h1', true],
  ];
  const small: string[] = [];
  for (const [path, ready, signedIn] of pages) {
    if (signedIn) await api.signIn(page);
    await visit(page, path);
    await page.locator(ready).first().waitFor();
    const found = await page.evaluate(() =>
      Array.from(document.querySelectorAll('a, button, input, select, summary, textarea')).flatMap((el) => {
        const box = el.getBoundingClientRect();
        if (!box.width || !box.height) return [];
        const sentence =
          el.tagName === 'A' &&
          getComputedStyle(el).display === 'inline' &&
          (el.parentElement?.textContent ?? '').trim().length > (el.textContent ?? '').trim().length + 3;
        const tooSmall = box.height < 24 || box.width < 24;
        return !sentence && tooSmall ? [`"${(el.textContent ?? '').trim()}" ${box.width}x${box.height}`] : [];
      })
    );
    small.push(...found.map((text) => `${path}: ${text}`));
  }
  expect(small).toEqual([]);
  api.expectNothingUnexpected();
});
