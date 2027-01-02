// The logic of the tab and the card that needs no page, no clock and no Home Assistant.
//
// The caller gives the time and the data. The mutation gate runs on this file, so
// `test/utils.test.js` has a test for each function.

import type {
  Bookcase,
  Choices,
  Copy,
  Format,
  Item,
  Kind,
  Lib,
  Loan,
  Person,
  RawPerson,
  RawState,
  Room,
  Shelf,
  Status,
  StatusRow,
} from './types';

// ── Text ─────────────────────────────────────────────────────────────────────

/** Escape a text of a user before it goes into the markup. */
export function escapeHTML(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/** Lower case with no accents, for a search and for a sort. */
export function fold(value: unknown): string {
  return String(value ?? '')
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase();
}

/** The first letter of a name in upper case, or "?" for an empty name. */
export function initials(name: string): string {
  const [first] = name.trim();
  return first ? first.toUpperCase() : '?';
}

// ── Kinds ────────────────────────────────────────────────────────────────────

export const kindsOf = (choices: Choices): Kind[] => Object.keys(choices.kinds) as Kind[];

/** The formats of all kinds, each one 1 time. */
export const formatsOf = (choices: Choices): Format[] => [...new Set(Object.values(choices.kinds).flat())];

/**
 * The formats for a copy of *kind*. The first one is for a new copy. *current* stays in the
 * list, also after a change of the kind.
 */
export function formatsFor(choices: Choices, kind: Kind, current: Format | null = null): Format[] {
  const formats = choices.kinds[kind];
  return current && !formats.includes(current) ? [...formats, current] : formats;
}

/** The labels of the kind "other" that the library has, sorted. */
export function usedLabels(items: Item[]): string[] {
  const labels = items.map((item) => item.other?.label ?? '').filter(Boolean);
  return [...new Set(labels)].sort((a, b) => a.localeCompare(b));
}

// ── State ────────────────────────────────────────────────────────────────────

export const PERSON_COLORS = ['#00695c', '#6a1b9a', '#c62828', '#1565c0', '#ef6c00', '#2e7d32', '#4527a0', '#ad1457'];

/** The people, sorted by name. Each one gets the next color. */
export function normalizePeople(raw: RawPerson[]): Person[] {
  return raw
    .map((row) => ({
      id: row.person_id,
      name: row.name,
      share_status: row.share_status,
      yearly_goal: row.yearly_goal ?? null,
      wishlist_todo: row.wishlist_todo ?? null,
      done: row.done_this_year ?? 0,
    }))
    .sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id))
    .map((person, i) => ({ ...person, color: PERSON_COLORS[i % PERSON_COLORS.length] }));
}

/** Turn the reply of `get_state` into flat lists. The places keep their order. */
export function normalizeState(raw: RawState): Lib {
  const rooms: Room[] = [];
  const bookcases: Bookcase[] = [];
  const shelves: Shelf[] = [];
  for (const { bookcases: cases, ...room } of raw.places.rooms) {
    rooms.push(room);
    for (const { shelves: rows, ...bookcase } of cases) {
      bookcases.push(bookcase);
      shelves.push(...rows);
    }
  }
  return {
    items: raw.items,
    copies: raw.items.flatMap((item) => item.copies),
    loans: raw.loans,
    rooms,
    bookcases,
    shelves,
    places: raw.places.status,
    people: normalizePeople(raw.people),
    me: raw.me,
    lookupReady: raw.lookup?.ready === true,
    sources: raw.lookup?.attribution ?? {},
    today: raw.today,
    choices: raw.choices,
    limits: raw.limits,
    tab: raw.tab,
  };
}

export interface Index {
  room: Map<string, Room>;
  bookcase: Map<string, Bookcase>;
  shelf: Map<string, Shelf>;
  item: Map<string, Item>;
  copy: Map<string, Copy>;
  loan: Map<string, Loan>;
  person: Map<string, Person>;
  /** The copies on each shelf. The key '' has the physical copies with no shelf. */
  copiesByShelf: Map<string, Copy[]>;
  /** The loans that are not returned, by item. */
  openLoans: Map<string, Loan[]>;
}

