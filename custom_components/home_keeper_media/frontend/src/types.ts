// The data that the tab and the card read.
//
// The raw shapes are the reply of `home_keeper_media/get_state` (`core/projections.py`).
// `utils.normalizeState` turns them into `Lib`, which has flat lists in display order.

export type Kind = 'movie' | 'other';
export type Status = 'want' | 'started' | 'done' | 'dropped';
export type Format = 'dvd' | 'bluray' | '4k_bluray' | 'digital' | 'other';
export type Condition = 'new' | 'fine' | 'good' | 'fair' | 'poor';

/** A source of a lookup. Its terms require the notice. */
export interface Source {
  name: string;
  notice: string;
  url: string;
}

/** The record of an item in the service of a lookup. */
export interface Ref {
  source: string;
  id: string;
}

export interface Copy {
  id: string;
  item_id: string;
  shelf_id: string | null;
  format: Format;
  edition: string;
  condition: Condition | null;
  acquired: string | null;
  note: string;
  created_at: string;
  where: 'loan' | 'digital' | 'shelf' | 'none';
  loan_id: string | null;
  /** These 3 are only in the reply for an admin. */
  acquired_from?: string;
  price?: number | null;
  value?: number | null;
}

export interface StatusRow {
  /** Null: the person has only a rating, dates or notes. */
  status: Status | null;
  rating: number | null;
  started: string | null;
  finished: string | null;
  times: number;
  /** Only in the row of the caller. */
  private_notes?: string;
  updated_at: string;
}

export interface Wishlist {
  person_id: string;
  buy: boolean;
  added_at: string;
  bought: boolean;
}

/** An item has the section of each kind that it had, so a change of the kind loses nothing. */
export interface Item {
  id: string;
  kind: Kind;
  title: string;
  creators: string[];
  year: number | null;
  barcode: string;
  description: string;
  genres: string[];
  tags: string[];
  notes: string;
  wishlist: Wishlist | null;
  created_at: string;
  updated_at: string;
  movie?: { original_title: string; runtime: number | null; directors: string[]; cast: string[] };
  other?: { label: string };
  /** The directors of a movie, or the creators. */
  made_by: string[];
  copies: Copy[];
  statuses: Record<string, StatusRow>;
  /** From the lookup. */
  ref?: Ref | null;
  /** A path that needs a login. */
  poster?: string | null;
  /** "own" for a picture of the user, or the name of the source. */
  poster_source?: string | null;
}

export interface Loan {
  id: string;
  direction: 'out' | 'in';
  item_id: string;
  copy_id: string | null;
  person_id: string | null;
  /** Only in the reply for an admin. */
  party?: string;
  started: string;
  due: string | null;
  returned: string | null;
  note: string;
  format: Format | null;
  title: string;
  overdue: boolean;
  /** Below 0 if the loan is overdue. Null for no due date and for a returned loan. */
  days_left: number | null;
}

export interface Shelf {
  id: string;
  bookcase_id: string;
  name: string;
  /** The number of books on the shelf, from Home Keeper Library. */
  library_books?: number;
}

export interface Bookcase {
  id: string;
  room_id: string;
  name: string;
  note: string;
}

export interface Room {
  id: string;
  name: string;
  area_id: string | null;
}

/**
 * Who keeps the places. `own`: this integration. `shared`: Home Keeper Library, which is
 * ready. `waiting`: Home Keeper Library, which is not ready now.
 */
export type PlacesStatus = 'own' | 'shared' | 'waiting';

export interface RawPerson {
  person_id: string;
  name: string;
  share_status: boolean;
  yearly_goal?: number | null;
  wishlist_todo?: string | null;
  /** The items that the person finished this year. */
  done_this_year?: number;
}

export interface Me {
  person_id: string | null;
  is_admin: boolean;
}

/** The values that a user can select, in the order of the menus. */
export interface Choices {
  /** The formats of each kind. The first one is for a new copy. */
  kinds: Record<Kind, Format[]>;
  statuses: Status[];
  conditions: Condition[];
}

