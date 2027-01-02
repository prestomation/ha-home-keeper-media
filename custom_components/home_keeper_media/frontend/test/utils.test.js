import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as u from '../src/utils.ts';
import { ALEX, JO, SAM, state, userState } from './fixture.js';

const lib = () => u.normalizeState(state());
const ids = (rows) => rows.map((row) => row.id);
const { choices } = state();
const filters = (query = {}) => u.readFilters(query, choices);
const list = (query, who = ALEX) => ids(u.filterItems(lib().items, filters(query), who, choices).items);

describe('text', () => {
  it('escapes each character of markup', () => {
    expect(u.escapeHTML(`<a href="x" id='y'>&&</a>`)).toBe('&lt;a href=&quot;x&quot; id=&#39;y&#39;&gt;&amp;&amp;&lt;/a&gt;');
    expect(u.escapeHTML('<<>>""\'\'')).toBe('&lt;&lt;&gt;&gt;&quot;&quot;&#39;&#39;');
    expect([u.escapeHTML(null), u.escapeHTML(undefined), u.escapeHTML(0)]).toEqual(['', '', '0']);
  });
  it('folds case and accents', () => {
    expect(u.fold('Élan ÅB')).toBe('elan ab');
    expect([u.fold(null), u.fold(1984)]).toEqual(['', '1984']);
  });
  it('makes an initial', () => {
    expect([u.initials(' alex'), u.initials('😀x'), u.initials('  ')]).toEqual(['A', '😀', '?']);
  });
});

describe('kinds', () => {
  it('has the formats of each kind, and all formats 1 time', () => {
    expect(u.kindsOf(choices)).toEqual(['movie', 'other']);
    expect(u.formatsOf(choices)).toEqual(['dvd', 'bluray', '4k_bluray', 'digital', 'other']);
    expect(u.formatsFor(choices, 'other')).toEqual(['other', 'digital']);
  });
  it('keeps a format that the kind does not have', () => {
    expect(u.formatsFor(choices, 'other', 'dvd')).toEqual(['other', 'digital', 'dvd']);
    expect(u.formatsFor(choices, 'movie', 'dvd')).toEqual(choices.kinds.movie);
  });
  it('gives each used label 1 time, sorted', () => {
    const labels = ['Vinyl', 'Board game', '', 'Vinyl'].map((label) => ({ other: { label } }));
    expect(u.usedLabels([...labels, {}])).toEqual(['Board game', 'Vinyl']);
  });
});

describe('state', () => {
  it('makes flat lists in the order of the places', () => {
    const l = lib();
    expect([ids(l.rooms), ids(l.bookcases), ids(l.shelves)]).toEqual([['r-living', 'r-attic'], ['b-wall'], ['s-top', 's-low', 's-none']]);
    expect(l.rooms[0]).toEqual({ id: 'r-living', name: 'Living room', area_id: 'living_room' });
    expect(l.bookcases[0]).toEqual({ id: 'b-wall', room_id: 'r-living', name: 'Wall case', note: 'Oak' });
    expect(ids(l.copies)).toEqual(['c-harbor', 'c-orbit', 'c-orbit-d', 'c-game']);
    expect([l.places, l.lookupReady, l.me.person_id]).toEqual(['own', true, ALEX]);
    expect([l.items.length, l.loans.length]).toEqual([5, 3]);
  });
  it('has no lookup without the field', () => {
    const raw = state();
    delete raw.lookup;
    expect(u.normalizeState(raw).lookupReady).toBe(false);
  });
  it('sorts the people by name, then by id, and gives colors in turn', () => {
    const people = u.normalizePeople(state().people);
    expect(people.map((p) => p.name)).toEqual(['Alex', 'Jo', 'Sam']);
    expect(people[1]).toEqual({ id: JO, name: 'Jo', share_status: false, yearly_goal: null, wishlist_todo: null, done: 0, color: u.PERSON_COLORS[1] });
    expect([people[0].yearly_goal, people[0].done, people[2].wishlist_todo]).toEqual([10, 1, 'todo.shop']);
    const many = u.normalizePeople(Array.from({ length: 9 }, (_, i) => ({ person_id: `${9 - i}`, name: 'A' })));
    expect([many[0].id, many[8].color]).toEqual(['1', u.PERSON_COLORS[0]]);
  });
  it('indexes the records', () => {
    const l = lib();
    const idx = u.buildIndex(l);
    expect(['room', 'bookcase', 'shelf', 'item', 'copy', 'loan', 'person'].map((key) => idx[key].size)).toEqual([2, 1, 3, 5, 4, 3, 3]);
    expect(ids(idx.copiesByShelf.get('s-top'))).toEqual(['c-harbor', 'c-orbit']);
    expect(ids(idx.copiesByShelf.get(''))).toEqual(['c-game']);
    expect([...idx.openLoans.keys()]).toEqual(['i-harbor', 'i-borrowed']);
  });
  it('names a place', () => {
    const idx = u.buildIndex(lib());
    expect(u.locationLabel(idx, 's-top')).toBe('Living room › Wall case › Top');
    expect(u.shortLocation(idx, 's-top')).toBe('Living room · Top');
    expect([u.locationLabel(idx, null), u.shortLocation(idx, undefined), u.locationLabel(idx, 'gone')]).toEqual(['', '', '']);
    expect(u.shelfPath(idx, 's-low').bookcase.id).toBe('b-wall');
  });
  it('finds the items and the shelves of a place', () => {
    const l = lib();
    const idx = u.buildIndex(l);
    expect(ids(u.itemsOn(idx, ['s-top', 's-low']))).toEqual(['i-harbor', 'i-orbit']);
    l.copies.push({ ...l.copies[0], id: 'c-2', shelf_id: 's-low' });
    expect(ids(u.itemsOn(u.buildIndex(l), ['s-top', 's-low']))).toEqual(['i-harbor', 'i-orbit']);
    expect(u.shelvesOfRoom(l, 'r-living')).toEqual(['s-top', 's-low', 's-none']);
    expect(u.shelvesOfRoom(l, 'r-attic')).toEqual([]);
  });
});

