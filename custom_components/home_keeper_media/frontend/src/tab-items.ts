// The list of the items, and the page of 1 item.
//
// The scanner for covers gets its own page and its own module, `tab-scan.ts`. Its button
// goes first in `listActions`, and `frontend.md` in the rules names the other places.

import { markOf } from './flow';
import { formatDate, formatMoney, t, tn } from './i18n';
import { markdownBlock } from './markdown';
import {
  booksLink,
  button,
  byline,
  dataId,
  dateInput,
  dueText,
  formatLabel,
  ICONS,
  itemPath,
  kindLabel,
  loanLabel,
  nav,
  navBar,
  numberInput,
  options,
  peopleChoices,
  personDot,
  poster,
  shelfChoices,
  statusLabel,
  statusPill,
  tx,
  txn,
  type Option,
} from './markup';
import type { ViewCtx } from './tab-types';
import { tmdbPage } from './tmdb';
import type { Copy, Item, Loan } from './types';
import {
  buildPath,
  escapeHTML,
  filterItems,
  formatsOf,
  hasFilters,
  kindsOf,
  LAYOUTS,
  locationLabel,
  OWNED,
  readFilters,
  rowOf,
  shelfPath,
  shortLocation,
  SORT_KEYS,
  statusFilters,
  type ItemFilters,
} from './utils';

// ── List ─────────────────────────────────────────────────────────────────────

function menu(key: string, items: Option[], value: string): string {
  return `<label class="hkm-menu"><span class="hkm-menu-label">${tx(`filter.${key}`)}</span><select data-chg="filter" data-key="${key}" data-k="f-${key}">${options(items, value)}</select></label>`;
}

/** The people who started or finished the item. */
function peopleDots(ctx: ViewCtx, item: Item): string {
  return ctx.lib.people
    .map((person) => {
      const status = rowOf(item, person.id)?.status;
      return status === 'done' || status === 'started' ? personDot(person, status) : '';
    })
    .join('');
}

function loanPill(ctx: ViewCtx, item: Item): string {
  const loan = ctx.idx.openLoans.get(item.id)?.[0];
  if (!loan) return '';
  const due = loan.due ? ` · ${dueText(loan).text}` : '';
  return `<span class="hkm-pill loan${loan.overdue ? ' late' : ''}">${escapeHTML(loanLabel(loan) + due)}</span>`;
}

/** Where the first copy is, in a short form. */
function where(ctx: ViewCtx, item: Item): string {
  if (!item.copies.length) return t('item.not_owned');
  const shelf = item.copies.find((copy) => copy.shelf_id)?.shelf_id;
  if (shelf) return shortLocation(ctx.idx, shelf);
  return item.copies.every((copy) => copy.format === 'digital') ? t('format.digital') : t('common.no_shelf');
}

function tile(ctx: ViewCtx, item: Item): string {
  const wish = item.wishlist ? `<span class="hkm-loc">${tx('nav.wishlist')}</span>` : '';
  const kind = item.kind === 'other' ? `<span class="hkm-loc">${escapeHTML(kindLabel(item))}</span>` : '';
  return `<a class="hkm-tile" ${nav(itemPath(item.id))} data-k="i-${escapeHTML(item.id)}">
    ${poster(item)}
    <span class="hkm-tile-title">${escapeHTML(item.title)}</span>
    <span class="hkm-tile-author">${escapeHTML(byline(item))}</span>
    <span class="hkm-tile-meta">${kind}<span class="hkm-loc">${escapeHTML(where(ctx, item))}</span>${wish}</span>
    <span class="hkm-tile-readers">${peopleDots(ctx, item)}</span>
    ${loanPill(ctx, item)}
  </a>`;
}

function row(ctx: ViewCtx, item: Item): string {
  return `<a class="hkm-row" ${nav(itemPath(item.id))} data-k="i-${escapeHTML(item.id)}">
    ${poster(item, 'thumb')}
    <span class="hkm-row-main"><span class="hkm-row-title">${escapeHTML(item.title)}</span><span class="hkm-row-sub">${escapeHTML([kindLabel(item), byline(item)].filter(Boolean).join(' · '))}</span><span class="hkm-row-loc">${escapeHTML(where(ctx, item))}</span></span>
    <span class="hkm-row-dots">${peopleDots(ctx, item)}${loanPill(ctx, item)}</span>
    ${statusPill(rowOf(item, ctx.me)?.status ?? null)}
  </a>`;
}

