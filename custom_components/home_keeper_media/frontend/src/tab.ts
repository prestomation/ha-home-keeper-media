// The element `home-keeper-media-tab`. The panel of Home Keeper loads it for
// `/home-keeper/media/...` and gives it `hass`, `narrow`, `route` and `host`.
//
// The address decides what the tab shows. Only the setter of `route` changes the view, and
// each move goes through `host.navigate`. A render makes the full markup of the view. 1
// listener for each event type reads the attributes `data-act`, `data-chg`, `data-input`
// and `data-form`.

import { MAX_IMPORT_BYTES, MAX_POSTER_BYTES, MediaApi, POSTER_TYPES, type Fields } from './api';
import { mountConfirm, type ConfirmContent, type ConfirmHandle } from './confirm-dialog';
import * as confirms from './confirm-specs';
import { readForm, renderKeepFocus, type Values } from './dom';
import { setLanguage, t } from './i18n';
import { ensureMarkdown, wireMarkdown } from './markdown';
import { tx, wirePosters, type Option } from './markup';
import { STYLES } from './styles';
import { isNewTitle, newDialog, renderDialog, type Dialog, type DialogState } from './tab-dialogs';
import { renderImport } from './tab-import';
import { renderItem, renderItems } from './tab-items';
import { renderLoans, renderSettings, renderWishlist } from './tab-lists';
import { renderShelves } from './tab-shelves';
import type { ImportState, UiState, ViewCtx } from './tab-types';
import { tmdbNotice } from './tmdb';
import type { HomeAssistant, Item, Lib, TabHost } from './types';
import {
  buildIndex,
  buildPath,
  changedNames,
  debounce,
  escapeHTML,
  itemByTitle,
  normalizeState,
  numberOrNull,
  parseRoute,
  rowOf,
  splitList,
  todayISO,
  withQuery,
  type Index,
  type TabRoute,
} from './utils';

/** The number of items that the list adds at a time. */
const PAGE = 240;

const freshImport = (): ImportState => ({ fileName: '', document: null, reply: null, busy: false, error: '', done: false });

const freshUi = (): UiState => ({
  limit: PAGE,
  notesTab: 'shared',
  editNotes: false,
  statusPerson: null,
  import: freshImport(),
  todoLists: [],
});

/** The fields of a copy, from the form. */
function copyFields(values: Values, names: string[]): Fields {
  const out: Fields = {};
  for (const name of names) {
    const text = String(values[name]).trim();
    if (name === 'price' || name === 'value') out[name] = numberOrNull(text);
    else if (name === 'condition' || name === 'acquired' || name === 'shelf_id') out[name] = text || null;
    else out[name] = text;
  }
  return out;
}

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

/** The fields of an item, from the form. A field of a kind goes into its section. */
export function itemFields(values: Values, names: string[]): Fields {
  const out: Fields = {};
  for (const name of names) {
    const text = String(values[name]).trim();
    const value = LIST_FIELDS.includes(name) ? splitList(text) : NUMBER_FIELDS.includes(name) ? numberOrNull(text) : text;
    const section = KIND_FIELDS[name];
    if (section) out[section] = { ...(out[section] as Fields | undefined), [name]: value };
    else out[name] = value;
  }
  return out;
}

export class HomeKeeperMediaTab extends HTMLElement {
  private _hass?: HomeAssistant;
  private _api?: MediaApi;
  private _host: TabHost | null = null;
  private _route: TabRoute = parseRoute('');
  private _lib: Lib | null = null;
  private _idx: Index | null = null;
  private _error = '';
  private _lang = '';
  private _unsub?: () => void | Promise<void>;
  private _subscribing = false;
  private _refreshing: Promise<void> | null = null;
  private _again = false;
  private _ui: UiState = freshUi();
  private _dialog: DialogState | null = null;
  private _opener = '';
  private _confirmHandle: ConfirmHandle | null = null;
  private _listPath = '/items';
  private _todoLoaded = false;
  private readonly _root: ShadowRoot;
  private readonly _main: HTMLElement;
  private readonly _dlg: HTMLElement;
  private readonly _search = debounce((q: string) => this._setFilter('q', q), 250);