describe('addresses', () => {
  const read = (path) => {
    const { view, id, query } = u.parseRoute(path);
    return [view, id, query];
  };
  it('reads each view', () => {
    expect(read('')).toEqual(['items', null, {}]);
    expect(read('/')).toEqual(['items', null, {}]);
    expect(read('/items')).toEqual(['items', null, {}]);
    expect(read('/items/i-1')).toEqual(['item', 'i-1', {}]);
    expect(read('/shelves/r%2F1')).toEqual(['shelves', 'r/1', {}]);
    for (const view of ['shelves', 'loans', 'wishlist', 'import', 'settings']) expect(read(`/${view}`)).toEqual([view, null, {}]);
  });
  it('gives the list for an unknown path, and no id to a view with no id', () => {
    for (const path of ['/nope', '/item', '/toString', '/scan']) expect(read(path)).toEqual(['items', null, {}]);
    expect(read('/loans/x')).toEqual(['loans', null, {}]);
  });
  it('reads the parameters of the view and drops the others', () => {
    expect(read('/items;shelf=s-top;status=done')).toEqual(['items', null, { shelf: 's-top', status: 'done' }]);
    expect(read('/items;q=a%3Bb%3Dc;tab=in;sort=title;kind=;=x;odd')).toEqual(['items', null, { q: 'a;b=c' }]);
    expect(read('/loans;tab=in;q=x')).toEqual(['loans', null, { tab: 'in' }]);
    expect(read('/items;q=100%')).toEqual(['items', null, { q: '100%' }]);
  });
  it('writes a path that it reads back', () => {
    for (const path of ['/items', '/items/i%2F1', '/shelves', '/shelves/r', '/loans;tab=returned', '/items;q=a%3Bb;kind=movie;shelf=none;view=rows']) {
      expect(u.buildPath(u.parseRoute(path))).toBe(path);
    }
    expect(u.buildPath({ view: 'items', query: { view: 'rows', q: 'x', tab: 'in' } })).toBe('/items;q=x;view=rows');
  });
  it('sets and clears a parameter', () => {
    const query = { q: 'x' };
    expect(u.withQuery(query, 'kind', 'other')).toEqual({ q: 'x', kind: 'other' });
    expect(u.buildPath({ view: 'items', query: u.withQuery(query, 'q', '') })).toBe('/items');
    expect(query).toEqual({ q: 'x' });
  });
});

