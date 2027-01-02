import { adminState, books, expect, openTab, shelfIds, tabUrl, test } from './helpers';

/** Books and media on the same shelves. Home Keeper Library has the places. */
test.describe('shared shelves', { tag: '@responsive' }, () => {
  test('each tab links to the other one', async ({ page }) => {
    const shelf = shelfIds(await adminState()).get('Bookcase A/Shelf 1');
    const tab = await openTab(page, '/shelves');
    await expect(tab.locator(`[data-k="bk-${shelf}"]`)).toHaveText('12 books');
    await page.evaluate(() => Object.assign(window, { samePage: true }));
    await tab.locator(`[data-k="bk-${shelf}"]`).click();
    await expect(page).toHaveURL(tabUrl(`/library/books;shelf=${shelf}`));
    const library = page.locator('home-keeper-panel home-keeper-library-tab');
    await expect(library.locator('.hkl-tile')).toHaveCount(12);
    // The library counts the 4 items of this shelf, and its link comes back here.
    await library.locator('.hkl-others a').click();
    await expect(page).toHaveURL(tabUrl(`/media/items;shelf=${shelf}`));
    await expect(tab.locator('.hkm-tile')).toHaveCount(4);
    expect(await page.evaluate(() => (window as unknown as { samePage?: boolean }).samePage)).toBe(true);
  });

  test('the count follows a book that moves', async ({ page }) => {
    const ids = shelfIds(await adminState());
    const [one, two] = [ids.get('Bookcase A/Shelf 2'), ids.get('Bookcase A/Shelf 3')];
    const copy = (await books('get_state')).copies.find((row: { shelf_id: string }) => row.shelf_id === one);
    const tab = await openTab(page, '/shelves');
    await expect(tab.locator(`[data-k="bk-${one}"]`)).toHaveText('1 book');
    await expect(tab.locator(`[data-k="bk-${two}"]`)).toHaveCount(0);
    await books('move_copy', { copy_id: copy.id, shelf_id: two });
    await expect(tab.locator(`[data-k="bk-${two}"]`)).toHaveText('1 book');
    await expect(tab.locator(`[data-k="bk-${one}"]`)).toHaveCount(0);

    // The page of a shelf shows the count too, also with no media there.
    await openTab(page, `/items;shelf=${two}`);
    await expect(tab.locator('.hkm-tile')).toHaveCount(0);
    await expect(tab.locator(`[data-k="bk-${two}"]`)).toHaveText('1 book');
    await books('move_copy', { copy_id: copy.id, shelf_id: one });
    await expect(tab.locator(`[data-k="bk-${two}"]`)).toHaveCount(0);
  });

  test('the places change only in the library', async ({ page }) => {
    const tab = await openTab(page, '/shelves');
    await expect(tab.locator('[data-k="add-room"], [data-k="delete-room"], [data-k^="es-"]')).toHaveCount(0);
    await tab.locator('[data-k="places-link"]').click();
    await expect(page).toHaveURL(/\/home-keeper\/library\/shelves/);
  });
});
