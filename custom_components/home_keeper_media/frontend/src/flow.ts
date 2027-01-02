// What the tab does with its commands, and with their replies.
//
// A reply can come late: after the user went to another page, closed the dialog or opened
// another one, and after another user deleted the record. A second click can come before the
// first reply. The rules for this are here. The class knows no element and no Home Assistant:
// `tab.ts` gives it the functions of `FlowPort`. `test/flow.model.test.js` runs it with each
// order of events.

import { canImport, MAX_FILE_BYTES, type Fields } from './api';
import * as dialogs from './dialog';
import type { Dialog, DialogState } from './dialog';
import type { Values } from './dom';
import { FieldError, sendForm } from './forms';
import { t } from './i18n';
import { enterPage, firstPage, freshImport, samePage, type Page } from './page';
import type { ImportState, UiState } from './tab-types';
import type { ImportReply, Lib, LookupResult } from './types';
import { readNumber, rowOf, type Index } from './utils';

/**
 * The mark of a record: an item, or the status of a person for an item. The render puts it
 * on the page as `data-of`, and each save uses it. Chrome sends `change` when a render
 * removes the field that has the focus. The page or the person can be another one then.
 */
export const markOf = (itemId: string, personId = ''): string => (personId ? `${itemId} ${personId}` : itemId);

export function readMark(mark: string): { itemId: string; personId: string } {
  const [itemId, ...person] = mark.split(' ');
  return { itemId, personId: person.join(' ') };
}

/** What the class needs from the tab. */
export interface FlowPort {
  call<T = Record<string, unknown>>(command: string, fields: Fields): Promise<T>;
  lookup(query: string, year: number | null): Promise<LookupResult[]>;
  importData: (document: unknown, dryRun: boolean) => Promise<ImportReply>;
  /** The text of an error in the language of the user. */
  errorText(err: unknown): Promise<string>;
  /** Read the state of the library again. */
  refresh(): void;
  go(path: string, replace: boolean): void;
  toast(text: string): void;
  /** The fields that the form on the page has now, or null for no form. */
  values(): Values | null;
  /** The text in the editor of notes, or null for no editor on the page. */
  notes(): string | null;
  drawPage(): void;
  /** Draw the dialog, or take it off the page. */
  drawDialog(): void;
  /** The dialog closed. The keyboard goes back to the control that opened it. */
  closed(): void;
  /** Give the keyboard to the field *name* of the dialog. */
  focusField(name: string): void;
}

/** The file that the user selected. */
export type ImportFile = Pick<File, 'name' | 'size' | 'text'>;

export class Flow {
  page: Page = firstPage();
  dialog: DialogState | null = null;
  lib: Lib | null = null;
  idx: Index | null = null;
  private _dialogId = 0;
  private _editorId = 0;
  /** The last command that has no reply yet. */
  private _last: { key: string } | null = null;

  constructor(private readonly _port: FlowPort) {}

  get ui(): UiState {
    return this.page.ui;
  }

  // ── Pages and data ─────────────────────────────────────────────────────────

  /** Go to the page of an address. The result is false if only the filters are different. */
  enter(path: string): boolean {
    const { page, moved } = enterPage(this.page, path);
    this.page = page;
    if (moved && this.dialog) this.close();
    return moved;
  }

  /** The library has a new state. */
  show(lib: Lib, idx: Index): void {
    this.lib = lib;
    this.idx = idx;
    // A form for a record that is gone can only give an error. A form that sends now gets
    // its own reply.
    if (this.dialog && !this.dialog.busy && this._isGone(this.dialog)) {
      this.close();
      this._port.toast(t('dialog.gone'));
    }
    this._port.drawPage();
  }

  private _isGone(state: DialogState): boolean {
    return dialogs.isGone(state.dialog, this.idx!);
  }

  // ── Commands of a page ─────────────────────────────────────────────────────

