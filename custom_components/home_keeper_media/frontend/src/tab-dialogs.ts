// The dialogs of the tab. Each one is a form, and `tab.ts` sends its values.
//
// A dialog keeps the typed values in `DialogState.values`. Each render reads them back, so
// a new kind, a result of the lookup or an error changes the form and loses no text.

import type { Values } from './dom';
import { t } from './i18n';
import { button, formatLabel, ICONS, options, peopleChoices, shelfChoices, tx, type Option } from './markup';
import { lookupHint } from './tab-lists';
import type { ViewCtx } from './tab-types';
import { tmdbNotice } from './tmdb';
import type { Copy, Item, Kind, LookupResult } from './types';
import { CONDITIONS, escapeHTML, formatsFor, itemByTitle, KINDS, locationLabel, usedLabels } from './utils';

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

export interface DialogState {
  dialog: Dialog;
  /** What the fields have now, by name. */
  values: Values;
  /** What the fields had at the start, by name. */
  initial: Values;
  busy: boolean;
  error: string;
  /** The search in the lookup. `results` is null before the first search. */
  results: LookupResult[] | null;
  searching: boolean;
  picked: LookupResult | null;
  /** An item that this dialog added before a later step failed. */
  addedId: string | null;
}

export function newDialog(dialog: Dialog): DialogState {
  return { dialog, values: {}, initial: {}, busy: false, error: '', results: null, searching: false, picked: null, addedId: null };
}

// ── Fields ───────────────────────────────────────────────────────────────────

/** Makes the fields of 1 form. Each one shows the typed value, or else its first value. */
class Form {
  constructor(private readonly values: Values) {}

  value(name: string, first: unknown = ''): string {
    return String(this.values[name] ?? first ?? '');
  }

  private wrap(name: string, label: string, input: string, cls: string): string {
    return `<label class="hkm-field ${cls}" data-field="${name}">${escapeHTML(label)}${input}</label>`;
  }

  text(name: string, label: string, first: unknown = '', attrs = '', cls = ''): string {
    return this.wrap(name, label, `<input name="${name}" data-k="d-${name}" autocomplete="off" value="${escapeHTML(this.value(name, first))}" ${attrs} />`, cls);
  }

  area(name: string, label: string, first: unknown, max: number): string {
    return this.wrap(name, label, `<textarea name="${name}" rows="4" maxlength="${max}" data-k="d-${name}">${escapeHTML(this.value(name, first))}</textarea>`, 'wide');
  }

  /** With *live*, a change draws the dialog again. */
  select(name: string, label: string, items: Option[], first: unknown = '', cls = '', live = false): string {
    return this.wrap(name, label, `<select name="${name}" data-k="d-${name}"${live ? ' data-chg="dialog"' : ''}>${options(items, this.value(name, first))}</select>`, cls);
  }

  check(name: string, label: string, first: boolean, hint = '', live = false): string {
    const on = this.values[name] ?? first;
    // A name can have the id of a copy in it.
    const safe = escapeHTML(name);
    return `<label class="hkm-check"><input type="checkbox" name="${safe}" data-k="d-${safe}"${live ? ' data-chg="dialog"' : ''}${on ? ' checked' : ''} /><span>${escapeHTML(label)}${hint && `<span class="hkm-muted small block">${escapeHTML(hint)}</span>`}</span></label>`;
  }
}

const SHORT = 'maxlength="200"';
const NAME = 'maxlength="100"';
const DATE = 'type="date"';

const shelfOptions = (ctx: ViewCtx): Option[] => [['', t('common.no_shelf')], ...shelfChoices(ctx.lib)];

const formatOptions = (kind: Kind, current: Copy['format'] | null): Option[] =>
  formatsFor(kind, current).map((format) => [format, formatLabel(format)]);

function kindField(f: Form, first: Kind): string {
  return f.select('kind', t('field.kind'), KINDS.map((kind): Option => [kind, t(`kind.${kind}`)]), first, 'small', true);
}

/** What an item of the kind "other" is. The used labels are suggestions. */
function labelField(ctx: ViewCtx, f: Form, first = ''): string {
  const list = usedLabels(ctx.lib.items).map((label) => `<option value="${escapeHTML(label)}"></option>`).join('');
  return `${f.text('label', t('field.label'), first, `${NAME} required list="hkm-labels" placeholder="${tx('field.label_hint')}"`)}<datalist id="hkm-labels">${list}</datalist>`;
}

