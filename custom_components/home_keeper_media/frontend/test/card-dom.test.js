import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../src/card-index.ts';
import { sectionsOn } from '../src/card.ts';
import { fakeHass, flush } from './fake-hass.js';
import { ALEX, JO, SAM, state, userState, NOTICE } from './fixture.js';

const TAG = 'home-keeper-media-card';
let card;

async function open(config = {}, options = {}) {
  const fake = fakeHass(options);
  card = document.createElement(TAG);
  card.setConfig({ type: `custom:${TAG}`, ...config });
  document.body.append(card);
  card.hass = fake.hass;
  await flush();
  return fake;
}

const $ = (sel) => card.shadowRoot.querySelector(sel);
const k = (key) => $(`[data-k="${key}"]`);
const text = () => $('.c').textContent.replace(/\s+/g, ' ');
const click = async (key) => {
  k(key).click();
  await flush();
};
const search = async (q) => {
  k('q').value = q;
  k('q').dispatchEvent(new Event('input', { bubbles: true }));
  await new Promise((done) => setTimeout(done, 170));
};

beforeEach(() => vi.useFakeTimers({ now: new Date(2026, 4, 6, 12), toFake: ['Date'] }));
afterEach(() => {
  card?.remove();
  vi.useRealTimers();
});

describe('the card', () => {
  it('is in the list of the dashboard editor', () => {
    expect(window.customCards.filter((row) => row.type === TAG)).toHaveLength(1);
    const Card = customElements.get(TAG);
    expect([Card.getStubConfig(), Card.getConfigElement().localName]).toEqual([{}, `${TAG}-editor`]);
    expect(() => document.createElement(TAG).setConfig(null)).toThrow();
  });

  it('shows the parts for the person of the user', async () => {
    await open();
    expect($('h2').textContent).toBe('Media: Alex');
    for (const part of ['3 items', 'Orbit of Élan', 'Want · 2', 'Finished in 2026: 1 of 10', 'Sam: started The Glass Harbor', '5 stars', '3 days ago', NOTICE]) expect(text()).toContain(part);
    expect(text()).not.toContain('Jo');
  });

  it('follows each change, and stops when it leaves the page', async () => {
    const fake = await open();
    fake.state.items[1].title = 'New title';
    fake.push();
    await flush();
    expect(text()).toContain('New title');
    card.remove();
    expect(fake.subs.size).toBe(0);
    document.body.append(card);
    await flush();
    expect(fake.subs.size).toBe(1);
  });

  it('links to the tab only for an admin, and only while the tab is there', async () => {
    await open();
    expect(k('l-i-orbit').getAttribute('href')).toBe('/home-keeper/media/items/i-orbit');
    card.remove();
    await open({}, { state: { ...state(), tab: false } });
    expect(card.shadowRoot.querySelectorAll('.c a:not(.hkm-tmdb a)')).toHaveLength(0);
    expect(text()).toContain('Orbit of Élan');
    card.remove();
    await open({}, { state: userState() });
    expect(card.shadowRoot.querySelectorAll('.c a:not(.hkm-tmdb a)')).toHaveLength(0);
  });

  it('stops each timer when it leaves the page', async () => {
    vi.useFakeTimers({ now: new Date(2026, 4, 6, 12), toFake: ['Date', 'setTimeout', 'clearTimeout'] });
    const fake = fakeHass();
    card = document.createElement(TAG);
    card.setConfig({ type: `custom:${TAG}` });
    document.body.append(card);
    card.hass = fake.hass;
    await vi.advanceTimersByTimeAsync(100);
    const signs = () => fake.send.mock.calls.filter(([msg]) => msg.type === 'auth/sign_path').length;
    const first = signs();
    await vi.advanceTimersByTimeAsync(3_540_000);
    expect(signs()).toBeGreaterThan(first);
    k('q').value = 'glass';
    k('q').dispatchEvent(new Event('input', { bubbles: true }));
    card.remove();
    const before = [signs(), $('.c').innerHTML];
    await vi.advanceTimersByTimeAsync(7_200_000);
    expect([signs(), $('.c').innerHTML]).toEqual(before);
    expect(fake.subs.size).toBe(0);
  });

  it('finishes an item', async () => {
    const fake = await open();
    await click('done-i-orbit');
    expect(fake.calls('set_status')).toEqual([{ item_id: 'i-orbit', person_id: ALEX, status: 'done' }]);
    expect(fake.calls('get_state')).toHaveLength(2);
  });

  it('shows the error of an action', async () => {
    await open({}, { replies: { set_status: new Error('Not permitted') } });
    await click('done-i-orbit');
    expect($('[role="alert"]').textContent).toBe('Not permitted');
  });

  it('finds an item and its shelf, and adds it to the list to watch', async () => {
    const fake = await open();
    await search('glass');
    expect(text()).toContain('Living room › Wall case › Top');
    await search('signal');
    expect(text()).toContain('Winter Signal');
    await click('want-i-borrowed');
    expect(fake.calls('set_status')).toEqual([{ item_id: 'i-borrowed', person_id: ALEX, status: 'want' }]);
    expect(k('q').value).toBe('signal');
    await search('zzz');
    expect(text()).toContain('No item matches');
  });

  it('picks an item to watch by chance', async () => {
    await open();
    vi.spyOn(Math, 'random').mockReturnValue(0.9);
    await click('random');
    expect($('[role="status"]').textContent).toContain('Harvest Lanterns');
    expect($('.pick').title).toBe('Harvest Lanterns');
    Math.random.mockRestore();
  });

  it('shows only the parts that are on', async () => {
    expect(sectionsOn({ type: '', goal: false })).toEqual({ search: true, started: true, want: true, goal: false, household: true });
    await open({ title: 'Films', search: false, started: false, want: false, household: false });
    expect($('h2').textContent).toBe('Films');
    expect($$eyebrows()).toEqual([]);
    expect(k('q')).toBeNull();
    expect($('.ring')).not.toBeNull();
  });
  const $$eyebrows = () => [...card.shadowRoot.querySelectorAll('.eyebrow')].map((el) => el.textContent);

  it('shows another person only for an admin', async () => {
    await open({ person: JO });
    expect($('h2').textContent).toBe('Media: Jo');
    expect(text()).toContain('Finished in 2026: 0');
    card.remove();
    await open({ person: ALEX }, { state: userState() });
    expect($('h2').textContent).toBe('Media: Sam');
  });

  it('works with no person, no data and an error', async () => {
    const s = state();
    s.me = { person_id: null, is_admin: false };
    await open({}, { state: s });
    expect(text()).toContain('No person is linked to this user.');
    card.remove();
    await open({}, { state: { ...state(), items: [], loans: [] } });
    expect($('.hkm-tmdb')).toBeNull();
    expect(text()).toContain('0 items');
    card.remove();
    await open({}, { replies: { get_state: new Error('Not loaded') } });
    expect(text()).toBe('Not loaded');
  });
});

