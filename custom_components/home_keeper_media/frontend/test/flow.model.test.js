import * as fc from 'fast-check';
import { describe, expect, it, vi } from 'vitest';
import { MAX_FILE_BYTES, MAX_IMPORT_BYTES } from '../src/api.ts';
import { Flow, markOf, readMark } from '../src/flow.ts';
import { buildIndex, normalizeState } from '../src/utils.ts';
import { limit, runs } from './fast-check-setup.js';
import { ALEX, SAM, state } from './fixture.js';

// The flow of the tab with each order of the replies. The fake port keeps each command until
// a later step answers it. The model knows only what the user did, and says what must happen.

const GONE = 'The form closed, because its record was deleted.';
const OK_TEXT = 'Saved';
const DEFAULTS = { title: 't', year: '' };

const settle = async () => {
  for (let i = 0; i < 25; i += 1) await null;
};

/** The stored notes of each item. An item has no private notes. */
const NOTES = { shared: 'old', private: '' };
/** The status of Sam for the item `b`. */
const ROW = { status: 'done', rating: 3 };

/** The library with only the items of *ids*. */
function library(ids) {
  const raw = state();
  raw.items = ids.map((id) => ({ ...raw.items[0], id, title: id, notes: NOTES.shared, copies: [], statuses: id === 'b' ? { [SAM]: ROW } : {} }));
  raw.loans = [];
  const lib = normalizeState(raw);
  return [lib, buildIndex(lib)];
}

/** A flow, its port, the open calls, and a log of what the user notices. */
function setup() {
  const r = { calls: [], log: [], form: null, notes: null, draws: 0 };
  const wait = (command, fields) =>
    new Promise((resolve, reject) => {
      r.calls.push({ command, fields, resolve, reject });
    });
  r.port = {
    call: wait,
    lookup: (query, year) => wait('lookup', { query, year }),
    importData: (document, dryRun) => wait('import', { document, dryRun }),
    errorText: async (err) => err.message,
    refresh: () => r.log.push('refresh'),
    go: (path, replace) => {
      r.log.push(`go ${path} ${replace}`);
      r.flow.enter(path);
      r.port.drawPage();
    },
    toast: (text) => r.log.push(`toast ${text}`),
    values: () => r.form && { ...r.form },
    notes: () => r.notes?.text ?? null,
    // The editor keeps its text in a render for the same item and the same notes.
    drawPage: () => {
      r.draws += 1;
      const { ui, page, idx } = r.flow;
      const key = `${page.route.id}/${ui.notesTab}`;
      if (!ui.editor || !idx.item.has(page.route.id ?? '')) r.notes = null;
      else if (r.notes?.key !== key) r.notes = { key, text: NOTES[ui.notesTab] };
    },
    drawDialog: () => {
      r.form = r.flow.dialog ? { ...DEFAULTS, kind: 'movie', query: '', query_year: '', ...r.flow.dialog.values } : null;
    },
    closed: () => r.log.push('closed'),
    focusField: (name) => r.log.push(`focus ${name}`),
  };
  r.flow = new Flow(r.port);
  r.flow.show(...library(['a', 'b']));
  return r;
}

const NO_IMPORT = { busy: false, done: false, ready: false, error: '', run: 0 };
const model = () => ({
  path: '/items', items: ['a', 'b'], dialog: null, ids: 0, log: [], waiting: [], last: null, field: null, file: { ...NO_IMPORT }, tab: 'shared', editor: null,
});

