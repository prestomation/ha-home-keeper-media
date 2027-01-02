import { withWs } from '../ha-ws';
import { expect, itemByTitle, openCard, openTab, SAM_STATE, test } from './helpers';

/** Sam, a user who is not an admin. */
test.describe('a user who is not an admin', { tag: '@responsive' }, () => {
  test.use({ storageState: SAM_STATE });

  test('sees the library and no action of an admin', async ({ page }) => {
    const tab = await openTab(page);
    await expect(tab.locator('.hkm-tile')).toHaveCount(21);
    for (const view of ['items', 'shelves', 'loans', 'wishlist', 'settings']) {
      await tab.locator(`[data-k="nav-${view}"]`).click();
      await expect(tab.locator('#main')).toHaveAttribute('data-view', view);
      await expect(tab.locator('[data-act^="add-"], [data-act^="edit-"], [data-act^="delete-"], [data-act="lend"], [data-act="borrow"], [data-act="import"], [data-act="export"]')).toHaveCount(0);
    }
  });

  test('sets the own status, and cannot do more with a command', async ({ page }) => {
    const { id } = await itemByTitle('Kite Season');
    const tab = await openTab(page, `/items/${id}`);
    await tab.locator('[data-k="ss-want"]').click();
    await expect(tab.locator('[data-k="ss-want"]')).toHaveAttribute('aria-pressed', 'true');
    await withWs('user', async (ws) => {
      await ws.call({ type: 'home_keeper_media/clear_status', item_id: id });
      await expect(ws.call({ type: 'home_keeper_media/delete_item', item_id: id })).rejects.toThrow();
    });
    await expect(tab.locator('[data-k="ss-want"]')).toHaveAttribute('aria-pressed', 'false');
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
