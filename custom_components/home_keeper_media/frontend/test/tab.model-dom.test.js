import * as fc from 'fast-check';
import { limit, runs } from './fast-check-setup.js';
import { afterEach, describe, expect, it, vi } from 'vitest';
import '../src/tab-index.ts';
import { fakeHass, flush } from './fake-hass.js';

// The whole tab: pages, a form, the question before the text is lost, and a change of another
// user, in each order. The model says which form is open and what the user typed.

let tab;
afterEach(() => tab?.remove());

const $ = (sel) => tab.shadowRoot.querySelector(sel);
const k = (key) => $(`[data-k="${key}"]`);
const TITLE = 'The Glass Harbor';

const go = (path) => ({
  check: () => true,
  async run(m) {
    tab.route = { path };
    const page = path.split(';')[0];
    if (page !== m.page) Object.assign(m, { page, form: null, ask: false });
  },
  toString: () => `go ${path}`,
});
const COMMANDS = [
  go('/items'), go('/items;q=a'), go('/items/i-harbor'), go('/loans'),
  {
    check: (m) => !m.form && m.page === '/items/i-harbor' && m.there,
    async run(m) { k('edit-item').click(); m.form = TITLE; },
    toString: () => 'edit',
  },
  ...['Dusk', TITLE].map((text) => ({
    check: (m) => m.form !== null && !m.ask,
    async run(m) { $('#dlg [name="title"]').value = text; m.form = text; },
    toString: () => `type ${text}`,
  })),
  {
    check: (m) => m.form !== null && !m.ask,
    async run(m) {
      $('#dlg [name="title"]').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      if (m.form === TITLE) m.form = null;
      else m.ask = true;
    },
    toString: () => 'escape',
  },
  {
    check: (m) => m.ask,
    async run(m) { k('confirm-cancel').click(); m.ask = false; },
    toString: () => 'keep',
  },
  {
    check: (m) => m.ask,
    async run(m) { k('confirm-ok').click(); Object.assign(m, { ask: false, form: null }); },
    toString: () => 'discard',
  },
  {
    check: () => true,
    async run(m, r) { r.fake.state.items[1].year += 1; r.fake.push(); await flush(3); },
    toString: () => 'another user changes an item',
  },
  {
    check: (m) => m.there && !m.ask,
    async run(m, r) {
      m.there = false;
      m.form = null;
      r.fake.state.items.shift();
      r.fake.push();
      await flush(3);
    },
    toString: () => 'another user deletes the item',
  },
];

// The steps of the form come more often, because most of them need an earlier one.
const OFTEN = COMMANDS.flatMap((c) => (/^(edit|type|escape|keep|discard)/.test(String(c)) ? Array(6).fill(c) : [c]));

describe('the tab', () => {
  it('keeps the form and its text until the user leaves it', async () => {
    await fc.assert(
      fc.asyncProperty(fc.commands(OFTEN.map((c) => fc.constant(c)), { maxCommands: 25, size: 'max' }), async (commands) => {
        tab?.remove();
        const fake = fakeHass();
        tab = document.createElement('home-keeper-media-tab');
        tab.host = { apiVersion: 1, navigate: vi.fn(), showToast: vi.fn() };
        tab.route = { path: '/items/i-harbor' };
        document.body.append(tab);
        tab.hass = fake.hass;
        await flush(3);
        const model = { page: '/items/i-harbor', form: null, ask: false, there: true };
        const shown = (m) => {
          expect($('#dlg [name="title"]')?.value ?? null).toBe(m.form);
          expect(Boolean($('.hkm-confirm'))).toBe(m.ask);
          expect($('#main').dataset.view).toBe(m.page === '/items/i-harbor' ? 'item' : m.page.slice(1));
        };
        const checked = [...commands].map((c) => ({ check: (m) => c.check(m), toString: () => String(c), async run(m, r) { await c.run(m, r); shown(m); } }));
        await fc.asyncModelRun(() => ({ model, real: { fake } }), checked);
      }),
      { numRuns: runs(300) },
    );
  }, limit(60_000));
});