/** Each step ends here: the flow must be as the model. */
async function check(m, r, { draws = false } = {}) {
  await settle();
  expect(r.log).toEqual(m.log);
  if (draws) expect(r.draws).toBeGreaterThan(0);
  m.log = [];
  r.log = [];
  r.draws = 0;
  expect(r.calls.map(({ command, fields }) => [command, fields])).toEqual(m.waiting.map((w) => [w.command, w.fields]));
  const { dialog, page } = r.flow;
  const shown = dialog && { id: dialog.id, busy: dialog.busy, error: dialog.error, problem: dialog.problem?.field ?? '', title: r.form.title, year: r.form.year, searching: dialog.searching, results: dialog.results?.length ?? null };
  const { record: _record, search: _search, ...wanted } = m.dialog ?? {};
  expect(shown).toEqual(m.dialog && wanted);
  const at = page.route.view === 'item' ? `/items/${page.route.id}` : `/${page.route.view}`;
  expect(at).toBe(m.path);
  // The editor on the page has the text that the user typed in it.
  expect([page.ui.notesTab, page.ui.editor > 0, r.notes?.text ?? null]).toEqual([m.tab, m.editor !== null, m.editor?.text ?? null]);
  const { busy, done, reply, error } = page.ui.import;
  const { run: _run, ...file } = m.file;
  expect({ busy, done, ready: reply !== null, error: error && 'bad' }).toEqual({ ...file, error: file.error && 'bad' });
}

const close = (m) => {
  m.dialog = null;
  m.log.push('closed');
};
const move = (m, path) => {
  if (path === m.path) return;
  m.path = path;
  m.file = { ...NO_IMPORT };
  m.editor = null;
  if (m.dialog) close(m);
};
const step = (name, can, run) => ({
  check: can,
  run: async (m, r) => check(m, r, (await run(m, r)) ?? {}),
  toString: () => name,
});
/** A command of a page, which a second click does not send again. */
const send = (m, command, fields, more = {}) => {
  const key = JSON.stringify([command, fields]);
  if (m.last?.key === key) return;
  m.last = { command, fields, key, type: 'page', ...more };
  m.waiting.push(m.last);
};

const FILES = {
  good: { name: 'a.json', size: 9, text: async () => '{"format":1}' },
  limit: { name: 'a.json', size: MAX_FILE_BYTES, text: async () => '{"format":1}' },
  big: { name: 'a.json', size: MAX_FILE_BYTES + 1, text: async () => '{"format":1}' },
  text: { name: 'a.json', size: 9, text: async () => 'nope' },
  list: { name: 'a.json', size: 9, text: async () => '[1]' },
  nothing: { name: 'a.json', size: 9, text: async () => 'null' },
  number: { name: 'a.json', size: 9, text: async () => '7' },
  broken: { name: 'a.json', size: 9, text: async () => { throw new Error('gone'); } },
};

const REPLIES = {
  page(m, call, ok) {
    if (m.last === call) m.last = null;
    if (!ok) m.log.push('toast no');
    else {
      if (call.okText) m.log.push(`toast ${call.okText}`);
      m.log.push('refresh');
      if (call.from === m.path) {
        m.log.push('go /items true');
        move(m, '/items');
      }
    }
    return { draws: !ok };
  },
  notes(m, call, ok) {
    const { draws } = REPLIES.page(m, call, ok);
    // A reply closes only its own editor, and only if the user typed nothing more.
    if (!ok || m.editor !== call.editor) return { draws };
    if ([null, call.text].includes(m.editor.text)) m.editor = null;
    else m.editor.before = call.text;
    return {};
  },
  save(m, call, ok) {
    const mine = m.dialog?.id === call.dialog;
    if (ok && mine) {
      close(m);
      if (!call.fields.item_id) {
        m.log.push('go /items/n false');
        move(m, '/items/n');
      }
    } else if (!ok) {
      if (mine && m.dialog.record && !m.items.includes(m.dialog.record)) close(m);
      if (m.dialog?.id === call.dialog) Object.assign(m.dialog, { busy: false, error: 'no' });
      else m.log.push('toast no');
    }
    m.log.push('refresh');
  },
  lookup(m, call, ok) {
    if (m.dialog?.id !== call.dialog || m.dialog.search !== call.search) return;
    m.dialog.searching = false;
    Object.assign(m.dialog, ok ? { results: 1 } : { error: 'no' });
  },
  import(m, call, ok) {
    const { file } = call;
    file.busy = false;
    if (!ok) file.error = 'no';
    else if (call.fields.dryRun) file.ready = true;
    else file.done = true;
    if (ok && !call.fields.dryRun) m.log.push('refresh');
    if (!ok && !call.fields.dryRun && file !== m.file) m.log.push('toast no');
    return { draws: true };
  },
};

