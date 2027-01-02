import { afterEach, describe, expect, it, vi } from 'vitest';
import '../src/card-index.ts';
import '../src/tab-index.ts';
import { fakeHass, flush } from './fake-hass.js';
import { ALEX, state } from './fixture.js';

// Each text of the reply becomes markup. No page, dialog or card can make an element or
// an attribute of it. The test reads the finished DOM, so it also finds a place where a
// template has no `escapeHTML`.

const BAD = `"><img src=x onerror=alert(1)><b data-evil='1' x="`;
// Values that the backend picks from a fixed list, and dates.
const FIXED = new Set(['kind', 'format', 'condition', 'status', 'direction', 'poster_source', 'created_at', 'updated_at', 'added_at', 'started', 'finished', 'due', 'returned', 'acquired', 'where', 'person_id', 'source']);
const ID = /^(id|.*_id)$/;

/** The same state, with markup at the end of each free text and each id. */
function poison(value, key = '') {
  if (key === 'choices') return value;
  if (Array.isArray(value)) return value.map((row) => poison(row, key));
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([name, row]) => [name, poison(row, name)]));
  }
  if (typeof value !== 'string' || (FIXED.has(key) && key !== 'person_id')) return value;
  if (key === 'person_id') return value;
  return ID.test(key) ? `${value}${value ? BAD : ''}` : value + BAD;
}

const clean = (root, where) => {
  expect(root.querySelector('[data-evil], [onerror], img[src="x"]'), where).toBeNull();
};

afterEach(() => document.body.replaceChildren());

describe('text of the user', () => {
  const bad = poison(state());

  it('makes no markup on a page or in a dialog of the tab', async () => {
    const results = [{ ref: { source: 'tmdb', id: BAD }, title: BAD, year: 1, overview: BAD, poster: `https://x/${BAD}` }];
    const problems = [{ level: 'error', path: BAD, key: BAD, message: BAD }];
    const { hass } = fakeHass({ state: bad, replies: { lookup: { results }, import_data: { dry_run: true, counts: {}, problems }, list_todo_entities: { lists: [{ entity_id: BAD, name: BAD }] } } });
    hass.areas = { [BAD]: { area_id: BAD, name: BAD } };
    const tab = document.createElement('home-keeper-media-tab');
    tab.host = { apiVersion: 1, navigate: vi.fn(), showToast: vi.fn() };
    document.body.append(tab);
    tab.hass = hass;
    await flush();
    const root = tab.shadowRoot;
    const item = encodeURIComponent(bad.items[0].id);
    const pages = ['/items', '/items;view=rows', `/items/${item}`, '/shelves', '/loans', '/loans;tab=in', '/loans;tab=returned', '/wishlist', '/settings', '/import', `/items;q=${encodeURIComponent(BAD)}`];
    let dialogs = 0;
    for (const path of pages) {
      tab.route = { path };
      await flush(2);
      clean(root, path);
      expect(root.querySelector('#main').textContent.length, path).toBeGreaterThan(20);
      const count = root.querySelectorAll('#main [data-act]').length;
      for (let i = 0; i < count; i += 1) {
        const el = root.querySelectorAll('#main [data-act]')[i];
        if (!el || /^(sort|export|import-pick|pick-poster|back)$/.test(el.dataset.act)) continue;
        el.click();
        await flush(1);
        clean(root, `${path} ${el.dataset.act}`);
        if (root.querySelector('#dlg form, .hkm-confirm')) dialogs += 1;
        root.querySelector('[data-k="lookup"]')?.click();
        await flush(1);
        clean(root, `${path} ${el.dataset.act} lookup`);
        root.querySelector('[data-k="confirm-cancel"]')?.click();
        root.querySelector('.hkm-scrim')?.click();
        tab.route = { path };
      }
    }
    expect(dialogs).toBeGreaterThan(25);
  });

  it('makes no markup in the card and its editor', async () => {
    const { hass } = fakeHass({ state: bad });
    hass.states = { [`person.${BAD}`]: { entity_id: `person.${BAD}`, attributes: { id: BAD, friendly_name: BAD } } };
    const card = document.createElement('home-keeper-media-card');
    card.setConfig({ type: 'x', person: ALEX });
    document.body.append(card);
    card.hass = hass;
    await flush();
    expect(card.shadowRoot.textContent).toContain(BAD);
    clean(card.shadowRoot, 'card');
    const editor = document.createElement('home-keeper-media-card-editor');
    editor.setConfig({ type: 'x', title: BAD, person: BAD });
    editor.hass = hass;
    clean(editor, 'editor');
  });
});
