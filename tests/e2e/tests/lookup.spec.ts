import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { accessToken, media, withWs } from '../ha-ws';
import { setTmdbToken, TMDB_TOKEN } from '../seed';
import { adminState, deleteItems, expect, itemByTitle, openTab, showTmdbPictures, test } from './helpers';

const POSTER = resolve(__dirname, '../../fake_tmdb/posters/plain.jpg');

/** The title search, the posters and the notice, with the fake TMDB of tests/fake_tmdb. */
test.describe('title search', { tag: '@responsive' }, () => {
  test.beforeEach(({ page }) => showTmdbPictures(page));

  test('adds a movie with its details and its poster', async ({ page }) => {
    await deleteItems('Orbit Ten');
    const tab = await openTab(page, '/items');
    await tab.locator('[data-k="add-item"]').click();
    const dialog = tab.locator('#dlg .hkm-dialog');
    await dialog.locator('[name="query"]').fill('orbit');
    await dialog.locator('[data-k="lookup"]').click();
    await expect(dialog.locator('.hkm-result')).toHaveCount(3);
    const picture = dialog.locator('.hkm-result img').first();
    await expect.poll(() => picture.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth)).toBeGreaterThan(0);
    await expect(dialog).toContainText('not endorsed, certified, or otherwise approved by TMDB');
    await dialog.locator('.hkm-result').filter({ hasText: 'Orbit Ten' }).getByRole('button').click();
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(tab.locator('h1')).toHaveText('Orbit Ten');
    await expect.poll(() => tab.locator('.hkm-detail-cover img').evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth)).toBeGreaterThan(100);
    await expect(tab.locator('.hkm-tmdb')).toBeVisible();

    // The user can take the link away. The item and its title stay.
    await tab.locator('[data-k="unlink"]').click();
    await tab.locator('[data-k="confirm-ok"]').click();
    await expect(tab.locator('.hkm-detail-cover img')).toHaveCount(0);
    await expect(tab.locator('h1')).toHaveText('Orbit Ten');
    await deleteItems('Orbit Ten');
  });

  test('finds a box set, and keeps the form if nothing is found', async ({ page }) => {
    const tab = await openTab(page, '/items');
    await tab.locator('[data-k="add-item"]').click();
    const dialog = tab.locator('#dlg .hkm-dialog');
    await dialog.locator('[name="query"]').fill('moss king');
    await dialog.locator('[name="query"]').press('Enter');
    await expect(dialog.locator('.hkm-result')).toContainText('Box set');
    await dialog.locator('[name="query"]').fill('no such title');
    await dialog.locator('[data-k="lookup"]').click();
    await expect(dialog.locator('[data-k="lookup-results"]')).toContainText('Nothing found');
    await dialog.locator('[name="title"]').fill('My own title');
    await expect(dialog.locator('[data-k="d-submit"]')).toBeEnabled();
  });

  test('shows a poster of the user, and refuses a file that is no picture', async ({ page }) => {
    const { id } = await itemByTitle('Winter Bread');
    const tab = await openTab(page, `/items/${id}`);
    const choose = async (file: { name: string; mimeType: string; buffer: Buffer }): Promise<void> => {
      const chooser = page.waitForEvent('filechooser');
      await tab.locator('[data-k="pick-poster"]').click();
      await (await chooser).setFiles(file);
    };
    await choose({ name: 'a.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('no picture') });
    await expect(page.locator('home-assistant')).toContainText(/picture|image/i);
    await choose({ name: 'a.jpg', mimeType: 'image/jpeg', buffer: readFileSync(POSTER) });
    await expect(tab.locator('.hkm-detail-cover img')).toBeVisible();
    await tab.locator('[data-k="remove-poster"]').click();
    await tab.locator('[data-k="confirm-ok"]').click();
    await expect(tab.locator('.hkm-detail-cover img')).toHaveCount(0);
  });

  test('follows the token: without it, the form has the hint and no search', async ({ page }) => {
    const change = async (value: string | null): Promise<void> => {
      const { admin } = JSON.parse(readFileSync(resolve(__dirname, '../.auth/token.json'), 'utf8')) as { admin: string };
      await withWs('admin', async (ws) => setTmdbToken(await accessToken(admin), ws, value));
    };
    const tab = await openTab(page, '/settings');
    await expect(tab.locator('[data-k="lookup-hint"]')).toHaveCount(0);
    await expect(tab.locator('.hkm-tmdb')).toBeVisible();
    await change(null);
    try {
      await expect(tab.locator('[data-k="lookup-hint"]')).toBeVisible();
      await openTab(page, '/items');
      await tab.locator('[data-k="add-item"]').click();
      await expect(tab.locator('#dlg [data-k="lookup"]')).toHaveCount(0);
      await expect(tab.locator('#dlg [data-k="lookup-setup"]')).toBeVisible();
      await expect(media('lookup', { kind: 'movie', query: 'orbit' })).rejects.toThrow();
    } finally {
      await change(TMDB_TOKEN);
    }
    // The posters come back with the token.
    await expect.poll(async () => (await adminState()).items.filter((item: { ref: unknown; poster: string | null }) => item.ref && !item.poster).length, { timeout: 60_000 }).toBe(0);
  });
});
