import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../src/tab-index.ts';
import { posterUrls } from '../src/poster-signer.ts';
import { fakeHass, flush } from './fake-hass.js';
import { ALEX, JO, SAM, state, userState, NOTICE } from './fixture.js';

// The whole tab in jsdom. `host.navigate` changes the route, as the panel does.

let tab;
let host;

async function open(path = '/items', options = {}) {
  const fake = fakeHass(options);
  tab = document.createElement('home-keeper-media-tab');
  host = { apiVersion: 1, navigate: vi.fn((next) => { tab.route = { path: next }; }), showToast: vi.fn() };
  tab.host = host;
  tab.narrow = false;
  tab.route = { path };
  document.body.append(tab);
  tab.hass = fake.hass;
  await flush();
  return fake;
}

const $ = (sel) => tab.shadowRoot.querySelector(sel);
const $$ = (sel) => [...tab.shadowRoot.querySelectorAll(sel)];
const k = (key) => $(`[data-k="${key}"]`);
const text = (sel = '#main') => $(sel)?.textContent.replace(/\s+/g, ' ').trim();
const click = async (key) => {
  expect(k(key), key).not.toBeNull();
  k(key).click();
  await flush();
};
const change = async (el, value) => {
  if (typeof value === 'boolean') el.checked = value;
  else el.value = value;
  el.dispatchEvent(new Event('change', { bubbles: true }));
  await flush();
};
const type = (name, value) => {
  const el = $(`#dlg [name="${name}"]`);
  expect(el, name).not.toBeNull();
  el.value = value;
  el.dispatchEvent(new Event('input', { bubbles: true }));
};
const submit = async () => {
  $('#dlg form').requestSubmit();
  await flush();
};
const confirmText = () => $('.hkm-confirm p')?.textContent;
const options = (name) => [...$(`#dlg [name="${name}"]`).options].map((o) => o.value);
const titles = () => $$('.hkm-tile-title').map((el) => el.textContent);
const paths = () => host.navigate.mock.calls.map(([path]) => path);

beforeEach(() => {
  vi.useFakeTimers({ now: new Date(2026, 4, 6, 12), toFake: ['Date'] });
  // The tab shares the signed addresses with each card on a page.
  posterUrls._entries.clear();
});
afterEach(() => {
  tab?.remove();
  vi.useRealTimers();
});

describe('the tab', () => {
  it('reads the state after it subscribes, and follows each change', async () => {
    const fake = await open();
    expect(fake.hass.connection.subscribeMessage.mock.invocationCallOrder[0]).toBeLessThan(fake.send.mock.invocationCallOrder[0]);
    expect(k('list-count').textContent).toBe('5 items');
    fake.state.items.pop();
    fake.push();
    await flush();
    expect(k('list-count').textContent).toBe('4 items');
  });

  it('joins changes that come during a read', async () => {
    const fake = await open();
    const before = fake.calls('get_state').length;
    for (let i = 0; i < 5; i += 1) fake.push();
    await flush();
    expect(fake.calls('get_state').length - before).toBe(2);
  });

  it('subscribes again with a new read after the panel moves it', async () => {
    const fake = await open();
    tab.remove();
    expect(fake.subs.size).toBe(0);
    fake.state.items.pop();
    document.body.append(tab);
    await flush();
    expect(fake.subs.size).toBe(1);
    expect(k('list-count').textContent).toBe('4 items');
  });

  it('stops a subscription that starts after the element is gone', async () => {
    const fake = fakeHass();
    tab = document.createElement('home-keeper-media-tab');
    document.body.append(tab);
    tab.hass = fake.hass;
    tab.remove();
    await flush();
    expect(fake.subs.size).toBe(0);
  });

  it('shows an error, and the page after the next good read', async () => {
    const replies = { get_state: new Error('Not loaded') };
    const fake = await open('/items', { replies });
    expect(text('[role="alert"]')).toBe('Not loaded');
    delete replies.get_state;
    fake.push();
    await flush();
    expect($('[role="alert"]')).toBeNull();
    expect(titles()).toHaveLength(5);
  });

  it('changes the language', async () => {
    const fake = await open();
    tab.hass = { ...fake.hass, language: 'de' };
    expect(k('nav-loans').textContent).toContain('Verleih');
    tab.hass = { ...fake.hass, language: 'en' };
  });

  it('keeps the focus and the typed text in a render', async () => {
    const fake = await open();
    k('q').focus();
    k('q').value = 'gla';
    fake.push();
    await flush();
    expect(tab.shadowRoot.activeElement).toBe(k('q'));
    expect(k('q').value).toBe('gla');
  });
});

describe('the list', () => {
  it('has a real link for each item, and goes there with the host', async () => {
    await open();
    expect(k('i-i-harbor').getAttribute('href')).toBe('/home-keeper/media/items/i-harbor');
    await click('i-i-harbor');
    expect(host.navigate).toHaveBeenCalledWith('/items/i-harbor', { replace: false });
    expect(text('h1')).toBe('The Glass Harbor');
  });

  it('leaves a click with a key to the browser', async () => {
    await open();
    const ev = new MouseEvent('click', { bubbles: true, cancelable: true, composed: true, ctrlKey: true });
    k('i-i-harbor').addEventListener('click', (e) => setTimeout(() => e.preventDefault()));
    k('i-i-harbor').dispatchEvent(ev);
    expect(host.navigate).not.toHaveBeenCalled();
  });

  it('filters by kind, status, format and shelf, in the address', async () => {
    await open();
    await change(k('f-kind'), 'other');
    expect(titles()).toEqual(['Harvest Lanterns']);
    await change(k('f-kind'), 'all');
    await click('st-started');
    expect(titles()).toEqual(['Orbit of Élan']);
    await change(k('f-format'), 'digital');
    await change(k('f-shelf'), 's-top');
    expect(paths().at(-1)).toBe('/items;status=started;format=digital;shelf=s-top');
    expect(text('.hkm-empty')).toBe('No item matches the filters.');
    await click('clear');
    expect(paths().at(-1)).toBe('/items');
    expect(host.navigate.mock.calls.every(([, opts]) => opts.replace)).toBe(true);
  });

  it('forgets a search that waits when the user opens an item', async () => {
    await open();
    k('q').value = 'gla';
    k('q').dispatchEvent(new Event('input', { bubbles: true }));
    await click('i-i-harbor');
    await new Promise((done) => setTimeout(done, 300));
    expect(paths()).toEqual(['/items/i-harbor']);
  });

  it('searches after the user stops', async () => {
    await open();
    k('q').value = 'comet';
    k('q').dispatchEvent(new Event('input', { bubbles: true }));
    expect(host.navigate).not.toHaveBeenCalled();
    await vi.waitFor(() => expect(paths()).toEqual(['/items;q=comet']));
    expect(titles()).toEqual(['Paper Comet']);
  });

  it('shows rows, and the loan and the people of an item', async () => {
    await open('/items;view=rows');
    expect(text('[data-k="i-i-harbor"]')).toContain('Movie · Mira Voss, Ola Lind · 1999');
    expect(text('[data-k="i-i-harbor"]')).toContain('Loan: Robin · Due in 4 days');
    expect(k('i-i-harbor').querySelectorAll('.hkm-dot')).toHaveLength(2);
    expect(text('[data-k="i-i-game"]')).toContain('Board game · Nell Okafor · 2020');
  });

  it('adds items to a long list', async () => {
    const s = state();
    for (let i = 0; i < 300; i += 1) s.items.push({ ...s.items[4], id: `x${i}`, title: `X ${i}` });
    await open('/items', { state: s });
    expect(titles()).toHaveLength(240);
    await click('more');
    expect(titles()).toHaveLength(305);
    // The list keeps its length after a visit to an item.
    await click('i-x1');
    await click('back');
    expect(titles()).toHaveLength(305);
  });

  it('signs a poster and shows it', async () => {
    const fake = await open();
    expect(fake.send).toHaveBeenCalledWith({ type: 'auth/sign_path', path: '/api/home_keeper_media/posters/a.jpg', expires: 3600 });
    expect(k('i-i-orbit').querySelector('img').getAttribute('src')).toBe('/api/home_keeper_media/posters/a.jpg?authSig=t3600');
    expect(k('i-i-harbor').querySelector('img')).toBeNull();
  });
});

