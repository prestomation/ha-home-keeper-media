import { withWs } from '../ha-ws';
import { adminState, expect, itemByTitle, mediaTab, openCard, SAM_STATE, test } from './helpers';

/** Sam, a user who is not an admin. */
test.describe('a user who is not an admin', { tag: '@responsive' }, () => {
  test.use({ storageState: SAM_STATE });

  test('gets no Media tab, because Home Keeper shows its tabs only to an admin', async ({ page }) => {
    await page.goto('/home-keeper/media', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('home-keeper-panel')).toBeVisible({ timeout: 45_000 });
    await expect(mediaTab(page)).toHaveCount(0);
  });

  test('reads the library, and cannot change it with a command', async ({ page }) => {
    const { id } = await itemByTitle('Lanterns');
    const before = (await adminState()).items.length;
    const card = await openCard(page);
    await expect(card.locator('a[href*="home-keeper"]')).toHaveCount(0);
    await withWs('user', async (ws) => {
      const reply = await ws.call<{ items: Array<{ id: string }> }>({ type: 'home_keeper_media/get_state' });
      expect(reply.items).toHaveLength(before);
      await expect(ws.call({ type: 'home_keeper_media/delete_item', item_id: id })).rejects.toThrow();
      await expect(ws.call({ type: 'home_keeper_media/export_data' })).rejects.toThrow();
    });
    expect((await adminState()).items).toHaveLength(before);
  });

  test('uses the card', async ({ page }) => {
    const card = await openCard(page);
    await expect(card.locator('.head h2')).toHaveText('Media: Sam');
    await expect(card).toContainText('Lanterns');
    // The private notes of Alex are not in a search of Sam.
    await card.locator('[data-k="q"]').fill('last scene');
    await expect(card).toContainText('No item matches');
  });
});
