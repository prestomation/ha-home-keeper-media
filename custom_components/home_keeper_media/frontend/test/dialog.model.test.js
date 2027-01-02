import * as fc from 'fast-check';
import { runs } from './fast-check-setup.js';
import { describe, expect, it } from 'vitest';
import * as d from '../src/dialog.ts';
import { buildIndex, normalizeState } from '../src/utils.ts';
import { state } from './fixture.js';

const result = (id) => ({ ref: { source: 'tmdb', id }, title: id, year: null, overview: '', poster: null });
const IDS = ['1', '2', '3'];
const word = fc.constantFrom('', 'a', 'b');

// 1 dialog slot as in the tab. Searches and commands answer late and in each order. The model
// keeps only what the user did, and says which reply counts.

const COMMANDS = [
  fc.constant({
    check: () => true,
    run(m, r) {
      m.id += 1;
      Object.assign(m, { open: true, title: 'x', query: '', search: 0, results: null, picked: null, busy: false });
      r.state = d.started(d.openDialog(m.id, { kind: 'item', id: null }), { title: 'x', query: '' });
      expect(d.isDirty(r.state)).toBe(false);
    },
    toString: () => 'open',
  }),
  fc.constant({
    check: (m) => m.open,
    run(m, r) {
      m.open = false;
      r.state = null;
    },
    toString: () => 'close',
  }),
  fc.tuple(word, word).map(([title, query]) => ({
    check: (m) => m.open,
    run(m, r) {
      Object.assign(m, { title, query });
      r.state = d.typed(r.state, { title, query });
    },
    toString: () => `type ${title}/${query}`,
  })),
  fc.constant({
    check: (m) => m.open,
    run(m, r) {
      m.search += 1;
      m.results = null;
      r.state = d.startSearch(r.state);
      expect(r.state.searching).toBe(true);
      m.waiting.push({ id: m.id, search: r.state.search });
    },
    toString: () => 'search',
  }),
  fc.tuple(fc.nat(5), fc.option(fc.subarray(IDS))).map(([at, found]) => ({
    check: (m) => m.waiting.length > 0,
    run(m, r) {
      const [{ id, search }] = m.waiting.splice(at % m.waiting.length, 1);
      const before = r.state;
      const reply = found ? { results: found.map(result) } : { error: 'no' };
      r.state = d.searchReply(r.state, id, search, reply);
      if (!m.open || id !== m.id || search !== m.search) {
        expect(r.state).toBe(before);
        return;
      }
      if (found) m.results = found;
      expect([r.state.searching, r.state.error]).toEqual([false, found ? before.error : 'no']);
    },
    toString: () => `reply ${at} ${found}`,
  })),
  fc.constantFrom(...IDS).map((id) => ({
    check: (m) => m.open,
    run(m, r) {
      if (m.results?.includes(id)) m.picked = id;
      r.state = d.pick(r.state, `tmdb:${id}`);
    },
    toString: () => `pick ${id}`,
  })),
  fc.constant({
    check: (m) => m.open,
    run(m, r) {
      m.picked = null;
      r.state = d.pick(r.state, null);
    },
    toString: () => 'pick none',
  }),
  fc.constant({
    check: (m) => m.open && !m.busy,
    run(m, r) {
      m.busy = true;
      r.state = d.startSend(r.state);
      m.sending.push(m.id);
    },
    toString: () => 'send',
  }),
  fc.nat(5).map((at) => ({
    check: (m) => m.sending.length > 0,
    run(m, r) {
      const [id] = m.sending.splice(at % m.sending.length, 1);
      const before = r.state;
      r.state = d.sendFailed(r.state, id, { error: 'bad' });
      if (!m.open || id !== m.id) expect(r.state).toBe(before);
      else {
        m.busy = false;
        expect(r.state.error).toBe('bad');
      }
    },
    toString: () => `send fails ${at}`,
  })),
];

