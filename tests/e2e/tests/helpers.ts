import { test as base, expect, type BrowserContext, type ConsoleMessage, type Locator, type Page } from '@playwright/test';
import { existsSync } from 'node:fs';
import { basename, resolve } from 'node:path';
import { HA_URL, media, withWs } from '../ha-ws';

export { dateInDays, shelfIds } from '../seed';

type Row = Record<string, any>;

/**
 * Keep Home Assistant from installing its service worker.
 *
 * In a new browser context the worker takes control about 14 s after the first
 * load, and Home Assistant then reloads the page. A reload in the middle of a test
 * resets the tab. Playwright's `serviceWorkers: 'block'` removes
 * `navigator.serviceWorker`, which breaks the start of the Home Assistant frontend,
 * so the init script only makes `register` wait forever.
 */
export async function noServiceWorker(context: BrowserContext): Promise<void> {
  await context.addInitScript(() => {
    const sw = navigator.serviceWorker;
    if (sw) Object.defineProperty(sw, 'register', { value: () => new Promise(() => undefined) });
  });
}

/** An error on the page that comes from our 2 bundles fails the test. */
function trackErrors(page: Page): string[] {
  const errors: string[] = [];
  const ours = (text: string): boolean => /home_keeper_media|home-keeper-media|media-(tab|card)/.test(text);
  page.on('pageerror', (err) => ours(`${err.stack}`) && errors.push(String(err.stack)));
  page.on('console', (msg: ConsoleMessage) => {
    // The browser writes this line for each refused picture or file. The test reads the text.
    if (/\/posters\/|\/import_data/.test(msg.location().url) && msg.text().includes('status of 400')) return;
    if (msg.type() === 'error' && ours(`${msg.text()} ${msg.location().url}`)) errors.push(msg.text());
  });
  return errors;
}

/** The Playwright `test` with no service worker, and with the check for errors. */
export const test = base.extend({
  context: async ({ context }, use) => {
    await noServiceWorker(context);
    await use(context);
  },
  page: async ({ page }, use) => {
    const errors = trackErrors(page);
    await use(page);
    expect(errors).toEqual([]);
  },
});

export { expect };

export const TAB_URL = '/home-keeper/media';
export const DASHBOARD_URL = '/home-keeper-media-e2e/media';
/** The storage state of Sam, who is not an admin. */
export const SAM_STATE = './.auth/sam.json';

/** Match a URL that ends with *path*. Home Keeper can encode each segment 1 more time. */
export function tabUrl(path: string): (url: URL) => boolean {
  return ({ pathname }) => pathname.endsWith(path) || decodeURIComponent(pathname).endsWith(path);
}

/** The tab element in the Home Keeper panel. */
export const mediaTab = (page: Page): Locator => page.locator('home-keeper-panel home-keeper-media-tab');

/** Open a path of the tab and wait for the data. */
export async function openTab(page: Page, path = ''): Promise<Locator> {
  await page.goto(`${TAB_URL}${path}`, { waitUntil: 'domcontentloaded' });
  const tab = mediaTab(page);
  await expect(tab.locator('#main[data-view]')).toBeVisible({ timeout: 45_000 });
  return tab;
}

/** Open the dashboard and wait for the data of the card. */
export async function openCard(page: Page): Promise<Locator> {
  await page.goto(DASHBOARD_URL, { waitUntil: 'domcontentloaded' });
  const card = page.locator('home-keeper-media-card');
  await expect(card.locator('.head h2')).toBeVisible({ timeout: 45_000 });
  return card;
}

/** The `get_state` reply of Alex. */
export const adminState = (): Promise<Row> => media('get_state');

export async function itemByTitle(title: string): Promise<Row> {
  const item = (await adminState()).items.find((row: Row) => row.title === title);
  if (!item) throw new Error(`no item "${title}"`);
  return item;
}

/** Delete each item with one of *titles*, so a test can run again. */
export async function deleteItems(...titles: string[]): Promise<void> {
  for (const item of (await adminState()).items.filter((row: Row) => titles.includes(row.title))) {
    await media('delete_item', { item_id: item.id });
  }
}

/** A `home_keeper_library/<command>` call as Alex. */
export const books = <T = Row>(command: string, fields: Row = {}): Promise<T> =>
  withWs('admin', (ws) => ws.call<T>({ type: `home_keeper_library/${command}`, ...fields }));

/** The config entry of *domain*. */
export const entryOf = (domain: string): Promise<Row> =>
  withWs('admin', async (ws) => (await ws.call<Row[]>({ type: 'config_entries/get', domain }))[0]);

/** Turn the integration *domain* off or on, as a user does in the settings. */
export async function setDisabled(domain: string, off: boolean): Promise<void> {
  const { entry_id } = await entryOf(domain);
  await withWs('admin', (ws) => ws.call({ type: 'config_entries/disable', entry_id, disabled_by: off ? 'user' : null }));
}

/**
 * Show the pictures of the fake TMDB in the results. Home Assistant gives the address of the
 * fake, which the browser cannot read. The page gets the address of the real one in its
 * place, and the file comes from the fake. Call it before the page opens.
 */
export async function showTmdbPictures(page: Page): Promise<void> {
  await page.routeWebSocket(/\/api\/websocket/, (socket) => {
    const server = socket.connectToServer();
    server.onMessage((message) => socket.send(typeof message === 'string' ? message.replaceAll('http://tmdb:8080', 'https://image.tmdb.org') : message));
  });
  await page.route('https://image.tmdb.org/**', (route) => {
    const file = resolve(__dirname, '../../fake_tmdb/posters', basename(new URL(route.request().url()).pathname));
    return route.fulfill({ path: existsSync(file) ? file : resolve(file, '../plain.jpg') });
  });
}

export { HA_URL };