function summaryLine(ctx: ViewCtx, f: ItemFilters, count: number): string {
  const shelf = ctx.idx.shelf.get(f.shelf);
  const place = shelf ? locationLabel(ctx.idx, f.shelf) : f.shelf === 'none' ? t('common.no_shelf') : '';
  const books = booksLink(shelf);
  const clear = hasFilters(f) ? `<button type="button" class="hkm-link" data-act="clear-filters" data-k="clear">${tx('filter.clear')}</button>` : '';
  return `<div class="hkm-summary">${place ? `<h1 class="hkm-eyebrow" data-k="list-place">${escapeHTML(place)}</h1>` : ''}<span class="hkm-badge" data-k="list-count">${txn('count.items', count)}</span>${books && `<span class="hkm-others">${books}</span>`}${clear}</div>`;
}

function listActions(ctx: ViewCtx): string {
  if (!ctx.can.edit) return '';
  return button(t('action.add_item'), 'add-item', 'primary', 'add-item') + button(t('action.import'), 'nav', 'text', 'import', 'data-path="/import"');
}

/** The list of the items. With the filter `shelf` it is the page of a shelf. */
export function renderItems(ctx: ViewCtx): string {
  const f = readFilters(ctx.route.query, ctx.lib.choices);
  const { items, counts } = filterItems(ctx.lib.items, f, ctx.me, ctx.lib.choices);
  const chips = statusFilters(ctx.lib.choices).map((status) => {
    const on = f.status === status;
    const label = status === 'all' ? t('filter.all') : statusLabel(status === 'none' ? null : status);
    return `<button type="button" class="hkm-seg${on ? ' on' : ''}" data-act="filter" data-key="status" data-value="${status}" data-k="st-${status}" aria-pressed="${on}">${escapeHTML(label)} <span class="hkm-seg-n">${counts[status]}</span></button>`;
  }).join('');
  const layouts = LAYOUTS.map((name) => {
    const on = f.view === name;
    const label = tx(`items.layout_${name}`);
    return `<button type="button" data-act="filter" data-key="view" data-value="${name}" data-k="lay-${name}" class="${on ? 'on' : ''}" aria-pressed="${on}" aria-label="${label}" title="${label}">${ICONS[name]}</button>`;
  }).join('');
  const any: Option = ['', t('filter.any')];
  const shown = items.slice(0, ctx.ui.limit);
  const list = f.view === 'rows'
    ? `<div class="hkm-rows">${shown.map((item) => row(ctx, item)).join('')}</div>`
    : `<div class="hkm-grid">${shown.map((item) => tile(ctx, item)).join('')}</div>`;
  const left = items.length - shown.length;
  const empty = ctx.lib.items.length ? 'items.no_match' : ctx.can.edit ? 'items.empty' : 'items.empty_user';
  return `${navBar(ctx.lib, ctx.route, listActions(ctx))}
  <div class="hkm-filterbar">
    <div class="hkm-segs" data-scroll="status" role="group" aria-label="${tx('filter.status')}">${chips}</div>
    <label class="hkm-search">${ICONS.search}<input type="search" data-input="q" data-k="q" aria-label="${tx('items.search')}" placeholder="${tx('items.search_hint')}" value="${escapeHTML(f.q)}" /></label>
  </div>
  <div class="hkm-menus" data-scroll="filters">
    ${menu('kind', [['all', t('filter.any')], ...kindsOf(ctx.lib.choices).map((kind): Option => [kind, t(`kind.${kind}`)])], f.kind)}
    ${menu('format', [any, ...formatsOf(ctx.lib.choices).map((format): Option => [format, formatLabel(format)])], f.format)}
    ${menu('shelf', [any, ['none', t('common.no_shelf')], ...shelfChoices(ctx.lib)], f.shelf)}
    ${menu('owned', OWNED.map((value): Option => [value, t(`filter.owned_${value}`)]), f.owned)}
    ${menu('sort', SORT_KEYS.map((key): Option => [key, t(`sort.${key}`)]), f.sort)}
    <div class="hkm-spacer"></div>
    <div class="hkm-toggle" role="group" aria-label="${tx('items.layout')}">${layouts}</div>
  </div>
  ${summaryLine(ctx, f, items.length)}
  ${items.length ? list : `<div class="hkm-empty">${tx(empty)}</div>`}
  ${left > 0 ? `<div class="hkm-more">${button(t('items.show_more', { n: left }), 'more', 'outline', 'more')}</div>` : ''}
  <div class="hkm-legend"><span><span class="hkm-ring ring-done" aria-hidden="true"></span>${tx('status.done')}</span><span><span class="hkm-ring ring-started" aria-hidden="true"></span>${tx('status.started')}</span></div>`;
}

