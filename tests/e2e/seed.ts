/**
 * The test home: rooms, shelves and books in Home Keeper Library, and movies and other
 * media here. Each title and name is invented.
 *
 * `seed` changes nothing in a home that has the data. If an earlier run removed an
 * integration, it adds that integration again. The places come from the library, and the
 * media go in through `import_data`, so each run also tests the import.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { HA_URL, haWs, type HaWs } from './ha-ws';

type Row = Record<string, any>;

export const ALEX = 'alex';
export const SAM = 'sam';
export const JO = 'jo';

/** The date *days* from today, in the time zone of this machine. */
export function dateInDays(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  const pad = (n: number): string => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
const timeInDays = (days: number): string => `${dateInDays(days)}T10:00:00+00:00`;
/** A date in this year that is not after today. */
const thisYear = (days: number): string => {
  const first = `${new Date().getFullYear()}-01-01`;
  return dateInDays(days) < first ? first : dateInDays(days);
};

const ROOMS = [
  { name: 'Living room', area_id: 'living_room', cases: [['Bookcase A', 'By the window', ['Shelf 1', 'Shelf 2', 'Shelf 3']], ['TV cabinet', '', ['Top', 'Bottom']]] },
  { name: 'Office', area_id: 'office', cases: [['Tall bookcase', '', ['Shelf 1', 'Shelf 2']]] },
] as const;

/** The number of books on each shelf. `Office / Shelf 2` has books and no media. */
const BOOKS: Record<string, number> = { 'Bookcase A/Shelf 1': 12, 'Bookcase A/Shelf 2': 1, 'TV cabinet/Bottom': 3, 'Tall bookcase/Shelf 2': 4 };
const BOOK_WORDS = ['River', 'Lantern', 'Orchard', 'Compass', 'Harbor'];

// title, year, minutes, directors, cast, genres, tags, text
type Movie = [string, number | null, number | null, string[], string[], string[], string[], string];
const MOVIES: Movie[] = [
  ['The Glass Harbor', 1998, 124, ['Mira Okafor'], ['Jonas Reed', 'Ana Lund'], ['Drama', 'Mystery'], ['Favorites'], 'A harbor pilot finds a message in the ice and follows it along the coast.'],
  ['Night Ferry', 2004, 97, ['Mira Okafor'], ['Ana Lund', 'Theo Marsh'], ['Thriller'], [], 'A storm keeps 9 travelers on the last ferry of the year.'],
  ['Orbit Nine', 2011, 133, ['Dev Castellan'], ['Lena Forsberg'], ['Science Fiction'], [], 'The crew of a small station hears a signal from its own future.'],
  ['The Violet Line', 2017, 126, ['Dev Castellan'], ['Clara Voss'], ['Science Fiction', 'Thriller'], [], 'A metro train stops at a station that is not on the map.'],
  ['The Old Signal', 1979, 113, ['Ivo Marek'], ['Clara Voss'], ['Science Fiction'], ['Classics'], 'A lighthouse gets an answer.'],
  ['The Tin Sparrow', 2019, 88, ['Yuki Hara'], ['Lin Zhao'], ['Animation', 'Family'], ['Kids'], 'A toy bird learns to fly south.'],
  ['Kite Season', 2020, 94, ['Yuki Hara'], ['Lin Zhao'], ['Animation', 'Family'], ['Kids'], '3 children build the largest kite of the island.'],
  ['Paper Moons', 1987, 101, ['Nora Feld'], ['Kofi Adu'], ['Comedy'], [], 'A printer makes a mistake, and a town believes it.'],
  ['The Salt Road', 1966, 142, ['Sam Ortega'], ['Kofi Adu'], ['Adventure', 'Drama'], ['Favorites'], '2 sisters cross a desert to sell a map.'],
  ['The Moss King Trilogy', 2006, 540, ['Elsa Brandt'], ['Noor Haddad'], ['Fantasy'], ['Box set'], 'The story of a boy who becomes king of the forest.'],
  ['Iron Coast', 1974, 131, ['Ivo Marek'], ['Anton Bell'], ['Crime'], ['Classics'], 'An inspector waits for a ship that no port knows.'],
  ['Lanterns', 2022, 117, ['Lena Forsberg'], ['Noor Haddad'], ['Drama'], [], 'A village lights the way for a friend who is late.'],
  ['The Small Hours', 2009, 102, ['Elsa Brandt'], ['Jonas Reed'], ['Drama'], [], '1 night in a radio studio.'],
  ['Winter Bread', 2016, 99, ['Mei Tan'], ['Ana Lund'], ['Comedy'], [], 'A baker teaches a village to bake in the snow.'],
  ['Deep Field', 2013, 90, ['Sam Ortega'], [], ['Documentary'], [], 'The people who point a telescope at an empty part of the sky.'],
  ['Summer at the lake', 1994, 42, ['Grandma'], ['The whole family'], ['Home movie'], ['Family'], 'Copied from tape. The boat is at minute 12.'],
  ['The Quiet Engine', 2021, 111, ['Lena Forsberg'], ['Anton Bell'], ['Drama'], [], 'A mechanic hears a sound in a machine that is off.'],
  ['Orbit Zero', 2023, 139, ['Dev Castellan'], ['Lena Forsberg'], ['Science Fiction'], [], 'How the small station came to be.'],
  ['Sugar Ships', 1959, 121, ['Ivo Marek'], ['Clara Voss'], ['Adventure'], [], 'A race of 5 ships, and 1 of them is made of sugar.'],
];
// title, label, year, creators
const OTHERS: Array<[string, string, number, string[]]> = [
  ['Harvest Lights', 'Vinyl', 1977, ['The Paper Boats']],
  ['Islands of Rain', 'Board game', 2018, ['Nell Okafor']],
];
// title, bookcase and shelf or null, format, condition, edition, price, note
type CopyRow = [string, string | null, string, string | null, string, number | null, string];
const COPIES: CopyRow[] = [
  ['The Glass Harbor', 'TV cabinet/Top', 'bluray', 'fine', 'Collector edition', 24.99, 'With booklet.'],
  ['Night Ferry', 'TV cabinet/Top', 'dvd', 'good', '', 9.5, ''],
  ['Orbit Nine', 'TV cabinet/Top', '4k_bluray', 'new', 'Steelbook', 29.99, ''],
  ['The Violet Line', 'TV cabinet/Top', 'bluray', 'good', '', 14.99, ''],
  ['The Old Signal', 'TV cabinet/Top', 'dvd', 'good', '', 1, ''],
  ['The Tin Sparrow', 'TV cabinet/Bottom', 'bluray', 'good', '', 17.99, ''],
  ['Kite Season', 'TV cabinet/Bottom', 'dvd', 'good', '', 12.99, ''],
  ['Paper Moons', 'TV cabinet/Bottom', 'dvd', 'fair', '', 6.5, ''],
  ['Islands of Rain', 'TV cabinet/Bottom', 'other', 'good', '', 35, ''],
  ['The Salt Road', 'Bookcase A/Shelf 1', 'bluray', 'fine', '', 34.95, ''],
  ['The Moss King Trilogy', 'Bookcase A/Shelf 1', 'dvd', 'good', 'Box set', 39.95, '3 discs and a booklet.'],
  ['Iron Coast', 'Bookcase A/Shelf 1', 'bluray', 'fine', '', 22, ''],
  ['Lanterns', 'Bookcase A/Shelf 1', 'bluray', 'new', '', 27, ''],
  ['Lanterns', null, 'digital', null, '', null, 'Code in the box.'],
  ['The Small Hours', 'Tall bookcase/Shelf 1', 'dvd', 'good', '', 8.99, ''],
  ['Winter Bread', 'Tall bookcase/Shelf 1', 'bluray', 'good', '', 13, ''],
  ['Harvest Lights', 'Tall bookcase/Shelf 1', 'other', 'good', 'First pressing', 18, ''],
  ['Summer at the lake', null, 'digital', null, '', null, 'On the home server.'],
  ['Deep Field', null, 'dvd', null, '', 11, ''],
];
// title, person, status, rating, started, finished, times, private notes, days ago
type StatusRow = [string, string, string, number | null, number | null, number | null, number, string, number];
const STATUSES: StatusRow[] = [
  ['The Glass Harbor', ALEX, 'done', 5, null, -12, 3, 'Watch the last scene again.', 12],
  ['The Glass Harbor', SAM, 'want', null, null, null, 0, '', 3],
  ['Night Ferry', ALEX, 'done', 4, null, -30, 1, '', 30],
  ['Night Ferry', JO, 'done', 4, null, -8, 1, '', 8],
  ['Orbit Nine', ALEX, 'done', 5, null, -25, 2, '', 25],
  ['Orbit Nine', SAM, 'done', 3, null, -6, 1, '', 6],
  ['The Moss King Trilogy', ALEX, 'started', null, -5, null, 0, '', 1],
  ['The Moss King Trilogy', JO, 'started', null, -4, null, 0, '', 2],
  ['The Tin Sparrow', JO, 'done', 5, null, -40, 4, '', 40],
  ['The Salt Road', ALEX, 'want', null, null, null, 0, '', 20],
  ['The Salt Road', SAM, 'dropped', null, null, null, 0, '', 50],
  ['Lanterns', SAM, 'started', null, -2, null, 0, '', 2],
  ['The Violet Line', ALEX, 'dropped', 2, null, null, 0, '', 60],
  ['The Quiet Engine', ALEX, 'started', null, -7, null, 0, '', 3],
  ['Deep Field', ALEX, 'want', null, null, null, 0, '', 9],
  ['Islands of Rain', ALEX, 'want', null, null, null, 0, '', 4],
];
const WISHES: Array<[string, string, boolean]> = [['Orbit Zero', ALEX, true], ['Sugar Ships', SAM, false]];

const slug = (title: string): string => title.toLowerCase().replace(/[^a-z0-9]+/g, '-');

/** The movies with a poster in the fake TMDB (tests/fake_tmdb), with their id there. */
const LINKS: Record<string, string> = {
  'Night Ferry': '900002', 'Orbit Nine': '900003', 'The Tin Sparrow': '900005', 'Paper Moons': '900006', 'The Salt Road': '900007',
  Lanterns: '900008', 'The Moss King Trilogy': 'collection-910001', 'Kite Season': '900012', 'The Quiet Engine': '900018', 'Orbit Zero': '900020',
};
/** The token that the fake TMDB takes. */
export const TMDB_TOKEN = /TOKEN = "([^"]+)"/.exec(readFileSync(resolve(__dirname, '../fake_tmdb/server.py'), 'utf8'))![1];