const COMMANDS = [
  fc.constantFrom(null, 'a', 'b').map((id) =>
    step(`open ${id}`, (m) => id === null || m.items.includes(id), (m, r) => {
      const opens = !m.dialog;
      if (opens) {
        m.ids += 1;
        m.dialog = { id: m.ids, record: id, busy: false, error: '', problem: '', title: 't', year: '', searching: false, results: null, search: 0 };
      }
      expect(r.flow.open({ kind: 'item', id })).toBe(opens);
      if (opens) expect(r.flow.isDirty()).toBe(false);
    }),
  ),
  fc.tuple(fc.constantFrom('t', 'x', 'y'), fc.constantFrom('', '1999', '1,234', '$5')).map(([title, year]) =>
    step(`type ${title} ${year}`, (m) => m.dialog !== null, (m, r) => {
      Object.assign(m.dialog, { title, year });
      Object.assign(r.form, { title, year });
      expect(r.flow.isDirty()).toBe(title !== 't' || year !== '');
    }),
  ),
  fc.constant(step('close', (m) => m.dialog !== null, (m, r) => {
    close(m);
    r.flow.close();
  })),
  fc.constant(step('save', () => true, (m, r) => {
    void r.flow.submit();
    const d = m.dialog;
    if (!d || d.busy) return;
    Object.assign(d, { error: '', problem: '' });
    if (d.year && d.year !== '1999') {
      d.problem = 'year';
      m.log.push('focus year', 'refresh');
      return;
    }
    const year = d.year ? 1999 : null;
    if (!d.record) {
      d.busy = true;
      m.waiting.push({ type: 'save', dialog: d.id, command: 'add_item', fields: { kind: 'movie', title: d.title, year, barcode: '', movie: { directors: [] } } });
    } else if (d.title === 't' && !d.year) {
      close(m);
      m.log.push('refresh');
    } else {
      d.busy = true;
      const fields = { item_id: d.record, ...(d.title === 't' ? {} : { title: d.title }), ...(d.year ? { year } : {}) };
      m.waiting.push({ type: 'save', dialog: d.id, command: 'update_item', fields });
    }
  })),
  fc.constantFrom('', ' ', 'q').map((query) =>
    // Only the form of a new item has the search.
    step(`search "${query}"`, (m) => !m.dialog?.record, (m, r) => {
      if (r.form) Object.assign(r.form, { query, query_year: '1950' });
      void r.flow.search();
      if (!m.dialog || !query.trim()) return;
      m.dialog.search += 1;
      Object.assign(m.dialog, { searching: true, results: null, error: '' });
      m.waiting.push({ type: 'lookup', dialog: m.dialog.id, search: m.dialog.search, command: 'lookup', fields: { query, year: 1950 } });
    }),
  ),
  fc.constant(step('delete', (m) => m.path.startsWith('/items/'), (m, r) => {
    const fields = { item_id: m.path.slice('/items/'.length) };
    send(m, 'delete_item', fields, { from: m.path });
    void r.flow.runThen('delete_item', fields, '/items');
  })),
  // The page shows the field of 1 item and 1 person. The change can come after each later step.
  fc.tuple(fc.constantFrom('a', 'b'), fc.constantFrom(ALEX, SAM)).map(([item, person]) =>
    step(`draw ${item} ${person}`, () => true, (m, r) => {
      m.field = { item, person };
      r.field = markOf(item, person);
      r.flow.ui.statusPerson = person;
    }),
  ),
  fc.nat(2).map((times) =>
    step(`status ${times}`, (m) => m.field !== null, (m, r) => {
      if (m.items.includes(m.field.item)) send(m, 'set_status', { item_id: m.field.item, person_id: m.field.person, times });
      void r.flow.setStatus(r.field, { times });
    }),
  ),
  fc.constantFrom('a', 'b').map((id) =>
    step(`refresh ${id}`, () => true, (m, r) => {
      send(m, 'refresh_item', { item_id: id }, { okText: OK_TEXT });
      void r.flow.run('refresh_item', { item_id: id }, OK_TEXT);
    }),
  ),
  fc.constantFrom(...Object.keys(FILES)).map((name) =>
    step(`file ${name}`, (m) => m.path === '/import', (m, r) => {
      void r.flow.readImport(FILES[name]);
      if (m.file.busy && m.file.ready) return {};
      m.file = { ...NO_IMPORT };
      if (!['good', 'limit'].includes(name)) m.file.error = 'bad';
      else {
        m.file.busy = true;
        m.waiting.push({ type: 'import', file: m.file, command: 'import', fields: { document: { format: 1 }, dryRun: true } });
      }
      return { draws: true };
    }),
  ),
  fc.constant(step('import', (m) => m.path === '/import', (m, r) => {
    void r.flow.runImport();
    if (m.file.busy || m.file.done || !m.file.ready) return;
    Object.assign(m.file, { busy: true, error: '' });
    m.waiting.push({ type: 'import', file: m.file, command: 'import', fields: { document: { format: 1 }, dryRun: false } });
  })),
  fc.constantFrom('/items', '/items/a', '/items/b', '/import', '/import', '/loans').map((path) =>
    step(`go ${path}`, () => true, (m, r) => {
      const moved = path !== m.path;
      move(m, path);
      expect(r.flow.enter(path)).toBe(moved);
      r.port.drawPage();
    }),
  ),
  fc.subarray(['a', 'b', 'n']).map((items) =>
    step(`event ${items}`, () => true, (m, r) => {
      m.items = items;
      if (m.dialog?.record && !m.dialog.busy && !items.includes(m.dialog.record)) {
        close(m);
        m.log.push(`toast ${GONE}`);
      }
      // An item that comes back has its stored notes in the editor.
      if (m.editor) m.editor.text = items.includes(m.editor.item) ? (m.editor.text ?? NOTES[m.tab]) : null;
      r.flow.show(...library(items));
      return { draws: true };
    }),
  ),
  fc.tuple(fc.nat(9), fc.boolean()).map(([at, ok]) =>
    step(`reply ${at} ${ok}`, (m) => m.waiting.length > 0, (m, r) => {
      const i = at % m.waiting.length;
      const [call] = m.waiting.splice(i, 1);
      const [open] = r.calls.splice(i, 1);
      if (ok) open.resolve(call.type === 'lookup' ? [{ ref: { source: 'tmdb', id: '1' }, title: 'F' }] : { item: { id: 'n' } });
      else open.reject(new Error('no'));
      return REPLIES[call.type](m, call, ok);
    }),
  ),
  fc.constantFrom(['status', 'done'], ['status', 'want'], ['rating', 3], ['rating', 4]).map(([name, value]) =>
    step(`toggle ${name} ${value}`, (m) => m.field !== null, (m, r) => {
      const { item, person } = m.field;
      const now = item === 'b' && person === SAM ? ROW[name] : null;
      if (m.items.includes(item)) send(m, 'set_status', { item_id: item, person_id: person, [name]: now === value ? null : value });
      void r.flow.toggleStatus(r.field, name, value);
    }),
  ),
  // The button is on the page of an item that is there and has no open editor.
  fc.constant(step('edit notes', (m) => m.editor === null && m.items.some((id) => m.path === `/items/${id}`), (m, r) => {
    m.editor = { item: m.path.slice('/items/'.length), text: NOTES[m.tab], before: NOTES[m.tab] };
    r.flow.editNotes();
  })),
  fc.constant(step('cancel notes', (m) => m.editor !== null, (m, r) => {
    m.editor = null;
    r.flow.closeNotes();
  })),
  fc.constantFrom('old', 'n', 'o').map((text) =>
    step(`type notes ${text}`, (m) => m.editor !== null && m.editor.text !== null, (m, r) => {
      m.editor.text = text;
      r.notes.text = text;
    }),
  ),
  fc.constantFrom('shared', 'private').map((tab) =>
    step(`notes ${tab}`, () => true, (m, r) => {
      m.tab = tab;
      m.editor = null;
      r.flow.showNotes(tab);
    }),
  ),
  fc.constant(step('save notes', (m) => m.editor !== null && m.editor.text !== null, (m, r) => {
    const { editor, tab } = m;
    const { item, text } = editor;
    if (text === editor.before) m.editor = null;
    else if (tab === 'shared') send(m, 'update_item', { item_id: item, notes: text }, { type: 'notes', editor, text });
    else send(m, 'set_status', { item_id: item, person_id: ALEX, private_notes: text, status: null }, { type: 'notes', editor, text });
    void r.flow.saveNotes(item, r.notes.text);
  })),
];

