import { media } from '../ha-ws';
import { deleteItems, expect, itemByTitle, openTab, shelfIds, adminState, TAB_URL, tabUrl, test } from './helpers';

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

  /** How often *person* finished the item *title*. */
  const times = async (title: string, person: string): Promise<number> => (await itemByTitle(title)).statuses[person]?.times ?? 0;

  // In the next 2 tests, the field has the focus and sent no change event yet. Chrome sends it
  // when a render removes the field, and the page shows another record then.
  test('saves a typed count on its own item after Back', async ({ page }) => {
    const [item, other] = [await itemByTitle('Paper Moons'), await itemByTitle('Winter Bread')];
    const before = await times('Winter Bread', 'alex');
    const tab = await openTab(page, `/items/${other.id}`);
    await page.evaluate((url) => {
      history.pushState(null, '', url);
      window.dispatchEvent(new CustomEvent('location-changed'));
    }, `${TAB_URL}/items/${item.id}`);
    await expect(tab.locator('h1')).toHaveText('Paper Moons');
    await tab.locator('[data-k="s-times"]').fill('7');
    await page.goBack();
    await expect(tab.locator('h1')).toHaveText('Winter Bread');
    await expect(tab.locator('[data-k="s-times"]')).toHaveValue(String(before));
    await expect.poll(() => times('Paper Moons', 'alex')).toBe(7);
    expect(await times('Winter Bread', 'alex')).toBe(before);
    await media('clear_status', { item_id: item.id, person_id: 'alex' });
  });

  test('saves a typed count for its own person after the selection of another one', async ({ page }) => {
    const { id } = await itemByTitle('Paper Moons');
    const before = await times('Paper Moons', 'sam');
    const tab = await openTab(page, `/items/${id}`);
    await tab.locator('[data-k="s-times"]').fill('8');
    await tab.locator('[data-k="sp"]').selectOption('sam');
    await expect(tab.locator('[data-k="s-times"]')).toHaveValue(String(before));
    await expect.poll(() => times('Paper Moons', 'alex')).toBe(8);
    expect(await times('Paper Moons', 'sam')).toBe(before);
    await media('clear_status', { item_id: id, person_id: 'alex' });
  });

  test('keeps the keyboard in the dialog, and the price after a text that is no number', async ({ page }) => {
    const { id, copies } = await itemByTitle('Winter Bread');
    const tab = await openTab(page, `/items/${id}`);
    const opener = tab.locator(`[data-k="ec-${copies[0].id}"]`);
    await opener.focus();
    await page.keyboard.press('Enter');
    const dialog = tab.locator('#dlg .hkm-dialog');
    await expect(dialog).toBeVisible();
    const inside = (): Promise<boolean> => tab.evaluate((el) => Boolean(el.shadowRoot!.activeElement?.closest('#dlg .hkm-dialog')));
    for (const key of ['Tab', 'Shift+Tab']) {
      for (let i = 0; i < 20; i += 1) {
        await page.keyboard.press(key);
        expect(await inside(), `${key} ${i}`).toBe(true);
      }
    }
    await dialog.locator('[name="price"]').fill('1,234.50');
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(dialog.locator('[data-field="price"] [role="alert"]')).toBeVisible();
    await expect(dialog.locator('[name="price"]')).toBeFocused();
    expect((await itemByTitle('Winter Bread')).copies[0].price).toBe(copies[0].price);

    // The question before the text goes away holds the keyboard too.
    await page.keyboard.press('Escape');
    const ask = tab.getByRole('alertdialog');
    await expect(ask).toBeVisible();
    for (let i = 0; i < 5; i += 1) {
      await page.keyboard.press('Tab');
      expect(await tab.evaluate((el) => Boolean(el.shadowRoot!.activeElement?.closest('[role="alertdialog"]')))).toBe(true);
    }
    await ask.locator('[data-k="confirm-ok"]').click();
    await expect(dialog).toHaveCount(0);
    await expect(opener).toBeFocused();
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