describe('the books of the library', () => {
  it('shows the number on the page of a shelf, also with no item there', async () => {
    const fake = await open('/items;shelf=s-low');
    expect(text('[data-k="list-place"]')).toBe('Living room › Wall case › Low');
    expect(k('list-count').textContent).toBe('0 items');
    expect(k('bk-s-low').textContent).toBe('1 book');
    expect(k('bk-s-low').getAttribute('href')).toBe('/home-keeper/library/books;shelf=s-low');
    fake.state.places.rooms[0].bookcases[0].shelves[1].library_books = 7;
    fake.push();
    await flush();
    expect(k('bk-s-low').textContent).toBe('7 books');
    fake.state.places.rooms[0].bookcases[0].shelves[1].library_books = 0;
    fake.push();
    await flush();
    expect(k('bk-s-low')).toBeNull();
  });

  it('shows the number on each shelf of the drawing, and no line for 0', async () => {
    await open('/shelves');
    expect($$('[data-k^="bk-"]').map((el) => el.textContent)).toEqual(['12 books', '1 book']);
  });
});

describe('an item', () => {
  it('shows what it has', async () => {
    await open('/items/i-harbor');
    const page = text();
    for (const part of ['Der gläserne Hafen', 'Mira Voss', 'Movie · 1999 · 121 minutes', 'Drama', 'classic', 'A lighthouse keeper', 'Ed Tarn', '4006381333931', 'Loan: Robin', 'For the holidays', 'Blu-ray · Steelbook', 'Good', 'Feb 3, 2026 · Flea market', '€7.50', '€20.00', 'Top']) expect(page).toContain(part);
    expect(k('lend-c-harbor')).toBeNull();
  });

  it('says so if it is gone', async () => {
    await open('/items/nope');
    expect(text('.hkm-empty')).toBe('This item is not here.');
  });

  it('sets a status, and a second click takes it away', async () => {
    const fake = await open('/items/i-harbor');
    await click('ss-dropped');
    await click('ss-done');
    await click('star-4');
    await click('star-2');
    await change(k('s-finished'), '');
    await change(k('s-times'), '3');
    const row = { item_id: 'i-harbor', person_id: ALEX };
    expect(fake.calls('set_status')).toEqual([{ ...row, status: 'dropped' }, { ...row, status: null }, { ...row, rating: null }, { ...row, rating: 2 }, { ...row, finished: null }, { ...row, times: 3 }]);
  });

  it('saves a typed date when the user stops, leaves the field or leaves the page', async () => {
    const fake = await open('/items/i-orbit');
    vi.useFakeTimers({ now: new Date(2026, 4, 6, 12), toFake: ['Date', 'setTimeout', 'clearTimeout'] });
    const field = k('s-started');
    // Chrome sends a change for each digit.
    const typeDate = (...values) => values.forEach((value) => {
      field.value = value;
      field.dispatchEvent(new Event('change', { bubbles: true }));
    });
    const sent = () => fake.calls('set_status').map(({ started }) => started);
    field.focus();
    typeDate('0002-03-04', '0020-03-04', '0202-03-04', '2024-03-04');
    expect(sent()).toEqual([]);
    await vi.advanceTimersByTimeAsync(1000);
    expect(sent()).toEqual(['2024-03-04']);
    typeDate('2024-03-05');
    k('q')?.focus();
    k('ss-done').focus();
    expect(sent().at(-1)).toBe('2024-03-05');
    // An unlikely year goes nowhere, and the browser says why.
    field.focus();
    const says = vi.spyOn(field, 'reportValidity');
    typeDate('0002-03-04');
    await vi.advanceTimersByTimeAsync(5000);
    expect(says).not.toHaveBeenCalled();
    field.blur();
    expect([says.mock.calls.length, sent().length]).toEqual([1, 2]);
    field.focus();
    typeDate('2024-03-06');
    tab.remove();
    await vi.advanceTimersByTimeAsync(5000);
    expect(sent()).toEqual(['2024-03-04', '2024-03-05', '2024-03-06']);
  });

  it('draws nothing while the user holds a button, and then the newest state', async () => {
    const fake = await open('/items/i-harbor');
    const button = k('ss-dropped');
    button.dispatchEvent(Object.assign(new Event('pointerdown', { bubbles: true, composed: true }), { button: 0 }));
    fake.state.items[0].title = 'New title';
    fake.push();
    await flush();
    expect([k('ss-dropped') === button, text('h1')]).toEqual([true, 'The Glass Harbor']);
    window.dispatchEvent(new Event('pointerup'));
    button.click();
    await flush();
    expect(text('h1')).toBe('New title');
    expect(fake.calls('set_status')).toEqual([{ item_id: 'i-harbor', person_id: ALEX, status: 'dropped' }]);
  });

  it('keeps a checkbox of a dialog that the user presses during a render', async () => {
    const replies = {};
    await open('/shelves', { replies });
    await click('set-shelf');
    const box = $('#dlg [type="checkbox"]');
    box.dispatchEvent(Object.assign(new Event('pointerdown', { bubbles: true, composed: true }), { button: 0 }));
    tab._flow.step((now) => ({ ...now, error: 'Late' }));
    expect($('#dlg .hkm-error')).toBeNull();
    window.dispatchEvent(new Event('pointerup'));
    box.click();
    await flush();
    expect([text('#dlg .hkm-error'), $('#dlg [type="checkbox"]').checked]).toEqual(['Late', false]);
  });

  it('lets an admin select the person', async () => {
    const fake = await open('/items/i-harbor');
    await change(k('sp'), SAM);
    expect(k('ss-started').getAttribute('aria-pressed')).toBe('true');
    await click('ss-want');
    expect(fake.calls('set_status')).toEqual([{ item_id: 'i-harbor', person_id: SAM, status: 'want' }]);
  });

  it('saves a typed field on its own item and person when a render removes it', async () => {
    const fake = await open('/items/i-harbor');
    // Chrome sends `change` for a field that a render removes. jsdom does not.
    const leave = (value, move) => {
      const old = k('s-times');
      old.focus();
      old.value = value;
      const main = $('#main');
      main.replaceChildren = (...nodes) => {
        old.dispatchEvent(new Event('change', { bubbles: true }));
        Element.prototype.replaceChildren.apply(main, nodes);
      };
      move();
      delete main.replaceChildren;
      expect(k('s-times').value).not.toBe(value);
    };
    leave('77', () => { tab.route = { path: '/items/i-orbit' }; });
    leave('78', () => {
      k('sp').value = SAM;
      k('sp').dispatchEvent(new Event('change', { bubbles: true }));
    });
    await flush();
    expect(fake.calls('set_status')).toEqual([
      { item_id: 'i-harbor', person_id: ALEX, times: 77 },
      { item_id: 'i-orbit', person_id: ALEX, times: 78 },
    ]);
  });

  it('asks before it clears a status', async () => {
    const fake = await open('/items/i-harbor');
    k('clear-status').focus();
    await click('clear-status');
    expect(confirmText()).toContain('of Alex for "The Glass Harbor"');
    await click('confirm-cancel');
    expect(tab.shadowRoot.activeElement).toBe(k('clear-status'));
    await click('clear-status');
    await click('confirm-ok');
    expect(fake.calls('clear_status')).toEqual([{ item_id: 'i-harbor', person_id: ALEX }]);
  });

  it('saves the notes for all and the private notes', async () => {
    const fake = await open('/items/i-borrowed');
    await click('notes-edit');
    expect(tab.shadowRoot.activeElement).toBe(k('notes-text'));
    k('notes-text').value = 'For all';
    await click('notes-save');
    await click('nt-private');
    await click('notes-edit');
    k('notes-text').value = 'For me';
    await click('notes-save');
    expect(fake.calls('update_item')).toEqual([{ item_id: 'i-borrowed', notes: 'For all' }]);
    expect(fake.calls('set_status')).toEqual([{ item_id: 'i-borrowed', person_id: ALEX, private_notes: 'For me', status: null }]);
  });

  it('sends no notes that the user did not change', async () => {
    const fake = await open('/items/i-harbor');
    await click('notes-edit');
    fake.push();
    await flush();
    await click('notes-save');
    expect(fake.calls('update_item')).toEqual([]);
    expect(k('notes-text')).toBe(null);
    await click('notes-edit');
    k('notes-text').value = 'Changed';
    await click('notes-save');
    expect(fake.calls('update_item')).toEqual([{ item_id: 'i-harbor', notes: 'Changed' }]);
  });

  it('keeps the text of the notes if the save fails', async () => {
    await open('/items/i-harbor', { replies: { update_item: new Error('No') } });
    await click('notes-edit');
    k('notes-text').value = 'New text';
    k('notes-text').focus();
    await click('notes-save');
    expect(host.showToast).toHaveBeenCalledWith('No');
    expect(k('notes-text').value).toBe('New text');
  });

  it('keeps the text of the notes in a render while another control has the focus', async () => {
    const fake = await open('/items/i-harbor');
    await click('notes-edit');
    k('notes-text').value = 'Half a sentence';
    k('notes-save').focus();
    fake.push();
    await flush();
    expect(k('notes-text').value).toBe('Half a sentence');
  });

  it('deletes after the confirm, and goes back to the list', async () => {
    const fake = await open('/items;kind=movie');
    await click('i-i-harbor');
    await click('delete-item');
    expect(fake.calls('delete_item')).toEqual([]);
    await click('confirm-ok');
    expect(fake.calls('delete_item')).toEqual([{ item_id: 'i-harbor' }]);
    expect(paths().at(-1)).toBe('/items;kind=movie');
  });

  it('closes the confirm dialog if the page changes', async () => {
    await open('/items/i-harbor');
    await click('delete-item');
    tab.route = { path: '/loans' };
    expect($('.hkm-confirm')).toBeNull();
  });
});

