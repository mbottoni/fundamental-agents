/** The office scene, in fixed, made-up states (#150). */
import { gzipSync } from 'node:zlib';
import { expect, test, type Page } from '@playwright/test';
import { FakeApi, visit } from './api';
import { problems } from './axe';

const LABELS = [
  'Front desk', 'Records', 'Business', 'Value', 'Numbers', 'Writer', 'Your desk', 'Files',
  'Alerts', 'Account',
];
const EXAMPLES = [
  'Quiet', 'Front desk working', 'Value working', 'Folder moving', 'Finished', 'A problem',
];
/** Compressed. The office page's own code, and its picture with all the art (#147). */
const CODE_LIMIT = 20_000;
/** A row of one character's art, which only the picture has. */
const ART = '.KHHHhHHHHHHHKK.';
const ART_LIMIT = 40_000;

async function open(page: Page): Promise<string[]> {
  const wrong: string[] = [];
  page.on('pageerror', (error) => wrong.push(error.message));
  page.on('console', (message) => message.type() === 'error' && wrong.push(message.text()));
  page.on('request', (request) => request.url().includes('/api/') && wrong.push(request.url()));
  await visit(page, '/office/scene');
  await page.locator('canvas').waitFor();
  return wrong;
}

const places = (page: Page) => page.locator('[data-place]');

/** The picture at its own size. It has no text, so it is the same everywhere. */
const picture = (page: Page) =>
  page.locator('canvas').evaluate((canvas: HTMLCanvasElement) => canvas.toDataURL('image/png'));

const asFile = (url: string) => Buffer.from(url.split(',')[1], 'base64');

/** How many pictures are drawn in this time. */
async function drawnIn(page: Page, ms: number): Promise<number> {
  const before = await page.evaluate(() => (window as unknown as { drawn: number }).drawn);
  await page.waitForTimeout(ms);
  return (await page.evaluate(() => (window as unknown as { drawn: number }).drawn)) - before;
}

const countPictures = (page: Page) =>
  page.addInitScript(() => {
    const counted = window as unknown as { drawn: number };
    counted.drawn = 0;
    const real = CanvasRenderingContext2D.prototype.drawImage;
    CanvasRenderingContext2D.prototype.drawImage = function (...args: unknown[]) {
      counted.drawn += 1;
      return (real as (...all: unknown[]) => void).apply(this, args);
    };
  });

test('every place works with the keyboard, in an order that makes sense', async ({ page }) => {
  const wrong = await open(page);
  expect(await places(page).allInnerTexts()).toEqual(LABELS);
  await places(page).first().focus();
  for (let i = 0; i < LABELS.length; i += 1) {
    const place = places(page).nth(i);
    await expect(place).toBeFocused();
    expect(await place.getAttribute('aria-label')).toMatch(new RegExp(`^${LABELS[i]}`));
    if (LABELS[i] !== 'Account') {
      await page.keyboard.press('Enter');
      await expect(page.getByRole('dialog')).toContainText(`place: ${LABELS[i]}`);
      await page.keyboard.press('Escape');
      await expect(place).toBeFocused();
      await page.keyboard.press('Tab');
    }
  }
  await expect(page.getByRole('link', { name: 'Account', exact: true })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/office\/kit$/);
  expect(wrong).toEqual([]);
});

