/**
 * The Content-Security-Policy (#42). It is only reported for now, so a page
 * that breaks it still works: this test is what notices.
 */
import { expect, test } from '@playwright/test';
import { chooseInterface, FakeApi, visit } from './api';
import { PAGES } from './pages';

for (const { path, name = path, ready, signedIn, ui, open } of PAGES) {
  test(`${name} breaks nothing in the security policy`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop', 'the same on the phone');
    await page.addInitScript(() => {
      const seen: string[] = [];
      (window as unknown as { violations: string[] }).violations = seen;
      document.addEventListener('securitypolicyviolation', (event) => {
        const where = event.sourceFile ? ` (${event.sourceFile}:${event.lineNumber})` : '';
        const element = event.target instanceof Element ? event.target.outerHTML.slice(0, 120) : '';
        seen.push(`${event.effectiveDirective}: ${event.blockedURI || 'inline'}${where} ${event.sample} ${element}`);
      });
    });
    const api = await FakeApi.start(page);
    if (signedIn) await api.signIn(page);
    if (ui) await chooseInterface(page, ui);
    const response = await visit(page, path);
    expect(response?.headers()['content-security-policy-report-only']).toContain("default-src 'self'");
    await page.locator(ready).first().waitFor();
    await open?.(page);
    await page.waitForLoadState('load');

    const violations = await page.evaluate(() => (window as unknown as { violations: string[] }).violations);
    expect(violations).toEqual([]);
    api.expectNothingUnexpected();
  });
}