// The steps that need an earlier one come more often.
const [OPEN, TYPE, CLOSE, SAVE, SEARCH, DELETE, DRAW, STATUS, REFRESH, FILE, IMPORT, GO, EVENT, REPLY, TOGGLE, EDIT, CANCEL, NOTE, TAB, KEEP] = COMMANDS;
const OFTEN = [OPEN, OPEN, TYPE, TYPE, TYPE, CLOSE, SAVE, SAVE, SEARCH, DELETE, DELETE, DRAW, STATUS, STATUS, TOGGLE, EDIT, NOTE, KEEP, REFRESH, FILE, FILE, FILE, IMPORT, IMPORT, IMPORT, GO, EVENT, REPLY, REPLY, REPLY, REPLY, REPLY];

// The notes need an open item first. Few other steps come between, so a late reply is frequent.
const ITEM = fc.constantFrom('/items/a', '/items/b').map((path) =>
  step(`item ${path}`, () => true, (m, r) => {
    move(m, path);
    r.flow.enter(path);
    r.port.drawPage();
  }),
);
const ON_ITEM = [ITEM, EDIT, EDIT, CANCEL, NOTE, NOTE, NOTE, TAB, KEEP, KEEP, KEEP, TOGGLE, DRAW, EVENT, REFRESH, REPLY, REPLY, REPLY];

