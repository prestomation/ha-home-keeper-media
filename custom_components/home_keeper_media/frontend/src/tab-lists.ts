// The pages for the loans, the wishlist and the settings.

import { formatDate, t } from './i18n';
import { button, byline, dataId, dueText, formatLabel, itemPath, loanLabel, nav, navBar, options, personDot, poster, tx, type Option } from './markup';
import type { ViewCtx } from './tab-types';
import { tmdbNotice } from './tmdb';
import type { Item, Loan, Person } from './types';
import { buildPath, escapeHTML, LOAN_TABS, loansFor, readLoanTab } from './utils';
import { PANEL_VERSION } from 'panel-version';

// ── Loans ────────────────────────────────────────────────────────────────────

function loanRow(ctx: ViewCtx, loan: Loan): string {
  const item = ctx.idx.item.get(loan.item_id);
  const due = dueText(loan);
  const meta = [
    loan.returned ? loanLabel(loan) : loan.party,
    ctx.idx.person.get(loan.person_id ?? '')?.name,
    loan.format ? formatLabel(loan.format) : '',
    t('loan.since', { date: formatDate(loan.started) }),
  ];
  const id = dataId(loan.id);
  const back = loan.returned
    ? button(t('action.reopen'), 'reopen-loan', 'text', `ro-${loan.id}`, id)
    : button(t('action.return'), 'return-loan', 'tonal', `rl-${loan.id}`, id);
  const actions = ctx.can.edit
    ? `${back}${button(t('action.edit'), 'edit-loan', 'text', `el-${loan.id}`, id)}${button(t('action.delete'), 'delete-loan', 'text', `dl-${loan.id}`, id)}`
    : '';
  return `<div class="hkm-listrow ${due.cls}" data-loan="${escapeHTML(loan.id)}">
    <span class="hkm-edge"></span>
    ${item ? poster(item, 'thumb') : ''}
    <span class="hkm-row-main"><a class="hkm-row-title" ${nav(itemPath(loan.item_id))} data-k="li-${escapeHTML(loan.id)}">${escapeHTML(loan.title)}</a><span class="hkm-row-sub">${escapeHTML(meta.filter(Boolean).join(' · '))}</span>${loan.note ? `<span class="hkm-row-loc">${escapeHTML(loan.note)}</span>` : ''}</span>
    <span class="hkm-pill due ${due.cls}">${escapeHTML(due.text)}</span>
    <span class="hkm-row-acts">${actions}</span>
  </div>`;
}

/** The loans: lent out, borrowed or returned. */
export function renderLoans(ctx: ViewCtx): string {
  const tab = readLoanTab(ctx.route.query);
  const tabs = LOAN_TABS.map((name) => {
    const on = name === tab;
    return `<a class="hkm-subtab${on ? ' on' : ''}" ${nav(buildPath({ view: 'loans', query: { tab: name } }))} data-replace="1" data-k="lt-${name}"${on ? ' aria-current="page"' : ''}>${tx(`loans.tab_${name}`)} <span class="hkm-seg-n">${loansFor(ctx.lib.loans, name).length}</span></a>`;
  }).join('');
  const actions = ctx.can.edit
    ? button(t('action.lend_item'), 'lend', 'primary', 'lend') + button(t('action.add_borrowed'), 'borrow', 'tonal', 'borrow')
    : '';
  const rows = loansFor(ctx.lib.loans, tab).map((loan) => loanRow(ctx, loan)).join('');
  return `${navBar(ctx.lib, ctx.route, actions)}
  <section class="hkm-card">
    <div class="hkm-subtabs">${tabs}</div>
    <div class="hkm-list">${rows || `<div class="hkm-empty">${tx(`loans.empty_${tab}`)}</div>`}</div>
  </section>`;
}

// ── Wishlist ─────────────────────────────────────────────────────────────────

function wishRow(ctx: ViewCtx, item: Item): string {
  const wish = item.wishlist!;
  const person = ctx.idx.person.get(wish.person_id);
  const id = dataId(item.id);
  const buy = ctx.can.edit
    ? `<label class="hkm-check"><input type="checkbox" data-chg="wish-buy" ${id} data-k="buy-${escapeHTML(item.id)}"${wish.buy ? ' checked' : ''} />${tx('wishlist.buy')}</label>
      <span class="hkm-row-acts">${button(t('action.got_it'), 'got-it', 'tonal', `got-${item.id}`, id)}${button(t('action.remove'), 'wish-remove', 'text', `wr-${item.id}`, id)}</span>`
    : wish.buy ? `<span class="hkm-pill">${tx('wishlist.buy')}</span>` : '';
  return `<div class="hkm-listrow" data-wish="${escapeHTML(item.id)}">
    ${poster(item, 'thumb')}
    <span class="hkm-row-main"><a class="hkm-row-title" ${nav(itemPath(item.id))} data-k="wi-${escapeHTML(item.id)}">${escapeHTML(item.title)}</a><span class="hkm-row-sub">${escapeHTML(byline(item))}</span></span>
    ${wish.bought ? `<span class="hkm-pill ok">${tx('wishlist.bought')}</span>` : ''}
    <span class="hkm-who">${personDot(person)}<span>${escapeHTML(person?.name ?? '')}</span></span>
    ${buy}
  </div>`;
}

