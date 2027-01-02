// The element `home-keeper-media-tab`. The panel of Home Keeper loads it for
// `/home-keeper/media/...` and gives it `hass`, `narrow`, `route` and `host`.
//
// The address decides what the tab shows. Only the setter of `route` changes the view, and
// each move goes through `host.navigate`. A render makes the full markup of the view. 1
// listener for each event type reads the attributes `data-act`, `data-chg`, `data-input`
// and `data-form`.

import { accessOf, personFor } from './access';
import { MAX_IMPORT_BYTES, MediaApi, type Fields } from './api';
import { mountConfirm, type ConfirmContent, type ConfirmHandle } from './confirm-dialog';
import * as confirms from './confirm-specs';
import * as dialogs from './dialog';
import type { Dialog, DialogState } from './dialog';
import { readForm, renderKeepFocus } from './dom';
import { isNewTitle, sendForm } from './forms';
import { setLanguage, t } from './i18n';
import { Live } from './live';
import { ensureMarkdown, wireMarkdown } from './markdown';
import { tx, wirePosters, type Option } from './markup';
import { enterPage, firstPage, freshImport, PAGE, samePage, type Page } from './page';
import { STYLES } from './styles';
import { renderDialog } from './tab-dialogs';
import { renderImport } from './tab-import';
import { renderItem, renderItems } from './tab-items';
import { renderLoans, renderSettings, renderWishlist } from './tab-lists';
import { renderShelves } from './tab-shelves';
import type { ImportState, UiState, ViewCtx } from './tab-types';
import { tmdbNotice } from './tmdb';
import type { HomeAssistant, Item, Lib, RawState, TabHost } from './types';
import {
  buildIndex,
  buildPath,
  debounce,
  escapeHTML,
  normalizeState,
  numberOrNull,
  parseRoute,
  rowOf,
  withQuery,
  type Index,
  type TabRoute,
} from './utils';

export class HomeKeeperMediaTab extends HTMLElement {
  private _hass?: HomeAssistant;
  private _api?: MediaApi;
  private _host: TabHost | null = null;
  private _page: Page = firstPage();
  private _lib: Lib | null = null;
  private _idx: Index | null = null;
  private _error = '';
  private _lang = '';
  private readonly _live = new Live<RawState>({
    subscribe: (changed) => this._api!.subscribe(changed),
    onReady: (ready) => this._api!.onReady(ready),
    read: () => this._api!.getState(),
    show: (raw) => this._show(raw),
    fail: async (err) => {
      this._error = await this._api!.errorText(err);
      this._render();
    },
  });
  private _dialog: DialogState | null = null;
  private _dialogId = 0;
  private _opener = '';
  private _confirmHandle: ConfirmHandle | null = null;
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

  private get _route(): TabRoute {
    return this._page.route;
  }

  private get _ui(): UiState {
    return this._page.ui;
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
    if (first) this._start();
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
    const { page, moved } = enterPage(this._page, route.path);
    this._page = page;
    // The text of a search that waits is for the old page.
    if (moved) this._search.cancel();
    if (moved && this._dialog) this._closeDialog();
    if (moved) this._closeConfirm(false);
    this._render();
    void this._loadTodo();
  }
  get route(): { path: string } {
    return { path: buildPath(this._route) };
  }

  connectedCallback(): void {
    this._start();
  }

  disconnectedCallback(): void {
    this._closeConfirm(false);
    this._live.disconnect();
    this._search.cancel();
  }

  // ── Data ───────────────────────────────────────────────────────────────────

  /** Read the data while the tab is on the page. Home Keeper can move the element. */
  private _start(): void {
    if (!this._hass || !this.isConnected) return;
    this._render();
    void ensureMarkdown().then((ok) => ok && this._render());
    void this._live.connect();
  }

  private _show(raw: RawState): void {
    this._lib = normalizeState(raw);
    this._idx = buildIndex(this._lib);
    this._error = '';
    // A form for a record that is gone can only give an error.
    if (this._dialog && !this._dialog.busy && dialogs.isGone(this._dialog.dialog, this._idx)) {
      this._closeDialog();
      this._toast(t('dialog.gone'));
    }
    this._render();
    void this._loadTodo();
  }

  /** The to-do lists for the settings. Only an admin can read them. */
  private async _loadTodo(): Promise<void> {
    if (this._todoLoaded || this._route.view !== 'settings' || !this._lib || !accessOf(this._lib).edit) return;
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
    void this._live.refresh();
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
      can: accessOf(this._lib),
      currency: this._hass?.config?.currency ?? 'USD',
      ui: this._ui,
      listPath: this._page.listPath,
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
        const list = renderItems({ ...ctx, route: parseRoute(this._page.listPath) });
        return ctx.can.edit ? list + renderImport(ctx) : list;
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
    const notice = this._route.view !== 'settings' && ctx.lib.items.some((item) => item.ref) ? tmdbNotice(ctx.lib) : '';
    const moved = this._main.dataset.view !== this._route.view;
    this._main.dataset.view = this._route.view;
    renderKeepFocus(this._root, this._main, `${error}${this._viewHtml(ctx)}${notice}`);
    // On a phone, the row of the pages is wider than the screen. Show the open one.
    const bar = this._main.querySelector<HTMLElement>('.hkm-nav');
    const chip = bar?.querySelector<HTMLElement>('.on');
    if (moved && bar && chip) bar.scrollLeft = chip.offsetLeft - bar.offsetLeft - (bar.clientWidth - chip.offsetWidth) / 2;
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
    this._dialogId += 1;
    this._dialog = dialogs.openDialog(this._dialogId, dialog);
    this._renderDialog();
    if (!this._dialog || !this._form) return;
    this._dialog = dialogs.started(this._dialog, readForm(this._form));
    const first = '.hkm-dlg-body :is(input:not([type=checkbox]), select, textarea):not(:disabled)';
    (this._form.querySelector<HTMLElement>(first) ?? this._form.querySelector<HTMLElement>('[data-k="d-submit"]'))?.focus();
  }

