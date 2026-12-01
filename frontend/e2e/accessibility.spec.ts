/**
 * axe on the main pages, on a desktop and a phone.
 *
 * It finds problems such as faint text and missing labels. It cannot find
 * every problem, so it does not replace trying a page with a keyboard or a
 * screen reader.
 */
import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import type { AxeResults } from 'axe-core';
import { FakeApi, LINK_TOKEN } from './api';

const axeSource = readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8');

async function problems(page: Page): Promise<string[]> {
  await page.evaluate(axeSource);
  const results: AxeResults = await page.evaluate(() =>
    (window as unknown as { axe: typeof import('axe-core') }).axe.run(document, {
      runOnly: ['wcag2a', 'wcag2aa'],
    })
  );
  return results.violations.flatMap((rule) =>
    rule.nodes.map((node) => `${rule.id}: ${node.html.slice(0, 150)}`)
  );
}

/** Each page, what shows that it has loaded, and what to open on it first. */
const PAGES: {
  path: string;
  ready: string;
  signedIn?: boolean;
  open?: (page: Page) => Promise<void>;
}[] = [
  { path: '/', ready: 'h1' },
  { path: '/login', ready: 'form' },
  { path: '/register', ready: 'form' },
  { path: '/forgot-password', ready: 'form' },
  { path: `/reset-password?token=${LINK_TOKEN}`, ready: 'form' },
  { path: '/reset-password', ready: 'text=Request a new reset link' },
  { path: `/verify-email?token=${LINK_TOKEN}`, ready: 'text=Email Verified!' },
  { path: '/pricing', ready: 'h1' },
  { path: '/dashboard', ready: 'form', signedIn: true },
  { path: '/rating', ready: 'form', signedIn: true },
  {
    path: '/rating/AAPL',
    ready: 'text=Estimated value',
    signedIn: true,
    open: async (page) => {
      await page.getByRole('button', { name: 'Try your own assumptions' }).click();
      await page.getByLabel('Discount rate (%)').waitFor();
    },
  },
  {
    path: '/portfolio',
    ready: 'text=Result so far',
    signedIn: true,
    open: async (page) => {
      await page.getByRole('button', { name: 'Add a holding' }).click();
      await page.getByLabel('Number of shares').waitFor();
    },
  },
  {
    path: '/report/7',
    ready: '#viz-dividends svg.recharts-surface',
    signedIn: true,
    open: async (page) => {
      for (const control of await page.getByText('Show as a table').all()) await control.click();
      await expect(page.locator('details table')).toHaveCount(8);
    },
  },
];

// Otherwise text could be checked part of the way through fading in.
test.use({ contextOptions: { reducedMotion: 'reduce' } });

for (const { path, ready, signedIn, open } of PAGES) {
  test(`${path} has no problems axe can find`, async ({ page }) => {
    const api = await FakeApi.start(page);
    if (signedIn) await api.signIn(page);
    await page.goto(path);
    await page.locator(ready).first().waitFor();
    await open?.(page);

    expect(await problems(page)).toEqual([]);
    const isTooWide = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth
    );
    expect(isTooWide, 'the whole page scrolls sideways').toBe(false);
    api.expectNothingUnexpected();
  });
}