// ── 1 item ───────────────────────────────────────────────────────────────────

const chips = (texts: string[]): string =>
  texts.length ? `<div class="hkm-chips">${texts.map((text) => `<span class="hkm-chip">${escapeHTML(text)}</span>`).join('')}</div>` : '';

const fact = (label: string, value: string): string =>
  value ? `<span class="hkm-kv"><span>${escapeHTML(label)}</span><span>${escapeHTML(value)}</span></span>` : '';

function loanBox(ctx: ViewCtx, loan: Loan): string {
  const person = ctx.idx.person.get(loan.person_id ?? '')?.name;
  const since = t('loan.since', { date: formatDate(loan.started) });
  const actions = ctx.can.edit
    ? `<span class="hkm-box-actions">${button(t('action.return'), 'return-loan', 'tonal', `ret-${loan.id}`, dataId(loan.id))}${button(t('action.edit'), 'edit-loan', 'text', `el-${loan.id}`, dataId(loan.id))}</span>`
    : '';
  return `<div class="hkm-box${loan.overdue ? ' late' : ''}">
    <span class="hkm-box-main">${escapeHTML(loanLabel(loan))}</span>
    <span class="hkm-box-sub">${escapeHTML([person, since, dueText(loan).text].filter(Boolean).join(' · '))}</span>
    ${loan.note ? `<span class="hkm-box-sub">${escapeHTML(loan.note)}</span>` : ''}
    ${actions}
  </div>`;
}

function copyBox(ctx: ViewCtx, copy: Copy): string {
  const digital = copy.format === 'digital';
  const { shelf } = shelfPath(ctx.idx, copy.shelf_id);
  const place = shelf ? locationLabel(ctx.idx, shelf.id) : digital ? t('format.digital') : t('common.no_shelf');
  const main = shelf
    ? `<a class="hkm-box-main" ${nav(buildPath({ view: 'items', query: { shelf: shelf.id } }))} data-k="cs-${escapeHTML(copy.id)}">${escapeHTML(place)}</a>`
    : `<span class="hkm-box-main">${escapeHTML(place)}</span>`;
  const loan = ctx.idx.loan.get(copy.loan_id ?? '');
  const acquired = [copy.acquired ? formatDate(copy.acquired) : '', copy.acquired_from].filter(Boolean).join(' · ');
  const id = dataId(copy.id);
  const actions = ctx.can.edit
    ? `<span class="hkm-box-actions">${digital ? '' : button(t('action.move'), 'move-copy', 'tonal', `mv-${copy.id}`, id)}${digital || loan ? '' : button(t('action.lend'), 'lend', 'text', `lend-${copy.id}`, id)}${button(t('action.edit'), 'edit-copy', 'text', `ec-${copy.id}`, id)}${button(t('action.delete'), 'delete-copy', 'text', `dc-${copy.id}`, id)}</span>`
    : '';
  return `<div class="hkm-box" data-copy="${escapeHTML(copy.id)}">
    ${main}
    <span class="hkm-box-sub">${escapeHTML([digital ? '' : formatLabel(copy.format), copy.edition, loan ? loanLabel(loan) : ''].filter(Boolean).join(' · '))}</span>
    ${fact(t('field.condition'), copy.condition ? t(`condition.${copy.condition}`) : '')}
    ${fact(t('field.acquired'), acquired)}
    ${fact(t('field.price'), formatMoney(copy.price, ctx.currency))}
    ${fact(t('field.value'), formatMoney(copy.value, ctx.currency))}
    ${copy.note ? `<span class="hkm-box-sub">${escapeHTML(copy.note)}</span>` : ''}
    ${actions}
  </div>`;
}

function copiesSection(ctx: ViewCtx, item: Item): string {
  const boxes = item.copies.map((copy) => copyBox(ctx, copy)).join('');
  const add = ctx.can.edit ? button(t('action.add_copy'), 'add-copy', 'tonal', 'add-copy') : '';
  return `<section class="hkm-card"><div class="hkm-card-head"><h2>${tx('item.copies')}</h2><span class="hkm-spacer"></span>${add}</div>
    ${boxes ? `<div class="hkm-boxes">${boxes}</div>` : `<p class="hkm-muted">${tx('item.no_copies')}</p>`}
  </section>`;
}

function stars(rating: number | null): string {
  const out = [1, 2, 3, 4, 5].map((n) => {
    const on = n <= (rating ?? 0);
    return `<button type="button" class="hkm-star${on ? ' on' : ''}" data-act="rate" data-value="${n}" data-k="star-${n}" aria-label="${txn('count.stars', n)}" aria-pressed="${n === rating}">${ICONS.star}</button>`;
  });
  return `<div class="hkm-stars" role="group" aria-label="${tx('field.rating')}">${out.join('')}</div>`;
}

