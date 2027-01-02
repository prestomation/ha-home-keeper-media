// A small home for the tests, in the form of the reply of `get_state`. All names are
// invented. `state()` gives a new copy each time.

/** The notice of TMDB as the backend sends it. */
export const NOTICE = 'This product uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.';

export const ALEX = 'p-alex';
export const SAM = 'p-sam';
export const JO = 'p-jo';

const status = (fields) => ({ status: null, rating: null, started: null, finished: null, times: 0, updated_at: '2026-05-01T10:00:00+00:00', ...fields });

const copy = (id, item_id, fields) => ({
  id, item_id, shelf_id: null, format: 'dvd', edition: '', condition: null, acquired: null, note: '',
  created_at: '2026-01-01T00:00:00+00:00', where: fields.shelf_id ? 'shelf' : 'none', loan_id: null,
  acquired_from: '', price: null, value: null, ...fields,
});

const item = (id, title, fields) => ({
  id, kind: 'movie', title, creators: [], year: null, barcode: '', description: '', genres: [], tags: [], notes: '',
  wishlist: null, created_at: '2026-01-01T00:00:00+00:00', updated_at: '2026-01-01T00:00:00+00:00', copies: [], statuses: {},
  movie: { original_title: '', runtime: null, directors: [], cast: [] }, ref: null, poster: null, poster_source: null,
  made_by: fields.movie?.directors ?? fields.creators ?? [], ...fields,
});

const loan = (id, direction, item_id, title, fields) => ({
  id, direction, item_id, title, copy_id: null, person_id: null, party: 'Robin', started: '2026-05-01', due: null,
  returned: null, note: '', format: null, overdue: false, days_left: null, ...fields,
});

export function state() {
  return {
    items: [
      item('i-harbor', 'The Glass Harbor', {
        year: 1999, barcode: '4006381333931', genres: ['Drama'], tags: ['classic'], notes: 'Watch with *subtitles*.',
        description: 'A lighthouse keeper finds a letter.', created_at: '2026-01-03T00:00:00+00:00',
        movie: { original_title: 'Der gläserne Hafen', runtime: 121, directors: ['Mira Voss', 'Ola Lind'], cast: ['Ed Tarn'] },
        copies: [copy('c-harbor', 'i-harbor', { shelf_id: 's-top', format: 'bluray', edition: 'Steelbook', condition: 'good', acquired: '2026-02-03', acquired_from: 'Flea market', price: 7.5, value: 20, loan_id: 'l-out', where: 'loan' })],
        statuses: {
          [ALEX]: status({ status: 'done', rating: 4, finished: '2026-03-02', times: 2, private_notes: 'Cried at the end.', updated_at: '2026-05-04T10:00:00+00:00' }),
          [SAM]: status({ status: 'started', rating: 5, updated_at: '2026-05-03T10:00:00+00:00' }),
        },
      }),
      item('i-orbit', 'Orbit of Élan', {
        year: 2011, created_at: '2026-01-02T00:00:00+00:00', poster: '/api/home_keeper_media/posters/a.jpg', poster_source: 'tmdb', ref: { source: 'tmdb', id: '77' },
        copies: [copy('c-orbit', 'i-orbit', { shelf_id: 's-top' }), copy('c-orbit-d', 'i-orbit', { format: 'digital', where: 'digital' })],
        statuses: { [ALEX]: status({ status: 'started', started: '2026-05-02', updated_at: '2026-05-02T10:00:00+00:00' }), [SAM]: status({ status: 'want' }) },
      }),
      item('i-game', 'Harvest Lanterns', {
        kind: 'other', creators: ['Nell Okafor'], year: 2020, other: { label: 'Board game' }, created_at: '2026-01-05T00:00:00+00:00',
        copies: [copy('c-game', 'i-game', { format: 'other' })],
        statuses: { [ALEX]: status({ status: 'want', updated_at: '2026-04-02T10:00:00+00:00' }), [JO]: status({ status: 'done', finished: '2026-04-20', updated_at: '2026-04-20T10:00:00+00:00' }) },
      }),
      item('i-wish', 'Paper Comet', { year: 2025, wishlist: { person_id: SAM, buy: true, added_at: '2026-04-01T00:00:00+00:00', bought: false }, statuses: { [ALEX]: status({ status: 'want', updated_at: '2026-04-03T10:00:00+00:00' }) } }),
      item('i-borrowed', 'Winter Signal', { year: 1984 }),
    ],
    loans: [
      loan('l-out', 'out', 'i-harbor', 'The Glass Harbor', { copy_id: 'c-harbor', due: '2026-05-10', days_left: 4, format: 'bluray', note: 'For the holidays' }),
      loan('l-in', 'in', 'i-borrowed', 'Winter Signal', { person_id: ALEX, format: 'dvd' }),
      loan('l-old', 'out', 'i-orbit', 'Orbit of Élan', { copy_id: 'c-orbit', started: '2026-01-02', returned: '2026-02-01' }),
    ],
    places: {
      status: 'own',
      rooms: [
        {
          id: 'r-living', name: 'Living room', area_id: 'living_room',
          bookcases: [
            {
              id: 'b-wall', room_id: 'r-living', name: 'Wall case', note: 'Oak',
              shelves: [
                { id: 's-top', bookcase_id: 'b-wall', name: 'Top', library_books: 12 },
                { id: 's-low', bookcase_id: 'b-wall', name: 'Low', library_books: 1 },
                { id: 's-none', bookcase_id: 'b-wall', name: 'Floor', library_books: 0 },
              ],
            },
          ],
        },
        { id: 'r-attic', name: 'Attic', area_id: null, bookcases: [] },
      ],
    },
    people: [
      { person_id: SAM, name: 'Sam', share_status: true, yearly_goal: null, wishlist_todo: 'todo.shop', done_this_year: 0 },
      { person_id: ALEX, name: 'Alex', share_status: true, yearly_goal: 10, wishlist_todo: null, done_this_year: 1 },
      { person_id: JO, name: 'Jo', share_status: false },
    ],
    me: { person_id: ALEX, is_admin: true },
    lookup: { ready: true, attribution: { tmdb: { name: 'TMDB', notice: NOTICE, url: 'https://www.themoviedb.org' } } },
    today: '2026-05-06',
    choices: {
      kinds: { movie: ['dvd', 'bluray', '4k_bluray', 'digital', 'other'], other: ['other', 'digital'] },
      statuses: ['want', 'started', 'done', 'dropped'],
      conditions: ['new', 'fine', 'good', 'fair', 'poor'],
    },
    limits: { name: 100, short: 200, title: 500, note: 2000, long: 20000, year: { min: 1000, max: 2200 }, runtime: { min: 1, max: 100000 }, times: { min: 0, max: 1000 }, yearly_goal: { min: 1, max: 10000 } },
    tab: true,
  };
}

/** The reply for a user who is not an admin: the fields for an admin are not there. */
export function userState() {
  const raw = state();
  raw.me = { person_id: SAM, is_admin: false };
  for (const row of raw.loans) delete row.party;
  for (const it of raw.items) {
    for (const c of it.copies) for (const key of ['acquired_from', 'price', 'value']) delete c[key];
    delete it.statuses[JO];
    for (const row of Object.values(it.statuses)) delete row.private_notes;
  }
  for (const person of raw.people) delete person.wishlist_todo;
  return raw;
}