/** The export document of the media, with the rooms and the shelves of *state*. */
function mediaDocument(state: Row): Row {
  const shelves = shelfIds(state);
  const rooms: Row[] = state.places.rooms;
  const cases: Row[] = rooms.flatMap((room) => room.bookcases.map((row: Row) => ({ ...row, room_id: room.id })));
  const wish = new Map(WISHES.map(([title, person_id, buy]) => [title, { person_id, buy, added_at: timeInDays(-20) }]));
  const common = (title: string, n: number): Row => ({
    id: slug(title), title, wishlist: wish.get(title) ?? null, created_at: timeInDays(-90 + n), updated_at: timeInDays(-90 + n),
  });
  return {
    format: 1,
    rooms: rooms.map(({ id, name, area_id }) => ({ id, name, area_id })),
    bookcases: cases.map(({ id, name, note, room_id }) => ({ id, name, note, room_id })),
    shelves: cases.flatMap((row) => row.shelves.map(({ id, name }: Row) => ({ id, name, bookcase_id: row.id }))),
    items: [
      ...MOVIES.map(([title, year, runtime, directors, cast, genres, tags, description], n) => ({
        ...common(title, n), kind: 'movie', refs: LINKS[title] ? { tmdb: LINKS[title] } : {}, year, genres, tags, description,
        notes: title === 'The Glass Harbor' ? 'Movie club pick, **next month**. Sam has the booklet.' : '',
        movie: { original_title: title === 'The Old Signal' ? 'Starý signál' : '', runtime, directors, cast },
      })),
      ...OTHERS.map(([title, label, year, creators], n) => ({ ...common(title, 40 + n), kind: 'other', year, creators, other: { label } })),
    ],
    copies: COPIES.map(([title, shelf, format, condition, edition, price, note], n) => ({
      id: `copy-${n}-${slug(title)}`, item_id: slug(title), shelf_id: shelf ? shelves.get(shelf) : null,
      format, condition, edition, price, note, acquired: price ? dateInDays(-200 - n) : null, created_at: timeInDays(-90),
    })),
    loans: [
      { id: 'loan-salt', direction: 'out', item_id: 'the-salt-road', copy_id: 'copy-9-the-salt-road', party: 'Priya', started: dateInDays(-40), due: dateInDays(-3) },
      { id: 'loan-lanterns', direction: 'out', item_id: 'lanterns', copy_id: 'copy-12-lanterns', party: 'Movie club', started: dateInDays(-6), due: null, note: 'For the next meeting.' },
      { id: 'loan-ferry', direction: 'out', item_id: 'night-ferry', copy_id: 'copy-1-night-ferry', party: 'Lee', started: dateInDays(-80), due: dateInDays(-50), returned: dateInDays(-52) },
      { id: 'loan-engine', direction: 'in', item_id: 'the-quiet-engine', person_id: ALEX, party: 'City library', started: dateInDays(-8), due: dateInDays(6), format: 'bluray' },
    ],
    statuses: STATUSES.map(([title, person_id, status, rating, started, finished, times, private_notes, ago]) => ({
      item_id: slug(title), person_id, status, rating, times, private_notes, updated_at: timeInDays(-ago),
      started: started === null ? null : dateInDays(started), finished: finished === null ? null : thisYear(finished),
    })),
    people: [
      { person_id: ALEX, share_status: true, yearly_goal: 24, wishlist_todo: 'todo.shopping' },
      { person_id: SAM, share_status: true, yearly_goal: 12, wishlist_todo: null },
    ],
  };
}