const byId = <T extends { id: string }>(rows: T[]): Map<string, T> => new Map(rows.map((row) => [row.id, row]));

function push<T>(map: Map<string, T[]>, key: string, value: T): void {
  const list = map.get(key);
  if (list) list.push(value);
  else map.set(key, [value]);
}

/** Build the maps that the views use. */
export function buildIndex(lib: Lib): Index {
  const idx: Index = {
    room: byId(lib.rooms),
    bookcase: byId(lib.bookcases),
    shelf: byId(lib.shelves),
    item: byId(lib.items),
    copy: byId(lib.copies),
    loan: byId(lib.loans),
    person: byId(lib.people),
    copiesByShelf: new Map(),
    openLoans: new Map(),
  };
  for (const copy of lib.copies) {
    if (copy.format !== 'digital') push(idx.copiesByShelf, copy.shelf_id ?? '', copy);
  }
  for (const loan of lib.loans) if (!loan.returned) push(idx.openLoans, loan.item_id, loan);
  return idx;
}

/** The room, the bookcase and the shelf of a shelf id. */
export function shelfPath(idx: Index, shelfId: string | null | undefined): { room?: Room; bookcase?: Bookcase; shelf?: Shelf } {
  const shelf = idx.shelf.get(shelfId ?? '');
  const bookcase = idx.bookcase.get(shelf?.bookcase_id ?? '');
  return { shelf, bookcase, room: idx.room.get(bookcase?.room_id ?? '') };
}

/** "Room › Bookcase › Shelf", or '' for no shelf. */
export function locationLabel(idx: Index, shelfId: string | null | undefined): string {
  const { room, bookcase, shelf } = shelfPath(idx, shelfId);
  return [room?.name, bookcase?.name, shelf?.name].filter(Boolean).join(' › ');
}

/** "Room · Shelf", the short form for a tile. */
export function shortLocation(idx: Index, shelfId: string | null | undefined): string {
  const { room, shelf } = shelfPath(idx, shelfId);
  return [room?.name, shelf?.name].filter(Boolean).join(' · ');
}

/** The items with a copy on 1 of *shelfIds*, each item 1 time. */
export function itemsOn(idx: Index, shelfIds: string[]): Item[] {
  const ids = new Set(shelfIds.flatMap((id) => idx.copiesByShelf.get(id) ?? []).map((copy) => copy.item_id));
  return [...ids].map((id) => idx.item.get(id)!);
}

/** The ids of the shelves in a room. */
export function shelvesOfRoom(lib: Lib, roomId: string): string[] {
  const cases = new Set(lib.bookcases.filter((c) => c.room_id === roomId).map((c) => c.id));
  return lib.shelves.filter((s) => cases.has(s.bookcase_id)).map((s) => s.id);
}

// ── Addresses ────────────────────────────────────────────────────────────────

export type View = 'items' | 'item' | 'shelves' | 'loans' | 'wishlist' | 'import' | 'settings';

export interface TabRoute {
  view: View;
  /** The item of `item`, or the room of `shelves`. */
  id: string | null;
  /** The `;key=value` parameters that are not the default. */
  query: Record<string, string>;
}

/** The default of each parameter. A default is not in the address. */
export const QUERY_DEFAULTS: Record<string, string> = {
  kind: 'all',
  status: 'all',
  owned: 'all',
  sort: 'title',
  view: 'grid',
  tab: 'out',
};

/** The parameters of each view, in the order of the address. */
const VIEW_QUERY: Record<View, string[]> = {
  items: ['q', 'kind', 'status', 'format', 'shelf', 'owned', 'sort', 'view'],
  item: [],
  shelves: [],
  loans: ['tab'],
  wishlist: [],
  import: [],
  settings: [],
};