describe('the flow of the tab', () => {
  it('saves the notes of each editor for each order of the replies', async () => {
    await fc.assert(
      fc.asyncProperty(fc.commands(ON_ITEM, { maxCommands: 40, size: 'max' }), async (commands) => {
        await fc.asyncModelRun(() => ({ model: model(), real: setup() }), commands);
      }),
      { numRuns: runs(600) },
    );
  }, limit(30_000));

  it('is correct for each order of the replies', async () => {
    await fc.assert(
      fc.asyncProperty(fc.commands(OFTEN, { maxCommands: 50, size: 'max' }), async (commands) => {
        await fc.asyncModelRun(() => ({ model: model(), real: setup() }), commands);
      }),
      { numRuns: runs(600) },
    );
  }, limit(30_000));
});

// Each test below is 1 break that no test found before.

/** Answer the oldest open call. */
const answer = async (r, reply) => {
  const call = r.calls.shift();
  if (reply instanceof Error) call.reject(reply);
  else call.resolve(reply);
  await settle();
};
const NO = new Error('no');

describe('a late reply', () => {
  it('of a form does not close another dialog', async () => {
    const r = setup();
    r.flow.open({ kind: 'item', id: 'a' });
    r.form.title = 'x';
    void r.flow.submit();
    r.flow.close();
    r.flow.open({ kind: 'item', id: 'b' });
    await answer(r, {});
    expect(r.flow.dialog.dialog.id).toBe('b');
  });

  it('of a delete does not leave another page', async () => {
    const r = setup();
    r.flow.enter('/items/a');
    void r.flow.runThen('delete_item', { item_id: 'a' }, '/items');
    r.flow.enter('/items/b');
    await answer(r, {});
    expect([r.flow.page.route.id, r.log]).toEqual(['b', ['refresh']]);
  });

  it('of a form for a record that is gone says why', async () => {
    const r = setup();
    r.flow.open({ kind: 'item', id: 'a' });
    r.form.title = 'x';
    void r.flow.submit();
    r.flow.show(...library([]));
    expect(r.flow.dialog.busy).toBe(true);
    await answer(r, NO);
    expect([r.flow.dialog, r.log]).toEqual([null, ['closed', 'toast no', 'refresh']]);
  });
});

