import * as fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import * as d from '../src/dialog.ts';
import { copyFields, isNewTitle, itemFields, loanFields, sendForm } from '../src/forms.ts';
import { normalizeState } from '../src/utils.ts';
import { ALEX, state } from './fixture.js';

const lib = normalizeState(state());
const shelfName = (n) => `Shelf ${n}`;
const form = (dialog, initial, values = initial) => ({ ...d.started(d.openDialog(1, dialog), initial), values });

/** Send a form to a backend that knows only how to remember, and get the calls. */
async function sent(dialog, initial, values) {
  const calls = [];
  const call = async (command, fields) => {
    calls.push([command, fields]);
    return { item: { id: 'new' }, room: { id: 'new' }, bookcase: { id: 'new' } };
  };
  return [await sendForm(form(dialog, initial, values), lib, call, shelfName), calls];
}

describe('a form with an error', () => {
  // Each command can fail, and the user tries again, also with other values.
  const attempts = fc.array(
    fc.record({ failAt: fc.nat(6), shelves: fc.nat(4), name: fc.constantFrom('A', 'B') }),
    { minLength: 1, maxLength: 6 },
  );

  it('adds 1 bookcase and the shelves that are missing', async () => {
    await fc.assert(
      fc.asyncProperty(attempts, async (tries) => {
        const cases = [];
        const shelves = [];
        let left = 0;
        const call = async (command, fields) => {
          if (left === 0) throw new Error('no');
          left -= 1;
          if (command === 'add_bookcase') cases.push({ id: `b${cases.length}`, ...fields });
          else if (command === 'update_bookcase') Object.assign(cases.find((row) => row.id === fields.bookcase_id), fields);
          else shelves.push(fields);
          return { bookcase: cases.at(-1) };
        };
        const first = form({ kind: 'bookcase', roomId: 'r-living', id: null }, {});
        const send = async (values, max) => {
          left = max;
          try {
            await sendForm({ ...first, values: { note: '', ...values, shelves: String(values.shelves) } }, lib, call, shelfName);
          } catch { /* The user tries again. */ }
        };
        for (const { failAt, ...values } of tries) await send(values, failAt);
        await send({ name: 'End', shelves: 4 }, 99);
        expect(cases.map((row) => row.name)).toEqual(['End']);
        expect(shelves.map((row) => row.name)).toEqual(['Shelf 1', 'Shelf 2', 'Shelf 3', 'Shelf 4']);
        expect(new Set(shelves.map((row) => row.bookcase_id)).size).toBe(1);
      }),
    );
  });

  it('adds each new title 1 time, and links the title that the user sees', async () => {
    const title = fc.constantFrom('Dusk', 'Dawn', 'The Glass Harbor');
    const tries = fc.array(fc.record({ title, fails: fc.boolean() }), { minLength: 1, maxLength: 8 });
    await fc.assert(
      fc.asyncProperty(tries, fc.constantFrom('borrow', 'wish'), async (list, kind) => {
        const items = new Map();
        const base = form(kind === 'wish' ? { kind, id: null } : { kind }, {});
        for (const { title: name, fails } of list) {
          let linked = null;
          const call = async (command, fields) => {
            if (command === 'add_item') {
              items.set(`n${items.size}`, fields.title);
              return { item: { id: `n${items.size - 1}` } };
            }
            if (fails) throw new Error('no');
            linked = fields.item_id;
            return {};
          };
          const run = sendForm({ ...base, values: { title: name, kind: 'movie', person_id: ALEX } }, lib, call, shelfName);
          await run.catch(() => undefined);
          if (!fails) expect(linked === 'i-harbor' ? 'The Glass Harbor' : items.get(linked)).toBe(name);
        }
        expect(new Set(items.values()).size).toBe(items.size);
        expect([...items.values()]).not.toContain('The Glass Harbor');
      }),
    );
  });
});

