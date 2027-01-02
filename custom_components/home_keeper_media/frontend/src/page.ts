// The page that the tab shows, and what a move to another page changes.

import type { ImportState, UiState } from './tab-types';
import { buildPath, parseRoute, type TabRoute } from './utils';

/** The number of items that the list adds at a time. */
export const PAGE = 240;

export const freshImport = (): ImportState => ({ fileName: '', document: null, reply: null, busy: false, error: '', done: false });

export const freshUi = (): UiState => ({
  limit: PAGE,
  notesTab: 'shared',
  editNotes: false,
  notesBefore: '',
  statusPerson: null,
  import: freshImport(),
  todoLists: [],
});

export interface Page {
  route: TabRoute;
  /** The path of the last list of items, with its filters. An item goes back to it. */
  listPath: string;
  ui: UiState;
}

export const firstPage = (): Page => ({ route: parseRoute(''), listPath: '/items', ui: freshUi() });

/**
 * The page for *path*. `moved` is true for another page, and false if only the filters are
 * different. A move closes the dialogs and the editors of the old page.
 */
export function enterPage(old: Page, path: string): { page: Page; moved: boolean } {
  const route = parseRoute(path);
  const listPath = route.view === 'items' ? buildPath(route) : old.listPath;
  const moved = route.view !== old.route.view || route.id !== old.route.id;
  if (!moved) return { page: { route, listPath, ui: old.ui }, moved };
  // The list keeps its length while an item is open.
  const keep = route.view === 'item' || old.route.view === 'item';
  const ui: UiState = {
    ...old.ui,
    limit: keep ? old.ui.limit : PAGE,
    editNotes: false,
    notesBefore: '',
    statusPerson: null,
    import: freshImport(),
  };
  return { page: { route, listPath, ui }, moved };
}

/** True if *a* and *b* show the same page. The filters can be different. */
export const samePage = (a: TabRoute, b: TabRoute): boolean => a.view === b.view && a.id === b.id;