// ── Item ─────────────────────────────────────────────────────────────────────

/** The address of the picture of a result, if it is a secure one. */
const pictureUrl = (url: string | null): string => (url?.startsWith('https://') ? url : '');

function resultCard(result: LookupResult, action: string): string {
  const src = pictureUrl(result.poster);
  const picture = src
    ? `<img src="${escapeHTML(src)}" alt="" loading="lazy" referrerpolicy="no-referrer" />`
    : '<span class="hkm-result-blank" aria-hidden="true"></span>';
  const set = result.box_set ? ` · ${tx('lookup.box_set')}` : '';
  return `<div class="hkm-result">${picture}<span class="hkm-row-main"><span class="hkm-row-title">${escapeHTML(result.title)}</span><span class="hkm-row-sub">${escapeHTML(result.year)}${set}</span><span class="hkm-row-loc hkm-clamp">${escapeHTML(result.overview)}</span></span>${action}</div>`;
}

/** The search in the lookup, with its results or the picked one. */
function lookupBox(ctx: ViewCtx, state: DialogState, f: Form, query = '', year: unknown = ''): string {
  if (!ctx.lib.lookupReady) return lookupHint();
  if (state.picked) {
    return `<div class="hkm-lookup" data-k="lookup-picked">${resultCard(state.picked, button(t('action.change'), 'lookup-unpick', 'text', 'lookup-unpick'))}${tmdbNotice()}</div>`;
  }
  const key = (result: LookupResult): string => `${result.ref.source}:${result.ref.id}`;
  const results = state.results
    ?.map((result) => resultCard(result, button(t('lookup.pick'), 'lookup-pick', 'tonal', `pick-${key(result)}`, `data-value="${escapeHTML(key(result))}"`)))
    .join('');
  return `<div class="hkm-lookup">
    <div class="hkm-inline-form">${f.text('query', t('lookup.search_label'), query, 'maxlength="500" type="search" data-enter="lookup"')}${f.text('query_year', t('field.year'), year, 'type="number" min="1870" max="2200" data-enter="lookup"', 'small')}${button(t('action.search'), 'lookup', 'tonal', 'lookup', state.searching ? 'disabled' : '')}</div>
    ${state.searching ? `<div class="hkm-muted" role="status">${tx('lookup.searching')}</div>` : ''}
    ${results === undefined ? '' : `<div class="hkm-results" data-k="lookup-results">${results || `<span class="hkm-muted">${tx('lookup.nothing')}</span>`}</div>`}
    ${tmdbNotice()}
  </div>`;
}

function addItemForm(ctx: ViewCtx, state: DialogState, f: Form): string {
  const kind = f.value('kind', 'movie') as Kind;
  const movie = kind === 'movie';
  const own = state.values.own ?? true;
  const format = f.value('format', formatsFor(kind)[0]);
  const details = state.picked
    ? ''
    : `<div class="hkm-fields">
        ${f.text('title', t('field.title'), '', 'maxlength="500" required', 'wide')}
        ${f.text('makers', t(movie ? 'field.directors' : 'field.creators'), '', `placeholder="${tx('common.commas')}"`)}
        ${f.text('year', t('field.year'), '', 'type="number" min="1000" max="2200"', 'small')}
        ${f.text('barcode', t('field.barcode'), '', 'inputmode="numeric"')}
      </div>`;
  const copy = own
    ? `<div class="hkm-fields">${f.select('format', t('field.format'), formatOptions(kind, null), format, '', true)}${format === 'digital' ? '' : f.select('shelf_id', t('field.shelf'), shelfOptions(ctx))}</div>`
    : '';
  return `<div class="hkm-fields">${kindField(f, 'movie')}${movie ? '' : labelField(ctx, f)}</div>
    ${movie ? lookupBox(ctx, state, f) : ''}
    ${details}
    ${f.check('own', t('dialog.own_copy'), true, '', true)}
    ${copy}`;
}