describe('the commands of a form', () => {
  const edit = { title: 'A', kind: 'movie', year: '', directors: 'X', note: '' };

  it('sends only the changed fields of an edit, and nothing with no change', async () => {
    const names = Object.keys(edit);
    await fc.assert(
      fc.asyncProperty(fc.subarray(names), async (changed) => {
        const values = Object.fromEntries(names.map((name) => [name, changed.includes(name) ? '12' : edit[name]]));
        const [path, calls] = await sent({ kind: 'item', id: 'i-harbor' }, edit, values);
        expect(path).toBe('');
        expect(calls).toHaveLength(changed.length ? 1 : 0);
        if (!calls.length) return;
        const { item_id, movie = {}, ...rest } = calls[0][1];
        expect(item_id).toBe('i-harbor');
        expect(Object.keys({ ...rest, ...movie }).sort()).toEqual([...changed].sort());
      }),
    );
  });

  it('adds an item by hand or from the lookup, with or without a copy', async () => {
    const values = { kind: 'movie', title: ' Dusk ', makers: 'A, B', year: '1999', barcode: '', own: true, format: 'dvd', shelf_id: 's-top' };
    const d1 = { kind: 'item', id: null };
    expect(await sent(d1, {}, values)).toEqual(['/items/new', [['add_item', { kind: 'movie', title: 'Dusk', year: 1999, barcode: '', movie: { directors: ['A', 'B'] }, copy: { format: 'dvd', shelf_id: 's-top' } }]]]);
    expect((await sent(d1, {}, { ...values, format: 'digital' }))[1][0][1].copy).toEqual({ format: 'digital', shelf_id: null });
    expect((await sent(d1, {}, { ...values, shelf_id: '' }))[1][0][1].copy).toEqual({ format: 'dvd', shelf_id: null });
    expect((await sent(d1, {}, { kind: 'other', label: 'Game', title: 'T', makers: 'N', year: '', barcode: '', own: false }))[1]).toEqual([['add_item', { kind: 'other', title: 'T', year: null, barcode: '', creators: ['N'], other: { label: 'Game' } }]]);
    const picked = { ref: { source: 'tmdb', id: '5' } };
    const calls = [];
    const call = async (...args) => { calls.push(args); return { item: { id: 'x' } }; };
    await sendForm({ ...form(d1, {}, { kind: 'movie', own: false }), picked }, lib, call, shelfName);
    await sendForm({ ...form({ kind: 'link', id: 'i-wish' }, {}), picked }, lib, call, shelfName);
    await sendForm(form({ kind: 'link', id: 'i-wish' }, {}), lib, call, shelfName);
    expect(calls).toEqual([['add_item', { kind: 'movie', ref: picked.ref }], ['refresh_item', { item_id: 'i-wish', ref: picked.ref }]]);
  });

  it('adds a new title of each kind with its label', async () => {
    const values = { title: 'Dusk', kind: 'other', label: 'Vinyl', person_id: ALEX };
    expect((await sent({ kind: 'borrow' }, values))[1][0]).toEqual(['add_item', { title: 'Dusk', kind: 'other', other: { label: 'Vinyl' } }]);
    expect((await sent({ kind: 'borrow' }, { ...values, kind: 'movie' }))[1][0]).toEqual(['add_item', { title: 'Dusk', kind: 'movie' }]);
  });

  it('adds, edits and moves a copy', async () => {
    const values = { format: 'dvd', shelf_id: '', edition: ' a ', condition: '', acquired: '', acquired_from: '', price: '7,5', value: '', note: '' };
    const fields = { format: 'dvd', shelf_id: null, edition: 'a', condition: null, acquired: null, acquired_from: '', price: 7.5, value: null, note: '' };
    expect((await sent({ kind: 'copy', itemId: 'i', id: null }, values))[1]).toEqual([['add_copy', { item_id: 'i', ...fields }]]);
    expect((await sent({ kind: 'copy', itemId: 'i', id: 'c' }, values, { ...values, note: 'x' }))[1]).toEqual([['update_copy', { copy_id: 'c', note: 'x' }]]);
    expect((await sent({ kind: 'copy', itemId: 'i', id: 'c' }, values, { ...values, format: 'digital' }))[1]).toEqual([['update_copy', { copy_id: 'c', format: 'digital', shelf_id: null }]]);
    expect((await sent({ kind: 'move', id: 'c' }, { shelf_id: 's' }))[1]).toEqual([['move_copy', { copy_id: 'c', shelf_id: 's' }]]);
    expect((await sent({ kind: 'move', id: 'c' }, { shelf_id: '' }))[1]).toEqual([['move_copy', { copy_id: 'c', shelf_id: null }]]);
    expect((await sent({ kind: 'set-shelf' }, { shelf_id: 's', 'copy:a': true, 'copy:b': false, 'copy:c': true }))[1]).toEqual([['move_copy', { copy_id: 'a', shelf_id: 's' }], ['move_copy', { copy_id: 'c', shelf_id: 's' }]]);
  });

  it('lends, borrows and edits a loan', async () => {
    const values = { copy_id: 'c', person_id: ALEX, title: 'Paper Comet', party: ' Kim ', started: '2026-05-06', due: '', note: '', format: '' };
    expect((await sent({ kind: 'lend', copyId: null }, values))[1]).toEqual([['lend_copy', { copy_id: 'c', party: 'Kim', started: '2026-05-06', due: null, note: '' }]]);
    expect((await sent({ kind: 'borrow' }, values))[1]).toEqual([['borrow_item', { item_id: 'i-wish', person_id: ALEX, party: 'Kim', started: '2026-05-06', due: null, note: '', format: null }]]);
    expect((await sent({ kind: 'loan', id: 'l' }, values, { ...values, due: '2026-06-01' }))[1]).toEqual([['update_loan', { loan_id: 'l', due: '2026-06-01' }]]);
    expect((await sent({ kind: 'loan', id: 'l' }, values))[1]).toEqual([]);
    expect((await sent({ kind: 'wish', id: 'i' }, { person_id: ALEX, buy: true }))[1]).toEqual([['add_to_wishlist', { item_id: 'i', person_id: ALEX, buy: true }]]);
  });

  it('adds and edits a place, and opens a new room', async () => {
    const values = { name: ' Den ', note: 'Oak', area_id: '', shelves: '' };
    expect(await sent({ kind: 'room', id: null }, values)).toEqual(['/shelves/new', [['add_room', { name: 'Den', area_id: null }]]]);
    expect(await sent({ kind: 'room', id: 'r' }, { ...values, area_id: 'a' })).toEqual(['', [['update_room', { room_id: 'r', name: 'Den', area_id: 'a' }]]]);
    expect((await sent({ kind: 'bookcase', roomId: 'r', id: 'b' }, values))[1]).toEqual([['update_bookcase', { bookcase_id: 'b', name: 'Den', note: 'Oak' }]]);
    expect((await sent({ kind: 'bookcase', roomId: 'r', id: null }, values))[1]).toEqual([['add_bookcase', { room_id: 'r', name: 'Den', note: 'Oak' }]]);
    expect((await sent({ kind: 'shelf', bookcaseId: 'b', id: null }, values))[1]).toEqual([['add_shelf', { bookcase_id: 'b', name: 'Den' }]]);
    expect((await sent({ kind: 'shelf', bookcaseId: 'b', id: 's' }, values))[1]).toEqual([['update_shelf', { shelf_id: 's', name: 'Den' }]]);
  });

  it('puts each field in its form', () => {
    expect(itemFields({ original_title: 'O', cast: 'a,b', runtime: '90', label: 'L', genres: '', creators: 'c' }, ['original_title', 'cast', 'runtime', 'label', 'genres', 'creators', 'tags'])).toEqual({
      movie: { original_title: 'O', cast: ['a', 'b'], runtime: 90 }, other: { label: 'L' }, genres: [], creators: ['c'], tags: [],
    });
    expect(copyFields({}, ['note'])).toEqual({ note: '' });
    expect(loanFields({}, ['returned', 'party'])).toEqual({ returned: null, party: '' });
    expect([isNewTitle(lib.items, ' '), isNewTitle(lib.items, 'paper comet'), isNewTitle(lib.items, 'Dusk')]).toEqual([false, false, true]);
  });
});