function decodePart(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

function cleanQuery(view: View, query: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const key of VIEW_QUERY[view]) {
    const value = query[key];
    if (value && value !== QUERY_DEFAULTS[key]) out[key] = value;
  }
  return out;
}

/**
 * Read a path of the tab, which is the part after `/home-keeper/media`.
 *
 * The parameters are on the last segment, such as `/items;q=alien;status=done`. The panel
 * of Home Keeper keeps only the path, so a `?` or a `#` does not get here. An unknown path
 * gives the list of the items.
 */
export function parseRoute(path: string): TabRoute {
  const parts = path.split('/').filter(Boolean);
  const [last = '', ...params] = (parts.pop() ?? '').split(';');
  const query: Record<string, string> = {};
  for (const part of params) {
    const eq = part.indexOf('=');
    if (eq > 0) query[decodePart(part.slice(0, eq))] = decodePart(part.slice(eq + 1));
  }
  const [head, id = null] = [...parts, last].map(decodePart);
  let view: View = 'items';
  if (head === 'items' && id) view = 'item';
  else if (Object.keys(VIEW_QUERY).includes(head) && head !== 'item') view = head as View;
  return { view, id: view === 'item' || view === 'shelves' ? id : null, query: cleanQuery(view, query) };
}

/** The path of a route. `parseRoute` reads it back. */
export function buildPath(route: { view: View; id?: string | null; query?: Record<string, string> }): string {
  const head = route.view === 'item' ? 'items' : route.view;
  const id = route.id ? `/${encodeURIComponent(route.id)}` : '';
  const params = Object.entries(cleanQuery(route.view, route.query ?? {}));
  return `/${head}${id}${params.map(([key, value]) => `;${key}=${encodeURIComponent(value)}`).join('')}`;
}

/** A copy of *query* with a new value for *key*. An empty value removes the key. */
export function withQuery(query: Record<string, string>, key: string, value: string): Record<string, string> {
  return { ...query, [key]: value };
}

// ── The list of the items ────────────────────────────────────────────────────

/** "none" is an item with no status of the person. */
export type StatusFilter = 'all' | 'none' | Status;
export const statusFilters = (choices: Choices): StatusFilter[] => ['all', ...choices.statuses, 'none'];
export type SortKey = 'title' | 'year' | 'added' | 'rating';
export const SORT_KEYS: SortKey[] = ['title', 'year', 'added', 'rating'];
export const OWNED = ['all', 'yes', 'no'] as const;
export const LAYOUTS = ['grid', 'rows'] as const;

export interface ItemFilters {
  q: string;
  kind: 'all' | Kind;
  status: StatusFilter;
  format: '' | Format;
  /** A shelf id, "none" for no shelf, or ''. */
  shelf: string;
  owned: (typeof OWNED)[number];
  sort: SortKey;
  view: (typeof LAYOUTS)[number];
}

function oneOf<T extends string>(value: string | undefined, allowed: readonly T[]): T {
  return allowed.includes(value as T) ? (value as T) : allowed[0];
}

/** Read the filters from the parameters. An unknown value is the same as no filter. */
export function readFilters(query: Record<string, string>, choices: Choices): ItemFilters {
  return {
    q: query.q ?? '',
    kind: oneOf(query.kind, ['all', ...kindsOf(choices)]),
    status: oneOf(query.status, statusFilters(choices)),
    format: oneOf(query.format, ['', ...formatsOf(choices)]),
    shelf: query.shelf ?? '',
    owned: oneOf(query.owned, OWNED),
    sort: oneOf(query.sort, SORT_KEYS),
    view: oneOf(query.view, LAYOUTS),
  };
}

/** True if a filter makes the list shorter. */
export function hasFilters(f: ItemFilters): boolean {
  return Boolean(f.q || f.format || f.shelf) || [f.kind, f.status, f.owned].some((value) => value !== 'all');
}