describe('a second click', () => {
  it('sends a form only 1 time', () => {
    const r = setup();
    r.flow.open({ kind: 'item', id: null });
    void r.flow.submit();
    void r.flow.submit();
    expect(r.calls).toHaveLength(1);
  });

  it('sends a change again only after another one', async () => {
    const r = setup();
    for (const buy of [true, true, false, true]) void r.flow.run('add_to_wishlist', { buy });
    expect(r.calls.map(({ fields }) => fields.buy)).toEqual([true, false, true]);
    // The reply of an older command does not open the way for the last one.
    await answer(r, {});
    await answer(r, {});
    void r.flow.run('add_to_wishlist', { buy: true });
    expect(r.calls).toHaveLength(1);
    await answer(r, {});
    void r.flow.run('add_to_wishlist', { buy: true });
    expect(r.calls).toHaveLength(1);
  });
});

describe('a form', () => {
  it('sends only the fields that are on the page', async () => {
    const r = setup();
    r.flow.open({ kind: 'item', id: null });
    r.flow.dialog = { ...r.flow.dialog, values: { ...r.flow.dialog.values, own: true, format: 'dvd' } };
    void r.flow.submit();
    expect(r.calls[0].fields.copy).toBeUndefined();
  });

  it('gives each new shelf its name', async () => {
    const r = setup();
    const [lib] = library([]);
    r.flow.open({ kind: 'bookcase', roomId: 'r-living', id: null });
    Object.assign(r.form, { name: 'Case', shelves: '1' });
    r.flow.lib = lib;
    void r.flow.submit();
    await answer(r, { bookcase: { id: 'n' } });
    expect(r.calls[0]).toMatchObject({ command: 'add_shelf', fields: { bookcase_id: 'n', name: 'Shelf 1' } });
  });

  it('does not open without a form on the page', () => {
    const r = setup();
    r.port.values = () => null;
    expect([r.flow.open({ kind: 'borrow' }), r.flow.dialog, r.flow.isDirty()]).toEqual([false, null, false]);
  });

  it('does nothing in a step without a dialog', async () => {
    const r = setup();
    r.flow.step();
    r.flow.keep();
    r.flow.retitle();
    await r.flow.submit();
    await r.flow.search();
    expect([r.flow.dialog, r.calls, r.log]).toEqual([null, [], []]);
  });

  it('keeps the text in a step, and forgets the chosen item for a new title', () => {
    const r = setup();
    r.flow.open({ kind: 'borrow' });
    Object.assign(r.form, { title: 'x', item_id: 'a' });
    r.flow.step();
    expect(r.flow.dialog.values).toMatchObject({ title: 'x', item_id: 'a' });
    r.form.item_id = 'b';
    r.flow.keep();
    expect(r.flow.dialog.values).toMatchObject({ title: 'x', item_id: 'b' });
    r.form.title = 'y';
    r.flow.retitle();
    expect(r.flow.dialog.values).toMatchObject({ title: 'y', item_id: '' });
  });

  it('searches with no year if the year is not a number', () => {
    const r = setup();
    r.flow.open({ kind: 'item', id: null });
    Object.assign(r.form, { query: ' q ', query_year: 'x' });
    void r.flow.search();
    expect(r.calls[0].fields).toEqual({ query: 'q', year: null });
  });
});