/** Each shelf id of a media `get_state` by `bookcase/shelf`. */
export function shelfIds(state: Row): Map<string, string> {
  const out = new Map<string, string>();
  for (const room of state.places.rooms) {
    for (const bookcase of room.bookcases) for (const shelf of bookcase.shelves) out.set(`${bookcase.name}/${shelf.name}`, shelf.id);
  }
  return out;
}

async function seedLibrary(ws: HaWs): Promise<void> {
  const call = <T = Row>(command: string, fields: Row = {}): Promise<T> => ws.call({ type: `home_keeper_library/${command}`, ...fields });
  if ((await call('get_state')).rooms.length) return;
  const shelves = new Map<string, string>();
  for (const { name, area_id, cases } of ROOMS) {
    const { room } = await call('add_room', { name, area_id });
    for (const [caseName, note, names] of cases) {
      const { bookcase } = await call('add_bookcase', { room_id: room.id, name: caseName, note });
      for (const shelfName of names) {
        const { shelf } = await call('add_shelf', { bookcase_id: bookcase.id, name: shelfName });
        shelves.set(`${caseName}/${shelfName}`, shelf.id);
      }
    }
  }
  let n = 0;
  for (const [key, count] of Object.entries(BOOKS)) {
    for (let i = 0; i < count; i += 1, n += 1) {
      const title = `The ${BOOK_WORDS[n % 5]} ${['Letters', 'Atlas', 'Garden', 'Winter'][Math.floor(n / 5) % 4]}`;
      const { book } = await call('add_book', { title, lookup: false });
      await call('add_copy', { book_id: book.id, shelf_id: shelves.get(key) });
    }
  }
}

