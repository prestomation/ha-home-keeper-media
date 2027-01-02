import { media, withWs } from '../ha-ws';
import { adminState, entryOf, expect, HA_URL, openCard, openTab, setDisabled, shelfIds, test } from './helpers';
import { accessToken } from '../ha-ws';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

/**
 * 1 of the integrations goes away. This file is the last one, because it changes the home.
 * The global setup adds what it removed, so another run can follow.
 */
test.describe.configure({ mode: 'serial' });

async function removeEntry(domain: string): Promise<void> {
  const { entry_id } = await entryOf(domain);
  const tokens = JSON.parse(readFileSync(resolve(__dirname, '../.auth/token.json'), 'utf8')) as { admin: string };
  const r = await fetch(`${HA_URL}/api/config/config_entries/entry/${entry_id}`, {
    method: 'DELETE', headers: { Authorization: `Bearer ${await accessToken(tokens.admin)}` },
  });
  expect(r.ok).toBe(true);
}

test('without Home Keeper the card works, and a repair issue says what to do', async ({ page }) => {
  await setDisabled('home_keeper', true);
  try {
    await expect
      .poll(() => withWs('admin', async (ws) => (await ws.call<{ issues: Array<{ domain: string }> }>({ type: 'repairs/list_issues' })).issues.filter((row) => row.domain === 'home_keeper_media').length))
      .toBe(1);
    const card = await openCard(page);
    await expect(card).toContainText('The Quiet Engine');
    await expect(card.locator('a[href^="/home-keeper/"]')).toHaveCount(0);
    expect((await adminState()).items).toHaveLength(21);
  } finally {
    await setDisabled('home_keeper', false);
  }
  await expect.poll(() => withWs('admin', async (ws) => JSON.stringify(await ws.call({ type: 'home_keeper/get_panel_tabs' }))), { timeout: 30_000 }).toContain('home-keeper-media-tab');
  const tab = await openTab(page);
  await expect(tab.locator('.hkm-tile')).toHaveCount(21);
});

test('without the library the shelves stay, and change here', async ({ page }) => {
  const tab = await openTab(page, '/shelves');
  await expect(tab.locator('[data-k^="bk-"]').first()).toBeVisible();
  await removeEntry('home_keeper_library');
  // The open page follows.
  await expect(tab.locator('[data-k="add-room"]')).toBeVisible();
  await expect(tab.locator('[data-k^="bk-"]')).toHaveCount(0);
  await expect(tab.locator('.hkm-spine').first()).toBeVisible();

  await tab.locator('[data-k="add-room"]').click();
  await tab.locator('#dlg [name="name"]').fill('Attic');
  await tab.locator('#dlg [data-k="d-submit"]').click();
  await expect(tab.locator('h1')).toHaveText('Attic');
  await tab.locator('[data-k="delete-room"]').click();
  await expect(tab.getByRole('alertdialog')).toContainText('Delete "Attic"?');
  await tab.locator('[data-k="confirm-ok"]').click();
  await expect(tab.locator('[data-k^="room-"]')).toHaveCount(2);
  expect((await media<{ places: { status: string } }>('get_state')).places.status).toBe('own');
});

test('without this integration the library has no link to it', async ({ page }) => {
  // The library comes back first, and has the places again.
  const { ensureEntry } = await import('../seed');
  const tokens = JSON.parse(readFileSync(resolve(__dirname, '../.auth/token.json'), 'utf8')) as { admin: string };
  await withWs('admin', async (ws) => ensureEntry(await accessToken(tokens.admin), ws, 'home_keeper_library'));
  await expect.poll(async () => (await adminState()).places.status).toBe('shared');
  const shelf = shelfIds(await adminState()).get('Bookcase A/Shelf 1');
  await page.goto(`/home-keeper/library/books;shelf=${shelf}`, { waitUntil: 'domcontentloaded' });
  const library = page.locator('home-keeper-panel home-keeper-library-tab');
  await expect(library.locator('.hkl-others')).toContainText('4', { timeout: 45_000 });
  await removeEntry('home_keeper_media');
  await expect(library.locator('.hkl-others')).toHaveCount(0);
  await page.goto('/home-keeper/media', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('home-keeper-panel')).toBeVisible();
  await expect(page.locator('home-keeper-media-tab')).toHaveCount(0);
});
