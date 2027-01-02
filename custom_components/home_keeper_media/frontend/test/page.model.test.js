import * as fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { enterPage, firstPage, freshImport, PAGE, samePage } from '../src/page.ts';
import { buildPath, parseRoute } from '../src/utils.ts';

const ID = fc.string({ minLength: 1, unit: 'binary' });
const VIEWS = ['items', 'shelves', 'loans', 'wishlist', 'import', 'settings'];
const route = fc.oneof(
  ID.map((id) => ({ view: 'item', id, query: {} })),
  ID.map((id) => ({ view: 'shelves', id, query: {} })),
  fc.record({ view: fc.constantFrom(...VIEWS), id: fc.constant(null), query: fc.constant({}) }),
  fc.record({
    view: fc.constant('items'),
    id: fc.constant(null),
    query: fc.dictionary(fc.constantFrom('q', 'kind', 'status', 'format', 'shelf', 'owned', 'sort', 'view'), ID),
  }),
);

describe('addresses', () => {
  it('reads back each address that it writes', async () => {
    await fc.assert(
      fc.property(route, (r) => {
        const path = buildPath(r);
        const read = parseRoute(path);
        expect([read.view, read.id]).toEqual([r.view, r.id]);
        // A default is not in the address.
        for (const [key, value] of Object.entries(read.query)) expect(value).toBe(r.query[key]);
        expect(buildPath(read)).toBe(path);
        // The panel keeps only the path.
        expect(path).not.toMatch(/[?#]/);
      }),
    );
  });

  it('shows a page for each text', async () => {
    await fc.assert(
      fc.property(fc.string({ unit: 'binary' }), (path) => {
        const read = parseRoute(path);
        expect(buildPath(parseRoute(buildPath(read)))).toBe(buildPath(read));
      }),
    );
  });
});

/** Go to an address. */
class Go {
  constructor(r) { this.route = r; }
  check() { return true; }
  run(model, real) {
    const old = real.page;
    const { page, moved } = enterPage(old, buildPath(this.route));
    real.page = page;
    expect(moved).toBe(!samePage(old.route, page.route));
    if (this.route.view === 'items') model.list = buildPath(this.route);
    if (!moved) {
      expect(page.ui).toBe(old.ui);
      return;
    }
    // A move loses what belongs to the old page, and keeps the choice of the notes.
    expect([page.ui.editNotes, page.ui.statusPerson, page.ui.import]).toEqual([false, null, freshImport()]);
    expect(page.ui.notesTab).toBe(old.ui.notesTab);
    if (this.route.view !== 'item' && old.route.view !== 'item') expect(page.ui.limit).toBe(PAGE);
    else expect(page.ui.limit).toBe(old.ui.limit);
  }
  toString() { return `go to ${buildPath(this.route)}`; }
}

/** The user works on the page. */
class Work {
  check() { return true; }
  run(model, real) {
    Object.assign(real.page.ui, { limit: real.page.ui.limit + PAGE, editNotes: true, notesBefore: 'Old', statusPerson: 'p', notesTab: 'private', import: { ...freshImport(), busy: true } });
  }
  toString() { return 'work'; }
}

describe('a move', () => {
  it('goes back to the last list from each page', async () => {
    await fc.assert(
      fc.property(fc.commands([route.map((r) => new Go(r)), fc.constant(new Work())], { maxCommands: 30, size: 'max' }), (commands) => {
        const real = { page: firstPage() };
        const model = { list: '/items' };
        fc.modelRun(() => ({ model, real }), commands);
        expect(real.page.listPath).toBe(model.list);
        expect(parseRoute(real.page.listPath).view).toBe('items');
      }),
    );
  });
});

describe('the first page', () => {
  it('is the list with nothing open', () => {
    expect(firstPage()).toEqual({
      route: { view: 'items', id: null, query: {} },
      listPath: '/items',
      ui: { limit: PAGE, notesTab: 'shared', editNotes: false, notesBefore: '', statusPerson: null, todoLists: [], import: { fileName: '', document: null, reply: null, busy: false, error: '', done: false } },
    });
  });
});