  /** Send a command, and show *okText* or the error. The result is true if it worked. */
  async run(command: string, fields: Fields, okText = ''): Promise<boolean> {
    // The same command as the last one is a second click.
    const key = JSON.stringify([command, fields]);
    if (key === this._last?.key) return false;
    const mine = { key };
    this._last = mine;
    try {
      await this._port.call(command, fields);
    } catch (err) {
      this._port.toast(await this._port.errorText(err));
      // Show the stored values again, not the change that failed.
      this._port.drawPage();
      return false;
    } finally {
      if (this._last === mine) this._last = null;
    }
    if (okText) this._port.toast(okText);
    this._port.refresh();
    return true;
  }

  /** Run a command that deletes the record of this page. If it works, go to *path*. */
  async runThen(command: string, fields: Fields, path: string): Promise<void> {
    const from = this.page.route;
    // The user can go to another page during the call.
    if ((await this.run(command, fields)) && samePage(from, this.page.route)) this._port.go(path, true);
  }

  /** Save fields of the status that *mark* names. */
  async setStatus(mark: string, fields: Fields): Promise<boolean> {
    const { itemId, personId } = readMark(mark);
    if (!personId || !this.idx!.item.has(itemId)) return false;
    return this.run('set_status', { item_id: itemId, person_id: personId, ...fields });
  }

  /** Set the status or the rating. A second click takes it away, and the other fields stay. */
  async toggleStatus(mark: string, name: 'status' | 'rating', value: string | number): Promise<boolean> {
    const { itemId, personId } = readMark(mark);
    const item = this.idx!.item.get(itemId);
    const now = item && rowOf(item, personId)?.[name];
    return this.setStatus(mark, { [name]: now === value ? null : value });
  }

  /** Show the shared or the private notes. */
  showNotes(tab: UiState['notesTab']): void {
    this.ui.notesTab = tab;
    this.closeNotes();
  }

  /** Open an editor for the notes. Each one has a number, so a late reply finds its own. */
  editNotes(): void {
    this._editorId += 1;
    this.ui.editor = this._editorId;
    this._port.drawPage();
    this.ui.notesBefore = this._port.notes() ?? '';
  }

  closeNotes(): void {
    this.ui.editor = 0;
    this._port.drawPage();
  }

  /** Save the text of the editor of notes. If the save fails, the text stays in the editor. */
  async saveNotes(itemId: string, text: string): Promise<void> {
    const { ui } = this;
    const { editor, notesTab: tab } = ui;
    const me = this.lib!.me.person_id;
    const item = this.idx!.item.get(itemId);
    if (!item) return;
    // With no change of the user, the stored notes stay. Another person can have new ones.
    const saved =
      text === ui.notesBefore ||
      (tab === 'shared' || !me
        ? await this.run('update_item', { item_id: itemId, notes: text })
        : await this.run('set_status', {
            item_id: itemId,
            person_id: me,
            private_notes: text,
            // A note on a new item is not a wish to see it.
            ...(rowOf(item, me) ? {} : { status: null }),
          }));
    // The user can open another editor or another page during the call.
    if (!saved || this.ui.editor !== editor) return;
    // Text that the user typed during the call is not saved.
    if ((this._port.notes() ?? text) === text) this.closeNotes();
    else ui.notesBefore = text;
  }

  // ── Dialogs ────────────────────────────────────────────────────────────────

  /** Open a dialog. Another open dialog can have text of the user, so it stays. */
  open(dialog: Dialog): boolean {
    if (this.dialog) return false;
    this._dialogId += 1;
    this.dialog = dialogs.openDialog(this._dialogId, dialog);
    this._port.drawDialog();
    const values = this._port.values();
    if (!values) this.dialog = null;
    else this.dialog = dialogs.started(this.dialog, values);
    return Boolean(values);
  }

  /** Keep what the user typed, do a step of the dialog, and draw it again. */
  step(change: (state: DialogState) => DialogState | null = (state) => state): void {
    if (!this.dialog) return;
    this.dialog = change(dialogs.typed(this.dialog, this._port.values() ?? {}));
    this._port.drawDialog();
  }

  /** Keep what the user typed. */
  keep(): void {
    if (this.dialog) this.dialog = dialogs.typed(this.dialog, this._port.values() ?? {});
  }

