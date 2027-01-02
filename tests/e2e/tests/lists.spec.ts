import { media } from '../ha-ws';
import { adminState, dateInDays, deleteItems, expect, itemByTitle, openTab, test } from './helpers';

/** The loans, the wishlist, the settings and the import. */
test.describe('lists', { tag: '@responsive' }, () => {
  test('lends a copy, takes it back, opens the loan again and deletes it', async ({ page }) => {
    const party = 'Robin of the tests';
    for (const loan of (await adminState()).loans.filter((row: { party: string }) => row.party === party)) await media('delete_loan', { loan_id: loan.id });
    const { id } = await itemByTitle('Winter Bread');
    const tab = await openTab(page, `/items/${id}`);
    await tab.locator('[data-k^="lend-"]').click();
    const dialog = tab.locator('#dlg .hkm-dialog');
    await dialog.locator('[name="party"]').fill(party);
    await dialog.locator('[name="due"]').fill(dateInDays(30));
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(tab.locator('#main')).toContainText(`Loan: ${party}`);

    await tab.locator('[data-k="nav-loans"]').click();
    const row = tab.locator('[data-loan]').filter({ hasText: party });
    await row.locator('[data-k^="rl-"]').click();
    await expect(row).toHaveCount(0);
    await tab.locator('[data-k="lt-returned"]').click();
    await row.locator('[data-k^="ro-"]').click();
    await expect(row).toHaveCount(0);
    await tab.locator('[data-k="lt-out"]').click();
    await row.locator('[data-k^="dl-"]').click();
    await tab.locator('[data-k="confirm-ok"]').click();
    await expect(row).toHaveCount(0);
  });

  test('borrows an item that is not here', async ({ page }) => {
    await deleteItems('The Borrowed Map');
    const tab = await openTab(page, '/loans;tab=in');
    await tab.locator('[data-k="borrow"]').click();
    const dialog = tab.locator('#dlg .hkm-dialog');
    await expect(dialog.locator('[data-k="d-fresh"]')).toBeHidden();
    await dialog.locator('[name="title"]').fill('The Borrowed Map');
    await expect(dialog.locator('[data-k="d-fresh"]')).toBeVisible();
    await dialog.locator('[name="party"]').fill('City library');
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(tab.locator('[data-loan]').filter({ hasText: 'The Borrowed Map' })).toBeVisible();
    await deleteItems('The Borrowed Map');
  });

  test('puts an item on the wishlist, and gets it', async ({ page }) => {
    await deleteItems('The Wished Lamp');
    const tab = await openTab(page, '/wishlist');
    await expect(tab.locator('[data-wish]')).toHaveCount(2);
    await tab.locator('[data-k="wish-add"]').click();
    const dialog = tab.locator('#dlg .hkm-dialog');
    await dialog.locator('[name="title"]').fill('The Wished Lamp');
    await dialog.locator('[data-k="d-submit"]').click();
    const row = tab.locator('[data-wish]').filter({ hasText: 'The Wished Lamp' });
    await row.locator('[data-k^="got-"]').click();
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(tab.locator('[data-wish]')).toHaveCount(2);
    expect((await itemByTitle('The Wished Lamp')).copies).toHaveLength(1);
    await deleteItems('The Wished Lamp');
  });

  test('asks which item it is if 2 have the same title', async ({ page }) => {
    const title = 'The Same Lamp';
    await deleteItems(title);
    const [, second] = [await media('add_item', { title, year: 1990 }), await media('add_item', { title, year: 2020 })];
    const tab = await openTab(page, '/wishlist');
    await tab.locator('[data-k="wish-add"]').click();
    const dialog = tab.locator('#dlg .hkm-dialog');
    await dialog.locator('[name="title"]').fill(title);
    const which = dialog.locator('[name="item_id"]');
    await expect(which).toHaveValue('');
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(dialog).toBeVisible();
    await which.selectOption(second.item.id);
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(dialog).toHaveCount(0);
    const same = (await adminState()).items.filter((row: { title: string }) => row.title === title);
    expect(same.map((row: { year: number; wishlist: unknown }) => [row.year, Boolean(row.wishlist)]).sort()).toEqual([[1990, false], [2020, true]]);

    // "Got it" takes an item off the wishlist, also if it had a copy before.
    await media('add_copy', { item_id: second.item.id, format: 'dvd' });
    await media('add_to_wishlist', { item_id: second.item.id, person_id: 'alex' });
    const row = tab.locator('[data-wish]').filter({ hasText: title });
    await row.locator('[data-k^="got-"]').click();
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(row).toHaveCount(0);
    expect((await itemByTitle(title)).title).toBe(title);
    await deleteItems(title);
  });

  test('exports the data, and the import of that file changes nothing', async ({ page }) => {
    const tab = await openTab(page, '/settings');
    const [download] = await Promise.all([page.waitForEvent('download'), tab.locator('[data-k="export"]').click()]);
    expect(download.suggestedFilename()).toMatch(/^home-keeper-media-\d{4}-\d\d-\d\d\.json$/);
    await openTab(page, '/import');
    await tab.locator('[data-k="import-file"]').setInputFiles({ name: 'export.json', mimeType: 'application/json', buffer: await (await import('node:fs/promises')).readFile(await download.path()) });
    await expect(tab.locator('[data-k="import-run"]')).toBeDisabled();
    await expect(tab.locator('.hkm-dialog')).toContainText('No changes to import');
  });

  // Home Assistant takes at most 16 MB. A file of this size goes over REST, as its error does.
  test('reads a large file, and says what is wrong with it', async ({ page }) => {
    const tab = await openTab(page, '/import');
    const read = (format: number, mb: number): Promise<void> => {
      const buffer = Buffer.from(JSON.stringify({ format, padding: 'x'.repeat(mb * 1024 * 1024) }));
      return tab.locator('[data-k="import-file"]').setInputFiles({ name: 'a.json', mimeType: 'application/json', buffer });
    };
    await read(1, 14.9);
    await expect(tab.locator('.hkm-dialog')).toContainText('No changes to import');
    await read(1, 15);
    await expect(tab.locator('.hkm-dialog')).toContainText('15 MB or less');
    await read(999, 4);
    await expect(tab.locator('.hkm-dialog')).toContainText('The document has format 999');
  });

  test('asks before the import', async ({ page }) => {
    await deleteItems('From a file');
    const tab = await openTab(page, '/import');
    const document = { format: 1, items: [{ id: 'from-a-file', kind: 'movie', title: 'From a file' }] };
    await tab.locator('[data-k="import-file"]').setInputFiles({ name: 'a.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(document)) });
    await tab.locator('[data-k="import-run"]').click();
    await expect(tab.getByRole('alertdialog')).toContainText('New: 1');
    expect((await adminState()).items.some((row: { title: string }) => row.title === 'From a file')).toBe(false);
    await tab.locator('[data-k="confirm-ok"]').click();
    await tab.locator('[data-k="import-done"]').click();
    await expect(tab.locator('.hkm-tile')).toHaveCount(22);
    await deleteItems('From a file');
  });
});
