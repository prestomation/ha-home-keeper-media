import { media } from '../ha-ws';
import { expect, itemByTitle, openCard, tabUrl, test } from './helpers';

test.describe('the card', { tag: '@responsive' }, () => {
  test('finishes an item, and the count of the year follows', async ({ page }) => {
    const { id } = await itemByTitle('The Quiet Engine');
    const card = await openCard(page);
    await expect(card.locator('.head h2')).toHaveText('Media: Alex');
    await expect(card.locator('.ring text')).toHaveText('3');
    await card.locator(`[data-k="done-${id}"]`).click();
    await expect(card.locator('.ring text')).toHaveText('4');
    await expect(card.locator(`[data-k="done-${id}"]`)).toHaveCount(0);
    await media('set_status', { item_id: id, person_id: 'alex', status: 'started', finished: null, times: 0 });
    await expect(card.locator(`[data-k="done-${id}"]`)).toBeVisible();
  });

  test('opens the page of an item with no page load', async ({ page }) => {
    const { id } = await itemByTitle('The Quiet Engine');
    const card = await openCard(page);
    await page.evaluate(() => Object.assign(window, { samePage: true }));
    await card.locator(`[data-k="l-${id}"]`).click();
    await expect(page).toHaveURL(tabUrl(`/media/items/${id}`));
    await expect(page.locator('home-keeper-media-tab h1')).toHaveText('The Quiet Engine');
    expect(await page.evaluate(() => (window as unknown as { samePage?: boolean }).samePage)).toBe(true);
  });
});