describe('a change of a status', () => {
  it('has a mark for its item and its person', () => {
    expect([markOf('a'), readMark('a'), readMark('')]).toEqual(['a', { itemId: 'a', personId: '' }, { itemId: '', personId: '' }]);
    expect(readMark(markOf('a', 'x y'))).toEqual({ itemId: 'a', personId: 'x y' });
  });

  it('goes to its own record, and not to the one on the page', async () => {
    const r = setup();
    r.flow.enter('/items/b');
    expect(await r.flow.setStatus('a', { times: 2 })).toBe(false);
    expect(await r.flow.setStatus(markOf('gone', SAM), { times: 2 })).toBe(false);
    void r.flow.setStatus(markOf('a', SAM), { times: 2 });
    expect(r.calls.map(({ fields }) => fields)).toEqual([{ item_id: 'a', person_id: SAM, times: 2 }]);
  });

  it('is taken away with the second click', async () => {
    const r = setup();
    const mark = markOf('a', SAM);
    r.flow.idx.item.get('a').statuses[SAM] = { status: 'done', rating: 3 };
    for (const [name, value] of [['status', 'done'], ['status', 'want'], ['rating', 3], ['rating', 4]]) {
      void r.flow.toggleStatus(mark, name, value);
    }
    void r.flow.toggleStatus(markOf('b', ALEX), 'rating', 3);
    expect(r.calls.map(({ fields: { item_id, status, rating } }) => [item_id, status, rating])).toEqual([
      ['a', null, undefined], ['a', 'want', undefined], ['a', undefined, null], ['a', undefined, 4], ['b', undefined, 3],
    ]);
  });
});

describe('the editor of notes', () => {
  const start = (notesTab, person = ALEX) => {
    const r = setup();
    r.flow.enter('/items/a');
    r.flow.lib.me.person_id = person;
    r.flow.showNotes(notesTab);
    r.flow.editNotes();
    r.draws = 0;
    return r;
  };

  it('saves the shared notes, or the private ones of the user', async () => {
    const saved = async (r) => {
      r.notes.text = 'N';
      void r.flow.saveNotes('a', 'N');
      const [{ command, fields }] = r.calls;
      await answer(r, {});
      expect(r.flow.ui.editor).toBe(0);
      expect(r.draws).toBeGreaterThan(0);
      return [command, fields];
    };
    expect(await saved(start('shared'))).toEqual(['update_item', { item_id: 'a', notes: 'N' }]);
    expect(await saved(start('private', null))).toEqual(['update_item', { item_id: 'a', notes: 'N' }]);
    const private_notes = { item_id: 'a', person_id: ALEX, private_notes: 'N' };
    expect(await saved(start('private'))).toEqual(['set_status', { ...private_notes, status: null }]);
    const r = start('private');
    r.flow.idx.item.get('a').statuses[ALEX] = { status: 'done' };
    expect(await saved(r)).toEqual(['set_status', private_notes]);
  });

  it('stays open after an error, and a late reply leaves the editor after it alone', async () => {
    const r = start('shared');
    const first = r.flow.ui.editor;
    r.notes.text = 'N';
    void r.flow.saveNotes('a', 'N');
    await answer(r, NO);
    expect([r.flow.ui.editor, r.notes.text]).toEqual([first, 'N']);
    void r.flow.saveNotes('a', 'N');
    r.flow.closeNotes();
    r.flow.editNotes();
    r.notes.text = 'More';
    await answer(r, {});
    expect([r.flow.ui.editor > first, r.notes.text]).toEqual([true, 'More']);
  });

  it('keeps the text that the user typed during the save', async () => {
    const r = start('shared');
    r.notes.text = 'N';
    void r.flow.saveNotes('a', 'N');
    r.notes.text = 'N and more';
    await answer(r, {});
    expect([r.flow.ui.editor > 0, r.flow.ui.notesBefore, r.notes.text]).toEqual([true, 'N', 'N and more']);
  });

  it('keeps the new notes of another person if the user changed nothing', async () => {
    const r = start('shared');
    r.flow.ui.notesBefore = r.notes.text = 'N';
    r.flow.idx.item.get('a').notes = 'New notes of another person';
    await r.flow.saveNotes('a', 'N');
    expect(r.calls).toEqual([]);
    expect(r.flow.ui.editor).toBe(0);
    expect(r.draws).toBeGreaterThan(0);
  });

  it('does nothing for an item that is gone', async () => {
    const r = start('shared');
    await r.flow.saveNotes('gone', 'N');
    expect(r.calls).toEqual([]);
  });
});