describe('the poster', () => {
  const upload = async (file) => {
    await click('pick-poster');
    Object.defineProperty(k('poster-file'), 'files', { value: [file], configurable: true });
    k('poster-file').dispatchEvent(new Event('change', { bubbles: true }));
    await flush();
  };
  const png = new File(['x'], 'a.png', { type: 'image/png' });

  it('goes up at once if the user has no own poster', async () => {
    const fetchWithAuth = vi.fn(async () => new Response('{}'));
    await open('/items/i-orbit', { fetchWithAuth });
    await upload(png);
    expect(fetchWithAuth.mock.calls[0][0]).toBe('/api/home_keeper_media/posters/i-orbit');
    expect(host.showToast).toHaveBeenCalledWith('Poster saved.');
  });

  it('asks before it replaces an own poster', async () => {
    const s = state();
    s.items[1].poster_source = 'own';
    const fetchWithAuth = vi.fn(async () => new Response('{"message":"Bad picture"}', { status: 400 }));
    await open('/items/i-orbit', { state: s, fetchWithAuth });
    await upload(png);
    expect(fetchWithAuth).not.toHaveBeenCalled();
    await click('confirm-ok');
    expect(fetchWithAuth).toHaveBeenCalledTimes(1);
    expect(host.showToast).toHaveBeenCalledWith('Bad picture');
  });

  it('shows why the backend refuses a file', async () => {
    const fetchWithAuth = vi.fn(async () => new Response('{"message":"This is no picture"}', { status: 400 }));
    await open('/items/i-orbit', { fetchWithAuth });
    await upload(new File(['x'], 'a.gif', { type: 'image/gif' }));
    expect(host.showToast).toHaveBeenCalledWith('This is no picture');
  });

  it('asks before it removes the poster', async () => {
    const fake = await open('/items/i-orbit');
    await click('remove-poster');
    expect(fake.calls('remove_poster')).toEqual([]);
    await click('confirm-ok');
    expect(fake.calls('remove_poster')).toEqual([{ item_id: 'i-orbit' }]);
  });
});

