// The element `home-keeper-media-tab`. The panel of Home Keeper loads it for
// `/home-keeper/media/...` and gives it `hass`, `narrow`, `route` and `host`.
//
// The address decides what the tab shows. Only the setter of `route` changes the view, and
// each move goes through `host.navigate`. A render makes the full markup of the view. 1
// listener for each event type reads the attributes `data-act`, `data-chg`, `data-input`
// and `data-form`.

import { accessOf } from './access';
import { MediaApi } from './api';
import { mountConfirm, type ConfirmContent, type ConfirmHandle } from './confirm-dialog';
import * as confirms from './confirm-specs';
import { pick, type Dialog } from './dialog';
import { forgetRender, holdFocus, readForm, recordOf, renderKeepFocus, watchPress, type Values } from './dom';
import { Flow, readMark } from './flow';
import { matchTitle } from './forms';
import { DrawGate, TypedChange } from './gate';
import { setLanguage, t } from './i18n';
import { Live } from './live';
import { ensureMarkdown, wireMarkdown } from './markdown';
import { tx, type Option } from './markup';
import { PAGE } from './page';
import { PosterSigner } from './poster-signer';
import { STYLES } from './styles';
import { borrowFormat, renderDialog, sameTitle } from './tab-dialogs';
import { renderImport } from './tab-import';
import { renderItem, renderItems } from './tab-items';
import { renderLoans, renderSettings, renderWishlist } from './tab-lists';
import { renderShelves } from './tab-shelves';
import type { UiState, ViewCtx } from './tab-types';
import { tmdbNotice } from './tmdb';
import type { HomeAssistant, Lib, RawState, TabHost } from './types';
import {
  buildIndex,
  buildPath,
  debounce,
  escapeHTML,
  normalizeState,
  parseRoute,
  readNumber,
  withQuery,
  type Index,
  type TabRoute,
} from './utils';

/**
 * The inputs for a file. They are outside the page, so a render while the file chooser of
 * the browser is open does not take the input away.
 */
const FILE_INPUTS = `<input type="file" accept="image/jpeg,image/png,image/webp" data-chg="poster-file" data-k="poster-file" hidden />
<input type="file" accept=".json,application/json" data-chg="import-file" data-k="import-file" hidden />`;

export class HomeKeeperMediaTab extends HTMLElement {
  private _hass?: HomeAssistant;
  private _api?: MediaApi;
  private _host: TabHost | null = null;
  /** The page, the open dialog and the library, with the rules for each late reply. */
  private readonly _flow = new Flow({
    call: (command, fields) => this._api!.call(command, fields),
    lookup: (query, year) => this._api!.lookup(query, year),
    importData: (document, dryRun) => this._api!.importData(document, dryRun),
    errorText: (err) => this._api!.errorText(err),
    refresh: () => void this._live.refresh(),
    go: (path, replace) => this._go(path, replace),
    toast: (text) => this._toast(text),
    values: () => this._values(),
    notes: () => this._main.querySelector<HTMLTextAreaElement>('[data-k="notes-text"]')?.value ?? null,
    drawPage: () => this._render(),
    drawDialog: () => this._renderDialog(),
    closed: () => this._gate.draw('focus', () => this._focus(this._opener)),
    focusField: (name) => this._gate.draw('focus', () => this._form?.querySelector<HTMLElement>(`[name="${CSS.escape(name)}"]`)?.focus()),
  });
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
  private readonly _signer = new PosterSigner();
  /** Each render goes through it, so a press always gets its click. */
  private readonly _gate = new DrawGate();
  private _stopPress: (() => void) | null = null;
  private readonly _typed = new TypedChange();
  /** The key of the control that opened the dialog. */
  private _opener = '';
  /** The item that gets the file. The user can go to another one while the file chooser is open. */
  private _posterItem = '';
  private _confirmHandle: ConfirmHandle | null = null;
  private _todoLoaded = false;
  private readonly _root: ShadowRoot;
  private readonly _main: HTMLElement;
  private readonly _dlg: HTMLElement;
  private readonly _search = debounce((q: string) => this._setFilter('q', q), 250);

