/**
 * The video of the Media tab and the card, for the comment on the PR. It is not in git.
 *
 *   bash ci/e2e-up.sh
 *   bash ci/capture-video.sh      # writes docs/videos/walkthrough.{webm,mp4,gif}
 *
 * The tour: the list, the search, an item, its status, the title search, a new item of another kind, the
 * delete that asks first, a shelf with books and media, a loan, the wishlist and the card.
 * `beat` gives time to read a step. The tour puts its changes back.
 */
import { resolve } from 'node:path';
import { media } from './ha-ws';
import { adminState, dateInDays, deleteItems, expect, itemByTitle, noServiceWorker, openCard, openTab, shelfIds, showTmdbPictures, test } from './tests/helpers';
import { DESKTOP } from './viewports';

const OUT = process.env.VIDEO_DIR || resolve(__dirname, '../../docs/videos');
const SEEN = 'Paper Moons';
const FOUND = 'Orbit Ten';
const NEW = 'Harbor Masters';
const LENT = 'Winter Bread';
const PARTY = 'Robin';

async function cleanUp(): Promise<void> {
  await deleteItems(NEW, FOUND);
  for (const loan of (await adminState()).loans.filter((row: { party: string }) => row.party === PARTY)) await media('delete_loan', { loan_id: loan.id });
  await media('clear_status', { item_id: (await itemByTitle(SEEN)).id, person_id: 'alex' }).catch(() => undefined);
}

test('record the tour', async ({ browser }) => {
  await cleanUp();
  const shelf = shelfIds(await adminState()).get('Bookcase A/Shelf 1');
  const context = await browser.newContext({ storageState: './.auth/state.json', viewport: DESKTOP, recordVideo: { dir: OUT, size: DESKTOP } });
  await noServiceWorker(context);
  const page = await context.newPage();
  await showTmdbPictures(page);
  const beat = (n = 1): Promise<void> => page.waitForTimeout(900 * n);
  try {
    // 1. The list and the search.
    const tab = await openTab(page, '/items');
    await expect(tab.locator('.hkm-tile').first()).toBeVisible();
    await beat(2);
    await tab.locator('[data-k="q"]').pressSequentially('moons', { delay: 90 });
    await expect(tab.locator('.hkm-tile')).toHaveCount(1);
    await beat();

    // 2. An item and its status.
    await tab.locator('.hkm-tile').click();
    await expect(tab.locator('h1')).toHaveText(SEEN);
    await beat();
    await tab.locator('[data-k="ss-done"]').click();
    await expect(tab.locator('[data-k="ss-done"]')).toHaveAttribute('aria-pressed', 'true');
    await tab.locator('[data-k="star-4"]').click();
    await expect(tab.locator('.hkm-star.on')).toHaveCount(4);
    await beat(2);

    // 3. A movie from the title search.
    await tab.locator('[data-k="nav-items"]').click();
    await tab.locator('[data-k="add-item"]').click();
    const dialog = tab.locator('#dlg .hkm-dialog');
    await dialog.locator('[name="query"]').pressSequentially('orbit', { delay: 90 });
    await dialog.locator('[data-k="lookup"]').click();
    await expect(dialog.locator('.hkm-result')).toHaveCount(3);
    await beat(2);
    await dialog.locator('.hkm-result').filter({ hasText: FOUND }).getByRole('button').click();
    await beat();
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(tab.locator('h1')).toHaveText(FOUND);
    await beat(2);

    // 4. A new item that is no movie, and the question before it is deleted.
    await tab.locator('[data-k="nav-items"]').click();
    await tab.locator('[data-k="add-item"]').click();
    await dialog.locator('[name="kind"]').selectOption('other');
    await dialog.locator('[name="label"]').pressSequentially('Board game', { delay: 50 });
    await dialog.locator('[name="title"]').pressSequentially(NEW, { delay: 50 });
    await dialog.locator('[name="shelf_id"]').selectOption(shelf!);
    await beat();
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(tab.locator('h1')).toHaveText(NEW);
    await beat(2);
    await tab.locator('[data-k="delete-item"]').click();
    await expect(tab.getByRole('alertdialog')).toBeVisible();
    await beat(2);
    await tab.locator('[data-k="confirm-cancel"]').click();

    // 5. The shelves, with the books of Home Keeper Library.
    await tab.locator('[data-k="nav-shelves"]').click();
    await expect(tab.locator(`[data-k="bk-${shelf}"]`)).toHaveText('12 books');
    await beat(2);
    await tab.locator(`[data-k="bk-${shelf}"]`).click();
    const library = page.locator('home-keeper-panel home-keeper-library-tab');
    await expect(library.locator('.hkl-tile').first()).toBeVisible();
    await beat(2);
    await library.locator('.hkl-others a').click();
    await expect(tab.locator('.hkm-tile')).toHaveCount(5);
    await beat(2);

    // 6. A loan.
    await openTab(page, `/items/${(await itemByTitle(LENT)).id}`);
    await tab.locator('[data-k^="lend-"]').click();
    await dialog.locator('[name="party"]').pressSequentially(PARTY, { delay: 90 });
    await dialog.locator('[name="due"]').fill(dateInDays(30));
    await beat();
    await dialog.locator('[data-k="d-submit"]').click();
    await expect(tab.locator('#main')).toContainText(`Loan: ${PARTY}`);
    await beat();
    await tab.locator('[data-k="nav-loans"]').click();
    await expect(tab.locator('[data-loan]').filter({ hasText: PARTY })).toBeVisible();
    await beat(2);

    // 7. The wishlist and the card.
    await tab.locator('[data-k="nav-wishlist"]').click();
    await expect(tab.locator('[data-wish]').first()).toBeVisible();
    await beat(2);
    await openCard(page);
    await beat(3);
  } finally {
    const video = page.video();
    await context.close();
    if (video) await video.saveAs(resolve(OUT, 'walkthrough.webm'));
    await cleanUp();
  }
});