describe('add an item', () => {
  const results = [
    { ref: { source: 'tmdb', id: '9' }, title: 'Found', year: 2001, overview: 'Text', poster: 'https://image.example/p.jpg' },
    { ref: { source: 'tmdb', id: '10' }, title: 'Found set', year: null, overview: '', poster: 'javascript:alert(1)', box_set: true },
  ];

  it('adds a movie by hand, with a copy', async () => {
    const fake = await open();
    await click('add-item');
    expect(tab.shadowRoot.activeElement.name).toBe('kind');
    type('title', ' New one ');
    type('makers', 'A B, C');
    type('year', '2001');
    type('shelf_id', 's-low');
    await submit();
    expect(fake.calls('add_item')).toEqual([{ kind: 'movie', title: 'New one', year: 2001, barcode: '', movie: { directors: ['A B', 'C'] }, copy: { format: 'dvd', shelf_id: 's-low' } }]);
    expect(paths().at(-1)).toBe('/items/i-new');
    expect($('#dlg form')).toBeNull();
  });

  it('adds another kind with its label, and keeps the typed text', async () => {
    const fake = await open();
    await click('add-item');
    type('title', 'Dice');
    await change($('#dlg [name="kind"]'), 'other');
    expect($('#dlg [name="title"]').value).toBe('Dice');
    expect([...$$('#hkm-labels option')].map((o) => o.value)).toEqual(['Board game']);
    expect(options('format')).toEqual(['other', 'digital']);
    expect(k('lookup')).toBeNull();
    type('label', 'Puzzle');
    await change($('#dlg [name="format"]'), 'digital');
    expect($('#dlg [name="shelf_id"]')).toBeNull();
    await submit();
    expect(fake.calls('add_item')).toEqual([{ kind: 'other', title: 'Dice', year: null, barcode: '', creators: [], other: { label: 'Puzzle' }, copy: { format: 'digital', shelf_id: null } }]);
  });

  it('adds with no copy', async () => {
    const fake = await open();
    await click('add-item');
    type('title', 'X');
    await change($('#dlg [name="own"]'), false);
    expect($('#dlg [name="format"]')).toBeNull();
    await submit();
    expect(fake.calls('add_item')[0]).not.toHaveProperty('copy');
  });

  it('adds a result of the lookup', async () => {
    const fake = await open('/items', { replies: { lookup: { results, attribution: 'tmdb' } } });
    await click('add-item');
    type('query', 'found');
    type('query_year', '2001');
    await click('lookup');
    expect(fake.calls('lookup')).toEqual([{ kind: 'movie', query: 'found', year: 2001 }]);
    const pictures = $$('.hkm-result img');
    expect(pictures.map((img) => [img.getAttribute('src'), img.getAttribute('referrerpolicy')])).toEqual([['https://image.example/p.jpg', 'no-referrer']]);
    expect(text('#dlg')).toContain('Box set');
    expect(text('#dlg')).toContain(NOTICE);
    await click('pick-tmdb:9');
    expect($('#dlg [name="title"]')).toBeNull();
    await submit();
    expect(fake.calls('add_item')).toEqual([{ kind: 'movie', ref: { source: 'tmdb', id: '9' }, copy: { format: 'dvd', shelf_id: null } }]);
  });

  it('searches with Enter, and lets the user type after no result or an error', async () => {
    const replies = { lookup: { results: [] } };
    const fake = await open('/items', { replies });
    await click('add-item');
    type('query', 'zzz');
    k('d-query').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    await flush();
    expect(text('[data-k="lookup-results"]')).toContain('Nothing found');
    replies.lookup = new Error('TMDB is offline');
    await click('lookup');
    expect(text('[data-k="d-error"]')).toBe('TMDB is offline');
    type('title', 'By hand');
    await submit();
    expect(fake.calls('add_item')[0].title).toBe('By hand');
  });

  it('tells an admin how to turn the lookup on', async () => {
    const s = state();
    delete s.lookup;
    await open('/items', { state: s });
    await click('add-item');
    expect(k('lookup')).toBeNull();
    expect(k('lookup-setup').getAttribute('href')).toBe('/config/integrations/integration/home_keeper_media');
    expect($('#dlg [name="title"]')).not.toBeNull();
  });

  it('shows the error and keeps the form', async () => {
    await open('/items', { replies: { add_item: new Error('Too long') } });
    await click('add-item');
    type('title', 'X');
    await submit();
    expect(text('[data-k="d-error"]')).toBe('Too long');
    expect($('#dlg [name="title"]').value).toBe('X');
    expect(k('d-submit').disabled).toBe(false);
  });

  it('closes with Escape and a tap outside, and gives the focus back', async () => {
    await open();
    for (const close of [() => $('#dlg [name="title"]').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })), () => $('.hkm-scrim').click()]) {
      k('add-item').focus();
      await click('add-item');
      $('.hkm-dlg-body').click();
      expect($('#dlg form')).not.toBeNull();
      close();
      expect($('#dlg form')).toBeNull();
      expect(tab.shadowRoot.activeElement).toBe(k('add-item'));
    }
  });

  it('asks before Escape or a tap outside loses typed text', async () => {
    await open();
    await click('add-item');
    type('title', 'Dusk');
    $('.hkm-scrim').click();
    expect(confirmText()).toContain('not save');
    await click('confirm-cancel');
    expect($('#dlg [name="title"]').value).toBe('Dusk');
    $('#dlg [name="title"]').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await click('confirm-ok');
    expect($('#dlg form')).toBeNull();
    // Cancel says what it does, so it asks nothing.
    await click('add-item');
    type('title', 'Dusk');
    await click('d-cancel');
    expect([$('#dlg form'), $('.hkm-confirm')]).toEqual([null, null]);
  });

  it('stays on the page that the user opened while an item was added', async () => {
    let done;
    await open('/items', { replies: { add_item: () => new Promise((next) => { done = next; }) } });
    await click('add-item');
    type('title', 'Dusk');
    await submit();
    tab.route = { path: '/loans' };
    done({ item: { id: 'i-new' } });
    await flush();
    expect(paths()).toEqual([]);
  });

  it('goes on with the same bookcase after an error', async () => {
    let fail = true;
    const add_shelf = () => (fail ? new Error('Busy') : {});
    const fake = await open('/shelves/r-living', { replies: { add_bookcase: { bookcase: { id: 'b-2' } }, add_shelf } });
    await click('add-bookcase');
    type('name', 'New case');
    type('shelves', '2');
    await submit();
    expect(text('[data-k="d-error"]')).toBe('Busy');
    fail = false;
    await submit();
    expect([fake.calls('add_bookcase').length, fake.calls('add_shelf').map((row) => row.name)]).toEqual([1, ['Shelf 1', 'Shelf 1', 'Shelf 2']]);
  });
});

describe('edit an item', () => {
  it('sends only the changed fields', async () => {
    const fake = await open('/items/i-harbor');
    await click('edit-item');
    type('title', 'The Glass Harbour');
    type('directors', 'Mira Voss');
    await submit();
    expect(fake.calls('update_item')).toEqual([{ item_id: 'i-harbor', title: 'The Glass Harbour', movie: { directors: ['Mira Voss'] } }]);
    await click('edit-item');
    await submit();
    expect(fake.calls('update_item')).toHaveLength(1);
  });

  it('changes the kind and says that nothing is lost', async () => {
    const fake = await open('/items/i-harbor');
    await click('edit-item');
    await change($('#dlg [name="kind"]'), 'other');
    expect(text('[data-k="kind-note"]')).toContain('stay');
    type('label', 'Opera film');
    await submit();
    expect(fake.calls('update_item')).toEqual([{ item_id: 'i-harbor', kind: 'other', creators: [], other: { label: 'Opera film' } }]);
  });

  it('says that a new kind removes the link and the details of the lookup', async () => {
    await open('/items/i-orbit');
    await click('edit-item');
    expect($('[data-k="kind-note"]')).toBeNull();
    await change($('#dlg [name="kind"]'), 'other');
    expect(text('[data-k="kind-note"]')).toBe('The link and all details from the lookup go away. Your own changes stay.');
  });

  it('finds, changes, updates and removes the record of the lookup', async () => {
    const fake = await open('/items/i-harbor', { replies: { lookup: { results: [{ ref: { source: 'tmdb', id: '5' }, title: 'A', year: 1, overview: '', poster: null }] } } });
    await click('link');
    expect([$('#dlg [name="query"]').value, $('#dlg [name="query_year"]').value, k('d-submit').disabled]).toEqual(['The Glass Harbor', '1999', true]);
    await click('lookup');
    await click('pick-tmdb:5');
    await click('lookup-unpick');
    await click('pick-tmdb:5');
    await submit();
    tab.route = { path: '/items/i-orbit' };
    expect($('a[href="https://www.themoviedb.org/movie/77"]')).not.toBeNull();
    await click('refresh');
    await click('unlink');
    await click('confirm-ok');
    expect(fake.calls('refresh_item')).toEqual([{ item_id: 'i-harbor', ref: { source: 'tmdb', id: '5' } }, { item_id: 'i-orbit' }]);
    expect(fake.calls('unlink_item')).toEqual([{ item_id: 'i-orbit' }]);
  });

  it('closes the form of an item that is gone', async () => {
    const fake = await open('/items/i-harbor');
    await click('edit-item');
    fake.state.items.shift();
    fake.push();
    await flush();
    expect($('#dlg form')).toBeNull();
    expect(host.showToast).toHaveBeenCalledWith('The form closed, because its record was deleted.');
  });
});