/** The row of a person for an item, or null. */
export function rowOf(item: Item, personId: string | null | undefined): StatusRow | null {
  return item.statuses[personId ?? ''] ?? null;
}

/** True if each word of *q* is in the texts of *item*. */
export function matchesSearch(item: Item, q: string, personId: string | null): boolean {
  const text = fold(
    [
      item.title,
      item.movie?.original_title,
      item.other?.label,
      item.year,
      item.barcode,
      item.notes,
      rowOf(item, personId)?.private_notes,
      ...item.creators,
      ...(item.movie?.directors ?? []),
      ...(item.movie?.cast ?? []),
      ...item.genres,
      ...item.tags,
    ].join('\n'),
  );
  return fold(q)
    .split(/\s+/)
    .every((word) => text.includes(word));
}

/** True if 1 copy of *item* fits both the format and the shelf. */
function hasCopy(item: Item, f: ItemFilters): boolean {
  if (!f.format && !f.shelf) return true;
  return item.copies.some((copy) => {
    if (f.format && copy.format !== f.format) return false;
    if (f.shelf === 'none') return !copy.shelf_id && copy.format !== 'digital';
    return !f.shelf || copy.shelf_id === f.shelf;
  });
}

function matchesStatus(item: Item, status: StatusFilter, me: string | null): boolean {
  return status === 'all' || (rowOf(item, me)?.status ?? 'none') === status;
}

/** True if *item* fits each filter, but for the status. */
function matchesBase(item: Item, f: ItemFilters, me: string | null): boolean {
  if (f.kind !== 'all' && item.kind !== f.kind) return false;
  if (f.owned !== 'all' && (f.owned === 'yes') !== item.copies.length > 0) return false;
  return hasCopy(item, f) && matchesSearch(item, f.q, me);
}

/** Sort items. The backend sends them by title, and 2 equal items keep that order. */
export function sortItems(items: Item[], key: SortKey, me: string | null): Item[] {
  const compare: Record<SortKey, (a: Item, b: Item) => number> = {
    title: () => 0,
    year: (a, b) => (b.year ?? 0) - (a.year ?? 0),
    added: (a, b) => b.created_at.localeCompare(a.created_at),
    rating: (a, b) => (rowOf(b, me)?.rating ?? 0) - (rowOf(a, me)?.rating ?? 0),
  };
  return [...items].sort(compare[key]);
}

/** The items that fit each filter, sorted, and the number of items for each status. */
export function filterItems(
  items: Item[],
  f: ItemFilters,
  me: string | null,
  choices: Choices,
): { items: Item[]; counts: Record<StatusFilter, number> } {
  const base = items.filter((item) => matchesBase(item, f, me));
  const counts = Object.fromEntries(
    statusFilters(choices).map((status) => [status, base.filter((item) => matchesStatus(item, status, me)).length]),
  ) as Record<StatusFilter, number>;
  return { items: sortItems(base.filter((item) => matchesStatus(item, f.status, me)), f.sort, me), counts };
}

/** The items with the title *text*. A remake has the title of the first movie. */
export function itemsByTitle(items: Item[], text: string): Item[] {
  const wanted = fold(text).trim();
  return wanted ? items.filter((item) => fold(item.title).trim() === wanted) : [];
}

// ── Drawing ──────────────────────────────────────────────────────────────────