describe('filters', () => {
  it('reads known values and drops unknown ones', () => {
    const none = { q: '', kind: 'all', status: 'all', format: '', shelf: '', owned: 'all', sort: 'title', view: 'grid' };
    expect(filters()).toEqual(none);
    expect(filters({ kind: 'x', status: 'x', format: 'x', owned: 'x', sort: 'x', view: 'x' })).toEqual(none);
    const all = { q: 'a', kind: 'other', status: 'none', format: 'digital', shelf: 's', owned: 'no', sort: 'rating', view: 'rows' };
    expect(filters(all)).toEqual(all);
    expect(u.statusFilters(choices)).toEqual(['all', 'want', 'started', 'done', 'dropped', 'none']);
  });
  it('knows if a filter is on', () => {
    expect([{}, { sort: 'year' }, { view: 'rows' }].map((q) => u.hasFilters(filters(q)))).toEqual([false, false, false]);
    for (const q of [{ q: 'a' }, { format: 'dvd' }, { shelf: 's' }, { kind: 'movie' }, { status: 'done' }, { owned: 'yes' }]) expect(u.hasFilters(filters(q)), JSON.stringify(q)).toBe(true);
  });
  it('filters by kind, format, shelf and ownership', () => {
    expect(list({})).toEqual(['i-harbor', 'i-orbit', 'i-game', 'i-wish', 'i-borrowed']);
    expect(list({ kind: 'other' })).toEqual(['i-game']);
    expect(list({ format: 'digital' })).toEqual(['i-orbit']);
    expect(list({ shelf: 's-top' })).toEqual(['i-harbor', 'i-orbit']);
    expect(list({ shelf: 's-top', format: 'dvd' })).toEqual(['i-orbit']);
    // The digital copy of this item is not "no shelf".
    expect(list({ shelf: 'none' })).toEqual(['i-game']);
    expect(list({ shelf: 's-top', format: 'digital' })).toEqual([]);
    expect(list({ owned: 'yes' })).toEqual(['i-harbor', 'i-orbit', 'i-game']);
    expect(list({ owned: 'no' })).toEqual(['i-wish', 'i-borrowed']);
  });
  it('filters by the status of the person, and counts each status', () => {
    expect(list({ status: 'done' })).toEqual(['i-harbor']);
    expect(list({ status: 'none' })).toEqual(['i-borrowed']);
    expect(list({ status: 'done' }, JO)).toEqual(['i-game']);
    const { counts } = u.filterItems(lib().items, filters({ kind: 'movie', status: 'done' }), ALEX, choices);
    expect(counts).toEqual({ all: 4, want: 1, started: 1, done: 1, dropped: 0, none: 1 });
  });
  it('counts an item with only a rating as "no status"', () => {
    const [item] = state().items;
    item.statuses[ALEX].status = null;
    expect(u.filterItems([item], filters({ status: 'none' }), ALEX, choices).items).toHaveLength(1);
  });
  it('searches each text, word by word', () => {
    const [harbor, , game] = state().items;
    const hits = ['glass HARBOR', 'glaserne', '1999', '4006381333931', 'subtitles', 'cried', 'voss', 'tarn', 'drama', 'classic', 'mira 1999', '', '  '];
    for (const q of hits) expect(u.matchesSearch(harbor, q.trim(), ALEX), q).toBe(true);
    for (const q of ['glass comet', 'lighthouse']) expect(u.matchesSearch(harbor, q, ALEX), q).toBe(false);
    expect([u.matchesSearch(harbor, 'cried', SAM), u.matchesSearch(harbor, 'cried', null)]).toEqual([false, false]);
    expect([u.matchesSearch(game, 'board nell', null), u.matchesSearch({ ...game, other: undefined, movie: undefined }, 'board', null)]).toEqual([true, false]);
    // A word does not go over the end of a text.
    expect(u.matchesSearch(harbor, 'dramaclassic', ALEX)).toBe(false);
  });
  it('sorts, and keeps the order of the backend for 2 equal items', () => {
    expect(list({ sort: 'year' })).toEqual(['i-wish', 'i-game', 'i-orbit', 'i-harbor', 'i-borrowed']);
    expect(list({ sort: 'added' })).toEqual(['i-game', 'i-harbor', 'i-orbit', 'i-wish', 'i-borrowed']);
    expect(list({ sort: 'rating' })).toEqual(['i-harbor', 'i-orbit', 'i-game', 'i-wish', 'i-borrowed']);
    const rows = [{ title: 'b', year: null }, { title: 'Á', year: null }, { title: 'c', year: 1 }];
    expect(u.sortItems(rows, 'year', null).map((r) => r.title)).toEqual(['c', 'b', 'Á']);
    expect(rows[0].title).toBe('b');
  });
  it('finds 1 item by its title', () => {
    const { items } = state();
    const ids = (rows, text) => u.itemsByTitle(rows, text).map((item) => item.id);
    expect(ids(items, ' orbit of elan ')).toEqual(['i-orbit']);
    expect([ids(items, 'orbit'), ids([...items, { id: 'x', title: '' }], ' ')]).toEqual([[], []]);
    expect(ids([...items, { ...items[0], id: 'b', title: ' the glass harbor ' }], 'The Glass Harbor')).toEqual(['i-harbor', 'b']);
  });
  it('gives no row without a person', () => {
    const [harbor] = state().items;
    expect([u.rowOf(harbor, null), u.rowOf(harbor, 'x'), u.rowOf(harbor, ALEX).rating]).toEqual([null, null, 4]);
  });
});