describe('a dialog', () => {
  it('keeps the text of the user, and drops each reply that is too late', async () => {
    await fc.assert(
      fc.property(fc.commands(COMMANDS, { maxCommands: 50, size: 'max' }), (commands) => {
        const model = { id: 0, open: false, waiting: [], sending: [] };
        const real = { state: null };
        fc.modelRun(() => ({ model, real }), commands);
        if (!model.open) {
          expect(real.state).toBeNull();
          return;
        }
        const s = real.state;
        expect(s.values).toEqual({ title: model.title, query: model.query });
        expect(s.results?.map((row) => row.ref.id) ?? null).toEqual(model.results);
        expect([s.picked?.ref.id ?? null, s.busy]).toEqual([model.picked, model.busy]);
        // The text of a search is no data of the library.
        expect(d.isDirty(s)).toBe(model.title !== 'x' || model.picked !== null);
      }),
      { numRuns: runs(300) },
    );
  });

  it('drops the reply of a dialog that is closed, also if the new one has a search', () => {
    const second = d.startSearch(d.openDialog(2, { kind: 'item', id: null }));
    expect(d.searchReply(second, 1, 1, { results: [] })).toBe(second);
    expect(d.searchReply(null, 1, 1, { results: [] })).toBeNull();
    expect(d.searchReply(second, 2, 1, { results: [] }).results).toEqual([]);
  });

  it('is not changed by a field that comes empty, and is changed by its text', () => {
    const open = d.started(d.openDialog(1, { kind: 'item', id: null }), { kind: 'movie' });
    expect(d.isDirty(d.typed(open, { label: '' }))).toBe(false);
    expect(d.isDirty(d.typed(open, { label: 'Vinyl' }))).toBe(true);
    expect(d.isDirty(d.typed(open, { query_year: '1999' }))).toBe(false);
  });
});

describe('a record that is gone', () => {
  const lib = normalizeState(state());
  const DIALOGS = [
    [{ kind: 'item', id: 'i-harbor' }, ['item', 'i-harbor']],
    [{ kind: 'link', id: 'i-harbor' }, ['item', 'i-harbor']],
    [{ kind: 'wish', id: 'i-harbor' }, ['item', 'i-harbor']],
    [{ kind: 'copy', itemId: 'i-harbor', id: null }, ['item', 'i-harbor']],
    [{ kind: 'copy', itemId: 'i-harbor', id: 'c-harbor' }, ['item', 'i-harbor'], ['copy', 'c-harbor']],
    [{ kind: 'move', id: 'c-harbor' }, ['copy', 'c-harbor']],
    [{ kind: 'lend', copyId: 'c-harbor' }, ['copy', 'c-harbor']],
    [{ kind: 'loan', id: 'l-out' }, ['loan', 'l-out']],
    [{ kind: 'room', id: 'r-attic' }, ['room', 'r-attic']],
    [{ kind: 'bookcase', roomId: 'r-living', id: null }, ['room', 'r-living']],
    [{ kind: 'bookcase', roomId: 'r-living', id: 'b-wall' }, ['room', 'r-living'], ['bookcase', 'b-wall']],
    [{ kind: 'shelf', bookcaseId: 'b-wall', id: null }, ['bookcase', 'b-wall']],
    [{ kind: 'shelf', bookcaseId: 'b-wall', id: 's-top' }, ['bookcase', 'b-wall'], ['shelf', 's-top']],
    [{ kind: 'item', id: null }], [{ kind: 'wish', id: null }], [{ kind: 'room', id: null }], [{ kind: 'lend', copyId: null }],
    [{ kind: 'borrow' }], [{ kind: 'set-shelf' }],
  ];

  it.each(DIALOGS)('closes %o only without its own records', (dialog, ...needs) => {
    expect(d.isGone(dialog, buildIndex(lib))).toBe(false);
    for (const name of ['item', 'copy', 'loan', 'room', 'bookcase', 'shelf']) {
      for (const id of buildIndex(lib)[name].keys()) {
        const idx = buildIndex(lib);
        idx[name].delete(id);
        expect(d.isGone(dialog, idx), `${name} ${id}`).toBe(needs.some(([n, i]) => n === name && i === id));
      }
    }
  });
});