  constructor() {
    super();
    this._root = this.attachShadow({ mode: 'open' });
    this._root.innerHTML = `<style>${STYLES}</style><div class="hkm-root" id="main"></div><div id="dlg"></div>${FILE_INPUTS}`;
    this._main = this._root.getElementById('main')!;
    this._dlg = this._root.getElementById('dlg')!;
    this._root.addEventListener('click', (ev) => this._onClick(ev as MouseEvent));
    this._root.addEventListener('change', (ev) => void this._onChange(ev));
    this._root.addEventListener('input', (ev) => this._onInput(ev));
    this._root.addEventListener('focusout', () => this._typed.flush());
    this._root.addEventListener('submit', (ev) => this._onSubmit(ev as SubmitEvent));
    this._root.addEventListener('keydown', (ev) => this._onKey(ev as KeyboardEvent));
  }

  private get _route(): TabRoute {
    return this._flow.page.route;
  }

  private get _ui(): UiState {
    return this._flow.ui;
  }

  private get _lib(): Lib | null {
    return this._flow.lib;
  }

  private get _idx(): Index | null {
    return this._flow.idx;
  }

  private get _listPath(): string {
    return this._flow.page.listPath;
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
    if (this._flow.enter(route.path)) {
      // The text of a search that waits is for the old page.
      this._search.cancel();
      this._closeConfirm(false);
    }
    this._render();
    void this._loadTodo();
  }
  get route(): { path: string } {
    return { path: buildPath(this._route) };
  }

  connectedCallback(): void {
    this._stopPress = watchPress(this._root, this._gate);
    this._start();
  }

