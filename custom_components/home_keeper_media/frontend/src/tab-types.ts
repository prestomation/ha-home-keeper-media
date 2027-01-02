// The state that the views of the tab read. A view is a function from `ViewCtx` to markup.

import type { Access } from './access';
import type { ImportReply, Lib } from './types';
import type { Index, TabRoute } from './utils';

export interface ImportState {
  fileName: string;
  document: unknown;
  /** The reply of the test run, or of the import if `done`. */
  reply: ImportReply | null;
  busy: boolean;
  error: string;
  done: boolean;
}

export interface UiState {
  /** The number of items that the list shows. */
  limit: number;
  notesTab: 'shared' | 'private';
  /** The number of the open editor of notes, or 0. */
  editor: number;
  /** The notes in the editor when it opened. */
  notesBefore: string;
  /** The person of the status section. Null is the user. */
  statusPerson: string | null;
  import: ImportState;
  todoLists: Array<{ entity_id: string; name: string }>;
}

export interface ViewCtx {
  lib: Lib;
  idx: Index;
  route: TabRoute;
  me: string | null;
  can: Access;
  currency: string;
  ui: UiState;
  /** The path of the list to go back to from an item. */
  listPath: string;
  areaName: (id: string) => string;
  todoName: (entityId: string) => string;
}