function editItemForm(ctx: ViewCtx, f: Form, item: Item): string {
  const kind = f.value('kind', item.kind) as Kind;
  const list = (values: string[] | undefined): string => (values ?? []).join(', ');
  const commas = `placeholder="${tx('common.commas')}"`;
  const special = kind === 'movie'
    ? f.text('original_title', t('field.original_title'), item.movie?.original_title, 'maxlength="500"', 'wide') +
      f.text('directors', t('field.directors'), list(item.movie?.directors), commas, 'wide') +
      f.text('cast', t('field.cast'), list(item.movie?.cast), commas, 'wide') +
      f.text('runtime', t('field.runtime'), item.movie?.runtime, 'type="number" min="1" max="100000"', 'small')
    : f.text('creators', t('field.creators'), list(item.creators), commas, 'wide');
  return `<div class="hkm-fields">${kindField(f, item.kind)}${kind === 'other' ? labelField(ctx, f, item.other?.label) : ''}</div>
    ${kind === item.kind ? '' : `<p class="hkm-muted small" data-k="kind-note">${tx('dialog.kind_change')}</p>`}
    <div class="hkm-fields">
      ${f.text('title', t('field.title'), item.title, 'maxlength="500" required', 'wide')}
      ${special}
      ${f.text('year', t('field.year'), item.year, 'type="number" min="1000" max="2200"', 'small')}
      ${f.text('barcode', t('field.barcode'), item.barcode, 'inputmode="numeric"')}
      ${f.text('genres', t('field.genres'), list(item.genres), commas, 'wide')}
      ${f.text('tags', t('field.tags'), list(item.tags), commas, 'wide')}
    </div>
    ${f.area('description', t('field.description'), item.description, 20000)}`;
}

/** True if *title* is not the title of 1 item in the library. */
export const isNewTitle = (items: Item[], title: string): boolean => Boolean(title.trim()) && !itemByTitle(items, title);

/**
 * The title of an item: one that is there, or a new one with its kind. The fields of a new
 * item show while the user types. This does not draw the dialog again, because that closes
 * the list of titles in the browser.
 */
function titleFields(ctx: ViewCtx, f: Form): string {
  const titles = ctx.lib.items.map((item) => `<option value="${escapeHTML(item.title)}"></option>`).join('');
  const other = f.value('kind', 'movie') === 'other';
  return `${f.text('title', t('field.title'), '', 'maxlength="500" required list="hkm-titles" data-input="dialog-title"', 'wide')}<datalist id="hkm-titles">${titles}</datalist>
    <fieldset class="hkm-plain" data-k="d-fresh"${isNewTitle(ctx.lib.items, f.value('title')) ? '' : ' hidden disabled'}>
      <div class="hkm-fields">${kindField(f, 'movie')}${other ? labelField(ctx, f) : ''}</div>
      <p class="hkm-muted small">${tx('dialog.new_item')}</p>
    </fieldset>`;
}

// ── Copies and loans ─────────────────────────────────────────────────────────

function copyForm(ctx: ViewCtx, f: Form, item: Item, copy: Copy | undefined): string {
  const first = copy?.format ?? formatsFor(item.kind)[0];
  const digital = f.value('format', first) === 'digital';
  const conditions: Option[] = [['', t('common.none')], ...CONDITIONS.map((c): Option => [c, t(`condition.${c}`)])];
  return `<div class="hkm-fields">
      ${f.select('format', t('field.format'), formatOptions(item.kind, copy?.format ?? null), first, '', true)}
      ${digital ? '' : f.select('shelf_id', t('field.shelf'), shelfOptions(ctx), copy?.shelf_id)}
      ${f.text('edition', t('field.edition'), copy?.edition, SHORT)}
      ${f.select('condition', t('field.condition'), conditions, copy?.condition, 'small')}
      ${f.text('acquired', t('field.acquired'), copy?.acquired, DATE, 'small')}
      ${f.text('acquired_from', t('field.acquired_from'), copy?.acquired_from, SHORT)}
      ${f.text('price', t('field.price'), copy?.price, 'inputmode="decimal"', 'small')}
      ${f.text('value', t('field.value'), copy?.value, 'inputmode="decimal"', 'small')}
    </div>
    ${f.area('note', t('field.note'), copy?.note, 2000)}`;
}

