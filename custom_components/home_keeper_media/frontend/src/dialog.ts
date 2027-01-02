// The state of an open dialog, and each step that changes it.
//
// A step gives a new state and changes nothing else. A reply can come late: after the user
// closed the dialog, or started a new search. So a reply has the `id` of its dialog and the
// number of its search, and a reply that is too late changes nothing.

import type { Values } from './dom';
import type { LookupResult } from './types';
import { changedNames, type Index } from './utils';

export type Dialog =
  | { kind: 'item'; id: string | null }
  /** Find the record of the lookup for an item. */
  | { kind: 'link'; id: string }
  | { kind: 'copy'; itemId: string; id: string | null; wished?: boolean }
  | { kind: 'move'; id: string }
  | { kind: 'set-shelf' }
  | { kind: 'lend'; copyId: string | null }
  | { kind: 'borrow' }
  | { kind: 'loan'; id: string }
  | { kind: 'wish'; id: string | null }
  | { kind: 'room'; id: string | null }
  | { kind: 'bookcase'; roomId: string; id: string | null }
  | { kind: 'shelf'; bookcaseId: string; id: string | null };

/** What the commands of a form added before one of them failed. A new try does not add it again. */
export interface Progress {
  /** The id of each new item, by its title and kind. */
  items: Map<string, string>;
  bookcase: string | null;
  /** The number of shelves in the new bookcase. */
  shelves: number;
}

export interface DialogState {
  id: number;
  dialog: Dialog;
  /** What the fields have now, by name. */
  values: Values;
  /** What the fields had at the start, by name. */
  initial: Values;
  busy: boolean;
  error: string;
  /** The field that the user must correct, with the text for it. */
  problem: { field: string; text: string } | null;
  /** The search in the lookup. `results` is null before the first search. */
  results: LookupResult[] | null;
  searching: boolean;
  /** The number of the last search. */
  search: number;
  picked: LookupResult | null;
  progress: Progress;
}

export const openDialog = (id: number, dialog: Dialog): DialogState => ({
  id,
  dialog,
  values: {},
  initial: {},
  busy: false,
  error: '',
  problem: null,
  results: null,
  searching: false,
  search: 0,
  picked: null,
  progress: { items: new Map(), bookcase: null, shelves: 0 },
});

/** The form is on the page with these first values. */
export const started = (state: DialogState, values: Values): DialogState => ({ ...state, values, initial: values });

/**
 * Keep what the user typed. A field that is not in the form now keeps its text. A new kind
 * drops the picked movie, because it is the record of a movie.
 */
export function typed(state: DialogState, values: Values): DialogState {
  const now = { ...state.values, ...values };
  return { ...state, values: now, picked: now.kind === state.values.kind ? state.picked : null };
}

/** The fields of the search. They are not data of the library. */
const SEARCH_FIELDS = ['query', 'query_year'];

/** True if the user loses something when the dialog closes. */
export function isDirty(state: DialogState): boolean {
  const blank = Object.fromEntries(Object.keys(state.values).map((name) => [name, '']));
  const names = changedNames({ ...blank, ...state.initial }, state.values);
  return state.picked !== null || names.some((name) => !SEARCH_FIELDS.includes(name));
}

// ── Lookup ───────────────────────────────────────────────────────────────────

/** A new search. The reply of an older one is then too late. */
export const startSearch = (state: DialogState): DialogState => ({
  ...state,
  searching: true,
  search: state.search + 1,
  results: null,
  error: '',
});

/** The reply of search *search* in dialog *id*. */
export function searchReply(
  state: DialogState | null,
  id: number,
  search: number,
  reply: { results: LookupResult[] } | { error: string },
): DialogState | null {
  if (state?.id !== id || state.search !== search) return state;
  return { ...state, searching: false, ...reply };
}

export const resultKey = (result: LookupResult): string => `${result.ref.source}:${result.ref.id}`;

/** Select the result with this key, or none for null. */
export function pick(state: DialogState, key: string | null): DialogState {
  if (key === null) return { ...state, picked: null };
  const picked = state.results?.find((result) => resultKey(result) === key);
  return picked ? { ...state, picked } : state;
}

// ── Send ─────────────────────────────────────────────────────────────────────

export const startSend = (state: DialogState): DialogState => ({ ...state, busy: true, error: '', problem: null });

/** What stops a form: an error of a command, or a field that the user must correct. */
export type Failure = { error: string } | { problem: { field: string; text: string } };

/** The commands of dialog *id* failed. The form stays with its text. */
export function sendFailed(state: DialogState | null, id: number, failure: Failure): DialogState | null {
  return state?.id === id ? { ...state, busy: false, ...failure } : state;
}

// ── A new state of the library ───────────────────────────────────────────────

/** True if another user deleted the record of the dialog. */
export function isGone(dialog: Dialog, idx: Index): boolean {
  const has = (rows: Map<string, unknown>, id: string | null): boolean => id === null || rows.has(id);
  switch (dialog.kind) {
    case 'item':
    case 'link':
    case 'wish':
      return !has(idx.item, dialog.id);
    case 'copy':
      return !has(idx.item, dialog.itemId) || !has(idx.copy, dialog.id);
    case 'move':
      return !has(idx.copy, dialog.id);
    case 'lend':
      return !has(idx.copy, dialog.copyId);
    case 'loan':
      return !has(idx.loan, dialog.id);
    case 'room':
      return !has(idx.room, dialog.id);
    case 'bookcase':
      return !has(idx.room, dialog.roomId) || !has(idx.bookcase, dialog.id);
    case 'shelf':
      return !has(idx.bookcase, dialog.bookcaseId) || !has(idx.shelf, dialog.id);
    case 'set-shelf':
    case 'borrow':
      return false;
  }
}