  disconnectedCallback(): void {
    this._typed.flush();
    this._stopPress?.();
    this._gate.stop();
    this._closeConfirm(false);
    this._live.disconnect();
    this._signer.stop();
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
    const lib = normalizeState(raw);
    this._error = '';
    this._flow.show(lib, buildIndex(lib));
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
      listPath: this._listPath,
      areaName: (id) => this._hass?.areas?.[id]?.name ?? id,
      todoName: (id) => String(this._hass?.states?.[id]?.attributes.friendly_name ?? id),
    };
  }

  private _viewHtml(ctx: ViewCtx): string {
    switch (ctx.route.view) {
      case 'item':
        return renderItem(ctx, ctx.idx.item.get(ctx.route.id ?? ''));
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
        return ctx.can.edit ? `<div inert>${list}</div>${renderImport(ctx)}` : list;
      }
      default:
        return renderItems(ctx);
    }
  }

  /** Draw the page, or wait for the end of a press. */
  private _render(): void {
    this._gate.draw('page', () => this._draw());
  }

  private _draw(): void {
    const ctx = this._ctx();
    const error = this._error ? `<div class="hkm-error" role="alert">${escapeHTML(this._error)}</div>` : '';
    if (!ctx) {
      renderKeepFocus(this._root, this._main, error || `<div class="hkm-loading">${tx('common.loading')}</div>`);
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
    this._signer.wire(this._main, this._api!, () => this._render());
    // The button that opened the import is behind it now.
    if (moved && this._route.view === 'import') this._focus('import-pick');
  }

  /** Only the top layer gets the keyboard and the pointer. */
  private _setLayers(): void {
    this._main.toggleAttribute('inert', Boolean(this._flow.dialog || this._confirmHandle));
    this._dlg.toggleAttribute('inert', Boolean(this._confirmHandle));
  }

  /** Draw the open dialog, or wait for the end of a press. */
  private _renderDialog(): void {
    this._gate.draw('dialog', () => {
      // The user can change a field while the render waits.
      this._flow.keep();
      this._drawDialog();
    });
  }

  private _drawDialog(): void {
    const ctx = this._ctx();
    const areas = Object.values(this._hass?.areas ?? {})
      .map((area): Option => [area.area_id, area.name])
      .sort((a, b) => a[1].localeCompare(b[1]));
    const { dialog } = this._flow;
    renderKeepFocus(this._root, this._dlg, dialog && ctx ? renderDialog(ctx, dialog, areas) : '');
    this._setLayers();
  }

  private get _form(): HTMLFormElement | null {
    return this._dlg.querySelector('form');
  }

  /** The fields of the open dialog. The page can still show the dialog before it. */
  private _values(): Values | null {
    const form = this._form;
    return form && form.dataset.dialog === String(this._flow.dialog?.id) ? readForm(form) : null;
  }

  private _openDialog(dialog: Dialog): void {
    const opener = (this._root.activeElement as HTMLElement | null)?.dataset.k ?? '';
    if (!this._flow.open(dialog)) return;
    this._opener = opener;
    const first = '.hkm-dlg-body :is(input:not([type=checkbox]), select, textarea):not(:disabled)';
    (this._form!.querySelector<HTMLElement>(first) ?? this._form!.querySelector<HTMLElement>('[data-k="d-submit"]'))?.focus();
  }

  /** Close the dialog after Escape or a tap outside. Ask first if the user typed something. */
  private _leaveDialog(): void {
    if (this._flow.isDirty()) this._confirm(confirms.discardForm(), () => this._flow.close());
    else this._flow.close();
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
    this._setLayers();
  }

  private _closeConfirm(back: boolean, key = ''): void {
    this._confirmHandle?.close();
    this._confirmHandle = null;
    this._setLayers();
    if (back) this._focus(key);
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
      return;
    }
    const modal = this._root.querySelector<HTMLElement>('.hkm-dialog');
    if (!modal) return;
    if (ev.key === 'Tab') holdFocus(modal, ev);
    else if (ev.key === 'Escape') {
      ev.stopPropagation();
      if (this._flow.dialog) this._leaveDialog();
      else this._closeImport();
    }
  }

  private _onInput(ev: Event): void {
    const el = ev.target as HTMLInputElement;
    if (el.dataset?.input === 'q') this._search(el.value);
    if (el.dataset?.input === 'dialog-title') {
      this._flow.retitle();
      const ctx = this._ctx()!;
      const { values } = this._flow.dialog!;
      const fresh = this._dlg.querySelector<HTMLFieldSetElement>('[data-k="d-fresh"]')!;
      fresh.hidden = fresh.disabled = !matchTitle(ctx.lib.items, values).fresh;
      this._dlg.querySelector<HTMLElement>('[data-k="d-same"]')!.innerHTML = sameTitle(ctx, values);
      const format = this._dlg.querySelector<HTMLElement>('[data-k="d-format"]');
      if (format) format.innerHTML = borrowFormat(ctx, values);
      forgetRender(this._dlg);
    }
  }

  private async _onChange(ev: Event): Promise<void> {
    const el = ev.target as HTMLInputElement;
    const value = el.type === 'checkbox' ? el.checked : el.value;
    const key = el.dataset?.key ?? '';
    const id = el.dataset?.id ?? '';
    // The browser says what is wrong at a field with no correct number. Nothing goes out.
    const isNumber = el.type === 'number';
    if (isNumber && !el.reportValidity()) return;
    const number = isNumber ? (readNumber(value) ?? null) : null;
    switch (el.dataset?.chg) {
      case 'filter':
        this._setFilter(key, String(value));
        return;
      case 'dialog':
        this._flow.step();
        return;
      case 'status-person':
        this._ui.statusPerson = String(value) || null;
        this._render();
        return;
      case 'status-field':
        this._setStatus(el, key, isNumber ? (number ?? 0) : String(value) || null);
        return;
      case 'poster-file':
        this._pickedPoster(el);
        return;
      case 'wish-buy': {
        const wish = this._idx?.item.get(id)?.wishlist;
        if (wish) await this._flow.run('add_to_wishlist', { item_id: id, person_id: wish.person_id, buy: value });
        return;
      }
      case 'person': {
        const field = isNumber ? number : key === 'wishlist_todo' ? value || null : value;
        await this._flow.run('set_person_settings', { person_id: id, [key]: field }, t('settings.saved'));
        return;
      }
      case 'import-file': {
        const file = el.files?.[0];
        el.value = '';
        // The user can leave the import while the file chooser is open.
        if (file && this._route.view === 'import') await this._flow.readImport(file);
        return;
      }
    }
  }

  /** Save a field of a status. A date waits until the user stops to type. */
  private _setStatus(el: HTMLInputElement, key: string, value: number | string | null): void {
    const mark = recordOf(el);
    const isDate = el.type === 'date';
    const good = !isDate || el.validity.valid;
    // The browser says what is wrong with a date, and nothing goes out.
    this._typed.set(() => void (good ? this._flow.setStatus(mark, { [key]: value }) : el.reportValidity()), good);
    if (!isDate || el !== this._root.activeElement) this._typed.flush();
  }

  private _onSubmit(ev: SubmitEvent): void {
    ev.preventDefault();
    const form = ev.target as HTMLFormElement;
    if (form.dataset.form !== 'notes') void this._flow.submit();
    else void this._flow.saveNotes(readMark(recordOf(form)).itemId, String(readForm(form).text));
  }

  private async _act(act: string, el: HTMLElement): Promise<void> {
    const lib = this._lib;
    const idx = this._idx;
    if (!lib || !idx) return;
    const id = el.dataset.id ?? '';
    const value = el.dataset.value ?? '';
    const mark = recordOf(el);
    const { itemId, personId } = readMark(mark);
    const item = idx.item.get(itemId);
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
          const after = this._listPath;
          this._confirm(confirms.deleteItem(lib, item), () => this._flow.runThen('delete_item', { item_id: item.id }, after));
        }
        return;
      case 'link-item':
        if (item) this._openDialog({ kind: 'link', id: item.id });
        return;
      case 'refresh-item':
        if (item) await this._flow.run('refresh_item', { item_id: item.id }, t('lookup.refreshed'));
        return;
      case 'unlink-item':
        if (item) this._confirm(confirms.unlinkItem(item), () => this._flow.run('unlink_item', { item_id: item.id }));
        return;
      case 'pick-poster':
        if (item) {
          this._posterItem = item.id;
          this._root.querySelector<HTMLInputElement>('[data-k="poster-file"]')!.click();
        }
        return;
      case 'remove-poster':
        if (item) this._confirm(confirms.removePoster(item), () => this._flow.run('remove_poster', { item_id: item.id }));
        return;

      case 'set-status':
        await this._flow.toggleStatus(mark, 'status', value);
        return;
      case 'rate':
        await this._flow.toggleStatus(mark, 'rating', Number(value));
        return;
      case 'clear-status': {
        const person = idx.person.get(personId);
        if (item && person) {
          this._confirm(confirms.clearStatus(item, person), () => this._flow.run('clear_status', { item_id: item.id, person_id: person.id }));
        }
        return;
      }
      case 'notes-tab':
        this._flow.showNotes(value === 'private' ? 'private' : 'shared');
        return;
      case 'notes-edit':
        this._flow.editNotes();
        this._focus('notes-text');
        return;
      case 'notes-cancel':
        this._flow.closeNotes();
        this._focus('notes-edit');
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
        if (copy) this._confirm(confirms.deleteCopy(idx, copy), () => this._flow.run('delete_copy', { copy_id: id }));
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
        await this._flow.run('return_loan', { loan_id: id }, t('loan.returned_toast'));
        return;
      case 'reopen-loan':
        await this._flow.run('update_loan', { loan_id: id, returned: null }, t('loan.reopened_toast'));
        return;
      case 'delete-loan': {
        const loan = idx.loan.get(id);
        if (loan) this._confirm(confirms.deleteLoan(loan), () => this._flow.run('delete_loan', { loan_id: id }));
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
        if (wished) this._confirm(confirms.removeWish(wished), () => this._flow.run('remove_from_wishlist', { item_id: id }));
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
        if (room) this._confirm(confirms.deleteRoom(lib, idx, room), () => this._flow.runThen('delete_room', { room_id: id, force: true }, '/shelves'));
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
        if (bookcase) this._confirm(confirms.deleteBookcase(lib, idx, bookcase), () => this._flow.run('delete_bookcase', { bookcase_id: id, force: true }));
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
        if (shelf) this._confirm(confirms.deleteShelf(idx, shelf), () => this._flow.run('delete_shelf', { shelf_id: id, force: true }));
        return;
      }

      case 'dialog-close':
        this._flow.close();
        return;
      case 'dialog-leave':
      case 'dialog-scrim':
        this._leaveDialog();
        return;
      case 'lookup':
        await this._lookup();
        return;
      case 'lookup-pick':
        this._flow.step((state) => pick(state, value));
        this._focus('d-submit');
        return;
      case 'lookup-unpick':
        this._flow.step((state) => pick(state, null));
        this._focus('d-query');
        return;

      case 'export':
        await this._export();
        return;
      case 'import-pick':
        this._root.querySelector<HTMLInputElement>('[data-k="import-file"]')!.click();
        return;
      case 'import-run': {
        const { reply } = this._ui.import;
        if (reply) this._confirm(confirms.importFile(reply), () => this._flow.runImport());
        return;
      }
      case 'import-close':
      case 'import-scrim':
        this._closeImport();
        return;
    }
  }

  // ── Poster ─────────────────────────────────────────────────────────────────

  private _pickedPoster(input: HTMLInputElement): void {
    const file = input.files?.[0];
    const item = this._idx?.item.get(this._posterItem);
    this._posterItem = '';
    input.value = '';
    if (!item || !file) return;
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
    const year = this._form?.querySelector<HTMLInputElement>('[name="query_year"]');
    if (!year || year.reportValidity()) await this._flow.search();
  }

  // ── Import and export ──────────────────────────────────────────────────────

  private _closeImport(): void {
    this._go(this._listPath, true);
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
