// The dialogs of the tab. Each one is a form, and `tab.ts` sends its values.
//
// A dialog keeps the typed values in `DialogState.values`. Each render reads them back, so
// a new kind, a result of the lookup or an error changes the form and loses no text.

import { resultKey, type DialogState } from './dialog';
import type { Values } from './dom';
import { matchTitle, NEW_ITEM, titleKind } from './forms';
import { t } from './i18n';
import { button, byline, dateInput, formatLabel, ICONS, kindLabel, numberInput, options, peopleChoices, shelfChoices, tx, type Option } from './markup';
import { lookupHint } from './tab-lists';
import type { ViewCtx } from './tab-types';
import { tmdbNotice } from './tmdb';
import type { Copy, Item, Kind, LookupResult, TextLimits } from './types';
import { escapeHTML, formatsFor, kindsOf, locationLabel, usedLabels } from './utils';

// ── Fields ───────────────────────────────────────────────────────────────────

/** What is wrong at a field. */
const problemNote = (text: string): string => `<span class="hkm-problem" role="alert">${escapeHTML(text)}</span>`;

/** Makes the fields of 1 form. Each one shows the typed value, or else its first value. */
class Form {
  constructor(
    private readonly values: Values,
    private readonly problem: DialogState['problem'] = null,
  ) {}

  value(name: string, first: unknown = ''): string {
    return String(this.values[name] ?? first ?? '');
  }