/** Ask *read* until it gives a value. */
export async function until<T>(what: string, read: () => Promise<T | undefined>, timeoutMs = 90_000): Promise<T> {
  const end = Date.now() + timeoutMs;
  let last = 'no value';
  while (Date.now() < end) {
    try {
      const value = await read();
      if (value !== undefined) return value;
    } catch (err) {
      last = String((err as Error).message ?? err);
    }
    await new Promise((ok) => setTimeout(ok, 500));
  }
  throw new Error(`${what}: ${last}`);
}

/** 1 step of a config flow. */
async function flow(token: string, path: string, body: Row): Promise<Row> {
  const r = await fetch(`${HA_URL}/api/config/config_entries/flow${path}`, {
    method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  return (await r.json()) as Row;
}

/** Give the token of TMDB, or take it away with null. */
export async function setTmdbToken(token: string, ws: HaWs, value: string | null): Promise<void> {
  const [{ entry_id }] = await ws.call<Row[]>({ type: 'config_entries/get', domain: 'home_keeper_media' });
  let step = await flow(token, '', { handler: 'home_keeper_media', entry_id });
  const steps: Row[] = value ? [{ tmdb_token: value }] : [{ next_step_id: 'remove_token' }, {}];
  if (value && step.type === 'menu') steps.unshift({ next_step_id: step.menu_options.find((name: string) => name !== 'remove_token') });
  for (const body of steps) step = await flow(token, `/${step.flow_id}`, body);
  if (step.type !== 'abort' || !String(step.reason).startsWith('token_')) throw new Error(`the token: ${JSON.stringify(step)}`);
}

/** Add the config entry of *domain* with its flow, if it is not there. */
export async function ensureEntry(token: string, ws: HaWs, domain: string): Promise<void> {
  const entries = await ws.call<Row[]>({ type: 'config_entries/get', domain });
  if (entries.length) return;
  let step = await flow(token, '', { handler: domain });
  if (step.type === 'form') step = await flow(token, `/${step.flow_id}`, domain === 'home_keeper_library' ? { currency: 'EUR' } : {});
  if (step.type !== 'create_entry') throw new Error(`${domain}: ${JSON.stringify(step)}`);
}

export async function seed(token: string): Promise<void> {
  const ws = await haWs(token);
  try {
    for (const domain of ['home_keeper', 'home_keeper_library', 'home_keeper_media']) await ensureEntry(token, ws, domain);
    await until('the library', async () => (await seedLibrary(ws), true));
    const books = Object.values(BOOKS).reduce((sum, count) => sum + count, 0);
    const state = await until('the shared shelves', async () => {
      const got = await ws.call<Row>({ type: 'home_keeper_media/get_state' });
      const counted = got.places.rooms.flatMap((r: Row) => r.bookcases.flatMap((c: Row) => c.shelves.map((s: Row) => s.library_books ?? 0))).reduce((a: number, b: number) => a + b, 0);
      if (got.places.status !== 'shared' || counted < books) throw new Error(`${got.places.status}, ${counted} books`);
      return got;
    });
    if (!state.lookup.ready) await setTmdbToken(token, ws, TMDB_TOKEN);
    if (!state.items.length) {
      const reply = await ws.call<Row>({ type: 'home_keeper_media/import_data', document: mediaDocument(state) });
      if (!reply.ok || reply.problems.length) throw new Error(`the import of the seed: ${JSON.stringify(reply.problems)}`);
    }
    await until('the posters', async () => {
      const { items } = await ws.call<Row>({ type: 'home_keeper_media/get_state' });
      return items.filter((item: Row) => item.ref && !item.poster).length ? undefined : true;
    });
  } finally {
    ws.close();
  }
}