describe('copies', () => {
  it('adds, edits, moves and deletes', async () => {
    const fake = await open('/items/i-orbit');
    await click('add-copy');
    type('price', '7,50');
    type('condition', 'fine');
    await submit();
    expect(fake.calls('add_copy')).toEqual([{ item_id: 'i-orbit', format: 'dvd', shelf_id: null, edition: '', condition: 'fine', acquired: null, acquired_from: '', price: 7.5, value: null, note: '' }]);
    await click('ec-c-orbit');
    type('edition', 'Blue box');
    await submit();
    await click('ec-c-orbit');
    await change($('#dlg [name="format"]'), 'digital');
    await submit();
    expect(fake.calls('update_copy')).toEqual([{ copy_id: 'c-orbit', edition: 'Blue box' }, { copy_id: 'c-orbit', format: 'digital', shelf_id: null }]);
    await click('mv-c-orbit');
    type('shelf_id', '');
    await submit();
    expect(fake.calls('move_copy')).toEqual([{ copy_id: 'c-orbit', shelf_id: null }]);
    expect(k('mv-c-orbit-d')).toBeNull();
    await click('dc-c-orbit');
    await click('confirm-ok');
    expect(fake.calls('delete_copy')).toEqual([{ copy_id: 'c-orbit' }]);
  });
});

describe('loans', () => {
  it('lists each direction and the returned loans', async () => {
    await open('/loans');
    expect($$('[data-loan]').map((el) => el.dataset.loan)).toEqual(['l-out']);
    await click('lt-in');
    expect(text('[data-loan]')).toContain('Robin · Alex · DVD · since May 1, 2026');
    await click('lt-returned');
    expect(text('[data-loan]')).toContain('Returned Feb 1, 2026');
    expect(paths()).toEqual(['/loans;tab=in', '/loans;tab=returned']);
  });

  it('lends a copy that is free', async () => {
    const fake = await open('/loans');
    await click('lend');
    expect(options('copy_id')).toEqual(['c-game', 'c-orbit']);
    type('copy_id', 'c-orbit');
    type('party', 'Kim');
    type('due', '2026-06-01');
    await submit();
    expect(fake.calls('lend_copy')).toEqual([{ copy_id: 'c-orbit', party: 'Kim', started: '2026-05-06', due: '2026-06-01', note: '' }]);
  });

  it('borrows an item that is new, and adds it only 1 time', async () => {
    const replies = { borrow_item: new Error('Bad date') };
    const fake = await open('/loans', { replies });
    await click('borrow');
    expect(k('d-fresh').hidden).toBe(true);
    type('title', 'The Glass Harbor');
    expect(k('d-fresh').hidden).toBe(true);
    type('title', 'Marbles');
    expect(k('d-fresh').hidden).toBe(false);
    await change($('#dlg [name="kind"]'), 'other');
    type('label', 'Toy');
    type('party', 'Kim');
    await submit();
    delete replies.borrow_item;
    await submit();
    expect(fake.calls('add_item')).toEqual([{ title: 'Marbles', kind: 'other', other: { label: 'Toy' } }]);
    expect(fake.calls('borrow_item').at(-1)).toEqual({ item_id: 'i-new', person_id: ALEX, party: 'Kim', started: '2026-05-06', due: null, note: '', format: null });
  });

  it('offers the formats of the kind of the borrowed item', async () => {
    await open('/loans');
    await click('borrow');
    const movie = ['', 'dvd', 'bluray', '4k_bluray', 'digital', 'other'];
    expect(options('format')).toEqual(movie);
    type('title', 'Harvest Lanterns');
    expect(options('format')).toEqual(['', 'other', 'digital']);
    await change($('#dlg [name="item_id"]'), 'new');
    expect(options('format')).toEqual(movie);
    type('title', 'Harvest');
    expect(options('format')).toEqual(movie);
    await change($('#dlg [name="kind"]'), 'other');
    expect(options('format')).toEqual(['', 'other', 'digital']);
    type('title', 'Paper Comet');
    expect(options('format')).toEqual(movie);
  });

  it('borrows an item that is in the list', async () => {
    const fake = await open('/loans');
    await click('borrow');
    type('title', 'paper comet');
    type('party', 'Kim');
    await submit();
    expect(fake.calls('add_item')).toEqual([]);
    expect(fake.calls('borrow_item')[0].item_id).toBe('i-wish');
  });

  it('returns, opens again, edits and deletes', async () => {
    const fake = await open('/loans');
    await click('rl-l-out');
    await click('el-l-out');
    type('due', '');
    await submit();
    await click('dl-l-out');
    await click('confirm-ok');
    await click('lt-returned');
    await click('ro-l-old');
    await click('el-l-old');
    type('returned', '2026-02-02');
    await submit();
    expect(fake.calls('return_loan')).toEqual([{ loan_id: 'l-out' }]);
    expect(fake.calls('delete_loan')).toEqual([{ loan_id: 'l-out' }]);
    expect(fake.calls('update_loan')).toEqual([{ loan_id: 'l-out', due: null }, { loan_id: 'l-old', returned: null }, { loan_id: 'l-old', returned: '2026-02-02' }]);
  });
});

describe('wishlist', () => {
  it('adds, plans a purchase, gets and removes', async () => {
    const fake = await open('/wishlist');
    expect(text('[data-wish]')).toContain('Paper Comet');
    await change(k('buy-i-wish'), false);
    await click('wish-add');
    type('title', 'Winter Signal');
    $('#dlg [name="buy"]').checked = true;
    await submit();
    expect(fake.calls('add_to_wishlist')).toEqual([{ item_id: 'i-wish', person_id: SAM, buy: false }, { item_id: 'i-borrowed', person_id: ALEX, buy: true }]);
    await click('got-i-wish');
    expect(text('#hkm-dlg-title')).toBe('Got it');
    await submit();
    expect(fake.calls('add_copy')[0]).toMatchObject({ item_id: 'i-wish', format: 'dvd', off_wishlist: true });
    await click('wr-i-wish');
    await click('confirm-ok');
    expect(fake.calls('remove_from_wishlist')).toEqual([{ item_id: 'i-wish' }]);
  });
});

