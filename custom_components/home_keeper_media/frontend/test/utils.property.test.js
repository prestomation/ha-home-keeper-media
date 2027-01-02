import * as fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { accessOf, canSetPerson, personFor } from '../src/access.ts';
import * as u from '../src/utils.ts';
import { state } from './fixture.js';

const { choices } = state();
const WHO = ['p', 'q'];
const word = fc.constantFrom('sun', 'Élan', 'moon', 'été');
const status = fc.record({
  status: fc.option(fc.constantFrom(...choices.statuses)),
  rating: fc.option(fc.integer({ min: 1, max: 5 })),
  updated_at: fc.integer({ min: 1, max: 9 }).map((n) => `2026-05-0${n}T10:00:00+00:00`),
});
const copy = fc.record({ format: fc.constantFrom(...u.formatsOf(choices)), shelf_id: fc.option(fc.constantFrom('s1', 's2')) })
  .map((c) => (c.format === 'digital' ? { ...c, shelf_id: null } : c));
const item = fc.record({
  kind: fc.constantFrom('movie', 'other'),
  title: fc.array(word, { minLength: 1, maxLength: 3 }).map((w) => w.join(' ')),
  year: fc.option(fc.integer({ min: 1990, max: 1994 })),
  created_at: fc.integer({ min: 1, max: 9 }).map((n) => `2026-01-0${n}`),
  copies: fc.array(copy, { maxLength: 3 }),
  statuses: fc.dictionary(fc.constantFrom(...WHO), status),
}).map((row) => ({ creators: [], genres: [], tags: [], barcode: '', notes: '', ...row }));
const items = fc.array(item, { maxLength: 15 }).map((rows) => rows.map((row, i) => ({ ...row, id: `i${i}` })));
const query = fc.record(
  {
    q: word, kind: fc.constantFrom('movie', 'other'), status: fc.constantFrom(...u.statusFilters(choices)), format: fc.constantFrom(...u.formatsOf(choices)),
    shelf: fc.constantFrom('s1', 'none'), owned: fc.constantFrom(...u.OWNED), sort: fc.constantFrom(...u.SORT_KEYS),
  },
  { requiredKeys: [] },
);
const me = fc.constantFrom('p', null);
const filter = (rows, q, who) => u.filterItems(rows, u.readFilters(q, choices), who, choices);

describe('the filters', () => {
  it('count what each status shows', async () => {
    await fc.assert(
      fc.property(items, query, me, (rows, q, who) => {
        const { counts } = filter(rows, q, who);
        for (const name of u.statusFilters(choices)) expect(filter(rows, { ...q, status: name }, who).items).toHaveLength(counts[name]);
        // Each item has exactly 1 status or none.
        expect(Object.values(counts).reduce((a, b) => a + b, 0)).toBe(2 * counts.all);
      }),
    );
  });

  it('only take items away, and each filter alone agrees', async () => {
    await fc.assert(
      fc.property(items, query, me, (rows, q, who) => {
        const shown = filter(rows, q, who).items.map((row) => row.id).sort();
        const { format, shelf, sort: _sort, ...single } = q;
        // The format and the shelf must fit the same copy.
        const onShelf = (c) => !shelf || (shelf === 'none' ? !c.shelf_id && c.format !== 'digital' : c.shelf_id === shelf);
        const fits = (row) => (!format && !shelf) || row.copies.some((c) => (!format || c.format === format) && onShelf(c));
        const parts = [...Object.entries(single).map(([key, value]) => ({ [key]: value }))];
        const both = rows.filter((row) => fits(row) && parts.every((part) => filter(rows, part, who).items.includes(row)));
        expect(shown).toEqual(both.map((row) => row.id).sort());
      }),
    );
  });

  it('sort by the key, and keep the order of 2 equal items', async () => {
    const value = { title: () => 0, year: (i) => -(i.year ?? 0), added: (i) => -Number(i.created_at.slice(-1)), rating: (i, who) => -(i.statuses[who]?.rating ?? 0) };
    await fc.assert(
      fc.property(items, fc.constantFrom(...u.SORT_KEYS), me, (rows, key, who) => {
        const before = [...rows];
        const sorted = u.sortItems(rows, key, who);
        expect(rows).toEqual(before);
        expect([...sorted].sort((a, b) => a.id.localeCompare(b.id))).toEqual([...rows].sort((a, b) => a.id.localeCompare(b.id)));
        for (let i = 1; i < sorted.length; i += 1) {
          const [a, b] = [value[key](sorted[i - 1], who), value[key](sorted[i], who)];
          expect(a < b || (a === b && rows.indexOf(sorted[i - 1]) < rows.indexOf(sorted[i]))).toBe(true);
        }
      }),
    );
  });
});