describe('drawing', () => {
  it('has the hash of FNV-1a', () => {
    expect([u.hash(''), u.hash('a'), u.hash('foobar')]).toEqual([0x811c9dc5, 0xe40c292c, 0xbf9cf968]);
  });
  it('gives stable colors and sizes', () => {
    const [bg, ink] = u.POSTER_COLORS[u.hash('a') % 12];
    expect(u.posterColors('a')).toEqual({ bg, ink });
    expect([u.spineSize(''), u.spineSize('a')]).toEqual([{ w: 10 + (0x811c9dc5 % 7), h: 60 + (0x811c9d % 17) }, { w: 10 + (0xe40c292c % 7), h: 60 + (0xe40c29 % 17) }]);
  });
  it('picks by chance', () => {
    expect([0, 0.34, 0.99].map((n) => u.pickRandom(['a', 'b', 'c'], n))).toEqual(['a', 'b', 'c']);
    expect(u.pickRandom([], 0.5)).toBeNull();
  });
});

describe('dates and numbers', () => {
  it('writes the local date', () => {
    expect(u.todayISO(new Date(2026, 0, 5, 23))).toBe('2026-01-05');
    expect(u.todayISO(new Date(2026, 10, 15))).toBe('2026-11-15');
  });
  it('counts days', () => {
    expect([u.daysBetween('2026-02-28', '2026-03-01'), u.daysBetween('2026-03-01T23:00:00Z', '2026-02-28T01:00:00Z')]).toEqual([1, -1]);
  });
  it('rates a due date', () => {
    expect([null, -2, -1, 0, 1, 3, 4].map(u.dueKind)).toEqual(['none', 'overdue', 'overdue', 'today', 'soon', 'soon', 'later']);
  });
  it('reads a number', () => {
    expect(['', '  ', null, undefined].map(u.readNumber)).toEqual([null, null, null, null]);
    expect(['7,5', ' 12 ', '0', 3, '-2', '.5', '7.', '0,125', '1234,5', '1234.567', '12.3456'].map(u.readNumber)).toEqual([7.5, 12, 0, 3, -2, 0.5, 7, 0.125, 1234.5, 1234.567, 12.3456]);
    // The stored value must not go away because of one of these.
    const unclear = ['x', '1,234.50', '1.234,50', '$15', '12 EUR', '1,234', '1.234', '-12.345', '1/0', '1e5', '0x10', 'Infinity', '-', ',', '1 234', '9'.repeat(400)];
    expect(unclear.map(u.readNumber)).toEqual(unclear.map(() => undefined));
  });
  it('reads a list', () => {
    expect(u.splitList(' a b, c;d\n,, ')).toEqual(['a b', 'c', 'd']);
  });
  it('names the changed fields', () => {
    expect(u.changedNames({ a: 1, b: 2, old: 1 }, { a: 1, b: 3, c: 4 })).toEqual(['b', 'c']);
  });
});

describe('loans', () => {
  it('reads the tab', () => {
    expect([{}, { tab: 'in' }, { tab: 'x' }].map(u.readLoanTab)).toEqual(['out', 'in', 'out']);
  });
  it('splits and sorts the loans', () => {
    const row = (id, direction, started, due, returned = null) => ({ id, direction, started, due, returned });
    const loans = [row('a', 'out', '2026-01-02', null), row('b', 'out', '2026-01-01', null), row('c', 'out', '2026-01-03', '2026-06-01'), row('d', 'in', '2026-01-01', null), row('e', 'in', '2026-01-01', null, '2026-02-01'), row('f', 'out', '2026-01-01', null, '2026-03-01')];
    expect([ids(u.loansFor(loans, 'out')), ids(u.loansFor(loans, 'in')), ids(u.loansFor(loans, 'returned'))]).toEqual([['c', 'b', 'a'], ['d'], ['f', 'e']]);
  });
});

