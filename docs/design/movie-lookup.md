---
title: Movie lookup
summary: The title search on TMDB, what it fills in an item, the posters, and the terms of TMDB.
implements:
  - custom_components/home_keeper_media/core/lookup.py
  - custom_components/home_keeper_media/core/tmdb.py
  - custom_components/home_keeper_media/core/marks.py
  - custom_components/home_keeper_media/core/content.py
  - custom_components/home_keeper_media/core/batch.py
  - custom_components/home_keeper_media/tmdb_client.py
  - custom_components/home_keeper_media/lookups.py
  - custom_components/home_keeper_media/posters.py
  - custom_components/home_keeper_media/poster_view.py
related: [core, store-and-services, architecture]
source_hash: 131ea5656b67
---

# Movie lookup

A user searches for a title and selects a result. The item then gets its year, description, genres,
directors, cast, runtime and poster from TMDB. The link to the record stays in the item.

## Goals

- **G1. The work of the user stays.** A value that a user typed, changed or emptied never changes
  through a lookup.
- **G2. The token stays secret.** It is only in the data of the config entry and in the header of a
  request to TMDB.
- **G3. The terms of TMDB are kept with no work for the user.** The content is renewed in time, and
  it goes away with the token.
- **G4. All else works with no lookup.** Without a token or a connection, a user types each item.
- **G5. A new kind needs no new service.** Games and music add 1 source and 1 provider.

## Non-goals

- A model of a box set. The owner decided: "I think we should just let them put it in as a single
  movie. It's up to them to put in separate movies or a single box set and we don't really model
  them. If tmdb or other data source gives us something useful we should use it in a sensical way
  though."
- A search for a barcode at TMDB, which has none. The interface has it for a later source.

## Design

**Interface.** `core/lookup.py` has a `Source` for each kind: its name, the fields that it fills,
the ages of its content and the notice of its terms. A `LookupProvider` reads the source. The
services and `lookups.py` know only these 2, and the scan of a cover can use `search` too.

**Values and marks.** The content is in the normal fields of the item. `local.lookup` has a row for
each linked item, with a short hash of each value that the lookup put in. A field with the same hash
belongs to the lookup. Each other value belongs to the user. A change of a user puts an empty mark
in the row, so the field belongs to the user also after the user empties it. `core/marks.py` and
`core/content.py` have all these rules:

| What happens | Result |
|---|---|
| A new item from a result | The values of the caller win, and the content fills the rest. |
| A refresh | New values for the fields of the lookup, and for the empty fields that no user changed. |
| A new link | As a refresh, and all empty fields and a removed poster come too. |
| `unlink_item`, or a new kind | The link, the content and its poster go. The title stays. |
| The token is gone, or the content is too old | The content and its poster go. The title, the year and the link stay. |

The title and the year stay in the last case because they name the item in each list and match it in
an import. The link stays because it is the choice of the user, and a new token then brings all
back. An id in `refs` of a source for another kind is no link, and the next pass removes it.

**Box sets.** A search also gives the collections of TMDB, after the movies. 1 collection is 1 item,
and its description has the list of its movies.

**Requests.** `tmdb_client.py` has a limit for the time, the size and the pace of the requests, and
it follows no redirect. An answer 429 stops all requests for the time that TMDB gives. An error of
the HTTP library can hold the header with the token, so it never leaves this module. TMDB gets the
language of Home Assistant. If a title is not translated, the original title is used.

**Token.** It comes in through the reconfigure step or the reauthentication step, and each of them
asks TMDB before it stores the token. The entry does not load again. If TMDB refuses the token
later, Home Assistant asks for a new one, and the background reads stop.

**Background.** `lookups.py` runs a pass after each change and each 6 hours. It removes what must go
first. Then it reads at most 20 items, and the next 20 after 5 minutes. 1 batch is 1 write of the
file. An item is due with no content, after 150 days, or in another language. If an item changes
during its read, that reading is not used. The same is true if the token goes away.