/** The FNV-1a hash of a text. */
export function hash(value: string): number {
  let h = 0x811c9dc5;
  for (const char of value) {
    h ^= char.codePointAt(0)!;
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

/** The colors of a poster with no picture: the background, and the text on it. */
export const POSTER_COLORS: Array<[string, string]> = [
  ['#2f3e46', '#f1e9d2'],
  ['#1d4e89', '#fdf6e3'],
  ['#8a4a12', '#fff8ec'],
  ['#5c2a6b', '#f6e9ff'],
  ['#264d3b', '#e8f3e0'],
  ['#6b5230', '#fffaf0'],
  ['#0f3d56', '#e3f2fd'],
  ['#7a2e2e', '#fdecea'],
  ['#2f5f2f', '#f1f8e9'],
  ['#8a2c4b', '#fff0f5'],
  ['#37474f', '#eceff1'],
  ['#4e342e', '#efebe9'],
];

/** The colors of an item. The same id always gives the same colors. */
export function posterColors(id: string): { bg: string; ink: string } {
  const [bg, ink] = POSTER_COLORS[hash(id) % POSTER_COLORS.length];
  return { bg, ink };
}

/** The size of a spine on the drawing of a shelf, in pixels. */
export function spineSize(id: string): { w: number; h: number } {
  const h = hash(id);
  return { w: 10 + (h % 7), h: 60 + ((h >>> 8) % 17) };
}

// ── Dates and numbers ────────────────────────────────────────────────────────

const pad = (n: number): string => String(n).padStart(2, '0');

/** The local date of *now* as YYYY-MM-DD. */
export function todayISO(now: Date): string {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** The days from date *a* to date *b*. Each one starts with YYYY-MM-DD. */
export function daysBetween(a: string, b: string): number {
  return Math.round((Date.parse(b.slice(0, 10)) - Date.parse(a.slice(0, 10))) / 86400000);
}

export type DueKind = 'none' | 'overdue' | 'today' | 'soon' | 'later';

/** The color of a due date with *left* days from the backend. "soon" is 1 to 3 days. */
export function dueKind(left: number | null): DueKind {
  if (left === null) return 'none';
  if (left < 0) return 'overdue';
  if (left === 0) return 'today';
  return left <= 3 ? 'soon' : 'later';
}

/**
 * The number in a field: null for an empty field, and undefined for a text that is no clear
 * number. The caller must not use undefined as null, because null deletes the old value.
 *
 * A comma is a decimal point too. So "1,234" can be 1.234 or 1234, and is no clear number.
 */
export function readNumber(value: unknown): number | null | undefined {
  const text = String(value ?? '').trim();
  if (!text) return null;
  if (!/^-?(\d+([.,]\d*)?|[.,]\d+)$/.test(text) || /^-?[1-9]\d{0,2}[.,]\d{3}$/.test(text)) return undefined;
  const number = Number(text.replace(',', '.'));
  return Number.isFinite(number) ? number : undefined;
}

/** A list from a field with commas. */
export function splitList(value: string): string[] {
  return value
    .split(/[,;\n]/)
    .map((part) => part.trim())
    .filter(Boolean);
}

/** The names in *now* with a value that is not the one in *before*. */
export function changedNames(before: Record<string, unknown>, now: Record<string, unknown>): string[] {
  return Object.keys(now).filter((name) => now[name] !== before[name]);
}

// ── Loans ────────────────────────────────────────────────────────────────────

export const LOAN_TABS = ['out', 'in', 'returned'] as const;
export type LoanTab = (typeof LOAN_TABS)[number];

/** The loan tab of the parameters. */
export function readLoanTab(query: Record<string, string>): LoanTab {
  return oneOf(query.tab, LOAN_TABS);
}

/** The loans of 1 tab. The first open loan is the next one due. The first returned one is the newest. */
export function loansFor(loans: Loan[], tab: LoanTab): Loan[] {
  if (tab === 'returned') {
    return loans.filter((l) => l.returned).sort((a, b) => b.returned!.localeCompare(a.returned!));
  }
  // A loan with no due date comes last.
  const key = (loan: Loan): string => loan.due ?? '9999';
  return loans
    .filter((l) => !l.returned && l.direction === tab)
    .sort((a, b) => key(a).localeCompare(key(b)) || a.started.localeCompare(b.started));
}

// ── Card ─────────────────────────────────────────────────────────────────────

export interface Activity {
  person: Person;
  item: Item;
  row: StatusRow;
}

export interface CardModel {
  started: Item[];
  want: Item[];
  household: Activity[];
}

/** The data that the card shows for a person. */
export function cardModel(lib: Lib, personId: string, maxActivity = 5): CardModel {
  const model: CardModel = { started: [], want: [], household: [] };
  const people = new Map(lib.people.map((person) => [person.id, person]));
  const updated = (item: Item): string => rowOf(item, personId)!.updated_at;
  for (const item of lib.items) {
    for (const [id, row] of Object.entries(item.statuses)) {
      if (id === personId) {
        if (row.status === 'started') model.started.push(item);
        if (row.status === 'want') model.want.push(item);
      } else if (row.status && row.status !== 'want' && people.get(id)?.share_status) {
        model.household.push({ person: people.get(id)!, item, row });
      }
    }
  }
  model.started.sort((a, b) => updated(b).localeCompare(updated(a)));
  model.want.sort((a, b) => updated(b).localeCompare(updated(a)));
  model.household.sort((a, b) => b.row.updated_at.localeCompare(a.row.updated_at));
  model.household.splice(maxActivity);
  return model;
}

/** 1 of *items*, where *rnd* is from 0 to below 1, or null for an empty list. */
export function pickRandom<T>(items: T[], rnd: number): T | null {
  return items[Math.floor(rnd * items.length)] ?? null;
}

// ── Time ─────────────────────────────────────────────────────────────────────

/** Call *fn* 1 time, *ms* after the last call. `cancel` stops a call that waits. */
export function debounce<A extends unknown[]>(fn: (...args: A) => void, ms: number): ((...args: A) => void) & { cancel: () => void } {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const wrapped = (...args: A): void => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
  wrapped.cancel = () => clearTimeout(timer);
  return wrapped;
}

// ── Posters ──────────────────────────────────────────────────────────────────

/** The life of a signed address in seconds. */
export const SIGN_SECONDS = 3600;

/** After this time an address is signed again, long before it ends. */
export const RESIGN_MS = 45 * 60 * 1000;

/** After a sign that failed, the next try comes after this time. */
export const SIGN_RETRY_MS = 60 * 1000;

/** An address is not used in its last minute, so an image does not start with a dead one. */
const USE_MS = (SIGN_SECONDS - 60) * 1000;

/**
 * The signed addresses of the posters. A poster needs a login, and an `<img>` cannot send
 * the token, so Home Assistant signs the path. Calls for the same path during a sign
 * share it. If a sign fails, the old address stays.
 */
export class PosterUrls {
  private readonly _entries = new Map<string, { url: string; at: number }>();
  private readonly _pending = new Map<string, Promise<boolean>>();

  /** The signed address of *path* at *now*, if there is one that works. */
  get(path: string, now: number): string | undefined {
    const entry = this._entries.get(path);
    return entry && now - entry.at < USE_MS ? entry.url : undefined;
  }

  /** Sign each path with no fresh address. The result is true if there is a new one. */
  async ensure(paths: Iterable<string>, sign: (path: string) => Promise<string>, now: number): Promise<boolean> {
    const jobs = [...new Set(paths)]
      .filter((path) => now - (this._entries.get(path)?.at ?? -Infinity) >= RESIGN_MS)
      .map((path) => {
        const running = this._pending.get(path);
        if (running) return running;
        const job = sign(path)
          .then(
            (url) => {
              this._entries.set(path, { url, at: now });
              return true;
            },
            () => false,
          )
          .finally(() => this._pending.delete(path));
        this._pending.set(path, job);
        return job;
      });
    return (await Promise.all(jobs)).includes(true);
  }

  /** The time from *now* until `ensure` must sign 1 of the paths again, in ms. Null for no path. */
  wait(paths: Iterable<string>, now: number): number | null {
    const times = [...paths].map((path) => (this._entries.get(path)?.at ?? -Infinity) + RESIGN_MS - now);
    return times.length ? Math.max(Math.min(...times), SIGN_RETRY_MS) : null;
  }
}