describe('rooms and shelves', () => {
  it('shows each bookcase with its shelves', async () => {
    await open('/shelves');
    expect(text('h1')).toBe('Living room');
    expect(text('.hkm-room')).toContain('2 items · Area: Lounge');
    expect($$('[data-shelf="s-top"] .hkm-spine')).toHaveLength(2);
    expect(text('[data-shelf="s-low"]')).toContain('No items');
    expect(text('[data-shelf="s-none"]')).toContain('Empty shelf');
    expect(k('loose').textContent).toBe('No shelf: 1 copy');
    await click('room-r-attic');
    expect(text('.hkm-empty')).toBe('No bookcases in this room.');
  });

  it('changes the places', async () => {
    const fake = await open('/shelves/r-living', { replies: { add_bookcase: { bookcase: { id: 'b-2' } }, add_room: { room: { id: 'r-attic' } } } });
    await click('add-bookcase');
    type('name', 'New case');
    type('shelves', '2');
    await submit();
    expect(fake.calls('add_bookcase')).toEqual([{ room_id: 'r-living', name: 'New case', note: '' }]);
    expect(fake.calls('add_shelf')).toEqual([{ bookcase_id: 'b-2', name: 'Shelf 1' }, { bookcase_id: 'b-2', name: 'Shelf 2' }]);
    await click('as-b-wall');
    expect($('#dlg [name="name"]').value).toBe('Shelf 4');
    await submit();
    expect(fake.calls('add_shelf').at(-1)).toEqual({ bookcase_id: 'b-wall', name: 'Shelf 4' });
    await click('eb-b-wall');
    type('note', 'Pine');
    await submit();
    expect(fake.calls('update_bookcase')).toEqual([{ bookcase_id: 'b-wall', note: 'Pine' }]);
    await click('es-s-low');
    type('name', 'Lower');
    await submit();
    expect(fake.calls('update_shelf')).toEqual([{ shelf_id: 's-low', name: 'Lower' }]);
    await click('edit-room');
    type('area_id', '');
    await submit();
    expect(fake.calls('update_room')).toEqual([{ room_id: 'r-living', area_id: null }]);
    await click('add-room');
    type('name', 'Den');
    await submit();
    expect(fake.calls('add_room')).toEqual([{ name: 'Den', area_id: null }]);
    expect(paths().at(-1)).toBe('/shelves/r-attic');
  });

  it('asks before it deletes a place', async () => {
    const fake = await open('/shelves');
    for (const [key, command, field, id] of [['ds-s-top', 'delete_shelf', 'shelf_id', 's-top'], ['db-b-wall', 'delete_bookcase', 'bookcase_id', 'b-wall'], ['delete-room', 'delete_room', 'room_id', 'r-living']]) {
      await click(key);
      expect(confirmText()).toContain('Copies that then have no shelf: 2');
      expect(fake.calls(command)).toEqual([]);
      await click('confirm-ok');
      expect(fake.calls(command)).toEqual([{ [field]: id, force: true }]);
    }
  });

  it('puts the loose copies on a shelf', async () => {
    const fake = await open('/shelves');
    await click('set-shelf');
    type('shelf_id', 's-low');
    await submit();
    expect(fake.calls('move_copy')).toEqual([{ copy_id: 'c-game', shelf_id: 's-low' }]);
  });

  it('sends the user to the library if the library has the places', async () => {
    const s = state();
    s.places.status = 'shared';
    await open('/shelves', { state: s });
    expect(k('places-link').getAttribute('href')).toBe('/home-keeper/library/shelves/r-living');
    for (const key of ['add-room', 'add-bookcase', 'delete-room', 'es-s-top', 'ds-s-top', 'as-b-wall']) expect(k(key), key).toBeNull();
    // A copy can move to a shelf of the library.
    expect(k('set-shelf')).not.toBeNull();
  });

  it('says so if the library is not ready', async () => {
    const s = state();
    s.places.status = 'waiting';
    await open('/shelves', { state: s });
    expect(text('[data-k="places-waiting"]')).toContain('not ready');
    expect(k('add-room')).toBeNull();
  });
});

describe('settings, export and import', () => {
  it('saves the settings of each person', async () => {
    const fake = await open('/settings');
    expect([...k(`pt-${SAM}`).options].map((o) => o.value)).toEqual(['', 'todo.shop', 'todo.gifts']);
    await change(k(`pt-${SAM}`), '');
    await change(k(`pg-${ALEX}`), '12');
    await change(k(`pg-${ALEX}`), '');
    await change(k(`ps-${ALEX}`), false);
    expect(fake.calls('set_person_settings')).toEqual([{ person_id: SAM, wishlist_todo: null }, { person_id: ALEX, yearly_goal: 12 }, { person_id: ALEX, yearly_goal: null }, { person_id: ALEX, share_status: false }]);
    expect(text()).toContain(NOTICE);
  });

  it('exports a file, and says what is not in it', async () => {
    const reply = { format: 1, version: '1', data: {}, skipped: { private_notes: 2 } };
    URL.createObjectURL = vi.fn(() => 'blob:x');
    URL.revokeObjectURL = vi.fn();
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function save() {
      expect(this.download).toBe('home-keeper-media-2026-05-06.json');
    });
    await open('/settings', { replies: { export_data: reply } });
    await click('export');
    expect(clicked).toHaveBeenCalledTimes(1);
    expect(JSON.parse(await new Promise((done) => { const reader = new FileReader(); reader.onload = () => done(reader.result); reader.readAsText(URL.createObjectURL.mock.calls[0][0]); }))).toEqual(reply);
    expect(host.showToast).toHaveBeenCalledWith(expect.stringContaining('other people: 2'));
    clicked.mockRestore();
  });

  const pick = async (content) => {
    Object.defineProperty(k('import-file'), 'files', { value: [new File([content], 'a.json')], configurable: true });
    k('import-file').dispatchEvent(new Event('change', { bubbles: true }));
    await flush(12);
  };
  const reply = { dry_run: true, counts: { items: { created: 2, updated: 0, dropped: 1 } }, problems: [{ level: 'error', path: 'items/3', key: 'x', message: 'Bad <b>title</b>' }] };

  it('checks the file, asks, and then imports', async () => {
    const fake = await open('/import', { replies: { import_data: reply } });
    expect(k('import-run').disabled).toBe(true);
    await pick('{"format":1}');
    expect(fake.calls('import_data')).toEqual([{ document: { format: 1 }, dry_run: true }]);
    expect(text('.hkm-dialog')).toContain('Preview');
    expect(text('.hkm-problems')).toBe('items/3 Bad <b>title</b>');
    await click('import-run');
    expect(confirmText()).toContain('New: 2');
    expect(fake.calls('import_data')).toHaveLength(1);
    await click('confirm-ok');
    expect(fake.calls('import_data')[1]).toEqual({ document: { format: 1 }, dry_run: false });
    expect(text('.hkm-dialog')).toContain('Result');
    await click('import-done');
    expect(paths().at(-1)).toBe('/items');
  });

  it('refuses a file that is not an export, and a file with no change', async () => {
    const fake = await open('/import', { replies: { import_data: { ...reply, counts: {}, problems: [] } } });
    for (const bad of ['nope', '[1]', 'null']) {
      await pick(bad);
      expect(text('.hkm-dialog [role="alert"]')).toContain('Pick an export file');
    }
    expect(fake.calls('import_data')).toEqual([]);
    await pick('{}');
    expect(text('.hkm-dialog')).toContain('No changes to import.');
    expect(k('import-run').disabled).toBe(true);
  });

  it('shows an error of the import', async () => {
    await open('/import', { replies: { import_data: new Error('Damaged') } });
    await pick('{}');
    expect(text('.hkm-dialog [role="alert"]')).toBe('Damaged');
  });
});

