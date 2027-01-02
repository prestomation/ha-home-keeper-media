import * as fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import * as d from '../src/dialog.ts';
import { copyFields, FieldError, itemFields, loanFields, matchTitle, NEW_ITEM, sendForm, titleKind } from '../src/forms.ts';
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
  return [await sendForm(form(dialog, initial, values), () => lib, call, shelfName), calls];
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
            await sendForm({ ...first, values: { note: '', ...values, shelves: String(values.shelves) } }, () => lib, call, shelfName);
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
          const run = sendForm({ ...base, values: { title: name, item_id: name === 'The Glass Harbor' ? 'i-harbor' : '', kind: 'movie', person_id: ALEX } }, () => lib, call, shelfName);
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
    await sendForm({ ...form(d1, {}, { kind: 'movie', own: false }), picked }, () => lib, call, shelfName);
    await sendForm({ ...form({ kind: 'link', id: 'i-wish' }, {}), picked }, () => lib, call, shelfName);
    await sendForm(form({ kind: 'link', id: 'i-wish' }, {}), () => lib, call, shelfName);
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
    expect((await sent({ kind: 'move', id: 'c' }, { shelf_id: '' }, { shelf_id: 's' }))[1]).toEqual([['move_copy', { copy_id: 'c', shelf_id: 's' }]]);
    expect((await sent({ kind: 'move', id: 'c' }, { shelf_id: 's' }))[1]).toEqual([]);
    expect((await sent({ kind: 'move', id: 'c' }, { shelf_id: 's' }, { shelf_id: '' }))[1]).toEqual([['move_copy', { copy_id: 'c', shelf_id: null }]]);
  });

  it('gives a shelf only to the copies that still have none', async () => {
    const copy = (id, more = {}) => ({ ...lib.copies[0], id, shelf_id: null, format: 'dvd', ...more });
    const values = { shelf_id: 's', 'copy:a': true, 'copy:b': false, 'copy:c': true, 'copy:d': true, 'copy:gone': true, 'copy:e': true };
    // While the first command runs, another person gives the copy `d` a shelf and deletes `e`.
    let now = { ...lib, copies: [copy('a'), copy('b'), copy('c', { shelf_id: 's2' }), copy('d'), copy('e'), copy('f')] };
    const calls = [];
    const call = async (command, fields) => {
      calls.push([command, fields]);
      now = { ...lib, copies: [copy('a', { shelf_id: 's' }), copy('b'), copy('d', { shelf_id: 's2' })] };
      return {};
    };
    const run = (more = {}) => sendForm(form({ kind: 'set-shelf' }, { ...values, ...more }), () => now, call, shelfName);
    await expect(run({ shelf_id: '' })).rejects.toThrow(FieldError);
    expect(await run()).toBe('');
    expect(calls).toEqual([['move_copy', { copy_id: 'a', shelf_id: 's' }]]);
    now = { ...lib, copies: [copy('c', { format: 'digital' }), copy('d')] };
    await run();
    expect(calls.slice(1)).toEqual([['move_copy', { copy_id: 'd', shelf_id: 's' }]]);
  });

  it('knows the kind of the item with the typed title', () => {
    const items = [{ ...lib.items[0], id: 'o', title: 'Vinyl', kind: 'other' }, { ...lib.items[0], id: 'm', title: 'Film', kind: 'movie' }];
    const kind = (values) => titleKind(items, values);
    expect([kind({}), kind({ title: 'New', kind: 'other' }), kind({ title: 'vinyl', kind: 'movie' }), kind({ title: 'Film', kind: 'other' })]).toEqual(['movie', 'other', 'other', 'movie']);
    expect(kind({ title: 'Vinyl', item_id: NEW_ITEM, kind: 'movie' })).toBe('movie');
  });

  it('lends, borrows and edits a loan', async () => {
    const values = { copy_id: 'c', person_id: ALEX, title: 'Paper Comet', item_id: 'i-wish', party: ' Kim ', started: '2026-05-06', due: '', note: '', format: '' };
    expect((await sent({ kind: 'lend', copyId: null }, values))[1]).toEqual([['lend_copy', { copy_id: 'c', party: 'Kim', started: '2026-05-06', due: null, note: '' }]]);
    expect((await sent({ kind: 'borrow' }, values))[1]).toEqual([['borrow_item', { item_id: 'i-wish', person_id: ALEX, party: 'Kim', started: '2026-05-06', due: null, note: '', format: null }]]);
    expect((await sent({ kind: 'loan', id: 'l' }, values, { ...values, due: '2026-06-01' }))[1]).toEqual([['update_loan', { loan_id: 'l', due: '2026-06-01' }]]);
    expect((await sent({ kind: 'loan', id: 'l' }, values))[1]).toEqual([]);
    expect((await sent({ kind: 'wish', id: 'i' }, { person_id: ALEX, buy: true }))[1]).toEqual([['add_to_wishlist', { item_id: 'i', person_id: ALEX, buy: true }]]);
  });

  it('adds and edits a place, and opens a new room', async () => {
    const values = { name: ' Den ', note: 'Oak', area_id: '', shelves: '' };
    expect(await sent({ kind: 'room', id: null }, values)).toEqual(['/shelves/new', [['add_room', { name: 'Den', area_id: null }]]]);
    expect((await sent({ kind: 'bookcase', roomId: 'r', id: null }, values))[1]).toEqual([['add_bookcase', { room_id: 'r', name: 'Den', note: 'Oak' }]]);
    expect((await sent({ kind: 'shelf', bookcaseId: 'b', id: null }, values))[1]).toEqual([['add_shelf', { bookcase_id: 'b', name: 'Den' }]]);
  });

  it('sends only the changed fields of a place', async () => {
    const places = [
      [{ kind: 'room', id: 'p' }, 'update_room', 'room_id', { name: 'Den', area_id: 'a' }, { name: ' Loft ', area_id: '' }, { name: 'Loft', area_id: null }],
      [{ kind: 'bookcase', roomId: 'r', id: 'p' }, 'update_bookcase', 'bookcase_id', { name: 'Den', note: 'Oak' }, { name: 'Loft', note: '' }, { name: 'Loft', note: '' }],
      [{ kind: 'shelf', bookcaseId: 'b', id: 'p' }, 'update_shelf', 'shelf_id', { name: 'Top' }, { name: 'Low' }, { name: 'Low' }],
    ];
    const pairs = places.flatMap((row) => [[], ['name'], Object.keys(row[3]).slice(1), Object.keys(row[3])].map((names) => [row, names]));
    for (const [[dialog, command, key, old, typed, fields], names] of pairs) {
      const only = (from) => Object.fromEntries(names.map((name) => [name, from[name]]));
      const expected = names.length ? [[command, { [key]: 'p', ...only(fields) }]] : [];
      expect(await sent(dialog, old, { ...old, ...only(typed) })).toEqual(['', expected]);
    }
  });

  it('takes an item off the wishlist only from the button for that', async () => {
    const copy = { kind: 'copy', itemId: 'i', id: null };
    expect((await sent({ ...copy, wished: true }, { format: 'dvd' }))[1]).toEqual([['add_copy', { item_id: 'i', format: 'dvd', off_wishlist: true }]]);
    expect((await sent(copy, { format: 'dvd' }))[1][0][1].off_wishlist).toBeUndefined();
  });

  it('sends nothing for an edit of a copy with no change', async () => {
    const copy = { kind: 'copy', itemId: 'i', id: 'c' };
    expect((await sent(copy, { format: 'digital', note: '' }))[1]).toEqual([]);
    // The shelf of the old format can still be in the form.
    expect((await sent(copy, { format: 'digital', shelf_id: '' }, { format: 'digital', shelf_id: 's' }))[1]).toEqual([['update_copy', { copy_id: 'c', shelf_id: null }]]);
  });

  it('puts each field in its form', () => {
    expect(itemFields({ original_title: 'O', cast: 'a,b', runtime: '90', label: 'L', genres: '', creators: 'c' }, ['original_title', 'cast', 'runtime', 'label', 'genres', 'creators', 'tags'])).toEqual({
      movie: { original_title: 'O', cast: ['a', 'b'], runtime: 90 }, other: { label: 'L' }, genres: [], creators: ['c'], tags: [],
    });
    expect(copyFields({}, ['note'])).toEqual({ note: '' });
    expect(loanFields({}, ['returned', 'party'])).toEqual({ returned: null, party: '' });
  });
});