  constructor() {
    super();
    this._root = this.attachShadow({ mode: 'open' });
    this._root.innerHTML = `<style>${STYLES}</style><div class="hkm-root" id="main"></div><div id="dlg"></div>`;
    this._main = this._root.getElementById('main')!;
    this._dlg = this._root.getElementById('dlg')!;
    this._root.addEventListener('click', (ev) => this._onClick(ev as MouseEvent));
    this._root.addEventListener('change', (ev) => void this._onChange(ev));
    this._root.addEventListener('input', (ev) => this._onInput(ev));
    this._root.addEventListener('submit', (ev) => this._onSubmit(ev as SubmitEvent));
    this._root.addEventListener('keydown', (ev) => this._onKey(ev as KeyboardEvent));
  }

  // ── What Home Keeper gives ─────────────────────────────────────────────────

  set hass(hass: HomeAssistant) {
    const first = !this._hass;
    this._hass = hass;
    if (this._api) this._api.setHass(hass);
    else this._api = new MediaApi(hass);
    const lang = hass.locale?.language || hass.language || 'en';
    if (lang !== this._lang) {
      this._lang = lang;
      setLanguage(lang);
      if (!first) this._render();
    }
    if (first) void this._start();
  }
  get hass(): HomeAssistant | undefined {
    return this._hass;
  }

  set narrow(_value: boolean) {
    // The styles select the layout.
  }

  set host(host: TabHost | null) {
    this._host = host;
  }
  get host(): TabHost | null {
    return this._host;
  }

  set route(route: { path: string }) {
    const old = this._route;
    this._route = parseRoute(route.path);
    if (this._route.view === 'items') this._listPath = buildPath(this._route);
    if (old.view !== this._route.view || old.id !== this._route.id) {
      this._ui.editNotes = false;
      this._ui.statusPerson = null;
      this._ui.import = freshImport();
      // The list keeps its length while an item is open.
      if (this._route.view !== 'item' && old.view !== 'item') this._ui.limit = PAGE;
      if (this._dialog) this._closeDialog();
      this._closeConfirm(false);
    }
    this._render();
    void this._loadTodo();
  }
  get route(): { path: string } {
    return { path: buildPath(this._route) };
  }

  connectedCallback(): void {
    if (!this._hass || this._unsub) return;
    // Home Keeper can move the element. A change in that time did not get here.
    void this._subscribe().then(() => this._refresh());
  }

  disconnectedCallback(): void {
    this._closeConfirm(false);
    void this._unsub?.();
    this._unsub = undefined;
    this._search.cancel();
  }

  // ── Data ───────────────────────────────────────────────────────────────────

  private async _start(): Promise<void> {
    this._render();
    void ensureMarkdown().then((ok) => ok && this._render());
    // The subscription comes first, so no change between the 2 calls is lost.
    await this._subscribe();
    await this._refresh();
    void this._loadTodo();
  }

  private async _subscribe(): Promise<void> {
    if (this._unsub || this._subscribing) return;
    this._subscribing = true;
    try {
      this._unsub = await this._api!.subscribe(() => void this._refresh());
      // The element can leave the page while the subscription starts.
      if (!this.isConnected) {
        void this._unsub();
        this._unsub = undefined;
      }
    } catch {
      // The read that comes next shows the error.
    } finally {
      this._subscribing = false;
    }
  }

  /** Read the state. Calls during a read start 1 more read after it. */
  private _refresh(): Promise<void> {
    if (this._refreshing) {
      this._again = true;
      return this._refreshing;
    }
    this._refreshing = (async () => {
      do {
        this._again = false;
        try {
          this._lib = normalizeState(await this._api!.getState());
          this._idx = buildIndex(this._lib);
          this._error = '';
        } catch (err) {
          this._error = await this._api!.errorText(err);
        }
        this._render();
      } while (this._again);
    })().finally(() => {
      this._refreshing = null;
    });
    return this._refreshing;
  }

  /** The to-do lists for the settings. Only an admin can read them. */
  private async _loadTodo(): Promise<void> {
    if (this._todoLoaded || this._route.view !== 'settings' || !this._lib?.me.is_admin) return;
    this._todoLoaded = true;
    try {
      this._ui.todoLists = await this._api!.listTodoEntities();
      this._render();
    } catch {
      this._todoLoaded = false;
    }
  }

  /** Send a command, and show *okText* or the error. The result is true if it worked. */
  private async _run(command: string, fields: Fields, okText = ''): Promise<boolean> {
    try {
      await this._api!.call(command, fields);
    } catch (err) {
      this._toast(await this._api!.errorText(err));
      // Show the stored values again, not the change that failed.
      this._render();
      return false;
    }
    if (okText) this._toast(okText);
    void this._refresh();
    return true;
  }

