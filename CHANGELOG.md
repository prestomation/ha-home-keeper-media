# Changelog

Each change that a user can see is in this file. The format is
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). `RELEASE.md` has the release steps.

## [0.1.0b6]

### Added

- **[Media tab](https://prestomation.github.io/ha-home-keeper-media/docs/guide/items).**
  The panel of Home Keeper has a page for your movies and other media. You find an item with
  the search and the filters, and you change its details and copies.
- **[Movie title search](https://prestomation.github.io/ha-home-keeper-media/docs/guide/movie-lookup).**
  Search for a movie, and it gets its details and its poster. You need a free TMDB token of your own.
  What you type or change always stays, and you can use your own picture.
- **[Books on shared shelves](https://prestomation.github.io/ha-home-keeper-media/docs/guide/rooms-and-shelves).**
  Each shelf shows how many books are on it, with a link to them in Home Keeper Library.
- **[Loans and wishlist pages](https://prestomation.github.io/ha-home-keeper-media/docs/guide/loans).**
  You lend, borrow and return an item, and you keep a list of what each person wants.
- **[Media card](https://prestomation.github.io/ha-home-keeper-media/docs/guide/dashboard-card).**
  Each user can add a card to a dashboard. It shows what the person watches, what is next and the
  goal of the year.
- **[Import page](https://prestomation.github.io/ha-home-keeper-media/docs/guide/import-export).**
  You save the library as a file and import a file. The page shows what an import changes before you
  start it.

### Changed

- **Loan formats and dates.** A new loan takes only a format of the kind of its item. Each date that
  you set needs a year from 1000 to 2200, and your stored data stays as it is.
- **New kind for a movie.** A movie that gets another kind loses its link to TMDB and all that came
  with it. What you typed and your own poster stay.

### Fixed

- **Lost posters.** A poster stays if TMDB sends something that is not a picture, and the next try
  comes soon.

## [0.1.0b5]

### Fixed

- **Deleted loan tasks.** A loan task that you delete in Home Keeper stays away, also if Home Keeper
  Media reloads at that moment.
- **Old loan tasks.** You can delete the completed task of a loan that you opened again. The loan
  keeps its new task.
- **Double to-do items.** A slow to-do list gets each thing to buy 1 time, also after a reload or
  with a new title.
- **Failed to-do changes.** If a to-do list refuses to remove a thing, the next try comes after 1
  minute. The next try for a new thing comes after 10 minutes.
- **Unwanted to-do items.** A thing that leaves the wishlist before a slow list shows it goes off the
  list when it comes.
- **Import of finished counts.** An import keeps how often you finished an item if you set its
  status again before the import.
- **Import of other time zones.** Imported items are in the correct order, also if their times are
  from another time zone.

## [0.1.0b4]

### Added

- **[Scan of a cover](https://github.com/prestomation/ha-home-keeper-media/blob/main/docs/INTEGRATING.md#scan-a-cover).**
  An AI of Home Assistant reads the photo of a cover or a spine, and you confirm each item. Nothing
  goes to an AI if you select "On this phone".

## [0.1.0b2]

### Added

- **[Movie and media library](https://github.com/prestomation/ha-home-keeper-media/blob/main/docs/INTEGRATING.md).**
  The services add your movies and other media, and give the shelf of each copy. The status, the
  rating and the notes are separate for each person.
- **[Shared rooms and shelves](https://github.com/prestomation/ha-home-keeper-media/blob/main/docs/INTEGRATING.md#home-keeper-library).**
  Books and media are on the same shelves if Home Keeper Library is installed. If you remove it,
  your rooms and shelves stay.
- **[Loan tasks](https://github.com/prestomation/ha-home-keeper-media/blob/main/docs/INTEGRATING.md#home-keeper).**
  A loan with a due date is a task in Home Keeper. Complete the task, and the loan is returned.
- **[Wishlist shopping](https://github.com/prestomation/ha-home-keeper-media/blob/main/docs/INTEGRATING.md#services).**
  Things to buy go on a to-do list that you select. When you complete one there, the wishlist shows
  it as bought.
- **[Sensors and lists](https://github.com/prestomation/ha-home-keeper-media/blob/main/docs/INTEGRATING.md#entities).**
  Each person gets a list of what is next, and 2 sensors for their progress. 3 sensors show the
  items and the loans of the home.
- **[Library export](https://github.com/prestomation/ha-home-keeper-media/blob/main/docs/INTEGRATING.md#import-and-export).**
  You can save the library as a document and import it again. A test run shows each problem first.

## [0.1.0b1]

### Added

- **Home Keeper connection.** You can add Home Keeper Media in **Devices & services**. If you
  remove or disable Home Keeper, a repair issue shows the next step.