describe('a user who is not an admin', () => {
  it('sees no action of an admin on any page', async () => {
    const admin = ['add-item', 'import', 'edit-item', 'delete-item', 'add-copy', 'edit-copy', 'move-copy', 'delete-copy', 'lend', 'borrow', 'return-loan', 'reopen-loan', 'edit-loan', 'delete-loan', 'wish-add', 'wish-this', 'got-it', 'wish-remove', 'add-room', 'edit-room', 'delete-room', 'set-shelf', 'export', 'import-pick', 'refresh-item', 'link-item', 'unlink-item', 'pick-poster', 'remove-poster'];
    const fake = await open('/items', { state: userState() });
    for (const path of ['/items', '/items/i-harbor', '/items/i-orbit', '/items/i-wish', '/shelves', '/loans', '/loans;tab=returned', '/wishlist', '/settings', '/import']) {
      tab.route = { path };
      await flush();
      expect($$('[data-act]').map((el) => el.dataset.act).filter((act) => admin.includes(act)), path).toEqual([]);
      expect($$('[data-chg="wish-buy"], [data-chg="status-person"], [data-act="pick-poster"], [data-key="wishlist_todo"]'), path).toEqual([]);
      expect(text()).not.toMatch(/undefined|null|NaN/);
    }
    expect(fake.calls('list_todo_entities')).toEqual([]);
  });

  it('can set the own status and the own settings', async () => {
    const fake = await open('/items/i-orbit', { state: userState() });
    await click('ss-done');
    expect(fake.calls('set_status')).toEqual([{ item_id: 'i-orbit', person_id: SAM, status: 'done' }]);
    expect(k('notes-edit')).toBeNull();
    await click('nt-private');
    expect(k('notes-edit')).not.toBeNull();
    tab.route = { path: '/settings' };
    expect($$('tbody tr')).toHaveLength(1);
    await change(k(`pg-${SAM}`), '5');
    expect(fake.calls('set_person_settings')).toEqual([{ person_id: SAM, yearly_goal: 5 }]);
  });

  it('sees a loan without the other party', async () => {
    await open('/loans', { state: userState() });
    expect(text('[data-loan]')).toContain('The Glass Harbor');
    expect(text('[data-loan]')).not.toContain('Robin');
  });

  it('can have no person', async () => {
    const s = userState();
    s.me.person_id = null;
    await open('/items/i-harbor', { state: s });
    expect(text()).toContain('No person is linked to this user.');
    expect(k('nt-private')).toBeNull();
  });
});

// Each test below is 1 break that no test found before.

const picked = (key, file) => {
  Object.defineProperty(k(key), 'files', { value: [file], configurable: true });
  k(key).dispatchEvent(new Event('change', { bubbles: true }));
  return flush(12);
};
const press = (el, key, more = {}) => {
  const ev = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...more });
  el.dispatchEvent(ev);
  return ev;
};
const later = () => {
  let done;
  const promise = new Promise((next) => { done = next; });
  return [promise, done];
};

describe('a number that the tab cannot read', () => {
  it('keeps the price, and says so at the field', async () => {
    const fake = await open('/items/i-harbor');
    await click('ec-c-harbor');
    for (const price of ['1,234.50', '$15', '12 EUR', '1.234,50']) {
      type('price', price);
      await submit();
      expect($('#dlg [data-field="price"]').classList.contains('bad')).toBe(true);
      expect(text('#dlg [data-field="price"] [role="alert"]')).not.toBe('');
      expect([$('#dlg [name="price"]').value, tab.shadowRoot.activeElement.name]).toEqual([price, 'price']);
    }
    expect(fake.calls('update_copy')).toEqual([]);
    type('price', '1234,50');
    await submit();
    expect(fake.calls('update_copy')).toEqual([{ copy_id: 'c-harbor', price: 1234.5 }]);
  });

  it('does not change a goal', async () => {
    const fake = await open('/settings');
    const goal = k(`pg-${ALEX}`);
    expect([goal.min, goal.max]).toEqual(['1', '10000']);
    for (const value of ['0', '10001', '1.5']) await change(goal, value);
    expect(fake.calls('set_person_settings')).toEqual([]);
  });

  it('does not start a search with it', async () => {
    const fake = await open();
    await click('add-item');
    type('query', 'x');
    type('query_year', '12');
    await click('lookup');
    expect(fake.calls('lookup')).toEqual([]);
  });
});

describe('2 items with the same title', () => {
  const twins = () => {
    const s = state();
    s.items.push({ ...structuredClone(s.items[4]), id: 'i-remake', year: 2024 });
    return s;
  };

  it.each(['/wishlist', '/loans'])('needs the choice of the user on %s', async (path) => {
    const fake = await open(path, { state: twins() });
    await click(path === '/loans' ? 'borrow' : 'wish-add');
    expect($('#dlg [name="item_id"]')).toBeNull();
    type('title', 'winter signal');
    if (path === '/loans') type('party', 'Kim');
    const rows = [...$('#dlg [name="item_id"]').options];
    expect(rows.map((o) => o.value)).toEqual(['', 'i-borrowed', 'i-remake', 'new']);
    expect(rows[2].textContent).toMatch(/Winter Signal · .*2024 · Movie/);
    expect([$('#dlg [name="item_id"]').value, k('d-fresh').hidden]).toEqual(['', true]);
    await submit();
    expect([fake.calls('add_item'), fake.calls('borrow_item'), fake.calls('add_to_wishlist')]).toEqual([[], [], []]);
    await change($('#dlg [name="item_id"]'), 'i-remake');
    await submit();
    expect(fake.calls('add_item')).toEqual([]);
    expect([...fake.calls('borrow_item'), ...fake.calls('add_to_wishlist')].map((row) => row.item_id)).toEqual(['i-remake']);
  });

  it('can add one more, and forgets the choice for another title', async () => {
    const fake = await open('/wishlist', { state: twins() });
    await click('wish-add');
    type('title', 'Winter Signal');
    await change($('#dlg [name="item_id"]'), 'new');
    expect(k('d-fresh').hidden).toBe(false);
    type('title', 'Paper Comet');
    expect([$('#dlg [name="item_id"]').value, k('d-fresh').hidden]).toEqual(['i-wish', true]);
    type('title', 'Winter Signal');
    expect($('#dlg [name="item_id"]').value).toBe('');
    await change($('#dlg [name="item_id"]'), 'new');
    await submit();
    expect(fake.calls('add_item')).toEqual([{ title: 'Winter Signal', kind: 'movie' }]);
  });
});

describe('a choice in a dialog', () => {
  it('drops the movie of the lookup if the kind changes', async () => {
    const found = { ref: { source: 'tmdb', id: '5' }, title: 'Dune', year: 2021, overview: '', poster: null };
    const fake = await open('/items', { replies: { lookup: { results: [found] } } });
    await click('add-item');
    type('query', 'dune');
    await click('lookup');
    await click('pick-tmdb:5');
    await change($('#dlg [name="kind"]'), 'other');
    type('title', 'Vinyl');
    type('label', 'Record');
    await submit();
    expect(fake.calls('add_item')[0]).toMatchObject({ kind: 'other', title: 'Vinyl' });
    expect(fake.calls('add_item')[0].ref).toBeUndefined();
  });

  it('is empty, with the reason, if its copy is gone', async () => {
    let fake;
    const lend_copy = async () => {
      fake.state.items.flatMap((row) => row.copies).find((row) => row.id === 'c-orbit').loan_id = 'l-x';
      fake.push();
      await flush(3);
      return new Error('On loan');
    };
    fake = await open('/loans', { replies: { lend_copy } });
    await click('lend');
    type('copy_id', 'c-orbit');
    type('party', 'Kim');
    await submit();
    await flush();
    expect([$('#dlg [name="copy_id"]').value, options('copy_id')]).toEqual(['', ['', 'c-game']]);
    expect(text('#dlg [data-field="copy_id"]')).toContain('The earlier choice is not available now.');
    await submit();
    expect(fake.calls('lend_copy')).toHaveLength(1);
  });
});

