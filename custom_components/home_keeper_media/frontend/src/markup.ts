// The markup that the views and the card share. Each function gives an HTML string, and
// escapes each text of a user.

import type { MediaApi } from './api';
import { formatDate, t, tn } from './i18n';
import type { Format, Item, Lib, Loan, Person, Ranges, Shelf, Status } from './types';
import {
  buildPath,
  dueKind,
  escapeHTML,
  initials,
  posterColors,
  PosterUrls,
  SIGN_SECONDS,
  type TabRoute,
} from './utils';

/** The address of the tab in the panel. A path of the tab comes after it. */
export const TAB_BASE = '/home-keeper/media';
/** The address of the tab of Home Keeper Library. */
export const LIBRARY_BASE = '/home-keeper/library';

const svg = (d: string, size = 18): string =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;

export const ICONS = {
  search: svg('<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>'),
  grid: svg('<rect x="4" y="4" width="6" height="7"/><rect x="14" y="4" width="6" height="7"/><rect x="4" y="14" width="6" height="7"/><rect x="14" y="14" width="6" height="7"/>', 16),
  rows: svg('<path d="M4 6h16M4 12h16M4 18h16"/>', 16),
  back: svg('<path d="M15 6l-6 6 6 6"/>'),
  close: svg('<path d="M6 6l12 12M18 6L6 18"/>'),
  check: svg('<path d="M5 12l5 5 9-10"/>', 16),
  star: '<svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/></svg>',
};

/** An escaped text in the language of the user. */
export const tx = (key: string, params?: Record<string, string | number>): string => escapeHTML(t(key, params));
/** An escaped text with a count. */
export const txn = (key: string, n: number): string => escapeHTML(tn(key, n));

/** The full address of a path of the tab, for a real link. */
export const href = (path: string): string => `${TAB_BASE}${path}`;
export const itemPath = (id: string): string => buildPath({ view: 'item', id });
export const shelfItemsPath = (id: string): string => buildPath({ view: 'items', query: { shelf: id } });

/**
 * The attributes of a link in the tab. A plain click goes through `host.navigate`, and a
 * click with a key opens the address in a new browser tab.
 */
export const nav = (path: string): string =>
  `href="${escapeHTML(href(path))}" data-act="nav" data-path="${escapeHTML(path)}"`;

/**
 * "12 books" as a link to the books on the shelf, or '' if the library has no book there.
 * The panel opens the tab of the library with no load of the page.
 */
export function booksLink(shelf: Shelf | undefined): string {
  if (!shelf?.library_books) return '';
  const path = `${LIBRARY_BASE}/books;shelf=${encodeURIComponent(shelf.id)}`;
  return `<a href="${escapeHTML(path)}" data-k="bk-${escapeHTML(shelf.id)}">${txn('count.books', shelf.library_books)}</a>`;
}

// ── Posters ──────────────────────────────────────────────────────────────────

/** The signed addresses. The tab shares them, and each card on a page too. */
export const posterUrls = new PosterUrls();

/**
 * The poster of an item: the picture, or a colored block with the title. A poster with no
 * signed address shows the block, and `wirePosters` signs it.
 */
export function poster(item: Item, size: 'tile' | 'thumb' | 'large' = 'tile'): string {
  const { bg, ink } = posterColors(item.id);
  const src = item.poster ? posterUrls.get(item.poster, Date.now()) : undefined;
  const by = size === 'thumb' ? '' : `<span class="hkm-cover-author">${escapeHTML(item.made_by[0] ?? '')}</span>`;
  const inner = src
    ? `<img src="${escapeHTML(src)}" alt="" loading="lazy" />`
    : `<span class="hkm-cover-title">${escapeHTML(item.title)}</span>${by}`;
  const path = item.poster ? ` data-poster="${escapeHTML(item.poster)}"` : '';
  return `<span class="hkm-cover hkm-cover-${size}${src ? ' has-img' : ''}" style="--c:${bg};--ink:${ink}"${path} aria-hidden="true">${inner}</span>`;
}

/** Signs the posters that an element shows, and signs them again before the addresses end. */
export class PosterSigner {
  private _timer: ReturnType<typeof setTimeout> | undefined;
  /** The number of the last render. An older one does no more work. */
  private _run = 0;

  /** After each render of *root*. *draw* renders it again with the new addresses. */
  wire(root: ParentNode, api: MediaApi, draw: () => void): void {
    this.stop();
    const run = this._run;
    const paths = [...root.querySelectorAll<HTMLElement>('[data-poster]')].map((el) => el.dataset.poster!);
    void posterUrls.ensure(paths, (path) => api.signPath(path, SIGN_SECONDS), Date.now()).then((signed) => {
      if (run !== this._run) return;
      if (signed) return draw();
      const wait = posterUrls.wait(paths, Date.now());
      // A page can stay open for days with no other render, such as on a tablet on a wall.
      if (wait !== null) this._timer = setTimeout(() => this.wire(root, api, draw), wait);
    });
  }

  /** The element left the page. */
  stop(): void {
    this._run += 1;
    clearTimeout(this._timer);
  }
}

// ── Items ────────────────────────────────────────────────────────────────────

/** What an item is: "Movie", or the label that the user typed. */
export const kindLabel = (item: Item): string => (item.kind === 'other' && item.other?.label) || t(`kind.${item.kind}`);

