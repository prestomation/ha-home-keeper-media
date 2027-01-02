import type { Page } from '@playwright/test';
import { media } from '../ha-ws';
import { expect, itemByTitle, openCard, openTab, test } from './helpers';

// A change of another user draws the page again while the user types or presses a control.
// `fill` and `click` are 1 step and hide the faults here, so these tests use each key and
// each half of a click.

const TITLE = 'Paper Moons';

/** The row of Alex for the item. */
const mine = async (): Promise<Record<string, any>> => (await itemByTitle(TITLE)).statuses.alex ?? {};
/** A change of another user, which draws each open page again. */
const change = async (tag: string): Promise<void> => {
  const { id } = await itemByTitle(TITLE);
  await media('update_item', { item_id: id, tags: tag ? [tag] : [] });
};

/** The dates of each `set_status` that the page sends. */
function sentDates(page: Page): unknown[] {
  const sent: unknown[] = [];
  page.on('websocket', (socket) =>
    socket.on('framesent', ({ payload }) => {
      for (const msg of [JSON.parse(String(payload))].flat()) {
        if (msg.type === 'home_keeper_media/set_status') sent.push(msg.started ?? msg.finished ?? null);
      }
    }),
  );
  return sent;
}

test.describe('a change while the user types', () => {
  let id = '';
  test.beforeEach(async () => {
    ({ id } = await itemByTitle(TITLE));
    await media('set_status', { item_id: id, person_id: 'alex', status: 'started', started: null, finished: null, times: 1 });
  });
  test.afterEach(async () => {
    await media('clear_status', { item_id: id, person_id: 'alex' });
    await change('');
  });

  test('saves a date only when it is complete', async ({ page }) => {
    const sent = sentDates(page);
    const tab = await openTab(page, `/items/${id}`);
    const field = tab.locator('[data-k="s-started"]');
    await field.focus();
    await field.pressSequentially('0304', { delay: 200 });
    await change('first');
    await expect(tab.locator('#main')).toContainText('first');
    await field.pressSequentially('2024', { delay: 200 });
    await expect.poll(async () => (await mine()).started).toBe('2024-03-04');
    await page.keyboard.press('Tab');
    await expect(field).toHaveValue('2024-03-04');
    expect(sent).toEqual(['2024-03-04']);

    // With the next field, the save does not wait.
    await field.focus();
    await field.pressSequentially('12', { delay: 50 });
    await tab.locator('[data-k="s-times"]').focus();
    await expect.poll(async () => (await mine()).started, { timeout: 900 }).toBe('2024-12-04');
    expect(sent).toHaveLength(2);
  });

  test('saves no date with an unlikely year', async ({ page }) => {
    const sent = sentDates(page);
    const tab = await openTab(page, `/items/${id}`);
    const field = tab.locator('[data-k="s-finished"]');
    await field.focus();
    await field.pressSequentially('03040024', { delay: 50 });
    await tab.locator('[data-k="s-times"]').click();
    // The browser says what is wrong, and a second click leaves the field.
    await expect(field).toBeFocused();
    await tab.locator('[data-k="s-times"]').click();
    await expect(tab.locator('[data-k="s-times"]')).toBeFocused();
    await page.waitForTimeout(1500);
    expect(sent).toEqual([]);
    expect((await mine()).finished).toBeNull();
  });

  test('keeps the place of the caret in a number', async ({ page }) => {
    const tab = await openTab(page, `/items/${id}`);
    const field = tab.locator('[data-k="s-times"]');
    await field.focus();
    await field.press('End');
    await change('second');
    await expect(tab.locator('#main')).toContainText('second');
    await field.pressSequentially('5', { delay: 100 });
    await field.press('Tab');
    await expect.poll(async () => (await mine()).times).toBe(15);

    const person = (await media('get_state')).people.find((row: { person_id: string }) => row.person_id === 'alex');
    await openTab(page, '/settings');
    const goal = tab.locator('[data-k="pg-alex"]');
    await goal.fill('1');
    await media('set_person_settings', { person_id: 'sam', yearly_goal: 77 });
    await expect(tab.locator('[data-k="pg-sam"]')).toHaveValue('77');
    await goal.pressSequentially('2', { delay: 100 });
    await goal.press('Tab');
    const goalOf = async (who: string): Promise<number> => (await media('get_state')).people.find((row: { person_id: string }) => row.person_id === who).yearly_goal;
    await expect.poll(() => goalOf('alex')).toBe(12);
    await media('set_person_settings', { person_id: 'alex', yearly_goal: person.yearly_goal });
  });

  test('sends no form with an unlikely year', async ({ page }) => {
    const tab = await openTab(page, `/items/${id}`);
    const before = (await itemByTitle(TITLE)).copies.length;
    await tab.locator('[data-k="add-copy"]').click();
    const field = tab.locator('#dlg [name="acquired"]');
    await field.focus();
    await field.pressSequentially('03040024', { delay: 50 });
    await tab.locator('[data-k="d-submit"]').click();
    await expect(field).toBeFocused();
    expect((await itemByTitle(TITLE)).copies).toHaveLength(before);
    await tab.locator('[data-k="d-cancel"]').click();
  });

  test('sends a button of the tab that the user holds', async ({ page }) => {
    const tab = await openTab(page, `/items/${id}`);
    await tab.locator('[data-k="ss-dropped"]').hover();
    await page.mouse.down();
    await change('fourth');
    await page.waitForTimeout(700);
    await page.mouse.up();
    await expect.poll(async () => (await mine()).status).toBe('dropped');
    await expect(tab.locator('#main')).toContainText('fourth');

    // The button goes up outside the page, and the page is not stuck.
    await tab.locator('[data-k="ss-want"]').hover();
    await page.mouse.down();
    await page.mouse.move(-20, -20);
    await change('fifth');
    await page.mouse.up();
    await expect(tab.locator('#main')).toContainText('fifth');
    expect((await mine()).status).toBe('dropped');
  });

  test('sends a button of the card that the user holds', async ({ page }) => {
    const card = await openCard(page);
    await card.locator(`[data-k="done-${id}"]`).hover();
    await page.mouse.down();
    await change('sixth');
    await page.waitForTimeout(700);
    await page.mouse.up();
    await expect.poll(async () => (await mine()).status).toBe('done');
  });

  test.describe('with a finger', () => {
    test.use({ hasTouch: true });

    test('sends the button that the user taps', async ({ page }) => {
      const tab = await openTab(page, `/items/${id}`);
      const button = tab.locator('[data-k="ss-dropped"]');
      await button.scrollIntoViewIfNeeded();
      const box = (await button.boundingBox())!;
      const touch = await page.context().newCDPSession(page);
      await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: box.x + box.width / 2, y: box.y + box.height / 2 }] });
      // A longer press of a finger is no tap.
      await media('update_item', { item_id: id, tags: ['seventh'] });
      await page.waitForTimeout(150);
      await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
      await expect.poll(async () => (await mine()).status).toBe('dropped');
      await expect(tab.locator('#main')).toContainText('seventh');
    });
  });
});