describe('a field that the user must correct', () => {
  /** What the form sent, and its error. */
  async function refusal(dialog, values, initial = {}) {
    const calls = [];
    const call = async (...args) => {
      calls.push(args);
      return { item: { id: 'x' }, bookcase: { id: 'x' } };
    };
    const error = await sendForm(form(dialog, initial, values), () => lib, call, shelfName).then(() => null, (err) => err);
    if (error) {
      expect(error).toBeInstanceOf(FieldError);
      expect(calls).toEqual([]);
    }
    return error && [error.field, error.key, error.message === error.key];
  }

  const NUMBERS = [
    [{ kind: 'copy', itemId: 'i-harbor', id: 'c-harbor' }, 'price'],
    [{ kind: 'copy', itemId: 'i-harbor', id: null }, 'value'],
    [{ kind: 'item', id: 'i-harbor' }, 'year'],
    [{ kind: 'item', id: 'i-harbor' }, 'runtime'],
    [{ kind: 'item', id: null }, 'year'],
    [{ kind: 'bookcase', roomId: 'r-living', id: null }, 'shelves'],
  ];

  it.each(NUMBERS)('sends nothing for a wrong number in %o %s', async (dialog, name) => {
    for (const text of ['1,234.50', '$15', '12 EUR', '1.234,50', 'x']) {
      expect(await refusal(dialog, { kind: 'movie', [name]: text })).toEqual([name, 'dialog.bad_number', true]);
    }
    expect(await refusal(dialog, { kind: 'movie', [name]: ' ' })).toBeNull();
    expect(await refusal(dialog, { kind: 'movie', [name]: '2' })).toBeNull();
  });

  it('never deletes a price because of its text', async () => {
    const text = fc.oneof(fc.string(), fc.stringMatching(/^[$€]? ?\d{1,4}([.,' ]\d{1,3}){0,3}( EUR)?$/), fc.float().map(String));
    await fc.assert(
      fc.asyncProperty(text, async (price) => {
        const calls = [];
        const edit = form({ kind: 'copy', itemId: 'i', id: 'c' }, { price: 'old' }, { price });
        const error = await sendForm(edit, () => lib, async (...args) => calls.push(args), shelfName).then(() => null, (err) => err);
        if (!price.trim()) expect(calls).toEqual([['update_copy', { copy_id: 'c', price: null }]]);
        else if (error) expect([error.field, calls]).toEqual(['price', []]);
        else expect(Number.isFinite(calls[0][1].price)).toBe(true);
      }),
    );
  });

  it('needs a choice for each record', async () => {
    const empty = { person_id: '', copy_id: '', shelf_id: '', title: 'Dusk', 'copy:a': true };
    for (const [dialog, name] of [
      [{ kind: 'lend', copyId: null }, 'copy_id'],
      [{ kind: 'set-shelf' }, 'shelf_id'],
      [{ kind: 'borrow' }, 'person_id'],
      [{ kind: 'wish', id: null }, 'person_id'],
      [{ kind: 'wish', id: 'i-harbor' }, 'person_id'],
    ]) expect(await refusal(dialog, empty)).toEqual([name, 'common.choose', true]);
  });
});

describe('a title that is there', () => {
  const twins = normalizeState(state());
  twins.items.push({ ...twins.items[4], id: 'i-remake', year: 2024 });
  const match = (title, item_id, from = twins) => {
    const { same, choice, fresh } = matchTitle(from.items, { title, item_id });
    return [same.map((item) => item.id), choice, fresh];
  };

  it('is the choice of the user', () => {
    const both = ['i-borrowed', 'i-remake'];
    expect(match(' winter signal ')).toEqual([both, '', false]);
    expect(match('Winter Signal', 'i-remake')).toEqual([both, 'i-remake', false]);
    expect(match('Winter Signal', NEW_ITEM)).toEqual([both, NEW_ITEM, true]);
    // Another item is never the choice without the user.
    expect(match('Winter Signal', 'i-harbor')).toEqual([both, '', false]);
    expect(match('Winter Signal', 'i-remake', lib)).toEqual([['i-borrowed'], '', false]);
    expect(match('Winter Signal', '', lib)).toEqual([['i-borrowed'], 'i-borrowed', false]);
    expect(match('Dusk')).toEqual([[], '', true]);
    expect(match(' ')).toEqual([[], '', false]);
  });

  it('adds no third item without the user', async () => {
    const send = async (item_id, from = twins) => {
      const calls = [];
      const call = async (command, fields) => { calls.push([command, fields.item_id ?? fields.title]); return { item: { id: 'n' } }; };
      const values = { title: 'Winter Signal', item_id, kind: 'movie', person_id: ALEX };
      const state1 = form({ kind: 'wish', id: null }, {}, values);
      await sendForm(state1, () => from, call, shelfName).catch((err) => calls.push([err.field, err.key]));
      return calls;
    };
    expect(await send('')).toEqual([['item_id', 'common.choose']]);
    expect(await send('i-gone')).toEqual([['item_id', 'common.choose']]);
    expect(await send('i-remake')).toEqual([['add_to_wishlist', 'i-remake']]);
    expect(await send(NEW_ITEM)).toEqual([['add_item', 'Winter Signal'], ['add_to_wishlist', 'n']]);
    // The item came after the user typed the title.
    expect(await send('', lib)).toEqual([['item_id', 'common.choose']]);
  });

  it('links the item that an earlier try added', async () => {
    const now = { ...lib, items: [...lib.items, { ...lib.items[0], id: 'n', title: 'Dusk' }] };
    const calls = [];
    let fails = true;
    const call = async (command, fields) => {
      calls.push([command, fields.item_id]);
      if (command === 'add_item') return { item: { id: 'n' } };
      if (fails) throw new Error('no');
      return {};
    };
    const state1 = form({ kind: 'wish', id: null }, {}, { title: 'Dusk', kind: 'movie', person_id: ALEX });
    await expect(sendForm(state1, () => lib, call, shelfName)).rejects.toThrow('no');
    fails = false;
    await sendForm(state1, () => now, call, shelfName);
    expect(calls.map(([command]) => command)).toEqual(['add_item', 'add_to_wishlist', 'add_to_wishlist']);
    expect(calls[2][1]).toBe('n');
  });
});