describe('text', () => {
  it('comes back from the markup', async () => {
    await fc.assert(
      fc.property(fc.string({ unit: 'binary' }), (text) => {
        const el = document.createElement('div');
        el.innerHTML = `<i title="${u.escapeHTML(text)}"></i>`;
        expect(el.children).toHaveLength(1);
        // The browser makes 1 form of a line end, and has no character 0.
        const plain = (value) => value.replace(/\r\n?/g, '\n').replace(/\0/g, '\ufffd');
        expect(plain(el.firstChild.title)).toBe(plain(text));
      }),
    );
  });

  it('makes a list that a second pass does not change', async () => {
    await fc.assert(
      fc.property(fc.string(), (text) => {
        const list = u.splitList(text);
        expect(u.splitList(list.join(', '))).toEqual(list);
      }),
    );
  });

  it('reads a number, and never takes a text for an empty field', async () => {
    await fc.assert(
      fc.property(fc.oneof(fc.string(), fc.stringMatching(/^[-$ ]?\d{0,5}[.,' e]?\d{0,4}[.,]?\d{0,3}$/)), (text) => {
        const n = u.readNumber(text);
        expect(n === null).toBe(text.trim() === '');
        expect(typeof n !== 'number' || Number.isFinite(n)).toBe(true);
      }),
    );
  });

  it('reads back each price that it can read', async () => {
    await fc.assert(
      fc.property(fc.integer({ min: 0, max: 1e11 }), (cents) => {
        const price = (cents / 100).toFixed(2);
        expect(u.readNumber(price)).toBe(cents / 100);
        expect(u.readNumber(price.replace('.', ','))).toBe(cents / 100);
      }),
    );
  });
});

describe('loans', () => {
  const day = fc.integer({ min: 1, max: 9 }).map((n) => `2026-05-0${n}`);
  const loans = fc.array(fc.record({ direction: fc.constantFrom('in', 'out'), started: day, due: fc.option(day), returned: fc.option(day) }));
  it('are each in 1 tab', async () => {
    await fc.assert(
      fc.property(loans, (rows) => {
        const all = u.LOAN_TABS.flatMap((tab) => u.loansFor(rows, tab));
        expect(all).toHaveLength(rows.length);
        expect(new Set(all).size).toBe(rows.length);
        for (const tab of ['in', 'out']) {
          const dues = u.loansFor(rows, tab).map((loan) => loan.due ?? '9');
          expect(dues).toEqual([...dues].sort());
        }
      }),
    );
  });
});

describe('the card', () => {
  it('shows each item of the person 1 time, and no other person who does not share', async () => {
    await fc.assert(
      fc.property(items, fc.boolean(), (rows, shares) => {
        const people = [{ id: 'p', name: 'P', share_status: false }, { id: 'q', name: 'Q', share_status: shares }];
        const model = u.cardModel({ items: rows, people }, 'p', 99);
        const has = (who, ...names) => rows.filter((row) => names.includes(row.statuses[who]?.status)).length;
        expect([model.started.length, model.want.length]).toEqual([has('p', 'started'), has('p', 'want')]);
        expect(model.household).toHaveLength(shares ? has('q', 'started', 'done', 'dropped') : 0);
        const times = model.household.map((a) => a.row.updated_at);
        expect(times).toEqual([...times].sort().reverse());
      }),
    );
  });
});

describe('what a user can do', () => {
  const lib = fc.record({
    me: fc.record({ person_id: fc.option(fc.constantFrom(...WHO)), is_admin: fc.boolean() }),
    places: fc.constantFrom('own', 'shared', 'waiting'),
    tab: fc.boolean(),
  });
  it('is only the own person for a user who is not an admin', async () => {
    await fc.assert(
      fc.property(lib, fc.option(fc.constantFrom(...WHO, '')), (l, wanted) => {
        const can = accessOf(l);
        expect([can.edit, can.openTab]).toEqual([l.me.is_admin, l.me.is_admin && l.tab]);
        expect(can.places).toBe(l.me.is_admin && l.places === 'own');
        const person = personFor(l, wanted);
        expect(person).toBe(wanted && l.me.is_admin ? wanted : l.me.person_id);
        if (person) expect(canSetPerson(l, person)).toBe(true);
      }),
    );
  });
});