describe('card model', () => {
  it('has the rows of the person and the activity of the others', () => {
    const model = u.cardModel(lib(), ALEX);
    expect([ids(model.started), ids(model.want)]).toEqual([['i-orbit'], ['i-wish', 'i-game']]);
    // Jo does not share, and a wish is not an activity.
    expect(model.household.map((a) => [a.person.name, a.item.id, a.row.status])).toEqual([['Sam', 'i-harbor', 'started']]);
  });
  it('sorts the newest first and limits the activity', () => {
    const model = u.cardModel(lib(), JO);
    expect(model.household.map((a) => a.item.id + a.person.name)).toEqual(['i-harborAlex', 'i-harborSam', 'i-orbitAlex']);
    expect(u.cardModel(lib(), JO, 1).household).toHaveLength(1);
    const two = lib();
    two.items[0].statuses[ALEX] = { ...two.items[1].statuses[ALEX], updated_at: '2026-05-09T00:00:00+00:00' };
    expect(ids(u.cardModel(two, ALEX).started)).toEqual(['i-harbor', 'i-orbit']);
  });
  it('skips a row with no status or person', () => {
    const l = lib();
    l.items[0].statuses[SAM].status = null;
    l.items[1].statuses.gone = { ...l.items[0].statuses[SAM], status: 'done' };
    const model = u.cardModel(l, ALEX);
    expect(model.household).toEqual([]);
  });
  it('works for a user who sees less', () => {
    const model = u.cardModel(u.normalizeState(userState()), SAM);
    expect(ids(model.started)).toEqual(['i-harbor']);
  });
});

describe('debounce', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());
  it('calls 1 time after the last call, and not after a cancel', () => {
    const fn = vi.fn();
    const call = u.debounce(fn, 100);
    call('a');
    vi.advanceTimersByTime(99);
    call('b');
    vi.advanceTimersByTime(99);
    expect(fn).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(fn.mock.calls).toEqual([['b']]);
    call('c');
    call.cancel();
    vi.advanceTimersByTime(500);
    expect(fn).toHaveBeenCalledTimes(1);
  });
});

describe('PosterUrls', () => {
  const sign = () => vi.fn(async (path) => `${path}#signed`);
  it('signs a path 1 time and keeps the address', async () => {
    const urls = new u.PosterUrls();
    const s = sign();
    expect(urls.get('/a', 0)).toBeUndefined();
    expect(await urls.ensure(['/a', '/a', '/b'], s, 1000)).toBe(true);
    expect(s.mock.calls.map((c) => c[0])).toEqual(['/a', '/b']);
    expect(urls.get('/a', 1000)).toBe('/a#signed');
    expect(await urls.ensure(['/a'], s, 1000)).toBe(false);
    expect(s).toHaveBeenCalledTimes(2);
  });
  it('signs again before the address ends', async () => {
    const urls = new u.PosterUrls();
    const s = sign();
    await urls.ensure(['/a'], s, 0);
    expect(await urls.ensure(['/a'], s, u.RESIGN_MS - 1)).toBe(false);
    expect(await urls.ensure(['/a'], s, u.RESIGN_MS)).toBe(true);
    const end = u.RESIGN_MS + (u.SIGN_SECONDS - 60) * 1000;
    expect([urls.get('/a', end - 1), urls.get('/a', end)]).toEqual(['/a#signed', undefined]);
  });
  it('says when the first address needs a new sign', async () => {
    const urls = new u.PosterUrls();
    expect(urls.wait([], 0)).toBeNull();
    // No address came. The next try is not at once.
    expect(urls.wait(['/a'], 0)).toBe(u.SIGN_RETRY_MS);
    await urls.ensure(['/a'], sign(), 1000);
    await urls.ensure(['/b'], sign(), 5000);
    expect(urls.wait(['/b'], 6000)).toBe(u.RESIGN_MS - 1000);
    expect(urls.wait(['/b', '/a'], 6000)).toBe(u.RESIGN_MS - 5000);
    expect(urls.wait(['/a'], 1000 + u.RESIGN_MS)).toBe(u.SIGN_RETRY_MS);
    // The wait ends before the address does.
    expect(urls.get('/a', 1000 + u.RESIGN_MS + u.SIGN_RETRY_MS)).toBe('/a#signed');
  });
  it('shares a sign that runs, and keeps the old address after an error', async () => {
    const urls = new u.PosterUrls();
    let done;
    const slow = vi.fn(() => new Promise((ok) => (done = ok)));
    const both = [urls.ensure(['/a'], slow, 0), urls.ensure(['/a'], slow, 0)];
    done('one');
    expect(await Promise.all(both)).toEqual([true, true]);
    expect(slow).toHaveBeenCalledTimes(1);
    expect(await urls.ensure(['/a'], () => Promise.reject(new Error('no')), u.RESIGN_MS)).toBe(false);
    expect(urls.get('/a', u.RESIGN_MS)).toBe('one');
    expect(await urls.ensure(['/a'], sign(), u.RESIGN_MS)).toBe(true);
  });
});