/** The number of characters that each type of text can have. */
export type TextLimits = Record<'name' | 'short' | 'title' | 'note' | 'long', number>;
/** The lowest and the highest value of each number. */
export type Ranges = Record<'year' | 'runtime' | 'times' | 'yearly_goal', { min: number; max: number }>;
export type Limits = TextLimits & Ranges;

export interface RawState {
  items: Item[];
  loans: Loan[];
  places: {
    rooms: Array<Room & { bookcases: Array<Bookcase & { shelves: Shelf[] }> }>;
    status: PlacesStatus;
  };
  people: RawPerson[];
  me: Me;
  lookup?: { ready: boolean; attribution: Record<string, Source> };
  /** The day in the home, as YYYY-MM-DD. */
  today: string;
  choices: Choices;
  limits: Limits;
  /** True while the Media tab is in the panel of Home Keeper, and is not turned off. */
  tab: boolean;
}

export interface Person {
  id: string;
  name: string;
  share_status: boolean;
  yearly_goal: number | null;
  wishlist_todo: string | null;
  /** The items that the person finished this year. */
  done: number;
  /** The color of the mark, from the order of the people. */
  color: string;
}

/** The state that each view reads. */
export interface Lib {
  items: Item[];
  copies: Copy[];
  loans: Loan[];
  rooms: Room[];
  bookcases: Bookcase[];
  shelves: Shelf[];
  places: PlacesStatus;
  people: Person[];
  me: Me;
  /** True if an admin gave the key of the lookup. */
  lookupReady: boolean;
  /** The sources of the lookup by name, such as `tmdb`. */
  sources: Record<string, Source>;
  today: string;
  choices: Choices;
  limits: Limits;
  /** True while a link to the Media tab works. */
  tab: boolean;
}

/** 1 result of `lookup`. */
export interface LookupResult {
  ref: Ref;
  title: string;
  year: number | null;
  overview: string;
  poster: string | null;
  /** True for a set of movies. */
  box_set?: boolean;
}

/** The reply of `import_data`. */
export interface ImportReply {
  dry_run: boolean;
  counts: Record<string, { created: number; updated: number; dropped: number }>;
  problems: Array<{ level: string; path: string; key: string; message: string }>;
}

/** The reply of `export_data`. */
export interface ExportReply {
  format: number;
  version: string;
  data: unknown;
  /** The number of things that the file does not have. */
  skipped: { private_notes: number; lookup_content?: number; own_posters?: number };
}

// ── Home Assistant and Home Keeper ───────────────────────────────────────────

export interface HomeAssistant {
  language?: string;
  locale?: { language?: string };
  config?: { currency?: string };
  states?: Record<string, { entity_id: string; state: string; attributes: Record<string, unknown> }>;
  areas?: Record<string, { area_id: string; name: string }>;
  connection: {
    sendMessagePromise<T = unknown>(msg: Record<string, unknown>): Promise<T>;
    addEventListener?(event: 'ready', cb: () => void): void;
    removeEventListener?(event: 'ready', cb: () => void): void;
    subscribeMessage<T = unknown>(cb: (msg: T) => void, msg: Record<string, unknown>): Promise<() => void | Promise<void>>;
  };
  fetchWithAuth?: (path: string, init?: RequestInit) => Promise<Response>;
  callApi?: <T = unknown>(method: 'GET' | 'POST' | 'DELETE', path: string, parameters?: Record<string, unknown>) => Promise<T>;
  /** Loads the texts of an integration, and gives the function that reads them. */
  loadBackendTranslation?: (
    category: string,
    integration?: string,
  ) => Promise<(key: string, values?: Record<string, unknown>) => string>;
}

/** What the panel of Home Keeper gives to a tab (host API 1). */
export interface TabHost {
  apiVersion: number;
  navigate(path: string, opts?: { replace?: boolean }): void;
  showToast(text: string): void;
}