  private wrap(name: string, label: string, input: string, cls: string): string {
    const note = this.problem?.field === name ? problemNote(this.problem.text) : '';
    return `<label class="hkm-field ${cls}${note && ' bad'}" data-field="${name}">${escapeHTML(label)}${input}${note}</label>`;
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

  /**
   * A select for a record. If the chosen record is gone, the choice is empty and the user
   * must select. The browser would take the first one.
   */
  record(name: string, label: string, items: Option[], first: unknown = '', cls = 'wide'): string {
    const value = this.value(name, first);
    if (items.some(([id]) => id === value)) return this.select(name, label, items, first, cls);
    const own = items.some(([id]) => !id);
    const rows = own ? options(items, '') : options([['', t('common.choose')], ...items], '');
    const note = value && this.problem?.field !== name ? problemNote(t('dialog.choice_gone')) : '';
    return this.wrap(name, label, `<select name="${name}" data-k="d-${name}"${own ? '' : ' required'}>${rows}</select>${note}`, cls);
  }

  check(name: string, label: string, first: boolean, hint = '', live = false): string {
    const on = this.values[name] ?? first;
    // A name can have the id of a copy in it.
    const safe = escapeHTML(name);
    return `<label class="hkm-check"><input type="checkbox" name="${safe}" data-k="d-${safe}"${live ? ' data-chg="dialog"' : ''}${on ? ' checked' : ''} /><span>${escapeHTML(label)}${hint && `<span class="hkm-muted small block">${escapeHTML(hint)}</span>`}</span></label>`;
  }
}

/** The longest text of a field, from the backend. */
const max = (ctx: ViewCtx, type: keyof TextLimits): string => `maxlength="${ctx.lib.limits[type]}"`;

const shelfOptions = (ctx: ViewCtx): Option[] => [['', t('common.no_shelf')], ...shelfChoices(ctx.lib)];

const formatOptions = (ctx: ViewCtx, kind: Kind, current: Copy['format'] | null): Option[] =>
  formatsFor(ctx.lib.choices, kind, current).map((format) => [format, formatLabel(format)]);

function kindField(ctx: ViewCtx, f: Form, first: Kind): string {
  return f.select('kind', t('field.kind'), kindsOf(ctx.lib.choices).map((kind): Option => [kind, t(`kind.${kind}`)]), first, 'small', true);
}

/** What an item of the kind "other" is. The used labels are suggestions. */
function labelField(ctx: ViewCtx, f: Form, first = ''): string {
  const list = usedLabels(ctx.lib.items).map((label) => `<option value="${escapeHTML(label)}"></option>`).join('');
  return `${f.text('label', t('field.label'), first, `${max(ctx, 'name')} required list="hkm-labels" placeholder="${tx('field.label_hint')}"`)}<datalist id="hkm-labels">${list}</datalist>`;
}

// ── Item ─────────────────────────────────────────────────────────────────────

/** The address of the picture of a result, if it is a secure one. */
const pictureUrl = (url: string | null): string => (url?.startsWith('https://') ? url : '');

function resultCard(result: LookupResult, action: string): string {
  const src = pictureUrl(result.poster);
  const picture = src
    ? `<img src="${escapeHTML(src)}" alt="" loading="lazy" referrerpolicy="no-referrer" />`
    : '<span class="hkm-result-blank" aria-hidden="true"></span>';
  const about = [result.year, result.box_set ? t('lookup.box_set') : ''].filter(Boolean).join(' · ');
  return `<div class="hkm-result">${picture}<span class="hkm-row-main"><span class="hkm-row-title">${escapeHTML(result.title)}</span><span class="hkm-row-sub">${escapeHTML(about)}</span><span class="hkm-row-loc hkm-clamp">${escapeHTML(result.overview)}</span></span>${action}</div>`;
}

/** The search in the lookup, with its results or the picked one. */
function lookupBox(ctx: ViewCtx, state: DialogState, f: Form, query = '', year: unknown = ''): string {
  if (!ctx.lib.lookupReady) return lookupHint();
  if (state.picked) {
    return `<div class="hkm-lookup" data-k="lookup-picked">${resultCard(state.picked, button(t('action.change'), 'lookup-unpick', 'text', 'lookup-unpick'))}${tmdbNotice(ctx.lib)}</div>`;
  }
  const results = state.results
    ?.map((result) => resultCard(result, button(t('lookup.pick'), 'lookup-pick', 'tonal', `pick-${resultKey(result)}`, `data-value="${escapeHTML(resultKey(result))}"`)))
    .join('');
  return `<div class="hkm-lookup">
    <div class="hkm-inline-form">${f.text('query', t('lookup.search_label'), query, `${max(ctx, 'title')} type="search" data-enter="lookup"`)}${f.text('query_year', t('field.year'), year, `${numberInput(ctx.lib, 'year')} data-enter="lookup"`, 'small')}${button(t('action.search'), 'lookup', 'tonal', 'lookup')}</div>
    ${state.searching ? `<div class="hkm-muted" role="status">${tx('lookup.searching')}</div>` : ''}
    ${results === undefined ? '' : `<div class="hkm-results" data-k="lookup-results">${results || `<span class="hkm-muted">${tx('lookup.nothing')}</span>`}</div>`}
    ${tmdbNotice(ctx.lib)}
  </div>`;
}

function addItemForm(ctx: ViewCtx, state: DialogState, f: Form): string {
  const kind = f.value('kind', 'movie') as Kind;
  const movie = kind === 'movie';
  const own = state.values.own ?? true;
  const format = f.value('format', formatsFor(ctx.lib.choices, kind)[0]);
  const details = state.picked
    ? ''
    : `<div class="hkm-fields">
        ${f.text('title', t('field.title'), '', `${max(ctx, 'title')} required`, 'wide')}
        ${f.text('makers', t(movie ? 'field.directors' : 'field.creators'), '', `placeholder="${tx('common.commas')}"`)}
        ${f.text('year', t('field.year'), '', numberInput(ctx.lib, 'year'), 'small')}
        ${f.text('barcode', t('field.barcode'), '', 'inputmode="numeric"')}
      </div>`;
  const copy = own
    ? `<div class="hkm-fields">${f.select('format', t('field.format'), formatOptions(ctx, kind, null), format, '', true)}${format === 'digital' ? '' : f.record('shelf_id', t('field.shelf'), shelfOptions(ctx), '', '')}</div>`
    : '';
  return `<div class="hkm-fields">${kindField(ctx, f, 'movie')}${movie ? '' : labelField(ctx, f)}</div>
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
    ? f.text('original_title', t('field.original_title'), item.movie?.original_title, max(ctx, 'title'), 'wide') +
      f.text('directors', t('field.directors'), list(item.movie?.directors), commas, 'wide') +
      f.text('cast', t('field.cast'), list(item.movie?.cast), commas, 'wide') +
      f.text('runtime', t('field.runtime'), item.movie?.runtime, numberInput(ctx.lib, 'runtime'), 'small')
    : f.text('creators', t('field.creators'), list(item.creators), commas, 'wide');
  return `<div class="hkm-fields">${kindField(ctx, f, item.kind)}${kind === 'other' ? labelField(ctx, f, item.other?.label) : ''}</div>
    ${kind === item.kind ? '' : `<p class="hkm-muted small" data-k="kind-note">${tx(item.ref ? 'dialog.kind_change_linked' : 'dialog.kind_change')}</p>`}
    <div class="hkm-fields">
      ${f.text('title', t('field.title'), item.title, `${max(ctx, 'title')} required`, 'wide')}
      ${special}
      ${f.text('year', t('field.year'), item.year, numberInput(ctx.lib, 'year'), 'small')}
      ${f.text('barcode', t('field.barcode'), item.barcode, 'inputmode="numeric"')}
      ${f.text('genres', t('field.genres'), list(item.genres), commas, 'wide')}
      ${f.text('tags', t('field.tags'), list(item.tags), commas, 'wide')}
    </div>
    ${f.area('description', t('field.description'), item.description, ctx.lib.limits.long)}`;
}

/** The choice between the items that have the typed title, and a new one. '' for no such item. */
export function sameTitle(ctx: ViewCtx, values: Values, problem: DialogState['problem'] = null): string {
  const { same, choice } = matchTitle(ctx.lib.items, values);
  if (!same.length) return '';
  const rows = same.map((item): Option => [item.id, [item.title, byline(item), kindLabel(item)].filter(Boolean).join(' · ')]);
  rows.push([NEW_ITEM, t('dialog.another_item')]);
  if (!choice) rows.unshift(['', t('common.choose')]);
  const note = problem?.field === 'item_id' ? problemNote(problem.text) : '';
  return `<label class="hkm-field wide${note && ' bad'}" data-field="item_id">${tx('dialog.which_item')}<select name="item_id" data-k="d-item_id" data-chg="dialog" required>${options(rows, choice)}</select>${note}</label>`;
}

/**
 * The title of an item: one that is there, or a new one with its kind. The fields of a new
 * item and the items with the same title show while the user types. This does not draw the
 * dialog again, because that closes the list of titles in the browser.
 */
function titleFields(ctx: ViewCtx, f: Form, { values, problem }: DialogState): string {
  const names = [...new Set(ctx.lib.items.map((item) => item.title))];
  const titles = names.map((title) => `<option value="${escapeHTML(title)}"></option>`).join('');
  const other = f.value('kind', 'movie') === 'other';
  return `${f.text('title', t('field.title'), '', `${max(ctx, 'title')} required list="hkm-titles" data-input="dialog-title"`, 'wide')}<datalist id="hkm-titles">${titles}</datalist>
    <div data-k="d-same">${sameTitle(ctx, values, problem)}</div>
    <fieldset class="hkm-plain" data-k="d-fresh"${matchTitle(ctx.lib.items, values).fresh ? '' : ' hidden disabled'}>
      <div class="hkm-fields">${kindField(ctx, f, 'movie')}${other ? labelField(ctx, f) : ''}</div>
      <p class="hkm-muted small">${tx('dialog.new_item')}</p>
    </fieldset>`;
}

// ── Copies and loans ─────────────────────────────────────────────────────────

function copyForm(ctx: ViewCtx, f: Form, item: Item, copy: Copy | undefined): string {
  const first = copy?.format ?? formatsFor(ctx.lib.choices, item.kind)[0];
  const digital = f.value('format', first) === 'digital';
  const conditions: Option[] = [['', t('common.none')], ...ctx.lib.choices.conditions.map((c): Option => [c, t(`condition.${c}`)])];
  return `<div class="hkm-fields">
      ${f.select('format', t('field.format'), formatOptions(ctx, item.kind, copy?.format ?? null), first, '', true)}
      ${digital ? '' : f.record('shelf_id', t('field.shelf'), shelfOptions(ctx), copy?.shelf_id, '')}
      ${f.text('edition', t('field.edition'), copy?.edition, max(ctx, 'short'))}
      ${f.select('condition', t('field.condition'), conditions, copy?.condition, 'small')}
      ${f.text('acquired', t('field.acquired'), copy?.acquired, dateInput(ctx.lib), 'small')}
      ${f.text('acquired_from', t('field.acquired_from'), copy?.acquired_from, max(ctx, 'short'))}
      ${f.text('price', t('field.price'), copy?.price, 'inputmode="decimal"', 'small')}
      ${f.text('value', t('field.value'), copy?.value, 'inputmode="decimal"', 'small')}
    </div>
    ${f.area('note', t('field.note'), copy?.note, ctx.lib.limits.note)}`;
}

/** The format of a borrowed item. The list follows the kind of the item with the typed title. */
export function borrowFormat(ctx: ViewCtx, values: Values): string {
  const formats: Option[] = [['', t('common.none')], ...formatOptions(ctx, titleKind(ctx.lib.items, values), null)];
  return new Form(values).select('format', t('field.format'), formats, '', 'small');
}

/** The fields that each loan has. */
function loanInputs(ctx: ViewCtx, f: Form, party: string, loan: { party?: string; started: string; due: string | null; note: string }): string {
  return `<div class="hkm-fields">
      ${f.text('party', t(party), loan.party, `${max(ctx, 'short')} required`)}
      ${f.text('started', t('loan.started'), loan.started, dateInput(ctx.lib), 'small')}
      ${f.text('due', t('loan.due'), loan.due, dateInput(ctx.lib), 'small')}
    </div>
    <p class="hkm-muted small">${tx('loan.task_hint')}</p>
    ${f.area('note', t('field.note'), loan.note, ctx.lib.limits.note)}`;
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
  const f = new Form(state.values, state.problem);
  const person = (): string => f.record('person_id', t('field.person'), peopleChoices(lib), ctx.me ?? lib.people[0]?.id, '');
  const blankLoan = { started: ctx.lib.today, due: null, note: '' };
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
        html: `<p><b>${escapeHTML(title)}</b></p>${f.record('shelf_id', t('field.shelf'), shelfOptions(ctx), copy.shelf_id)}`,
      };
    }
    case 'set-shelf': {
      const loose = idx.copiesByShelf.get('') ?? [];
      const rows = loose.map((copy) => f.check(`copy:${copy.id}`, `${idx.item.get(copy.item_id)!.title} · ${formatLabel(copy.format)}`, true)).join('');
      return {
        title: t('action.set_shelf'),
        submit: t('action.move'),
        html: `${f.record('shelf_id', t('field.shelf'), shelfChoices(lib), lib.shelves[0]?.id)}<div class="hkm-checklist">${rows}</div>`,
      };
    }
    case 'lend': {
      const copies = freeCopies(ctx);
      return {
        title: t('action.lend_item'),
        submit: t('action.lend'),
        off: !copies.length,
        html: copies.length
          ? `${f.record('copy_id', t('loan.copy'), copies, d.copyId ?? copies[0][0])}${loanInputs(ctx, f, 'loan.borrower', blankLoan)}`
          : `<p class="hkm-muted">${tx('loan.no_copies')}</p>`,
      };
    }
    case 'borrow': {
      return {
        title: t('action.add_borrowed'),
        submit: add,
        html: `${titleFields(ctx, f, state)}<div class="hkm-fields">${person()}<div class="hkm-of" data-k="d-format">${borrowFormat(ctx, state.values)}</div></div>${loanInputs(ctx, f, 'loan.lender', blankLoan)}`,
      };
    }
    case 'loan': {
      const loan = idx.loan.get(d.id);
      if (!loan) return null;
      const returned = loan.returned ? f.text('returned', t('loan.returned'), loan.returned, dateInput(ctx.lib), 'small') : '';
      return {
        title: t('dialog.edit_loan'),
        submit: save,
        html: `<p><b>${escapeHTML(loan.title)}</b></p>${loanInputs(ctx, f, loan.direction === 'out' ? 'loan.borrower' : 'loan.lender', loan)}${returned}`,
      };
    }
    case 'wish': {
      const item = idx.item.get(d.id ?? '');
      return {
        title: t('action.add_to_wishlist'),
        submit: add,
        html: `${item ? `<p><b>${escapeHTML(item.title)}</b></p>` : titleFields(ctx, f, state)}<div class="hkm-fields">${person()}</div>${f.check('buy', t('wishlist.buy'), false, t('wishlist.buy_hint'))}`,
      };
    }
    case 'room': {
      const room = idx.room.get(d.id ?? '');
      return {
        title: t(room ? 'dialog.edit_room' : 'action.add_room'),
        submit: room ? save : add,
        html: `${f.text('name', t('field.name'), room?.name, `${max(ctx, 'name')} required`, 'wide')}${f.record('area_id', t('field.area'), [['', t('common.none')], ...areas], room?.area_id)}<p class="hkm-muted small">${tx('shelves.area_hint')}</p>`,
      };
    }
    case 'bookcase': {
      const bookcase = idx.bookcase.get(d.id ?? '');
      return {
        title: t(bookcase ? 'dialog.edit_bookcase' : 'action.add_bookcase'),
        submit: bookcase ? save : add,
        html: `${f.text('name', t('field.name'), bookcase?.name, `${max(ctx, 'name')} required`, 'wide')}${f.text('note', t('field.note'), bookcase?.note, max(ctx, 'note'), 'wide')}${bookcase ? '' : f.text('shelves', t('dialog.shelf_count'), 4, 'type="number" min="0" max="20"', 'small')}`,
      };
    }
    case 'shelf': {
      const shelf = idx.shelf.get(d.id ?? '');
      const n = lib.shelves.filter((row) => row.bookcase_id === d.bookcaseId).length + 1;
      return {
        title: t(shelf ? 'dialog.edit_shelf' : 'action.add_shelf'),
        submit: shelf ? save : add,
        html: f.text('name', t('field.name'), shelf?.name ?? t('dialog.shelf_default', { n }), `${max(ctx, 'name')} required`, 'wide'),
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
    <form class="hkm-dialog" data-form="dialog" data-dialog="${state.id}" data-scroll role="dialog" aria-modal="true" aria-labelledby="hkm-dlg-title">
      <div class="hkm-dlg-head"><h2 id="hkm-dlg-title">${escapeHTML(title)}</h2><button type="button" class="hkm-iconbtn" data-act="dialog-leave" data-k="d-x" aria-label="${tx('action.close')}">${ICONS.close}</button></div>
      <div class="hkm-dlg-body">${html}</div>
      ${state.error ? `<div class="hkm-error" role="alert" data-k="d-error">${escapeHTML(state.error)}</div>` : ''}
      <div class="hkm-dlg-actions">
        ${button(t('action.cancel'), 'dialog-close', 'text', 'd-cancel')}
        <button type="submit" class="hkm-btn primary" data-k="d-submit"${state.busy || off ? ' disabled' : ''}>${escapeHTML(submit)}</button>
      </div>
    </form>
  </div>`;
}