  /** Keep what the user typed, do a step of the dialog, and draw it again. */
  private _stepDialog(step: (state: DialogState) => DialogState | null): void {
    if (!this._dialog) return;
    this._dialog = step(this._form ? dialogs.typed(this._dialog, readForm(this._form)) : this._dialog);
    this._renderDialog();
  }

  private _closeDialog(): void {
    this._dialog = null;
    this._renderDialog();
    this._focus(this._opener);
  }

  /** Close the dialog after Escape or a tap outside. Ask first if the user typed something. */
  private _leaveDialog(): void {
    if (!this._dialog || !this._form) return;
    this._dialog = dialogs.typed(this._dialog, readForm(this._form));
    if (dialogs.isDirty(this._dialog)) this._confirm(confirms.discardForm(), () => this._closeDialog());
    else this._closeDialog();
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
    const from = this._route;
    // The user can go to another page during the call.
    if ((await this._run(command, fields)) && samePage(from, this._route)) this._go(path, true);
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
      if (this._dialog) this._leaveDialog();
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
        this._stepDialog((state) => state);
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
        this._go(this._page.listPath, true);
        return;
      case 'filter':
        this._setFilter(el.dataset.key!, value);
        return;
      case 'clear-filters': {
        const { sort = '', view = '' } = this._route.query;
        this._search.cancel();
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
          const after = this._page.listPath;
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
        this._closeDialog();
        return;
      case 'dialog-leave':
      case 'dialog-scrim':
        this._leaveDialog();
        return;
      case 'lookup':
        await this._lookup();
        return;
      case 'lookup-pick':
        this._stepDialog((state) => dialogs.pick(state, value));
        this._focus('d-submit');
        return;
      case 'lookup-unpick':
        this._stepDialog((state) => dialogs.pick(state, null));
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
    return this._lib && personFor(this._lib, this._ui.statusPerson);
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
    const send = (): Promise<void> => this._uploadPoster(item.id, file);
    // The new picture deletes the old one of the user. A poster of the lookup can come back.
    if (item.poster_source === 'own') this._confirm(confirms.replacePoster(item), send);
    else void send();
  }

  private async _uploadPoster(itemId: string, file: File): Promise<void> {
    try {
      await this._api!.uploadPoster(itemId, file);
      this._toast(t('poster.saved'));
      void this._live.refresh();
    } catch (err) {
      this._toast(await this._api!.errorText(err));
    }
  }

  // ── Dialogs ────────────────────────────────────────────────────────────────

  private async _lookup(): Promise<void> {
    if (!this._dialog || !this._form) return;
    const values = readForm(this._form);
    const query = String(values.query ?? '').trim();
    if (!query) return;
    this._stepDialog(dialogs.startSearch);
    const { id, search } = this._dialog;
    let reply: Parameters<typeof dialogs.searchReply>[3];
    try {
      reply = { results: await this._api!.lookup(query, numberOrNull(values.query_year)) };
    } catch (err) {
      reply = { error: await this._api!.errorText(err) };
    }
    if (this._dialog?.id === id) this._stepDialog((state) => dialogs.searchReply(state, id, search, reply));
  }

  private async _submitDialog(form: HTMLFormElement): Promise<void> {
    if (!this._dialog || this._dialog.busy) return;
    const state = { ...this._dialog, values: readForm(form) };
    this._stepDialog(dialogs.startSend);
    try {
      const api = this._api!;
      const after = await sendForm(state, this._lib!, (command, fields) => api.call(command, fields), (n) => t('dialog.shelf_default', { n }));
      // The user can close this dialog and open another one during the call.
      if (this._dialog?.id === state.id) {
        this._closeDialog();
        if (after) this._go(after);
      }
    } catch (err) {
      const error = await this._api!.errorText(err);
      if (this._dialog?.id === state.id) this._stepDialog((now) => dialogs.sendFailed(now, state.id, error));
      else this._toast(error);
    }
    // A command before an error can have changed the data.
    void this._live.refresh();
  }

  // ── Import and export ──────────────────────────────────────────────────────

  private _closeImport(): void {
    this._go(this._page.listPath, true);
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
      void this._live.refresh();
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
      link.download = `home-keeper-media-${this._lib!.today}.json`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      if (reply.skipped.private_notes) this._toast(t('settings.export_notes', { n: reply.skipped.private_notes }));
    } catch (err) {
      this._toast(await this._api!.errorText(err));
    }
  }
}