export const formatLabel = (format: Format): string => t(`format.${format}`);

/** "Ridley Scott · 1979". */
export const byline = (item: Item): string => [item.made_by.join(', '), item.year].filter(Boolean).join(' · ');

export const statusLabel = (status: Status | null): string => t(`status.${status ?? 'none'}`);

/** A status as a pill with its name. */
export function statusPill(status: Status | null): string {
  return `<span class="hkm-pill st-${status ?? 'none'}">${escapeHTML(statusLabel(status))}</span>`;
}

/** A round mark for a person, with the first letter of the name. A ring shows the status. */
export function personDot(person: Person | undefined, status: Status | null = null): string {
  if (!person) return '';
  const label = escapeHTML(status ? `${person.name}: ${statusLabel(status)}` : person.name);
  const ring = status === 'done' || status === 'started' ? ` ring-${status}` : '';
  return `<span class="hkm-dot${ring}" style="--p:${person.color}" title="${label}" role="img" aria-label="${label}">${escapeHTML(initials(person.name))}</span>`;
}

// ── Loans ────────────────────────────────────────────────────────────────────

/** "Loan: Jo", or only "Loan" for a user who cannot read the other party. */
export function loanLabel(loan: Loan): string {
  const word = t(loan.direction === 'out' ? 'loan.out' : 'loan.in');
  return loan.party ? `${word}: ${loan.party}` : word;
}

/** The text and the class of the date of a loan. */
export function dueText(loan: Loan): { text: string; cls: string } {
  if (loan.returned) return { text: t('loan.returned_on', { date: formatDate(loan.returned) }), cls: '' };
  const kind = dueKind(loan.days_left);
  const days = Math.abs(loan.days_left ?? 0);
  if (kind === 'none') return { text: t('loan.no_date'), cls: '' };
  if (kind === 'overdue') return { text: tn('loan.overdue_days', days), cls: 'late' };
  if (kind === 'today') return { text: t('loan.due_today'), cls: 'soon' };
  return { text: tn('loan.due_in_days', days), cls: kind === 'soon' ? 'soon' : '' };
}

// ── Controls ─────────────────────────────────────────────────────────────────

type Weight = 'primary' | 'tonal' | 'text' | 'outline' | 'danger';

/** A button with an escaped label. *key* is its `data-k`, and *attrs* has more attributes. */
export function button(label: string, act: string, weight: Weight, key: string, attrs = ''): string {
  return `<button type="button" class="hkm-btn ${weight}" data-act="${act}" data-k="${escapeHTML(key)}" ${attrs}>${escapeHTML(label)}</button>`;
}

/** The attributes of an input for a number, with the range from the backend. */
export const numberInput = (lib: Lib, name: keyof Ranges): string =>
  `type="number" min="${lib.limits[name].min}" max="${lib.limits[name].max}" inputmode="numeric"`;

/** The attribute with the id of a record. */
export const dataId = (id: string): string => `data-id="${escapeHTML(id)}"`;

export type Option = [value: string, label: string];

/** `<option>` elements. */
export function options(items: Option[], selected: string | null | undefined): string {
  return items
    .map(([value, label]) => `<option value="${escapeHTML(value)}"${value === (selected ?? '') ? ' selected' : ''}>${escapeHTML(label)}</option>`)
    .join('');
}

/** The shelves as "Room › Bookcase › Shelf", in the order of the home. */
export function shelfChoices(lib: Lib): Option[] {
  const cases = new Map(lib.bookcases.map((c) => [c.id, c]));
  const rooms = new Map(lib.rooms.map((r) => [r.id, r]));
  return lib.shelves.map((shelf) => {
    const bookcase = cases.get(shelf.bookcase_id);
    return [shelf.id, [rooms.get(bookcase?.room_id ?? '')?.name, bookcase?.name, shelf.name].join(' › ')];
  });
}

export const peopleChoices = (lib: Lib): Option[] => lib.people.map((person) => [person.id, person.name]);

/** The pages of the tab, with the actions of the page on the right. */
export function navBar(lib: Lib, route: TabRoute, actions = ''): string {
  const current = route.view === 'item' || route.view === 'import' ? 'items' : route.view;
  const counts: Record<string, number> = {
    loans: lib.loans.filter((loan) => !loan.returned).length,
    wishlist: lib.items.filter((item) => item.wishlist && !item.wishlist.bought).length,
  };
  const chips = (['items', 'shelves', 'loans', 'wishlist', 'settings'] as const)
    .map((view) => {
      const on = view === current;
      const badge = counts[view] ? ` <span class="hkm-badge${view === 'loans' ? ' warn' : ''}">${counts[view]}</span>` : '';
      return `<a class="hkm-navchip${on ? ' on' : ''}" ${nav(buildPath({ view }))} data-k="nav-${view}"${on ? ' aria-current="page"' : ''}>${tx(`nav.${view}`)}${badge}</a>`;
    })
    .join('');
  return `<div class="hkm-navrow"><nav class="hkm-nav" data-scroll="nav" aria-label="${tx('nav.label')}">${chips}</nav><div class="hkm-spacer"></div><div class="hkm-actions">${actions}</div></div>`;
}