/** The wishlist of all people, the newest entry first. */
export function renderWishlist(ctx: ViewCtx): string {
  const items = ctx.lib.items
    .filter((item) => item.wishlist)
    .sort((a, b) => b.wishlist!.added_at.localeCompare(a.wishlist!.added_at));
  const lists = ctx.lib.people
    .map((person) => {
      const list = person.wishlist_todo ? ctx.todoName(person.wishlist_todo) : t('settings.no_list');
      return `<span class="hkm-todo">${personDot(person)}${escapeHTML(`${person.name}: ${list}`)}</span>`;
    })
    .join('');
  const info = ctx.can.edit
    ? `<div class="hkm-banner info"><div class="hkm-todos">${lists}<span class="hkm-muted small">${tx('wishlist.buy_hint')}</span></div><span class="hkm-spacer"></span>${button(t('action.change'), 'nav', 'text', 'wish-change', 'data-path="/settings"')}</div>`
    : '';
  const add = ctx.can.edit ? button(t('action.add_to_wishlist'), 'wish-add', 'primary', 'wish-add') : '';
  return `${navBar(ctx.lib, ctx.route, add)}
  ${info}
  <section class="hkm-card"><div class="hkm-list">${items.map((item) => wishRow(ctx, item)).join('') || `<div class="hkm-empty">${tx('wishlist.empty')}</div>`}</div></section>`;
}

// ── Settings ─────────────────────────────────────────────────────────────────

function personRow(ctx: ViewCtx, person: Person, lists: Option[]): string {
  const id = dataId(person.id);
  const k = escapeHTML(person.id);
  const list = person.wishlist_todo;
  // A list that is gone now stays in the menu, so a save does not change it.
  const choices = list && !lists.some(([value]) => value === list) ? [...lists, [list, ctx.todoName(list)] as Option] : lists;
  const todo = ctx.can.edit
    ? `<td><select class="hkm-input" data-chg="person" data-key="wishlist_todo" ${id} data-k="pt-${k}" aria-label="${tx('settings.wishlist_list')}">${options(choices, list)}</select></td>`
    : '';
  return `<tr>
    <th scope="row"><span class="hkm-who">${personDot(person)}<span>${escapeHTML(person.name)}</span></span></th>
    <td><label class="hkm-check"><input type="checkbox" data-chg="person" data-key="share_status" ${id} data-k="ps-${k}"${person.share_status ? ' checked' : ''} /><span class="hkm-sr">${tx('settings.share_status')}</span></label></td>
    <td><input class="hkm-input narrow" type="number" min="1" max="10000" inputmode="numeric" data-chg="person" data-key="yearly_goal" ${id} data-k="pg-${k}" value="${escapeHTML(person.yearly_goal)}" aria-label="${tx('settings.yearly_goal')}" /></td>
    ${todo}
  </tr>`;
}

/** The settings of the people, the files and the lookup. A user sees only their own row. */
export function renderSettings(ctx: ViewCtx): string {
  const people = ctx.lib.people.filter((person) => ctx.can.edit || person.id === ctx.me);
  const lists: Option[] = [['', t('settings.no_list')], ...ctx.ui.todoLists.map((list): Option => [list.entity_id, list.name])];
  const heads = ['field.person', 'settings.share_status', 'settings.yearly_goal', ...(ctx.can.edit ? ['settings.wishlist_list'] : [])];
  const table = people.length
    ? `<div class="hkm-tablewrap"><table class="hkm-table">
        <thead><tr>${heads.map((key) => `<th scope="col">${tx(key)}</th>`).join('')}</tr></thead>
        <tbody>${people.map((person) => personRow(ctx, person, lists)).join('')}</tbody>
      </table></div>`
    : `<p class="hkm-muted">${tx('common.no_person')}</p>`;
  const files = ctx.can.edit
    ? `<section class="hkm-card">
        <h2>${tx('settings.files')}</h2>
        <p class="hkm-muted small">${tx('settings.files_hint')}</p>
        <div class="hkm-detail-actions">${button(t('action.export'), 'export', 'tonal', 'export')}${button(t('action.import'), 'nav', 'text', 'import', 'data-path="/import"')}</div>
      </section>`
    : '';
  return `${navBar(ctx.lib, ctx.route)}
  <section class="hkm-card">
    <h2>${tx('settings.people')}</h2>
    <p class="hkm-muted small">${tx('settings.people_hint')}</p>
    ${table}
  </section>
  ${files}
  <section class="hkm-card">
    <h2>${tx('settings.about')}</h2>
    <p>${tx('common.version', { version: PANEL_VERSION })}</p>
    ${ctx.can.edit && !ctx.lib.lookupReady ? lookupHint() : ''}
    ${tmdbNotice(ctx.lib)}
  </section>`;
}

/** The page of the integration, where an admin gives the key of the lookup. */
const INTEGRATION_PAGE = '/config/integrations/integration/home_keeper_media';

/** How an admin turns on the lookup. */
export function lookupHint(): string {
  return `<div class="hkm-banner info" data-k="lookup-hint"><span>${tx('lookup.no_key')} <a href="${INTEGRATION_PAGE}" data-k="lookup-setup">${tx('lookup.open_settings')}</a></span></div>`;
}
