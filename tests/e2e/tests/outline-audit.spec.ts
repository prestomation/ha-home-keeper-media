import { auditOutlines } from '../outline-audit';
import { adminState, DASHBOARD_URL, expect, itemByTitle, openCard, openTab, shelfIds, test } from './helpers';

/** Each border, ring and outline is whole, on each view and in each dialog. */
test.describe('outlines', { tag: '@responsive' }, () => {
  test('of the tab', async ({ page }) => {
    test.setTimeout(120_000);
    const { id } = await itemByTitle('The Glass Harbor');
    const shelf = shelfIds(await adminState()).get('Bookcase A/Shelf 1');
    for (const path of ['/items', '/items;view=rows;status=done', `/items;shelf=${shelf}`, `/items/${id}`, '/shelves', '/loans', '/loans;tab=returned', '/wishlist', '/settings', '/import']) {
      await openTab(page, path);
      expect.soft(await auditOutlines(page), path).toEqual([]);
    }
  });

  test('of the dialogs', async ({ page }) => {
    const { id } = await itemByTitle('The Glass Harbor');
    const tab = await openTab(page, `/items/${id}`);
    for (const key of ['edit-item', 'add-copy', 'delete-item']) {
      await tab.locator(`[data-k="${key}"]`).click();
      await expect(tab.locator('[role="dialog"], [role="alertdialog"]')).toBeVisible();
      expect.soft(await auditOutlines(page), key).toEqual([]);
      await page.keyboard.press('Escape');
    }
  });

  test('of the card', async ({ page }) => {
    await openCard(page);
    expect(await auditOutlines(page), DASHBOARD_URL).toEqual([]);
  });
});