describe('the editor', () => {
  const edit = (config = {}) => {
    const editor = document.createElement(`${TAG}-editor`);
    document.body.append(editor);
    const seen = [];
    editor.addEventListener('config-changed', (ev) => {
      seen.push(ev.detail.config);
      editor.setConfig(ev.detail.config);
    });
    editor.hass = fakeHass().hass;
    editor.setConfig({ type: 'x', ...config });
    return { editor, seen, field: (key) => editor.querySelector(`[data-key="${key}"]`) };
  };
  const set = (el, value) => {
    if (typeof value === 'boolean') el.checked = value;
    else el.value = value;
    el.dispatchEvent(new Event('change'));
  };

  it('writes only what is not a default', () => {
    const { editor, seen, field } = edit({ title: 'A', goal: false });
    expect([...field('person').options].map((o) => o.textContent)).toEqual(['Current user', 'Alex', 'Jo', 'Sam']);
    expect([field('title').value, field('goal').checked, field('want').checked]).toEqual(['A', false, true]);
    set(field('title'), '');
    set(field('person'), SAM);
    set(field('goal'), true);
    set(field('want'), false);
    expect(seen).toEqual([{ type: 'x', goal: false }, { type: 'x', goal: false, person: SAM }, { type: 'x', person: SAM }, { type: 'x', person: SAM, want: false }]);
    editor.remove();
  });

  it('keeps the focus when the dashboard gives the change back', () => {
    const { editor, field } = edit();
    field('person').focus();
    set(field('title'), 'B');
    expect(document.activeElement).toBe(field('person'));
    editor.remove();
  });
});