  private _toast(text: string): void {
    this._host?.showToast(text);
  }

  // ── Moves ──────────────────────────────────────────────────────────────────

  private _go(path: string, replace = false): void {
    this._host?.navigate(path, { replace });
  }

  private _setFilter(key: string, value: string): void {
    this._ui.limit = PAGE;
    this._go(buildPath({ view: 'items', query: withQuery(this._route.query, key, value) }), true);
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  private _ctx(): ViewCtx | null {
    if (!this._lib || !this._idx) return null;
    return {
      lib: this._lib,
      idx: this._idx,
      route: this._route,
      me: this._lib.me.person_id,
      isAdmin: this._lib.me.is_admin,
      today: todayISO(new Date()),
      currency: this._hass?.config?.currency ?? 'USD',
      ui: this._ui,
      listPath: this._listPath,
      areaName: (id) => this._hass?.areas?.[id]?.name ?? id,
      todoName: (id) => String(this._hass?.states?.[id]?.attributes.friendly_name ?? id),
    };
  }

  private _viewHtml(ctx: ViewCtx): string {
    switch (ctx.route.view) {
      case 'item':
        return renderItem(ctx, this._item());
      case 'shelves':
        return renderShelves(ctx);
      case 'loans':
        return renderLoans(ctx);
      case 'wishlist':
        return renderWishlist(ctx);
      case 'settings':
        return renderSettings(ctx);
      case 'import': {
        const list = renderItems({ ...ctx, route: parseRoute(this._listPath) });
        return ctx.isAdmin ? list + renderImport(ctx) : list;
      }
      default:
        return renderItems(ctx);
    }
  }

  private _render(): void {
    const ctx = this._ctx();
    const error = this._error ? `<div class="hkm-error" role="alert">${escapeHTML(this._error)}</div>` : '';
    if (!ctx) {
      this._main.innerHTML = error || `<div class="hkm-loading">${tx('common.loading')}</div>`;
      return;
    }
    // The settings have the notice at all times.
    const notice = this._route.view !== 'settings' && ctx.lib.items.some((item) => item.ref) ? tmdbNotice() : '';
    this._main.dataset.view = this._route.view;
    renderKeepFocus(this._root, this._main, `${error}${this._viewHtml(ctx)}${notice}`);
    wireMarkdown(this._main);
    wirePosters(this._main, this._api!, () => this._render());
  }

  /** Draw the open dialog with the values that the user typed. */
  private _renderDialog(): void {
    const ctx = this._ctx();
    const areas = Object.values(this._hass?.areas ?? {})
      .map((area): Option => [area.area_id, area.name])
      .sort((a, b) => a[1].localeCompare(b[1]));
    const html = this._dialog && ctx ? renderDialog(ctx, this._dialog, areas) : '';
    if (!html) this._dialog = null;
    renderKeepFocus(this._root, this._dlg, html);
  }

  private get _form(): HTMLFormElement | null {
    return this._dlg.querySelector('form');
  }

  private _openDialog(dialog: Dialog): void {
    this._opener = (this._root.activeElement as HTMLElement | null)?.dataset.k ?? '';
    const state = newDialog(dialog);
    this._dialog = state;
    this._renderDialog();
    if (!this._form) return;
    state.initial = readForm(this._form);
    const first = '.hkm-dlg-body :is(input:not([type=checkbox]), select, textarea):not(:disabled)';
    (this._form.querySelector<HTMLElement>(first) ?? this._form.querySelector<HTMLElement>('[data-k="d-submit"]'))?.focus();
  }

  /** Keep what the user typed, change the state of the dialog, and draw it again. */
  private _updateDialog(state: DialogState, change: Partial<DialogState>): void {
    if (this._dialog !== state) return;
    if (this._form) state.values = { ...state.values, ...readForm(this._form) };
    Object.assign(state, change);
    this._renderDialog();
  }

  private _closeDialog(): void {
    this._dialog = null;
    this._renderDialog();
    this._focus(this._opener);
  }

  /** Give the keyboard to the control with the key *k*. */
  private _focus(k: string): void {
    if (k) this._root.querySelector<HTMLElement>(`[data-k="${CSS.escape(k)}"]`)?.focus();
  }

  /**
   * Ask before an action that deletes, removes or replaces data. Each such action of the
   * tab goes through here, and `test/destructive-scan-parity.test.js` checks that. *run*
   * starts only after the confirm button.
   */
  private _confirm(content: ConfirmContent, run: () => Promise<unknown> | void): void {
    this._closeConfirm(false);
    const key = (this._root.activeElement as HTMLElement | null)?.dataset.k ?? '';
    this._confirmHandle = mountConfirm(this._root, content, {
      onCancel: () => this._closeConfirm(true, key),
      onConfirm: () => {
        this._closeConfirm(false);
        void run();
      },
    });
  }

  private _closeConfirm(back: boolean, key = ''): void {
    this._confirmHandle?.close();
    this._confirmHandle = null;
    if (back) this._focus(key);
  }

  /** Run a command that deletes the record of this page. If it works, go to *path*. */
  private async _runThen(command: string, fields: Fields, path: string): Promise<void> {
    if (await this._run(command, fields)) this._go(path, true);
  }

  // ── Events ─────────────────────────────────────────────────────────────────

  private _onClick(ev: MouseEvent): void {
    const target = ev.target as HTMLElement;
    const el = target.closest<HTMLElement>('[data-act]');
    if (!el) return;
    const act = el.dataset.act!;
    if (act.endsWith('scrim') && el !== target) return;
    if (el.tagName === 'A') {
      // A click with a key or another button is for the browser.
      if (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey || ev.button !== 0) return;
      ev.preventDefault();
    }
    void this._act(act, el);
  }

  private _onKey(ev: KeyboardEvent): void {
    const el = ev.target as HTMLElement;
    if (ev.key === 'Enter' && el.dataset?.enter) {
      // Enter in the search of a dialog starts the search, not the dialog.
      ev.preventDefault();
      void this._act(el.dataset.enter, el);
    } else if (ev.key === 'Escape' && (this._dialog || this._route.view === 'import')) {
      ev.stopPropagation();
      if (this._dialog) this._closeDialog();
      else this._closeImport();
    }
  }

  private _onInput(ev: Event): void {
    const el = ev.target as HTMLInputElement;
    if (el.dataset?.input === 'q') this._search(el.value);
    if (el.dataset?.input === 'dialog-title') {
      const fresh = this._dlg.querySelector<HTMLFieldSetElement>('[data-k="d-fresh"]');
      if (fresh && this._lib) fresh.hidden = fresh.disabled = !isNewTitle(this._lib.items, el.value);
    }
  }

  private async _onChange(ev: Event): Promise<void> {
    const el = ev.target as HTMLInputElement;
    const value = el.type === 'checkbox' ? el.checked : el.value;
    const key = el.dataset?.key ?? '';
    const id = el.dataset?.id ?? '';
    switch (el.dataset?.chg) {
      case 'filter':
        this._setFilter(key, String(value));
        return;
      case 'dialog':
        if (this._dialog) this._updateDialog(this._dialog, {});
        return;
      case 'status-person':
        this._ui.statusPerson = String(value) || null;
        this._render();
        return;
      case 'status-field':
        await this._setStatus({ [key]: key === 'times' ? (numberOrNull(value) ?? 0) : String(value) || null });
        return;
      case 'poster-file':
        this._pickedPoster(el);
        return;
      case 'wish-buy': {
        const wish = this._idx?.item.get(id)?.wishlist;
        if (wish) await this._run('add_to_wishlist', { item_id: id, person_id: wish.person_id, buy: value });
        return;
      }
      case 'person': {
        const field = key === 'yearly_goal' ? numberOrNull(value) : key === 'wishlist_todo' ? value || null : value;
        await this._run('set_person_settings', { person_id: id, [key]: field }, t('settings.saved'));
        return;
      }
      case 'import-file':
        await this._readImport(el);
        return;
    }
  }

  private _onSubmit(ev: SubmitEvent): void {
    ev.preventDefault();
    const form = ev.target as HTMLFormElement;
    if (form.dataset.form === 'notes') void this._saveNotes(form);
    else void this._submitDialog(form);
  }

  private _item(): Item | undefined {
    return this._idx?.item.get(this._route.id ?? '');
  }

  private async _act(act: string, el: HTMLElement): Promise<void> {
    const lib = this._lib;
    const idx = this._idx;
    if (!lib || !idx) return;
    const id = el.dataset.id ?? '';
    const value = el.dataset.value ?? '';
    const item = this._item();
    switch (act) {
      case 'nav':
        this._go(el.dataset.path!, el.dataset.replace === '1');
        return;
      case 'back':
        this._go(this._listPath, true);
        return;
      case 'filter':
        this._setFilter(el.dataset.key!, value);
        return;
      case 'clear-filters': {
        const { sort = '', view = '' } = this._route.query;
        this._go(buildPath({ view: 'items', query: { sort, view } }), true);
        return;
      }
      case 'more':
        this._ui.limit += PAGE;
        this._render();
        return;

      case 'add-item':
        this._openDialog({ kind: 'item', id: null });
        return;
      case 'edit-item':
        if (item) this._openDialog({ kind: 'item', id: item.id });
        return;
      case 'delete-item':
        if (item) {
          const after = this._listPath;
          this._confirm(confirms.deleteItem(lib, item), () => this._runThen('delete_item', { item_id: item.id }, after));
        }
        return;
      case 'link-item':
        if (item) this._openDialog({ kind: 'link', id: item.id });
        return;
      case 'refresh-item':
        if (item) await this._run('refresh_item', { item_id: item.id }, t('lookup.refreshed'));
        return;
      case 'unlink-item':
        if (item) this._confirm(confirms.unlinkItem(item), () => this._run('unlink_item', { item_id: item.id }));
        return;
      case 'pick-poster':
        this._main.querySelector<HTMLInputElement>('[data-k="poster-file"]')?.click();
        return;
      case 'remove-poster':
        if (item) this._confirm(confirms.removePoster(item), () => this._run('remove_poster', { item_id: item.id }));
        return;

      case 'set-status':
        // A second click takes the status away. The rating, the dates and the notes stay.
        await this._setStatus({ status: item && rowOf(item, this._statusPerson())?.status === value ? null : value });
        return;
      case 'rate':
        await this._setStatus({ rating: item && rowOf(item, this._statusPerson())?.rating === Number(value) ? null : Number(value) });
        return;
      case 'clear-status': {
        const person = idx.person.get(this._statusPerson() ?? '');
        if (item && person) {
          this._confirm(confirms.clearStatus(item, person), () => this._run('clear_status', { item_id: item.id, person_id: person.id }));
        }
        return;
      }
      case 'notes-tab':
        this._ui.notesTab = value === 'private' ? 'private' : 'shared';
        this._ui.editNotes = false;
        this._render();
        return;
      case 'notes-edit':
      case 'notes-cancel':
        this._ui.editNotes = act === 'notes-edit';
        this._render();
        this._focus(this._ui.editNotes ? 'notes-text' : 'notes-edit');
        return;

      case 'add-copy':
        if (item) this._openDialog({ kind: 'copy', itemId: item.id, id: null });
        return;
      case 'edit-copy': {
        const copy = idx.copy.get(id);
        if (copy) this._openDialog({ kind: 'copy', itemId: copy.item_id, id });
        return;
      }
      case 'move-copy':
        this._openDialog({ kind: 'move', id });
        return;
      case 'set-shelf':
        this._openDialog({ kind: 'set-shelf' });
        return;
      case 'delete-copy': {
        const copy = idx.copy.get(id);
        if (copy) this._confirm(confirms.deleteCopy(idx, copy), () => this._run('delete_copy', { copy_id: id }));
        return;
      }

      case 'lend':
        this._openDialog({ kind: 'lend', copyId: id || null });
        return;
      case 'borrow':
        this._openDialog({ kind: 'borrow' });
        return;
      case 'edit-loan':
        this._openDialog({ kind: 'loan', id });
        return;
      case 'return-loan':
        await this._run('return_loan', { loan_id: id }, t('loan.returned_toast'));
        return;
      case 'reopen-loan':
        await this._run('update_loan', { loan_id: id, returned: null }, t('loan.reopened_toast'));
        return;
      case 'delete-loan': {
        const loan = idx.loan.get(id);
        if (loan) this._confirm(confirms.deleteLoan(loan), () => this._run('delete_loan', { loan_id: id }));
        return;
      }

      case 'wish-add':
        this._openDialog({ kind: 'wish', id: null });
        return;
      case 'wish-this':
        if (item) this._openDialog({ kind: 'wish', id: item.id });
        return;
      case 'got-it':
        this._openDialog({ kind: 'copy', itemId: id, id: null, wished: true });
        return;
      case 'wish-remove': {
        const wished = idx.item.get(id);
        if (wished) this._confirm(confirms.removeWish(wished), () => this._run('remove_from_wishlist', { item_id: id }));
        return;
      }

      case 'add-room':
        this._openDialog({ kind: 'room', id: null });
        return;
      case 'edit-room':
        this._openDialog({ kind: 'room', id });
        return;
      case 'delete-room': {
        const room = idx.room.get(id);
        if (room) this._confirm(confirms.deleteRoom(lib, idx, room), () => this._runThen('delete_room', { room_id: id, force: true }, '/shelves'));
        return;
      }
      case 'add-bookcase':
        this._openDialog({ kind: 'bookcase', roomId: id, id: null });
        return;
      case 'edit-bookcase': {
        const bookcase = idx.bookcase.get(id);
        if (bookcase) this._openDialog({ kind: 'bookcase', roomId: bookcase.room_id, id });
        return;
      }
      case 'delete-bookcase': {
        const bookcase = idx.bookcase.get(id);
        if (bookcase) this._confirm(confirms.deleteBookcase(lib, idx, bookcase), () => this._run('delete_bookcase', { bookcase_id: id, force: true }));
        return;
      }
      case 'add-shelf':
        this._openDialog({ kind: 'shelf', bookcaseId: id, id: null });
        return;
      case 'edit-shelf': {
        const shelf = idx.shelf.get(id);
        if (shelf) this._openDialog({ kind: 'shelf', bookcaseId: shelf.bookcase_id, id });
        return;
      }
      case 'delete-shelf': {
        const shelf = idx.shelf.get(id);
        if (shelf) this._confirm(confirms.deleteShelf(idx, shelf), () => this._run('delete_shelf', { shelf_id: id, force: true }));
        return;
      }

      case 'dialog-close':
      case 'dialog-scrim':
        this._closeDialog();
        return;
      case 'lookup':
        await this._lookup();
        return;
      case 'lookup-pick': {
        const picked = this._dialog?.results?.find((r) => `${r.ref.source}:${r.ref.id}` === value);
        if (this._dialog && picked) this._updateDialog(this._dialog, { picked });
        this._focus('d-submit');
        return;
      }
      case 'lookup-unpick':
        if (this._dialog) this._updateDialog(this._dialog, { picked: null });
        this._focus('d-query');
        return;

      case 'export':
        await this._export();
        return;
      case 'import-pick':
        this._main.querySelector<HTMLInputElement>('[data-k="import-file"]')?.click();
        return;
      case 'import-run': {
        const { reply } = this._ui.import;
        if (reply) this._confirm(confirms.importFile(reply), () => this._runImport());
        return;
      }
      case 'import-close':
      case 'import-scrim':
        this._closeImport();
        return;
    }
  }

  // ── Status, notes and poster ───────────────────────────────────────────────

  private _statusPerson(): string | null {
    return this._ui.statusPerson ?? this._lib?.me.person_id ?? null;
  }

  private async _setStatus(fields: Fields): Promise<boolean> {
    const item = this._item();
    const person = this._statusPerson();
    return item && person ? this._run('set_status', { item_id: item.id, person_id: person, ...fields }) : false;
  }

  private async _saveNotes(form: HTMLFormElement): Promise<void> {
    const item = this._item();
    const me = this._lib?.me.person_id;
    if (!item) return;
    const text = String(readForm(form).text);
    const saved =
      this._ui.notesTab === 'shared' || !me
        ? await this._run('update_item', { item_id: item.id, notes: text })
        : await this._run('set_status', {
            item_id: item.id,
            person_id: me,
            private_notes: text,
            // A note on a new item is not a wish to see it.
            ...(rowOf(item, me) ? {} : { status: null }),
          });
    // If the save fails, the text stays in the editor.
    if (saved) this._ui.editNotes = false;
    this._render();
  }

  private _pickedPoster(input: HTMLInputElement): void {
    const item = this._item();
    const file = input.files?.[0];
    if (!item || !file) return;
    input.value = '';
    if (file.size > MAX_POSTER_BYTES || !POSTER_TYPES.includes(file.type)) {
      this._toast(t('poster.bad_file'));
      return;
    }
    const send = (): Promise<void> => this._uploadPoster(item.id, file);
    // The new picture deletes the old one of the user. A poster of the lookup can come back.
    if (item.poster_source === 'own') this._confirm(confirms.replacePoster(item), send);
    else void send();
  }

  private async _uploadPoster(itemId: string, file: File): Promise<void> {
    try {
      await this._api!.uploadPoster(itemId, file);
      this._toast(t('poster.saved'));
      void this._refresh();
    } catch (err) {
      this._toast(await this._api!.errorText(err));
    }
  }

  // ── Dialogs ────────────────────────────────────────────────────────────────

  private async _lookup(): Promise<void> {
    const state = this._dialog;
    if (!state || state.searching || !this._form) return;
    const values = readForm(this._form);
    const query = String(values.query ?? '').trim();
    if (!query) return;
    this._updateDialog(state, { searching: true, error: '', results: null });
    try {
      const results = await this._api!.lookup(query, numberOrNull(values.query_year));
      this._updateDialog(state, { searching: false, results });
    } catch (err) {
      this._updateDialog(state, { searching: false, error: await this._api!.errorText(err) });
    }
  }

  private async _submitDialog(form: HTMLFormElement): Promise<void> {
    const state = this._dialog;
    if (!state || state.busy) return;
    const values = readForm(form);
    this._updateDialog(state, { busy: true, error: '' });
    try {
      const after = await this._send(state, values);
      // The user can close this dialog and open another one during the call.
      if (this._dialog === state) this._closeDialog();
      void this._refresh();
      if (after) this._go(after);
    } catch (err) {
      const error = await this._api!.errorText(err);
      if (this._dialog === state) this._updateDialog(state, { busy: false, error });
      else this._toast(error);
      // A step before the error can have changed the data.
      void this._refresh();
    }
  }

  /** The id of the item with the typed title. A new title adds an item, 1 time for each dialog. */
  private async _itemForTitle(state: DialogState, values: Values): Promise<string> {
    const known = itemByTitle(this._lib!.items, String(values.title));
    if (known) return known.id;
    if (!state.addedId) {
      const names = ['title', 'kind', ...(values.kind === 'other' ? ['label'] : [])];
      const reply = await this._api!.call<{ item: Item }>('add_item', itemFields(values, names));
      state.addedId = reply.item.id;
    }
    return state.addedId;
  }

  /** Send the commands of a dialog. The result is the path to go to, if there is one. */
  private async _send(state: DialogState, values: Values): Promise<string | void> {
    const api = this._api!;
    const d = state.dialog;
    const text = (name: string): string => String(values[name] ?? '').trim();
    const changed = changedNames(state.initial, values);
    const loan = (names: string[]): Fields =>
      Object.fromEntries(names.map((name) => [name, name === 'party' || name === 'note' ? text(name) : text(name) || null]));
    switch (d.kind) {
      case 'item': {
        if (!d.id) return this._addItem(state, values);
        // Only the fields that the user changed go out. So a change of another person in
        // the same time stays, and the lookup keeps the fields that it filled.
        const names = changed.filter((name) => name in values);
        if (names.length) await api.call('update_item', { item_id: d.id, ...itemFields(values, names) });
        return;
      }
      case 'link':
        if (state.picked) await api.call('refresh_item', { item_id: d.id, ref: state.picked.ref });
        return;
      case 'copy': {
        const fields = copyFields(values, d.id ? changed : Object.keys(values));
        if (values.format === 'digital') fields.shelf_id = null;
        if (d.id) await api.call('update_copy', { copy_id: d.id, ...fields });
        else await api.call('add_copy', { item_id: d.itemId, ...fields });
        return;
      }
      case 'move':
        await api.call('move_copy', { copy_id: d.id, shelf_id: text('shelf_id') || null });
        return;
      case 'set-shelf':
        for (const [name, on] of Object.entries(values)) {
          if (on === true) await api.call('move_copy', { copy_id: name.slice('copy:'.length), shelf_id: text('shelf_id') });
        }
        return;
      case 'lend':
        await api.call('lend_copy', { copy_id: text('copy_id'), ...loan(['party', 'started', 'due', 'note']) });
        return;
      case 'borrow': {
        const itemId = await this._itemForTitle(state, values);
        await api.call('borrow_item', { item_id: itemId, person_id: text('person_id'), ...loan(['party', 'started', 'due', 'note', 'format']) });
        return;
      }
      case 'loan':
        if (changed.length) await api.call('update_loan', { loan_id: d.id, ...loan(changed) });
        return;
      case 'wish': {
        const itemId = d.id ?? (await this._itemForTitle(state, values));
        await api.call('add_to_wishlist', { item_id: itemId, person_id: text('person_id'), buy: values.buy });
        return;
      }
      case 'room': {
        const fields = { name: text('name'), area_id: text('area_id') || null };
        if (d.id) {
          await api.call('update_room', { room_id: d.id, ...fields });
          return;
        }
        const { room } = await api.call<{ room: { id: string } }>('add_room', { ...fields, order: this._lib!.rooms.length });
        return buildPath({ view: 'shelves', id: room.id });
      }
      case 'bookcase': {
        const fields = { name: text('name'), note: text('note') };
        if (d.id) {
          await api.call('update_bookcase', { bookcase_id: d.id, ...fields });
          return;
        }
        const order = this._lib!.bookcases.filter((row) => row.room_id === d.roomId).length;
        const { bookcase } = await api.call<{ bookcase: { id: string } }>('add_bookcase', { room_id: d.roomId, ...fields, order });
        for (let n = 1; n <= (numberOrNull(text('shelves')) ?? 0); n += 1) {
          await api.call('add_shelf', { bookcase_id: bookcase.id, name: t('dialog.shelf_default', { n }), order: n - 1 });
        }
        return;
      }
      case 'shelf': {
        const name = text('name');
        if (d.id) await api.call('update_shelf', { shelf_id: d.id, name });
        else {
          const order = this._lib!.shelves.filter((row) => row.bookcase_id === d.bookcaseId).length;
          await api.call('add_shelf', { bookcase_id: d.bookcaseId, name, order });
        }
      }
    }
  }

  private async _addItem(state: DialogState, values: Values): Promise<string> {
    const movie = values.kind === 'movie';
    const fields = itemFields(
      // The form has 1 field for who made the item. Each kind has its own name for it.
      { ...values, [movie ? 'directors' : 'creators']: values.makers ?? '' },
      state.picked ? ['kind'] : ['kind', 'title', 'year', 'barcode', ...(movie ? ['directors'] : ['creators', 'label'])],
    );
    if (state.picked) fields.ref = state.picked.ref;
    if (values.own) fields.copy = { format: values.format, shelf_id: values.format === 'digital' ? null : values.shelf_id || null };
    const { item } = await this._api!.call<{ item: Item }>('add_item', fields);
    return buildPath({ view: 'item', id: item.id });
  }

  // ── Import and export ──────────────────────────────────────────────────────

  private _closeImport(): void {
    this._go(this._listPath, true);
  }

  private async _readImport(input: HTMLInputElement): Promise<void> {
    const file = input.files?.[0];
    if (!file) return;
    input.value = '';
    const state: ImportState = { ...freshImport(), fileName: file.name };
    this._ui.import = state;
    try {
      if (file.size > MAX_IMPORT_BYTES) throw new Error('size');
      state.document = JSON.parse(await file.text());
      if (!state.document || typeof state.document !== 'object' || Array.isArray(state.document)) throw new Error('form');
    } catch {
      state.error = t('import.bad_file');
      this._render();
      return;
    }
    await this._dryRun(state);
  }

  /** Check the file. This changes nothing. */
  private async _dryRun(state: ImportState): Promise<void> {
    state.busy = true;
    this._render();
    try {
      state.reply = await this._api!.importData(state.document, true);
    } catch (err) {
      state.error = await this._api!.errorText(err);
    }
    state.busy = false;
    this._render();
  }

  private async _runImport(): Promise<void> {
    const state = this._ui.import;
    if (state.busy) return;
    state.busy = true;
    this._render();
    try {
      state.reply = await this._api!.importData(state.document, false);
      state.done = true;
      void this._refresh();
    } catch (err) {
      state.error = await this._api!.errorText(err);
    }
    state.busy = false;
    this._render();
  }

  private async _export(): Promise<void> {
    try {
      const reply = await this._api!.exportData();
      const url = URL.createObjectURL(new Blob([JSON.stringify(reply, null, 1)], { type: 'application/json' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = `home-keeper-media-${todayISO(new Date())}.json`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      if (reply.skipped.private_notes) this._toast(t('settings.export_notes', { n: reply.skipped.private_notes }));
    } catch (err) {
      this._toast(await this._api!.errorText(err));
    }
  }
}
