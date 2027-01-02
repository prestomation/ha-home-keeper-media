/**
 * The images of the tab and the card, for docs/images/ and the guide.
 *
 *   bash ci/e2e-up.sh
 *   cd tests/e2e && npx playwright test --config=screenshots.config.ts
 *
 * Each image comes at the width of a desktop and, with `-mobile` in its name, of a phone.
 * The capture changes no data. Each page here also has a test under tests/.
 */
import { adminState, dateInDays, expect, itemByTitle, openCard, openTab, shelfIds, showTmdbPictures, test } from './tests/helpers';
import { docShot } from './shots';
import { PHONE } from './viewports';

const DESKTOP_SHOT = { width: 1280, height: 900 };
const MOVIE = 'Night Ferry';

for (const phone of [false, true]) {
  test(`images at the width of a ${phone ? 'phone' : 'desktop'}`, async ({ page }) => {
    await page.setViewportSize(phone ? PHONE : DESKTOP_SHOT);
    await showTmdbPictures(page);
    const state = await adminState();
    const movie = await itemByTitle(MOVIE);

    let tab = await openTab(page, '/items');
    await expect(tab.locator('.hkm-tile').first()).toBeVisible();
    await docShot(page, phone ? 'items-mobile' : 'items-desktop');
    tab = await openTab(page, `/items;shelf=${shelfIds(state).get('Bookcase A/Shelf 1')}`);
    await expect(tab.locator('.hkm-tile')).toHaveCount(4);
    await docShot(page, phone ? 'shelf-mobile' : 'shelf-desktop');

    await openTab(page, `/items/${movie.id}`);
    await expect(tab.locator('h1')).toHaveText(MOVIE);
    await docShot(page, phone ? 'item-mobile' : 'item-desktop');
    await tab.locator('[data-k="delete-item"]').click();
    await expect(tab.getByRole('alertdialog')).toBeVisible();
    await docShot(page, phone ? 'confirm-mobile' : 'confirm-desktop');

    await openTab(page, '/shelves');
    await expect(tab.locator('[data-k^="bk-"]').first()).toBeVisible();
    await docShot(page, phone ? 'shelves-mobile' : 'shelves-desktop');
    await openTab(page, '/loans');
    await expect(tab.locator('[data-loan]').first()).toBeVisible();
    await docShot(page, phone ? 'loans-mobile' : 'loans-desktop');
    await openTab(page, '/wishlist');
    await expect(tab.locator('[data-wish]').first()).toBeVisible();
    await docShot(page, phone ? 'wishlist-mobile' : 'wishlist-desktop');
    await tab.locator('[data-k="wish-add"]').click();
    await tab.locator('#dlg [name="title"]').fill(MOVIE);
    await expect(tab.locator('#dlg [name="item_id"]')).toBeVisible();
    await docShot(page, phone ? 'which-item-mobile' : 'which-item-desktop');
    await openTab(page, '/settings');
    await docShot(page, phone ? 'settings-mobile' : 'settings-desktop');

    await openTab(page, '/import');
    const items = [
      { id: 'image-1', kind: 'movie', title: 'The Paper Harbor', year: 2019 },
      { id: 'image-2', kind: 'other', title: 'Songs for a Long Road', other: { label: 'Vinyl record' } },
      { id: 'image-3', kind: 'movie', title: '' },
    ];
    await tab.locator('[data-k="import-file"]').setInputFiles({ name: 'my-media.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({ format: 1, items })) });
    await expect(tab.locator('[data-k="import-run"]')).toBeEnabled();
    await docShot(page, phone ? 'import-mobile' : 'import-desktop');

    await openTab(page, '/items');
    await tab.locator('[data-k="add-item"]').click();
    const dialog = tab.locator('#dlg .hkm-dialog');
    await dialog.locator('[name="kind"]').selectOption('other');
    await dialog.locator('[name="label"]').fill('Board game');
    await dialog.locator('[name="title"]').fill('Harbor Masters');
    await docShot(page, phone ? 'add-item-mobile' : 'add-item-desktop');
    await openTab(page, '/items');
    await tab.locator('[data-k="add-item"]').click();
    await dialog.locator('[name="query"]').fill('orbit');
    await dialog.locator('[data-k="lookup"]').click();
    await expect(dialog.locator('.hkm-result')).toHaveCount(3);
    await expect.poll(() => dialog.locator('.hkm-result img').evaluateAll((all) => (all as HTMLImageElement[]).filter((img) => img.complete && img.naturalWidth).length)).toBe(3);
    await docShot(page, phone ? 'lookup-mobile' : 'lookup-desktop');
    await openTab(page, `/items/${(await itemByTitle('Winter Bread')).id}`);
    await tab.locator('[data-k^="lend-"]').click();
    await dialog.locator('[name="party"]').fill('Robin');
    await dialog.locator('[name="due"]').fill(dateInDays(30));
    await docShot(page, phone ? 'lend-mobile' : 'lend-desktop');

    await openCard(page);
    await docShot(page, phone ? 'card-mobile' : 'card-desktop');
  });
}
