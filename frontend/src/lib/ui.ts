/**
 * The two interfaces, and the same page in each (#158).
 *
 * The office is the default. Classic is chosen with a cookie, which the
 * server reads (`middleware.ts`), so a page never shows one interface and then
 * jumps to the other. Both keep their addresses: a bookmark, an email link or
 * a page Stripe returns to opens the same page in the chosen one.
 *
 * Runs in the middleware too, so it must use nothing but plain JavaScript.
 */
export type Ui = 'office' | 'classic';

export const UI_COOKIE = 'ui';

/** A value that cannot be read, or none, is the office. */
export const chosen = (value: string | undefined): Ui =>
  value === 'classic' ? 'classic' : 'office';

const TO_OFFICE: [RegExp, string][] = [
  [/^\/dashboard\/?$/, '/office'],
  [/^\/report\/([^/]+)\/?$/, '/office/report/$1'],
  [/^\/rating\/?$/, '/office/desk'],
  [/^\/rating\/([^/]+)\/?$/, '/office/rating/$1'],
  [/^\/portfolio\/?$/, '/office/desk'],
  [/^\/alerts\/?$/, '/office/alerts'],
  [/^\/account\/?$/, '/office/account'],
];

const TO_CLASSIC: [RegExp, string][] = [
  [/^\/office\/?$/, '/dashboard'],
  [/^\/office\/report\/([^/]+)\/?$/, '/report/$1'],
  [/^\/office\/rating\/([^/]+)\/?$/, '/rating/$1'],
  [/^\/office\/desk\/?$/, '/portfolio'],
  [/^\/office\/alerts\/?$/, '/alerts'],
  [/^\/office\/account\/?$/, '/account'],
];

// Only in classic, because they show the market data provider's figures,
// whose display terms are still open (#67).
const CLASSIC_ONLY = /^\/(market|screener|compare|lists|chart)(\/|$)/;

export const HOME: Record<Ui, string> = { office: '/office', classic: '/dashboard' };

/** Which interface a page is part of. The public pages are part of both. */
export function interfaceOf(path: string): Ui | null {
  if (/^\/office(\/|$)/.test(path)) return 'office';
  if (CLASSIC_ONLY.test(path) || TO_OFFICE.some(([from]) => from.test(path))) return 'classic';
  return null;
}

/** The same page in this interface, or null if it has none there. */
export function samePageIn(ui: Ui, path: string): string | null {
  if (interfaceOf(path) !== (ui === 'office' ? 'classic' : 'office')) return path;
  for (const [from, to] of ui === 'office' ? TO_OFFICE : TO_CLASSIC) {
    if (from.test(path)) return path.replace(from, to);
  }
  return null;
}

/** Where to go after choosing an interface on this page: the same page, or the start. */
export function afterSwitch(ui: Ui, path: string): string {
  return samePageIn(ui, path) ?? HOME[ui];
}

/** The address that switches to this interface, from this page. */
export const switchAddress = (ui: Ui, path: string) =>
  `/interface/${ui}?next=${encodeURIComponent(path)}`;