/** The fields that each loan has. */
function loanFields(f: Form, party: string, loan: { party?: string; started: string; due: string | null; note: string }): string {
  return `<div class="hkm-fields">
      ${f.text('party', t(party), loan.party, `${SHORT} required`)}
      ${f.text('started', t('loan.started'), loan.started, DATE, 'small')}
      ${f.text('due', t('loan.due'), loan.due, DATE, 'small')}
    </div>
    <p class="hkm-muted small">${tx('loan.task_hint')}</p>
    ${f.area('note', t('field.note'), loan.note, 2000)}`;
}

/** The copies that can go out: physical, and not lent out now. */
function freeCopies(ctx: ViewCtx): Option[] {
  return ctx.lib.copies
    .filter((copy) => copy.format !== 'digital' && !copy.loan_id)
    .map((copy): Option => {
      const place = locationLabel(ctx.idx, copy.shelf_id) || t('common.no_shelf');
      return [copy.id, [ctx.idx.item.get(copy.item_id)!.title, formatLabel(copy.format), place].join(' · ')];
    })
    .sort((a, b) => a[1].localeCompare(b[1]));
}

// ── All dialogs ──────────────────────────────────────────────────────────────

interface Body {
  title: string;
  html: string;
  /** The label of the main button. */
  submit: string;
  /** True if the main button cannot work yet. */
  off?: boolean;
}