describe('an import', () => {
  it('reads no file that is too large', async () => {
    const r = setup();
    const text = vi.fn(FILES.big.text);
    await r.flow.readImport({ ...FILES.big, text });
    expect(text).not.toHaveBeenCalled();
    expect(r.flow.ui.import).toMatchObject({ fileName: 'a.json', busy: false, error: expect.stringContaining('Pick an export file') });
  });

  it('checks the size of the request, not of the file', async () => {
    const room = MAX_IMPORT_BYTES - '{"document":{"notes":""},"dry_run":false}'.length;
    const read = async (notes) => {
      const r = setup();
      void r.flow.readImport({ name: 'a.json', size: MAX_FILE_BYTES, text: async () => JSON.stringify({ notes }, null, 9) });
      await settle();
      return [r.calls.length, r.flow.ui.import.error];
    };
    expect(await read('x'.repeat(room))).toEqual([1, '']);
    expect(await read('x'.repeat(room + 1))).toEqual([0, expect.stringContaining('15 MB')]);
    // A letter with an accent has 2 bytes.
    expect((await read('é'.repeat(room / 2 + 1)))[0]).toBe(0);
  });

  it('runs 1 time for 2 clicks', async () => {
    const r = setup();
    void r.flow.readImport(FILES.good);
    await settle();
    await answer(r, { counts: {} });
    void r.flow.runImport();
    void r.flow.runImport();
    expect(r.calls).toHaveLength(1);
    expect(r.draws).toBeGreaterThan(2);
  });

  /** An import that checked its file. */
  const ready = async () => {
    const r = setup();
    r.flow.enter('/import');
    void r.flow.readImport(FILES.good);
    await settle();
    await answer(r, { counts: {} });
    r.draws = 0;
    void r.flow.runImport();
    expect([r.calls[0].fields.dryRun, r.draws, r.flow.ui.import.busy]).toEqual([false, 1, true]);
    return r;
  };

  it('ends with its result', async () => {
    const r = await ready();
    await answer(r, { counts: { items: 1 } });
    expect(r.flow.ui.import).toMatchObject({ busy: false, done: true, reply: { counts: { items: 1 } } });
    expect([r.log, r.draws]).toEqual([['refresh'], 2]);
  });

  it('shows its error on the page, or as a message on another page', async () => {
    const r = await ready();
    await answer(r, NO);
    expect([r.flow.ui.import.error, r.flow.ui.import.busy, r.log]).toEqual(['no', false, []]);
    void r.flow.runImport();
    expect(r.flow.ui.import.error).toBe('');
    r.flow.enter('/items');
    await answer(r, NO);
    expect(r.log).toEqual(['toast no']);
  });
});
