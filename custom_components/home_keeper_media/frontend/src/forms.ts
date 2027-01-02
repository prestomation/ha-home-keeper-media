// From the values of a form to the commands of the backend.
//
// Nothing here knows a page or Home Assistant. `call` sends 1 command. If a command fails,
// the form stays open, and `Progress` remembers what is there already.

import type { Fields } from './api';
import type { DialogState } from './dialog';
import type { Values } from './dom';
import type { Item, Lib } from './types';
import { buildPath, changedNames, itemByTitle, numberOrNull, splitList } from './utils';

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

/** The fields of an item, from the form. A field of a kind goes into its section. */
export function itemFields(values: Values, names: string[]): Fields {
  const out: Fields = {};
  for (const name of names) {
    const text = textOf(values, name);
    const value = LIST_FIELDS.includes(name) ? splitList(text) : NUMBER_FIELDS.includes(name) ? numberOrNull(text) : text;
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
    if (name === 'price' || name === 'value') out[name] = numberOrNull(text);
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

/** True if *title* is not the title of 1 item in the library. */
export const isNewTitle = (items: Item[], title: string): boolean => Boolean(title.trim()) && !itemByTitle(items, title);

/** The id of the item with the typed title. A new title adds an item, 1 time for each dialog. */
async function itemForTitle(state: DialogState, lib: Lib, call: Call): Promise<string> {
  const { values, progress } = state;
  const known = itemByTitle(lib.items, textOf(values, 'title'));
  if (known) return known.id;
  const fields = itemFields(values, ['title', 'kind', ...(values.kind === 'other' ? ['label'] : [])]);
  const key = JSON.stringify(fields);
  const added = progress.items.get(key);
  if (added) return added;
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
  const fields = { name: textOf(values, 'name'), note: textOf(values, 'note') };
  if (progress.bookcase) await call('update_bookcase', { bookcase_id: progress.bookcase, ...fields });
  else {
    const reply = await call<{ bookcase: { id: string } }>('add_bookcase', { room_id: roomId, ...fields });
    progress.bookcase = reply.bookcase.id;
  }
  const wanted = numberOrNull(textOf(values, 'shelves')) ?? 0;
  while (progress.shelves < wanted) {
    const n = progress.shelves + 1;
    await call('add_shelf', { bookcase_id: progress.bookcase, name: shelfName(n) });
    progress.shelves = n;
  }
}

/** Send the commands of a dialog. The result is the path to go to, or '' to stay. */
export async function sendForm(state: DialogState, lib: Lib, call: Call, shelfName: (n: number) => string): Promise<string> {
  const { dialog: d, values } = state;
  const text = (name: string): string => textOf(values, name);
  const changed = changedNames(state.initial, values);
  const loan = (names: string[]): Fields => loanFields(values, names);
  switch (d.kind) {
    case 'item':
      if (!d.id) return addItem(state, call);
      // Only the fields that the user changed go out. So a change of another person in the
      // same time stays, and the lookup keeps the fields that it filled.
      if (changed.length) await call('update_item', { item_id: d.id, ...itemFields(values, changed) });
      return '';
    case 'link':
      if (state.picked) await call('refresh_item', { item_id: d.id, ref: state.picked.ref });
      return '';
    case 'copy': {
      const fields = copyFields(values, d.id ? changed : Object.keys(values));
      if (values.format === 'digital') fields.shelf_id = null;
      if (d.id) await call('update_copy', { copy_id: d.id, ...fields });
      else await call('add_copy', { item_id: d.itemId, ...fields });
      return '';
    }
    case 'move':
      await call('move_copy', { copy_id: d.id, shelf_id: text('shelf_id') || null });
      return '';
    case 'set-shelf':
      for (const [name, on] of Object.entries(values)) {
        if (on === true) await call('move_copy', { copy_id: name.slice('copy:'.length), shelf_id: text('shelf_id') });
      }
      return '';
    case 'lend':
      await call('lend_copy', { copy_id: text('copy_id'), ...loan(['party', 'started', 'due', 'note']) });
      return '';
    case 'borrow': {
      const itemId = await itemForTitle(state, lib, call);
      await call('borrow_item', { item_id: itemId, person_id: text('person_id'), ...loan(['party', 'started', 'due', 'note', 'format']) });
      return '';
    }
    case 'loan':
      if (changed.length) await call('update_loan', { loan_id: d.id, ...loan(changed) });
      return '';
    case 'wish': {
      const itemId = d.id ?? (await itemForTitle(state, lib, call));
      await call('add_to_wishlist', { item_id: itemId, person_id: text('person_id'), buy: values.buy });
      return '';
    }
    case 'room': {
      const fields = { name: text('name'), area_id: text('area_id') || null };
      if (d.id) {
        await call('update_room', { room_id: d.id, ...fields });
        return '';
      }
      const { room } = await call<{ room: { id: string } }>('add_room', fields);
      return buildPath({ view: 'shelves', id: room.id });
    }
    case 'bookcase':
      if (d.id) await call('update_bookcase', { bookcase_id: d.id, name: text('name'), note: text('note') });
      else await addBookcase(state, d.roomId, call, shelfName);
      return '';
    case 'shelf': {
      const name = text('name');
      if (d.id) await call('update_shelf', { shelf_id: d.id, name });
      else await call('add_shelf', { bookcase_id: d.bookcaseId, name });
      return '';
    }
  }
}