function statusField(name: string, type: string, value: unknown): string {
  return `<label class="hkm-field small">${tx(`field.${name}`)}<input ${type} data-chg="status-field" data-key="${name}" data-k="s-${name}" value="${escapeHTML(value)}" /></label>`;
}

/** The status of 1 person. An admin can select the person. */
function statusSection(ctx: ViewCtx, item: Item): string {
  const pid = ctx.ui.statusPerson ?? ctx.me;
  const person = ctx.idx.person.get(pid ?? '');
  const mine = rowOf(item, pid);
  const others = ctx.lib.people
    .filter((other) => other.id !== pid && item.statuses[other.id])
    .map((other) => {
      const r = item.statuses[other.id];
      const facts = [r.rating ? tn('count.stars', r.rating) : '', r.finished ? formatDate(r.finished) : ''].filter(Boolean).join(' · ');
      return `<div class="hkm-hh">${personDot(other)}<span class="hkm-hh-name">${escapeHTML(other.name)}</span>${statusPill(r.status)}<span class="hkm-muted">${escapeHTML(facts)}</span></div>`;
    })
    .join('');
  const household = others ? `<span class="hkm-eyebrow">${tx('item.household')}</span><div class="hkm-household">${others}</div>` : '';
  const pick = ctx.can.edit && ctx.lib.people.length > 1
    ? `<label class="hkm-inline">${tx('field.person')} <select data-chg="status-person" data-k="sp">${options([...(person ? [] : [['', t('common.none')] as Option]), ...peopleChoices(ctx.lib)], pid)}</select></label>`
    : `<span class="hkm-muted">${escapeHTML(person?.name ?? '')}</span>`;
  const head = `<div class="hkm-card-head"><h2>${tx('field.status')}</h2><span class="hkm-spacer"></span>${pick}</div>`;
  if (!person) return `<section class="hkm-card">${head}<p class="hkm-muted">${tx('common.no_person')}</p>${household}</section>`;
  const segs = ctx.lib.choices.statuses.map((status) => {
    const on = mine?.status === status;
    return `<button type="button" class="hkm-seg${on ? ' on' : ''}" data-act="set-status" data-value="${status}" data-k="ss-${status}" aria-pressed="${on}">${on ? ICONS.check : ''}${escapeHTML(statusLabel(status))}</button>`;
  }).join('');
  return `<section class="hkm-card">${head}
    <div class="hkm-of" data-of="${escapeHTML(markOf(item.id, person.id))}">
    <div class="hkm-reading"><div class="hkm-segs" role="group" aria-label="${tx('field.status')}">${segs}</div>${stars(mine?.rating ?? null)}</div>
    <div class="hkm-fields">${statusField('started', dateInput(ctx.lib), mine?.started)}${statusField('finished', dateInput(ctx.lib), mine?.finished)}${statusField('times', numberInput(ctx.lib, 'times'), mine?.times ?? 0)}</div>
    ${mine ? button(t('item.clear_status'), 'clear-status', 'text', 'clear-status') : ''}
    </div>
    ${household}
  </section>`;
}

/** The notes for all, and the private notes of the user. Nobody else reads the private notes. */
function notesSection(ctx: ViewCtx, item: Item): string {
  const tab = ctx.me ? ctx.ui.notesTab : 'shared';
  const text = tab === 'shared' ? item.notes : rowOf(item, ctx.me)?.private_notes;
  const canEdit = tab === 'private' || ctx.can.edit;
  const names = ctx.me ? (['shared', 'private'] as const) : (['shared'] as const);
  const tabs = names
    .map((name) => `<button type="button" class="hkm-subtab${tab === name ? ' on' : ''}" data-act="notes-tab" data-value="${name}" data-k="nt-${name}" aria-pressed="${tab === name}">${tx(`item.notes_${name}`)}</button>`)
    .join('');
  const form = `<form data-form="notes" class="hkm-notes-form"><textarea name="text" rows="6" maxlength="${ctx.lib.limits.long}" data-k="notes-text" data-keep="${escapeHTML(item.id)}/${tab}" aria-label="${tx(`item.notes_${tab}`)}">${escapeHTML(text)}</textarea><div class="hkm-dlg-actions">${button(t('action.cancel'), 'notes-cancel', 'text', 'notes-cancel')}<button class="hkm-btn primary" type="submit" data-k="notes-save">${tx('action.save')}</button></div></form>`;
  const view = `${markdownBlock(text) || `<p class="hkm-muted">${tx('item.no_notes')}</p>`}${canEdit ? button(t('action.edit_notes'), 'notes-edit', 'text', 'notes-edit') : ''}`;
  return `<section class="hkm-card"><div class="hkm-subtabs">${tabs}</div>${ctx.ui.editor && canEdit ? form : view}${tab === 'private' ? `<span class="hkm-muted small">${tx('item.private_hint')}</span>` : ''}</section>`;
}