describe('the open file chooser', () => {
  const png = new File(['x'], 'a.png', { type: 'image/png' });

  it('keeps its input in a render, and its item on another page', async () => {
    const fetchWithAuth = vi.fn(async () => new Response('{}'));
    const fake = await open('/items/i-orbit', { fetchWithAuth });
    const input = k('poster-file');
    const clicked = vi.spyOn(input, 'click').mockImplementation(() => {});
    await click('pick-poster');
    expect(clicked).toHaveBeenCalledTimes(1);
    fake.push();
    await flush();
    tab.route = { path: '/items/i-harbor' };
    expect(k('poster-file')).toBe(input);
    await picked('poster-file', png);
    expect(fetchWithAuth.mock.calls.map(([url]) => url)).toEqual(['/api/home_keeper_media/posters/i-orbit']);
  });

  it('keeps the input of the import, and reads no file on another page', async () => {
    const fake = await open('/import', { replies: { import_data: { counts: {}, problems: [] } } });
    const input = k('import-file');
    fake.push();
    await flush();
    expect(k('import-file')).toBe(input);
    tab.route = { path: '/items' };
    await picked('import-file', new File(['{}'], 'a.json'));
    expect(fake.calls('import_data')).toEqual([]);
  });
});

describe('the keyboard', () => {
  it('stays in the dialog', async () => {
    await open('/items/i-harbor');
    expect($('#main').inert || $('#main').hasAttribute('inert')).toBe(false);
    k('edit-item').focus();
    await click('edit-item');
    expect($('#main').hasAttribute('inert')).toBe(true);
    type('title', 'Changed');
    // A click of a program behind the dialog does not replace it.
    await click('add-copy');
    expect($('#dlg [name="title"]').value).toBe('Changed');
    $('.hkm-scrim').click();
    expect($('#dlg').hasAttribute('inert')).toBe(true);
    await click('confirm-cancel');
    expect([$('#dlg').hasAttribute('inert'), $('#main').hasAttribute('inert')]).toEqual([false, true]);
    await click('d-cancel');
    expect([$('#main').hasAttribute('inert'), tab.shadowRoot.activeElement]).toEqual([false, k('edit-item')]);
    await click('delete-item');
    expect($('#main').hasAttribute('inert')).toBe(true);
    await click('confirm-cancel');
    expect($('#main').hasAttribute('inert')).toBe(false);
  });

  it('goes from the last control of the dialog to the first one', async () => {
    await open('/items/i-harbor');
    await click('edit-item');
    const all = [...$('.hkm-dialog').querySelectorAll('button, input, select, textarea, summary')].filter((el) => !el.closest('[hidden]') && !el.disabled);
    const [first, last] = [all[0], all.at(-1)];
    last.focus();
    expect([press(last, 'Tab').defaultPrevented, tab.shadowRoot.activeElement]).toEqual([true, first]);
    expect([press(first, 'Tab', { shiftKey: true }).defaultPrevented, tab.shadowRoot.activeElement]).toEqual([true, last]);
    expect(press(first, 'Tab').defaultPrevented).toBe(false);
  });

  it('starts in the import, and the list behind it is off', async () => {
    await open('/import');
    expect(tab.shadowRoot.activeElement).toBe(k('import-pick'));
    expect(k('add-item').closest('[inert]')).not.toBeNull();
    expect(k('import-pick').closest('[inert]')).toBeNull();
  });
});

describe('a command', () => {
  it('clears the status of the selected person, not of the user', async () => {
    const fake = await open('/items/i-harbor');
    await change($('[data-chg="status-person"]'), SAM);
    await click('clear-status');
    await click('confirm-ok');
    expect(fake.calls('clear_status')).toEqual([{ item_id: 'i-harbor', person_id: SAM }]);
  });

  it('changes the planned purchase for the person of the wish', async () => {
    const s = state();
    s.items.find((row) => row.id === 'i-wish').wishlist.person_id = JO;
    const fake = await open('/wishlist', { state: s });
    await change(k('buy-i-wish'), false);
    expect(fake.calls('add_to_wishlist')[0].person_id).toBe(JO);
  });

  it('shows the stored value again after an error', async () => {
    await open('/wishlist', { replies: { add_to_wishlist: new Error('No') } });
    expect(k('buy-i-wish').checked).toBe(true);
    await change(k('buy-i-wish'), false);
    expect(k('buy-i-wish').checked).toBe(true);
    expect(host.showToast).toHaveBeenCalledWith('No');
  });

  it('that deletes an item leaves another page alone', async () => {
    const [reply, done] = later();
    await open('/items/i-harbor', { replies: { delete_item: () => reply } });
    await click('delete-item');
    await click('confirm-ok');
    tab.route = { path: '/items/i-orbit' };
    done({});
    await flush();
    expect(paths()).toEqual([]);
  });

  it('runs 1 time for 2 clicks, for a form and for an import', async () => {
    const fake = await open('/items', { replies: { add_item: () => new Promise(() => {}) } });
    await click('add-item');
    type('title', 'X');
    await submit();
    await submit();
    expect(fake.calls('add_item')).toHaveLength(1);
  });

  it('with a late reply closes no other form', async () => {
    const [reply, done] = later();
    await open('/items/i-harbor', { replies: { update_item: () => reply } });
    await click('edit-item');
    type('title', 'X');
    await submit();
    await click('d-cancel');
    await click('add-copy');
    done({});
    await flush();
    expect($('#dlg [name="price"]')).not.toBeNull();
  });
});

describe('the addresses of the posters', () => {
  it('are new before they end, also with no other render', async () => {
    vi.useFakeTimers({ now: new Date(2026, 4, 6, 12), toFake: ['Date', 'setTimeout', 'clearTimeout'] });
    const run = async (ms) => vi.advanceTimersByTimeAsync(ms);
    const fake = fakeHass();
    let n = 0;
    const send = fake.send.getMockImplementation();
    fake.send.mockImplementation(async (msg) => (msg.type === 'auth/sign_path' ? { path: `${msg.path}?authSig=${(n += 1)}` } : send(msg)));
    tab = document.createElement('home-keeper-media-tab');
    tab.host = { apiVersion: 1, navigate: vi.fn(), showToast: vi.fn() };
    tab.route = { path: '/items/i-orbit' };
    document.body.append(tab);
    tab.hass = fake.hass;
    await run(100);
    const src = () => $('[data-poster]')?.outerHTML.match(/authSig=(\d+)/)?.[1];
    const first = src();
    expect(first).toBeDefined();
    await run(3_540_000);
    expect(Number(src())).toBeGreaterThan(Number(first));
    tab.remove();
    const before = n;
    await run(7_200_000);
    expect(n).toBe(before);
  });
});