**Failures.** A record that TMDB does not have, or that gives a bad reply, does not stop the batch.
It waits for 1 hour, and after each later failure for 4 times longer, up to 8 days. So there are
some tries before its content is too old. The batch stops if TMDB gives no answer, is busy or
refuses the token, and after 3 bad replies in a row. The next one starts after 15 minutes, or at
once with a new token.

**Posters.** The files are in `.storage/home_keeper_media_posters/`, so a backup has them. Each name
is random. A poster of TMDB stays as it came. An own picture becomes a JPEG of at most 1200 pixels
with no metadata. An own poster is not content of TMDB, and it wins. After each change, the files
that the document names no more are deleted. A daily check finds files that are left after a stop,
and asks for lost ones again. A reply that is not a picture removes no poster.

**Removal.** The folder goes with the entry. If a damaged document stays as `.kept.<time>`, the own
posters stay in a folder with the same end. The posters of TMDB go, because nothing renews them.

**Export.** It has the link, the title and the year, and each value of the user. It has no other
content of TMDB, because a file can be older than the terms permit. An import reads the content
again through the link. The field `lookup_marks` says what belongs to the user. So an emptied field
or a removed poster stays away in a new home too. An export has no own posters either, because 1
JSON document cannot hold some hundred pictures. The backup of Home Assistant has them. `skipped` in
the reply counts both.

## Terms of TMDB

- The user has an own account and token, for a use that is not commercial.
- `get_state` has the required notice, which the tab shows with the logo. It is never translated.
- TMDB permits content for 6 months. It is renewed after 150 days, and removed after 175 days.
- A read service can give the content to an AI agent. NorthFrame31 asked TMDB on 2026-10-17 about a
  personal project that gives its data to a third-party LLM and trains nothing. Travis Bell of TMDB
  [answered on 2026-11-06](https://www.themoviedb.org/talk/6ad372361e2def6740b406a5):

  > So long as you're not training an LLM with our data, you should be ok. You are free to use TMDB
  > for the project you describe. The only other stipulation I would add is around
  > commercialization. If you decide to monetize this project in any way down the road, you would be
  > expected to upgrade to a commercial plan. But, so long as this project is just a hobby project,
  > with no monetization, you are good to go.

  This answer is for the 1 project that asked, and not for this integration. We read it as a guide.
  The page was checked on 2027-01-01.

**Rules in the core.** `lookup.Access` knows if the source takes the token. `tmdb.py` says what a
status and a wait time mean. `marks.py` decides which value belongs to whom. `content.py` decides
what to read, what to remove and which files nobody uses. `batch.py` decides what stops a batch and
when the next one starts. The other modules only do what these say.
`tests/unit/core/test_core_lookup_model.py` uses the token, the items and the files in a random
order, and it checks these rules after each step.

## Trade-offs

- **Hashes in the document, not a second copy of the content.** The file stays small. In return, a
  user who types the same value as TMDB does not own that value.
- **A slow background.** 5000 new links take about 1 day. In return, TMDB and the disk see little
  work. The items of a user who waits are read at once.
- **The backup gets larger.** A poster of TMDB has about 25 KB, so 1000 items add about 25 MB. In
  return, a screen needs no connection to TMDB.
- **A removal needs Home Assistant to run.** Content gets too old while the integration is off. The
  first pass after the next start removes it.
- **The title and the year stay after the token is gone.** Without them, the list has items with no
  name.

## One-way doors

- The source name `tmdb`, the ids `<number>` and `collection-<number>`, and their place in `refs`.
- The section `local.lookup`, the field `poster` of an item, and the names of the files and folder.
- The field `lookup_marks` of an item in an export.
- The key `tmdb_token` in the data of the config entry.
- The address `/api/home_keeper_media/posters/`, and the fields of the 4 new services.
- The event `home_keeper_media_lookup_data_removed`, and the error keys.