/** The form of a dialog, or null if its record is gone. */
function body(ctx: ViewCtx, state: DialogState, areas: Option[]): Body | null {
  const { lib, idx } = ctx;
  const d = state.dialog;
  const f = new Form(state.values);
  const person = (): string => f.select('person_id', t('field.person'), peopleChoices(lib), ctx.me ?? lib.people[0]?.id);
  const blankLoan = { started: ctx.today, due: null, note: '' };
  const add = t('action.add');
  const save = t('action.save');
  switch (d.kind) {
    case 'item': {
      if (!d.id) return { title: t('action.add_item'), submit: add, html: addItemForm(ctx, state, f) };
      const item = idx.item.get(d.id);
      return item ? { title: t('dialog.edit_item'), submit: save, html: editItemForm(ctx, f, item) } : null;
    }
    case 'link': {
      const item = idx.item.get(d.id);
      if (!item) return null;
      return { title: t('lookup.find'), submit: save, off: !state.picked, html: lookupBox(ctx, state, f, item.title, item.year) };
    }
    case 'copy': {
      const item = idx.item.get(d.itemId);
      const copy = idx.copy.get(d.id ?? '');
      if (!item || (d.id && !copy)) return null;
      const title = copy ? t('dialog.edit_copy') : d.wished ? t('action.got_it') : t('action.add_copy');
      return { title, submit: save, html: `<p><b>${escapeHTML(item.title)}</b></p>${copyForm(ctx, f, item, copy)}` };
    }
    case 'move': {
      const copy = idx.copy.get(d.id);
      if (!copy) return null;
      const title = idx.item.get(copy.item_id)!.title;
      return {
        title: t('dialog.move'),
        submit: t('action.move'),
        html: `<p><b>${escapeHTML(title)}</b></p>${f.select('shelf_id', t('field.shelf'), shelfOptions(ctx), copy.shelf_id, 'wide')}`,
      };
    }
    case 'set-shelf': {
      const loose = idx.copiesByShelf.get('') ?? [];
      const rows = loose.map((copy) => f.check(`copy:${copy.id}`, `${idx.item.get(copy.item_id)!.title} · ${formatLabel(copy.format)}`, true)).join('');
      return {
        title: t('action.set_shelf'),
        submit: t('action.move'),
        html: `${f.select('shelf_id', t('field.shelf'), shelfChoices(lib), lib.shelves[0]?.id, 'wide')}<div class="hkm-checklist">${rows}</div>`,
      };
    }
    case 'lend': {
      const copies = freeCopies(ctx);
      return {
        title: t('action.lend_item'),
        submit: t('action.lend'),
        off: !copies.length,
        html: copies.length
          ? `${f.select('copy_id', t('loan.copy'), copies, d.copyId ?? copies[0][0], 'wide')}${loanFields(f, 'loan.borrower', blankLoan)}`
          : `<p class="hkm-muted">${tx('loan.no_copies')}</p>`,
      };
    }
    case 'borrow': {
      const formats: Option[] = [['', t('common.none')], ...formatOptions(f.value('kind', 'movie') as Kind, null)];
      return {
        title: t('action.add_borrowed'),
        submit: add,
        html: `${titleFields(ctx, f)}<div class="hkm-fields">${person()}${f.select('format', t('field.format'), formats, '', 'small')}</div>${loanFields(f, 'loan.lender', blankLoan)}`,
      };
    }
    case 'loan': {
      const loan = idx.loan.get(d.id);
      if (!loan) return null;
      const returned = loan.returned ? f.text('returned', t('loan.returned'), loan.returned, DATE, 'small') : '';
      return {
        title: t('dialog.edit_loan'),
        submit: save,
        html: `<p><b>${escapeHTML(loan.title)}</b></p>${loanFields(f, loan.direction === 'out' ? 'loan.borrower' : 'loan.lender', loan)}${returned}`,
      };
    }
    case 'wish': {
      const item = idx.item.get(d.id ?? '');
      return {
        title: t('action.add_to_wishlist'),
        submit: add,
        html: `${item ? `<p><b>${escapeHTML(item.title)}</b></p>` : titleFields(ctx, f)}${person()}${f.check('buy', t('wishlist.buy'), false, t('wishlist.buy_hint'))}`,
      };
    }
    case 'room': {
      const room = idx.room.get(d.id ?? '');
      return {
        title: t(room ? 'dialog.edit_room' : 'action.add_room'),
        submit: room ? save : add,
        html: `${f.text('name', t('field.name'), room?.name, `${NAME} required`, 'wide')}${f.select('area_id', t('field.area'), [['', t('common.none')], ...areas], room?.area_id, 'wide')}<p class="hkm-muted small">${tx('shelves.area_hint')}</p>`,
      };
    }
    case 'bookcase': {
      const bookcase = idx.bookcase.get(d.id ?? '');
      return {
        title: t(bookcase ? 'dialog.edit_bookcase' : 'action.add_bookcase'),
        submit: bookcase ? save : add,
        html: `${f.text('name', t('field.name'), bookcase?.name, `${NAME} required`, 'wide')}${f.text('note', t('field.note'), bookcase?.note, 'maxlength="2000"', 'wide')}${bookcase ? '' : f.text('shelves', t('dialog.shelf_count'), 4, 'type="number" min="0" max="20"', 'small')}`,
      };
    }
    case 'shelf': {
      const shelf = idx.shelf.get(d.id ?? '');
      const n = lib.shelves.filter((row) => row.bookcase_id === d.bookcaseId).length + 1;
      return {
        title: t(shelf ? 'dialog.edit_shelf' : 'action.add_shelf'),
        submit: shelf ? save : add,
        html: f.text('name', t('field.name'), shelf?.name ?? t('dialog.shelf_default', { n }), `${NAME} required`, 'wide'),
      };
    }
  }
}

/** The markup of the dialog. It is '' if the record of the dialog is gone. */
export function renderDialog(ctx: ViewCtx, state: DialogState, areas: Option[]): string {
  const content = body(ctx, state, areas);
  if (!content) return '';
  const { title, html, submit, off } = content;
  return `<div class="hkm-scrim" data-act="dialog-scrim">
    <form class="hkm-dialog" data-form="dialog" data-scroll role="dialog" aria-modal="true" aria-labelledby="hkm-dlg-title">
      <div class="hkm-dlg-head"><h2 id="hkm-dlg-title">${escapeHTML(title)}</h2><button type="button" class="hkm-iconbtn" data-act="dialog-close" data-k="d-x" aria-label="${tx('action.close')}">${ICONS.close}</button></div>
      <div class="hkm-dlg-body">${html}</div>
      ${state.error ? `<div class="hkm-error" role="alert" data-k="d-error">${escapeHTML(state.error)}</div>` : ''}
      <div class="hkm-dlg-actions">
        ${button(t('action.cancel'), 'dialog-close', 'text', 'd-cancel')}
        <button type="submit" class="hkm-btn primary" data-k="d-submit"${state.busy || off ? ' disabled' : ''}>${escapeHTML(submit)}</button>
      </div>
    </form>
  </div>`;
}