function itemActions(ctx: ViewCtx, item: Item): string {
  if (!ctx.can.edit) return '';
  const lookup = item.ref
    ? button(t('lookup.refresh'), 'refresh-item', 'tonal', 'refresh') + button(t('lookup.change'), 'link-item', 'text', 'link') + button(t('lookup.unlink'), 'unlink-item', 'text', 'unlink')
    : item.kind === 'movie' && ctx.lib.lookupReady
      ? button(t('lookup.find'), 'link-item', 'tonal', 'link')
      : '';
  return `<div class="hkm-detail-actions">${button(t('action.edit'), 'edit-item', 'tonal', 'edit-item')}${lookup}${item.wishlist ? '' : button(t('action.add_to_wishlist'), 'wish-this', 'text', 'wish-this')}${button(t('action.delete'), 'delete-item', 'danger', 'delete-item')}</div>`;
}

/** The page of an item. */
export function renderItem(ctx: ViewCtx, item: Item | undefined): string {
  const back = `<button type="button" class="hkm-back" data-act="back" data-k="back">${ICONS.back}${tx('action.back')}</button>`;
  if (!item) return `${navBar(ctx.lib, ctx.route)}${back}<div class="hkm-empty">${tx('item.gone')}</div>`;
  const by = item.made_by
    .map((name) => `<a ${nav(buildPath({ view: 'items', query: { q: name } }))}>${escapeHTML(name)}</a>`)
    .join(', ');
  const movie = item.kind === 'movie' ? item.movie : undefined;
  const meta = [kindLabel(item), item.year, movie?.runtime ? tn('count.minutes', movie.runtime) : ''].filter(Boolean).join(' · ');
  const original = movie?.original_title && movie.original_title !== item.title ? movie.original_title : '';
  const tmdb = item.ref?.source === 'tmdb' ? ` · <a href="${escapeHTML(tmdbPage(item.ref))}" target="_blank" rel="noreferrer noopener">TMDB</a>` : '';
  const wisher = ctx.idx.person.get(item.wishlist?.person_id ?? '')?.name ?? '';
  const wish = item.wishlist
    ? `<div class="hkm-banner">${tx('item.on_wishlist', { name: wisher })}${ctx.can.edit ? button(t('action.got_it'), 'got-it', 'tonal', 'got-it', dataId(item.id)) : ''}</div>`
    : '';
  const loans = (ctx.idx.openLoans.get(item.id) ?? []).map((loan) => loanBox(ctx, loan)).join('');
  const posterActions = ctx.can.edit
    ? `<div class="hkm-cover-actions">${button(t(item.poster ? 'poster.change' : 'poster.add'), 'pick-poster', 'tonal', 'pick-poster')}${item.poster ? button(t('poster.remove'), 'remove-poster', 'text', 'remove-poster') : ''}</div>`
    : '';
  return `${navBar(ctx.lib, ctx.route)}
  ${back}
  <div class="hkm-of" data-of="${escapeHTML(markOf(item.id))}">
  <div class="hkm-detail">
    <div class="hkm-detail-cover">${poster(item, 'large')}${posterActions}</div>
    <div class="hkm-detail-info">
      <h1>${escapeHTML(item.title)}</h1>
      ${original ? `<span class="hkm-subtitle">${escapeHTML(original)}</span>` : ''}
      ${by ? `<span class="hkm-byline">${by}</span>` : ''}
      <span class="hkm-muted">${escapeHTML(meta)}${tmdb}</span>
      ${chips([...item.genres, ...item.tags])}
      ${wish}
      ${item.description ? `<p class="hkm-desc">${escapeHTML(item.description)}</p>` : ''}
      ${fact(t('field.cast'), movie?.cast.join(', ') ?? '')}
      ${fact(t('field.barcode'), item.barcode)}
      ${loans ? `<div class="hkm-boxes">${loans}</div>` : ''}
    </div>
  </div>
  ${copiesSection(ctx, item)}
  <div class="hkm-two">${statusSection(ctx, item)}${notesSection(ctx, item)}</div>
  ${itemActions(ctx, item)}
  </div>`;
}
