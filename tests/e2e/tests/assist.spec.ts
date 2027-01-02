import { media, withWs } from '../ha-ws';
import { deleteItems, expect, itemByTitle, openCard, openTab, test } from './helpers';

const TITLE = 'Copper Valley';

/** Assist changes a to-do list with no service call and no user. The open views follow. */
test.describe('a change through Assist', { tag: '@responsive' }, () => {
  test.beforeEach(() => deleteItems(TITLE));
  test.afterEach(() => deleteItems(TITLE));

  const say = (text: string): Promise<unknown> =>
    withWs('admin', async (ws) => {
      const { response } = await ws.call<{ response: { response_type: string } }>({ type: 'conversation/process', text, language: 'en' });
      expect(response).toMatchObject({ response_type: 'action_done' });
    });

  test('shows on the tab and on the card with no reload', async ({ page, context }) => {
    const tab = await openTab(page, '/items');
    await expect(tab.locator('.hkm-tile').first()).toBeVisible();
    const second = await context.newPage();
    const card = await openCard(second);
    await expect(card).not.toContainText(TITLE);

    await say(`add ${TITLE} to my Home Keeper Media Alex up next list`);
    await expect(tab.locator('.hkm-tile', { hasText: TITLE })).toBeVisible();
    await expect(card).toContainText(TITLE);

    const { id } = await itemByTitle(TITLE);
    await media('clear_status', { item_id: id, person_id: 'alex' });
    await expect(card).not.toContainText(TITLE);
  });
});