test('the names say what the picture shows', async ({ page }) => {
  const wrong = await open(page);
  await page.getByLabel('Value working').check();
  await expect(page.getByRole('button', { name: 'Value: Valuation analyst. Working' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Records: Records clerk. Finished' })).toBeVisible();
  await page.getByLabel('A problem').check();
  await expect(
    page.getByRole('button', { name: 'Records: Records clerk. Has a problem' })
  ).toBeVisible();
  expect(wrong).toEqual([]);
});

test('it moves until still pictures are chosen', async ({ page }) => {
  await countPictures(page);
  const wrong = await open(page);
  const moving = await drawnIn(page, 2000);
  expect(moving).toBeGreaterThan(4);
  expect(moving).toBeLessThan(20); // about 8 a second, and not one for every frame

  await page.getByLabel('Still pictures').check();
  await page.waitForTimeout(200);
  expect(await drawnIn(page, 800)).toBe(0);
  const quiet = await picture(page);
  // It still shows what happens.
  await page.getByLabel('A problem').check();
  await expect.poll(() => picture(page)).not.toBe(quiet);
  expect(await drawnIn(page, 800)).toBe(0);
  expect(wrong).toEqual([]);
});

test('it follows the device’s motion setting, and changes to it', async ({ page }) => {
  await countPictures(page);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const wrong = await open(page);
  await page.waitForTimeout(200);
  expect(await drawnIn(page, 800)).toBe(0);
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.waitForTimeout(200);
  expect(await drawnIn(page, 1000)).toBeGreaterThan(2);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForTimeout(200);
  expect(await drawnIn(page, 800)).toBe(0);
  expect(wrong).toEqual([]);
});

test('it draws nothing while the tab is hidden, and goes on afterwards', async ({ page }) => {
  await countPictures(page);
  const wrong = await open(page);
  const hide = (hidden: boolean) =>
    page.evaluate((value) => {
      Object.defineProperty(document, 'hidden', { configurable: true, get: () => value });
      document.dispatchEvent(new Event('visibilitychange'));
    }, hidden);

  expect(await drawnIn(page, 1000)).toBeGreaterThan(2);
  await hide(true);
  await page.waitForTimeout(200);
  expect(await drawnIn(page, 1000)).toBe(0);
  // Nor does a change start it again.
  await page.getByLabel('Finished').check();
  await page.waitForTimeout(200);
  expect(await drawnIn(page, 1000)).toBe(0);
  await hide(false);
  expect(await drawnIn(page, 1000)).toBeGreaterThan(2);
  expect(wrong).toEqual([]);
});

/** The files of code that a page downloads, and their compressed size. */
async function scripts(page: Page, path: string): Promise<Map<string, number>> {
  const found = new Map<string, number>();
  const reading: Promise<void>[] = [];
  page.on('response', (response) => {
    if (response.request().resourceType() !== 'script') return;
    reading.push(
      response.body().then((body) => void found.set(response.url(), gzipSync(body).length))
    );
  });
  await visit(page, path);
  await page.waitForLoadState('networkidle');
  await Promise.all(reading);
  return found;
}

test('the office is a small download, and other pages do not have it', async ({ browser }) => {
  const visit = async (path: string) => {
    const context = await browser.newContext({ baseURL: 'http://localhost:3210' });
    const page = await context.newPage();
    const api = await FakeApi.start(page);
    await api.signIn(page);
    const found = await scripts(page, path);
    // The page's own code is named in its HTML. The picture is loaded later.
    const html = await (await page.request.get(path)).text();
    const hasArt = new Set<string>();
    for (const url of Array.from(found.keys())) {
      if ((await (await page.request.get(url)).text()).includes(ART)) hasArt.add(url);
    }
    await context.close();
    return { found, hasArt, isPage: (url: string) => html.includes(new URL(url).pathname) };
  };
  // Another signed-in page has everything that they share, such as signing in.
  const other = await visit('/dashboard');
  const office = await visit('/office');
  const own = Array.from(office.found).filter(([url]) => !other.found.has(url));
  const size = (pick: (url: string) => boolean) =>
    own.filter(([url]) => pick(url)).reduce((sum, [, bytes]) => sum + bytes, 0);
  const code = size(office.isPage);
  // The picture's files are the ones with the art, and what loads with them.
  // Others are other pages', which Next.js loads early for links.
  const picture = size((url) => office.hasArt.has(url));
  const early = size((url) => !office.isPage(url) && !office.hasArt.has(url));
  console.log(
    `The office's own code: ${code} bytes compressed, its picture ${picture}, and other pages' ${early}`
  );
  expect(other.found.size).toBeGreaterThan(2);
  expect(code).toBeGreaterThan(2_000);
  expect(code).toBeLessThan(CODE_LIMIT);
  expect(picture).toBeGreaterThan(2_000);
  expect(picture).toBeLessThan(ART_LIMIT);
  // The art is only in the picture, which the dashboard does not have.
  expect(office.hasArt.size).toBeGreaterThan(0);
  office.hasArt.forEach((url) => expect(office.isPage(url)).toBe(false));
  expect(other.hasArt.size).toBe(0);
});

/** Only the picture's own file has the art in it. Returns how many were blocked. */
async function blockPicture(page: Page): Promise<() => number> {
  let blocked = 0;
  await page.route('**/_next/static/chunks/*.js', async (route) => {
    const response = await route.fetch();
    if (!(await response.text()).includes(ART)) return route.fulfill({ response });
    blocked += 1;
    return route.abort();
  });
  return () => blocked;
}

test('everything works when the picture cannot be loaded', async ({ page }) => {
  const blocked = await blockPicture(page);
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await visit(page, '/office/scene');
  await expect(page.getByText('The picture could not be loaded.')).toBeVisible();
  expect(blocked()).toBeGreaterThan(0);
  await expect(page.locator('canvas')).toHaveCount(0);

  await page.getByLabel('A problem').check();
  await page.getByRole('button', { name: 'Records: Records clerk. Has a problem' }).click();
  await expect(page.getByRole('dialog')).toContainText('place: Records');
  await page.keyboard.press('Escape');
  expect(await problems(page)).toEqual([]);
  expect(errors).toEqual([]);
});

// Real pairs: phones have dense screens, and zooming in raises the density.
for (const [width, density] of [[1280, 1], [900, 1], [700, 1], [700, 2], [390, 3], [320, 2], [320, 4]]) {
  test(`without the picture, nothing is covered at ${width} pixels (${density}x)`, async ({
    browser,
  }) => {
    const context = await browser.newContext({
      viewport: { width, height: 900 },
      deviceScaleFactor: density,
      baseURL: 'http://localhost:3210',
    });
    const page = await context.newPage();
    await blockPicture(page);
    await visit(page, '/office/scene');
    const message = (await page.getByText('The picture could not be loaded.').boundingBox())!;
    await expect(places(page)).toHaveCount(LABELS.length);
    for (const place of await places(page).all()) {
      expect(await place.evaluate((one) => getComputedStyle(one).borderTopWidth)).toBe('2px');
      const box = (await place.boundingBox())!;
      const isApart = box.y + box.height <= message.y || message.y + message.height <= box.y;
      expect(isApart, await place.innerText()).toBe(true);
    }
    await context.close();
  });
}

test('everything works when the browser cannot draw', async ({ page }) => {
  await page.addInitScript(() => {
    HTMLCanvasElement.prototype.getContext = () => null;
  });
  const wrong = await open(page);
  await page.getByRole('button', { name: 'Your desk' }).click();
  await expect(page.getByRole('dialog')).toContainText('place: Your desk');
  expect(wrong).toEqual([]);
});

test('it works with a policy that allows no inline styles and no eval', async ({ page }) => {
  const refused: string[] = [];
  page.on('console', (message) => {
    if (/content security policy/i.test(message.text())) refused.push(message.text());
  });
  await page.route('**/office/scene', async (route) => {
    const response = await route.fetch();
    // Next.js still needs its own inline scripts. #42 is about those.
    const policy = "default-src 'self'; style-src 'self'; script-src 'self' 'unsafe-inline'";
    return route.fulfill({
      response,
      headers: { ...response.headers(), 'content-security-policy': policy },
    });
  });
  const answer = await visit(page, '/office/scene');
  expect(answer!.headers()['content-security-policy']).toContain("style-src 'self'");
  await page.locator('canvas').waitFor();

  const scene = (await page.locator('[data-layout]').boundingBox())!;
  const desk = (await page.locator('[data-place="writer"]').boundingBox())!;
  expect(scene.width).toBeGreaterThan(1000);
  expect(desk.x).toBeGreaterThan(scene.x + scene.width * 0.7);
  expect(desk.y).toBeGreaterThan(scene.y + scene.height * 0.6);
  expect(refused).toEqual([]);
});

const SIZES: [number, number, string][] = [
  [320, 2, 'phone'], [360, 3, 'phone'], [390, 3, 'phone'], [412, 2.625, 'phone'],
  [700, 1, 'phone'], [768, 1, 'phone'], [700, 2, 'wide'], [768, 2, 'wide'],
  [1024, 1, 'wide'], [1280, 1.25, 'wide'], [1280, 2, 'wide'], [1920, 1, 'wide'],
];
for (const [width, density, layout] of SIZES) {
  test(`it fits, with sharp pixels, at ${width} pixels (${density}x)`, async ({ browser }) => {
    const context = await browser.newContext({
      viewport: { width, height: 900 },
      deviceScaleFactor: density,
      baseURL: 'http://localhost:3210',
    });
    const page = await context.newPage();
    const wrong = await open(page);
    const pageWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(pageWidth).toBeLessThanOrEqual(width);
    await expect(page.locator('[data-layout]')).toHaveAttribute('data-layout', layout);

    const canvas = (await page.locator('canvas').boundingBox())!;
    const own = await page
      .locator('canvas')
      .evaluate((c: HTMLCanvasElement) => ({ w: c.width, h: c.height }));
    for (const scale of [(canvas.width * density) / own.w, (canvas.height * density) / own.h]) {
      expect(Math.abs(scale - Math.round(scale))).toBeLessThan(0.02);
    }

    for (const place of await places(page).all()) {
      const box = (await place.boundingBox())!;
      expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44);
      const label = (await place.locator('span').boundingBox())!;
      expect(label.x).toBeGreaterThanOrEqual(0);
      expect(label.x + label.width).toBeLessThanOrEqual(width);
    }
    expect(wrong).toEqual([]);
    await context.close();
  });
}

test('it changes between the two layouts with the window', async ({ page }) => {
  const wrong = await open(page);
  const scene = page.locator('[data-layout]');
  await expect(scene).toHaveAttribute('data-layout', 'wide');
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(scene).toHaveAttribute('data-layout', 'phone');
  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(scene).toHaveAttribute('data-layout', 'wide');
  expect(wrong).toEqual([]);
});

for (const [layout, width] of [['wide', 1280], ['phone', 390]] as const) {
  test.describe(`the ${layout} office, without motion`, () => {
    test.use({ contextOptions: { reducedMotion: 'reduce' }, viewport: { width, height: 900 } });

    for (const name of EXAMPLES) {
      test(`looks as it should: ${name}`, async ({ page }) => {
        const wrong = await open(page);
        await page.getByLabel(name, { exact: true }).check();
        await expect(page.getByRole('status')).toHaveText(`Now showing: ${name}`);
        await page.waitForTimeout(200);
        const file = `${layout}-${name.toLowerCase().replace(/ /g, '-')}.png`;
        expect(asFile(await picture(page))).toMatchSnapshot(file, { maxDiffPixels: 0, threshold: 0 });
        expect(await problems(page)).toEqual([]);
        expect(wrong).toEqual([]);
      });
    }
  });
}
