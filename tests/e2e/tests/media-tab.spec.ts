import { media } from '../ha-ws';
import { deleteItems, expect, itemByTitle, openTab, shelfIds, adminState, tabUrl, test } from './helpers';

/** The items of the Media tab: the list, the page of an item, add, edit and delete. */
test.describe('items', { tag: '@responsive' }, () => {
  test('opens from the navigation of the panel, and finds an item', async ({ page }) => {
    const tab = await openTab(page);
    await expect(tab.locator('.hkm-tile')).toHaveCount(21);
    await tab.locator('[data-k="q"]').fill('okafor ferry');
    await expect(tab.locator('.hkm-tile')).toHaveCount(1);
    await expect(page).toHaveURL(tabUrl('/media/items;q=okafor%20ferry'));
    await tab.locator('.hkm-tile').click();
    await expect(tab.locator('h1')).toHaveText('Night Ferry');
    await page.goBack();
    await expect(tab.locator('[data-k="q"]')).toHaveValue('okafor ferry');
  });

  test('filters by kind, status, format and shelf, and keeps the filters after a reload', async ({ page }) => {
    const shelf = shelfIds(await adminState()).get('TV cabinet/Top');
    const tab = await openTab(page, `/items;shelf=${shelf}`);
    await expect(tab.locator('.hkm-tile')).toHaveCount(5);
    await tab.locator('[data-k="f-format"]').selectOption('bluray');
    await expect(tab.locator('.hkm-tile')).toHaveCount(2);
    await tab.locator('[data-k="st-done"]').click();
    await expect(tab.locator('.hkm-tile')).toHaveCount(1);
    await page.reload();
    await expect(tab.locator('.hkm-tile')).toHaveCount(1);
    await tab.locator('[data-k="f-kind"]').selectOption('other');
    await expect(tab.locator('.hkm-empty')).toBeVisible();
    await tab.locator('[data-k="clear"]').click();
    await expect(tab.locator('.hkm-tile')).toHaveCount(21);
  });

  test('adds an item of another kind, edits it, changes its kind and deletes it', async ({ page }) => {
    await deleteItems('Little Trains', 'Little Trains 2');
    const tab = await openTab(page);
    const dialog = tab.locator('#dlg .hkm-dialog');
    await tab.locator('[data-k="add-item"]').click();
    await dialog.locator('[name="kind"]').selectOption('other');
    await dialog.locator('[name="label"]').fill('Audio book');
    await dialog.locator('[name="title"]').fill('Little Trains');
    await dialog.locator('[name="makers"]').fill('Ada Fixture');
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(tab.locator('h1')).toHaveText('Little Trains');
    await expect(tab.locator('#main')).toContainText('Audio book');

    await tab.locator('[data-k="edit-item"]').click();
    await dialog.locator('[name="title"]').fill('Little Trains 2');
    await dialog.locator('[name="kind"]').selectOption('movie');
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(tab.locator('h1')).toHaveText('Little Trains 2');
    await tab.locator('[data-k="edit-item"]').click();
    await dialog.locator('[name="kind"]').selectOption('other');
    // The text of the first kind is still there.
    await expect(dialog.locator('[name="label"]')).toHaveValue('Audio book');
    await dialog.locator('[data-k="d-cancel"]').click();

    await tab.locator('[data-k="delete-item"]').click();
    const ask = tab.getByRole('alertdialog');
    await expect(ask).toContainText('Delete "Little Trains 2"?');
    await ask.locator('[data-k="confirm-cancel"]').click();
    await expect(tab.locator('h1')).toHaveText('Little Trains 2');
    await tab.locator('[data-k="delete-item"]').click();
    await ask.locator('[data-k="confirm-ok"]').click();
    await expect(tab.locator('.hkm-tile')).toHaveCount(21);
  });

  test('sets the status, and a second click takes it away', async ({ page }) => {
    const { id } = await itemByTitle('Paper Moons');
    await media('clear_status', { item_id: id, person_id: 'alex' }).catch(() => undefined);
    const tab = await openTab(page, `/items/${id}`);
    await tab.locator('[data-k="ss-done"]').click();
    await expect(tab.locator('[data-k="ss-done"]')).toHaveAttribute('aria-pressed', 'true');
    await expect(tab.locator('[data-k="s-finished"]')).not.toHaveValue('');
    await tab.locator('[data-k="star-4"]').click();
    await expect(tab.locator('.hkm-star.on')).toHaveCount(4);
    await tab.locator('[data-k="ss-done"]').click();
    await expect(tab.locator('[data-k="ss-done"]')).toHaveAttribute('aria-pressed', 'false');
    await expect(tab.locator('.hkm-star.on')).toHaveCount(4);
    await tab.locator('[data-k="clear-status"]').click();
    await tab.locator('[data-k="confirm-ok"]').click();
    await expect(tab.locator('.hkm-star.on')).toHaveCount(0);
  });

  test('shows the open page in the navigation', async ({ page }) => {
    const tab = await openTab(page, '/settings');
    await expect(tab.locator('[data-k="nav-settings"]')).toBeInViewport({ ratio: 0.9 });
  });

  test('follows a change from another place with no reload', async ({ page }) => {
    await deleteItems('From a service');
    const tab = await openTab(page);
    await expect(tab.locator('.hkm-tile')).toHaveCount(21);
    await media('add_item', { title: 'From a service', kind: 'movie' });
    await expect(tab.locator('.hkm-tile')).toHaveCount(22);
    await deleteItems('From a service');
    await expect(tab.locator('.hkm-tile')).toHaveCount(21);
  });
});