  /** Keep the title that the user typed. The choice between items with the old title is gone. */
  retitle(): void {
    if (this.dialog) this.dialog = dialogs.typed(this.dialog, { ...this._port.values(), item_id: '' });
  }

  close(): void {
    this.dialog = null;
    this._port.drawDialog();
    this._port.closed();
  }

  /** True if the user loses something when the dialog closes. */
  isDirty(): boolean {
    return this.dialog !== null && dialogs.isDirty(dialogs.typed(this.dialog, this._port.values() ?? {}));
  }

  /** Search for the title in the lookup. */
  async search(): Promise<void> {
    const values = this._port.values();
    const query = String(values?.query ?? '').trim();
    if (!this.dialog || !query) return;
    this.step(dialogs.startSearch);
    const { id, search } = this.dialog;
    let reply: Parameters<typeof dialogs.searchReply>[3];
    try {
      reply = { results: await this._port.lookup(query, readNumber(values!.query_year) ?? null) };
    } catch (err) {
      reply = { error: await this._port.errorText(err) };
    }
    if (this.dialog?.id === id) this.step((state) => dialogs.searchReply(state, id, search, reply));
  }

  /** Send the form. */
  async submit(): Promise<void> {
    const values = this._port.values();
    if (!this.dialog || this.dialog.busy || !values) return;
    // Only the fields on the page count. The form of another kind can have left others.
    const state = { ...this.dialog, values };
    this.step(dialogs.startSend);
    try {
      const after = await sendForm(
        state,
        () => this.lib!,
        (command, fields) => this._port.call(command, fields),
        (n) => t('dialog.shelf_default', { n }),
      );
      // The user can close this dialog and open another one during the call.
      if (this.dialog?.id === state.id) {
        this.close();
        if (after) this._port.go(after, false);
      }
    } catch (err) {
      await this._failed(state, err);
    }
    // A command before an error can have changed the data.
    this._port.refresh();
  }

  private async _failed(state: DialogState, err: unknown): Promise<void> {
    if (err instanceof FieldError) {
      const problem = { field: err.field, text: t(err.key) };
      this.step((now) => dialogs.sendFailed(now, state.id, { problem }));
      this._port.focusField(err.field);
      return;
    }
    const error = await this._port.errorText(err);
    const open = this.dialog?.id === state.id;
    if (open && !this._isGone(state)) {
      this.step((now) => dialogs.sendFailed(now, state.id, { error }));
      return;
    }
    // There is no form for the text any more.
    if (open) this.close();
    this._port.toast(error);
  }

  // ── Import ─────────────────────────────────────────────────────────────────

  /** Read a file, and check it. This changes nothing in the library. */
  async readImport(file: ImportFile): Promise<void> {
    // The result of an import that runs now must stay on the page.
    if (this.ui.import.busy && this.ui.import.reply) return;
    const state: ImportState = { ...freshImport(), fileName: file.name, busy: true };
    this.ui.import = state;
    this._port.drawPage();
    try {
      if (file.size > MAX_FILE_BYTES) throw new Error('size');
      state.document = JSON.parse(await file.text());
      if (!state.document || typeof state.document !== 'object' || Array.isArray(state.document)) throw new Error('form');
      if (!canImport(state.document)) throw new Error('size');
    } catch {
      state.error = t('import.bad_file');
    }
    if (!state.error) await this._import(state, true);
    state.busy = false;
    this._port.drawPage();
  }

  /** Import the file that `readImport` checked. */
  async runImport(): Promise<void> {
    const state = this.ui.import;
    if (state.busy || state.done || !state.reply) return;
    Object.assign(state, { busy: true, error: '' });
    this._port.drawPage();
    state.done = await this._import(state, false);
    state.busy = false;
    if (state.done) this._port.refresh();
    // The user can go to another page during the import.
    else if (this.ui.import !== state) this._port.toast(state.error);
    this._port.drawPage();
  }

  private async _import(state: ImportState, dryRun: boolean): Promise<boolean> {
    try {
      state.reply = await this._port.importData(state.document, dryRun);
      return true;
    } catch (err) {
      state.error = await this._port.errorText(err);
      return false;
    }
  }
}
