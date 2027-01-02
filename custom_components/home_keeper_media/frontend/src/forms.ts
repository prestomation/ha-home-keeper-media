// From the values of a form to the commands of the backend.
//
// Nothing here knows a page or Home Assistant. `call` sends 1 command. If a command fails,
// the form stays open, and `Progress` remembers what is there already.

import type { Fields } from './api';
import type { DialogState } from './dialog';
import type { Values } from './dom';
import type { Item, Kind, Lib } from './types';
import { buildPath, changedNames, itemsByTitle, readNumber, splitList } from './utils';

export type Call = <T = Record<string, unknown>>(command: string, fields: Fields) => Promise<T>;

const LIST_FIELDS = ['creators', 'directors', 'cast', 'genres', 'tags'];
const NUMBER_FIELDS = ['year', 'runtime'];
/** The fields that are in the section of a kind. */
const KIND_FIELDS: Record<string, string> = {
  original_title: 'movie',
  directors: 'movie',
  cast: 'movie',
  runtime: 'movie',
  label: 'other',
};

const textOf = (values: Values, name: string): string => String(values[name] ?? '').trim();

/**
 * A field that the user must correct or fill in. `sendForm` throws it before the first
 * command, so nothing is sent.
 */
export class FieldError extends Error {
  /** *key* is the text for the user. */
  constructor(readonly field: string, readonly key: string) {
    super(key);
  }
}

/** The number of a field. A text that is no clear number must not delete the old value. */
function numberOf(values: Values, name: string): number | null {
  const number = readNumber(values[name]);
  if (number === undefined) throw new FieldError(name, 'dialog.bad_number');
  return number;
}

/** The record that the user selected. An empty choice is an error. */
function chosen(values: Values, name: string): string {
  const id = textOf(values, name);
  if (!id) throw new FieldError(name, 'common.choose');
  return id;
}

/** The fields of an item, from the form. A field of a kind goes into its section. */
export function itemFields(values: Values, names: string[]): Fields {
  const out: Fields = {};
  for (const name of names) {
    const text = textOf(values, name);
    const value = LIST_FIELDS.includes(name) ? splitList(text) : NUMBER_FIELDS.includes(name) ? numberOf(values, name) : text;
    const section = KIND_FIELDS[name];
    if (section) out[section] = { ...(out[section] as Fields | undefined), [name]: value };
    else out[name] = value;
  }
  return out;
}

/** The fields of a copy, from the form. */
export function copyFields(values: Values, names: string[]): Fields {
  const out: Fields = {};
  for (const name of names) {
    const text = textOf(values, name);
    if (name === 'price' || name === 'value') out[name] = numberOf(values, name);
    else if (name === 'condition' || name === 'acquired' || name === 'shelf_id') out[name] = text || null;
    else out[name] = text;
  }
  return out;
}

/** The fields of a loan, from the form. */
export const loanFields = (values: Values, names: string[]): Fields =>
  Object.fromEntries(
    names.map((name) => [name, textOf(values, name) || (name === 'party' || name === 'note' ? '' : null)]),
  );

/** The fields of a place, from the form. */
const placeFields = (values: Values, names: string[]): Fields =>
  Object.fromEntries(names.map((name) => [name, textOf(values, name) || (name === 'area_id' ? null : '')]));

// ── The title of an item ─────────────────────────────────────────────────────

/** The choice of a new item, in a list of items with the same title. */
export const NEW_ITEM = 'new';

export interface TitleMatch {
  /** The items with the typed title. */
  same: Item[];
  /** The selected item, `NEW_ITEM`, or '' if the user must select. */
  choice: string;
  /** True if the form adds an item. Then it needs the kind. */
  fresh: boolean;
}

/** What the typed title means. 1 item with the title is the first choice, and the user sees it. */
export function matchTitle(items: Item[], values: Values): TitleMatch {
  const title = textOf(values, 'title');
  const same = itemsByTitle(items, title);
  const wanted = textOf(values, 'item_id');
  let choice = '';
  if (wanted) choice = wanted === NEW_ITEM || same.some((item) => item.id === wanted) ? wanted : '';
  else if (same.length === 1) choice = same[0].id;
  return { same, choice, fresh: Boolean(title) && (!same.length || choice === NEW_ITEM) };
}

/** The kind of the item of the form: of the item with the typed title, or of the new one. */
export function titleKind(items: Item[], values: Values): Kind {
  const { same, choice } = matchTitle(items, values);
  return same.find((item) => item.id === choice)?.kind ?? ((textOf(values, 'kind') || 'movie') as Kind);
}

/** The id of the item of the form. A new title adds an item, 1 time for each dialog. */
async function itemForTitle(state: DialogState, lib: Lib, call: Call): Promise<string> {
  const { values, progress } = state;
  const wanted = textOf(values, 'item_id');
  const { same } = matchTitle(lib.items, values);
  if (same.some((item) => item.id === wanted)) return wanted;
  const fields = itemFields(values, ['title', 'kind', ...(values.kind === 'other' ? ['label'] : [])]);
  const key = JSON.stringify(fields);
  const added = progress.items.get(key);
  if (added) return added;
  // The user did not see these items, or their choice is gone.
  if (same.length && wanted !== NEW_ITEM) throw new FieldError('item_id', 'common.choose');
  const { item } = await call<{ item: { id: string } }>('add_item', fields);
  progress.items.set(key, item.id);
  return item.id;
}

