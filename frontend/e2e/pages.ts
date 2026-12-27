/** The pages that the accessibility tests check, at desktop and phone size. Add new pages here. */
import { expect, type Page } from '@playwright/test';
import type { Ui } from '../src/lib/ui';
import { LINK_TOKEN } from './api';

/**
 * Each page, what shows that it has loaded, and what to open on it first.
 * `name` tells apart two states of one page. `ui` is for a page that both
 * interfaces have at one address, such as the home page.
 */
export const PAGES: {
  path: string;
  name?: string;
  ready: string;
  signedIn?: boolean;
  ui?: Ui;
  open?: (page: Page) => Promise<void>;
}[] = [
  { path: '/', ready: '[data-layout] canvas' },
  { path: '/', name: '/ in classic', ready: 'h1', ui: 'classic' },
  { path: '/login', ready: 'form' },
  { path: '/login', name: '/login in classic', ready: 'form', ui: 'classic' },
  { path: '/register', ready: 'form' },
  { path: '/register', name: '/register in classic', ready: 'form', ui: 'classic' },
  { path: '/forgot-password', ready: 'form' },
  { path: '/forgot-password', name: '/forgot-password in classic', ready: 'form', ui: 'classic' },
  {
    path: `/reset-password?token=${LINK_TOKEN}`,
    name: '/reset-password in classic',
    ready: 'form',
    ui: 'classic',
  },
  {
    path: `/verify-email?token=${LINK_TOKEN}`,
    name: '/verify-email in classic',
    ready: 'text=Email Verified!',
    ui: 'classic',
  },
  { path: `/reset-password?token=${LINK_TOKEN}`, ready: 'form' },
  { path: '/reset-password', ready: 'text=Request a new reset link' },
  { path: `/verify-email?token=${LINK_TOKEN}`, ready: 'text=Email Verified!' },
  { path: '/pricing', ready: 'h1' },
  { path: '/pricing', name: '/pricing in classic', ready: 'h1', ui: 'classic' },
  { path: '/terms', ready: 'h1' },
  { path: '/terms', name: '/terms in classic', ready: 'h1', ui: 'classic' },
  { path: '/privacy', ready: 'h1' },
  { path: '/privacy', name: '/privacy in classic', ready: 'h1', ui: 'classic' },
  { path: '/methodology', ready: 'h1' },
  { path: '/methodology', name: '/methodology in classic', ready: 'h1', ui: 'classic' },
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
  { path: '/alerts', ready: 'text=AAPL passed your target.', signedIn: true },
  {
    path: '/account',
    ready: 'text=See what Premium has',
    signedIn: true,
    open: async (page) => {
      await page.getByRole('button', { name: 'Delete my account' }).click();
      await page.getByLabel('Your password, to confirm').waitFor();
    },
  },
  { path: '/account-deleted', ready: 'h1' },
  { path: '/office/art', ready: 'h1' },
  { path: '/office/kit', ready: 'h1' },
  { path: '/office/scene', ready: '[data-layout] canvas' },
  { path: '/office', ready: '[data-layout] canvas', signedIn: true },
  {
    path: '/office',
    name: '/office, with the files open',
    ready: '[data-layout] canvas',
    signedIn: true,
    open: async (page) => {
      await page.locator('[data-place="cabinet"]').click();
      await page.getByRole('dialog', { name: 'Files' }).waitFor();
    },
  },
  {
    path: '/office',
    name: "/office, with a person's window open",
    ready: '[data-layout] canvas',
    signedIn: true,
    open: async (page) => {
      await page.locator('[data-place="value"]').click();
      await page.getByRole('dialog', { name: 'Valuation analyst' }).waitFor();
    },
  },
  { path: '/office/report/7', ready: '#viz-dividends svg.recharts-surface', signedIn: true },
  { path: '/office/report/8', ready: '#viz-years svg.recharts-surface', signedIn: true },
  { path: '/office/desk', ready: 'role=heading[name="AAPL"]', signedIn: true },
  { path: '/office/rating/AAPL', ready: 'text=Your call', signedIn: true },
  { path: '/office/account', ready: 'text=Signed in as', signedIn: true },
  {
    path: '/office/alerts',
    ready: 'text=AAPL passed your target.',
    signedIn: true,
  },
  { path: '/market', ready: 'text=Technology', signedIn: true },
  {
    path: '/screener',
    ready: 'form',
    signedIn: true,
    open: async (page) => {
      await page.locator('form button[type=submit]').click();
      await page.getByText('Apple Inc.').first().waitFor();
    },
  },
  { path: '/compare', ready: 'form', signedIn: true },
  { path: '/lists', ready: 'text=Large companies.', signedIn: true },
  { path: '/chart/AAPL', ready: 'svg.recharts-surface', signedIn: true },
  {
    path: '/report/7',
    ready: '#viz-dividends svg.recharts-surface',
    signedIn: true,
    open: async (page) => {
      for (const control of await page.getByText('Show as a table').all()) await control.click();
      await expect(page.locator('details table')).toHaveCount(8);
    },
  },
  {
    path: '/report/8',
    ready: '#viz-years svg.recharts-surface',
    signedIn: true,
    open: async (page) => {
      for (const control of await page.getByText('Show as a table').all()) await control.click();
      await expect(page.locator('details table')).toHaveCount(4);
    },
  },
];