async function addItem({ values, picked }: DialogState, call: Call): Promise<string> {
  const movie = values.kind === 'movie';
  const fields = itemFields(
    // The form has 1 field for who made the item. Each kind has its own name for it.
    { ...values, [movie ? 'directors' : 'creators']: values.makers ?? '' },
    picked ? ['kind'] : ['kind', 'title', 'year', 'barcode', ...(movie ? ['directors'] : ['creators', 'label'])],
  );
  if (picked) fields.ref = picked.ref;
  if (values.own) fields.copy = { format: values.format, shelf_id: values.format === 'digital' ? null : values.shelf_id || null };
  const { item } = await call<{ item: { id: string } }>('add_item', fields);
  return buildPath({ view: 'item', id: item.id });
}

/** Add a bookcase with its shelves. A new try after an error goes on with the same bookcase. */
async function addBookcase(state: DialogState, roomId: string, call: Call, shelfName: (n: number) => string): Promise<void> {
  const { values, progress } = state;
  const fields = placeFields(values, ['name', 'note']);
  const wanted = numberOf(values, 'shelves') ?? 0;
  if (progress.bookcase) await call('update_bookcase', { bookcase_id: progress.bookcase, ...fields });
  else {
    const reply = await call<{ bookcase: { id: string } }>('add_bookcase', { room_id: roomId, ...fields });
    progress.bookcase = reply.bookcase.id;
  }
  while (progress.shelves < wanted) {
    const n = progress.shelves + 1;
    await call('add_shelf', { bookcase_id: progress.bookcase, name: shelfName(n) });
    progress.shelves = n;
  }
}

/**
 * Send the commands of a dialog. The result is the path to go to, or '' to stay. An edit
 * sends only the fields that the user changed. So a change of another person in the same
 * time stays, and the lookup keeps the fields that it filled. *now* gives the library, which
 * can change between 2 commands.
 */
export async function sendForm(state: DialogState, now: () => Lib, call: Call, shelfName: (n: number) => string): Promise<string> {
  const { dialog: d, values } = state;
  const text = (name: string): string => textOf(values, name);
  const changed = changedNames(state.initial, values);
  const loan = (names: string[]): Fields => loanFields(values, names);
  switch (d.kind) {
    case 'item':
      if (!d.id) return addItem(state, call);
      if (changed.length) await call('update_item', { item_id: d.id, ...itemFields(values, changed) });
      return '';
    case 'link':
      if (state.picked) await call('refresh_item', { item_id: d.id, ref: state.picked.ref });
      return '';
    case 'copy': {
      const fields = copyFields(values, d.id ? changed : Object.keys(values));
      if (values.format === 'digital' && ('format' in fields || 'shelf_id' in fields)) fields.shelf_id = null;
      if (!d.id) await call('add_copy', { item_id: d.itemId, ...fields, off_wishlist: d.wished });
      else if (Object.keys(fields).length) await call('update_copy', { copy_id: d.id, ...fields });
      return '';
    }
    case 'move':
      // With no new choice, the copy stays where another person put it in the same time.
      if (changed.length) await call('move_copy', { copy_id: d.id, shelf_id: text('shelf_id') || null });
      return '';
    case 'set-shelf': {
      const shelf_id = chosen(values, 'shelf_id');
      for (const [name, on] of Object.entries(values)) {
        // Another person can delete a copy or give it a shelf while the dialog is open.
        const copy = now().copies.find((row) => `copy:${row.id}` === name);
        if (on === true && copy && !copy.shelf_id && copy.format !== 'digital') await call('move_copy', { copy_id: copy.id, shelf_id });
      }
      return '';
    }
    case 'lend':
      await call('lend_copy', { copy_id: chosen(values, 'copy_id'), ...loan(['party', 'started', 'due', 'note']) });
      return '';
    case 'borrow': {
      const person = chosen(values, 'person_id');
      const itemId = await itemForTitle(state, now(), call);
      await call('borrow_item', { item_id: itemId, person_id: person, ...loan(['party', 'started', 'due', 'note', 'format']) });
      return '';
    }
    case 'loan':
      if (changed.length) await call('update_loan', { loan_id: d.id, ...loan(changed) });
      return '';
    case 'wish': {
      const person = chosen(values, 'person_id');
      const itemId = d.id ?? (await itemForTitle(state, now(), call));
      await call('add_to_wishlist', { item_id: itemId, person_id: person, buy: values.buy });
      return '';
    }
    case 'room': {
      if (d.id) {
        if (changed.length) await call('update_room', { room_id: d.id, ...placeFields(values, changed) });
        return '';
      }
      const { room } = await call<{ room: { id: string } }>('add_room', placeFields(values, ['name', 'area_id']));
      return buildPath({ view: 'shelves', id: room.id });
    }
    case 'bookcase':
      if (!d.id) await addBookcase(state, d.roomId, call, shelfName);
      else if (changed.length) await call('update_bookcase', { bookcase_id: d.id, ...placeFields(values, changed) });
      return '';
    case 'shelf':
      if (!d.id) await call('add_shelf', { bookcase_id: d.bookcaseId, name: text('name') });
      else if (changed.length) await call('update_shelf', { shelf_id: d.id, name: text('name') });
      return '';
  }
}
