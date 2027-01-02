# Movie lookup

The title search finds a movie at [TMDB](https://www.themoviedb.org/) and fills in its
details. These are the title, the original title, the year, the description, the genres, the
directors, the cast, the length and the poster.

The search is optional. It needs your own TMDB token.

**The use of TMDB must be non-commercial.** **Do not use TMDB data to train a model.**

![The title search with 3 results](../../images/lookup-desktop.png)

## Get an API key

TMDB gives a free account and a token for non-commercial use. Copy the long
**API Read Access Token**, because Home Keeper Media cannot use the short API key.

1. Create an account at [TMDB](https://www.themoviedb.org/), or sign in.
2. Open the [API page of your account settings](https://www.themoviedb.org/settings/api).
3. If TMDB asks for it, fill in the request for an API key.
4. Copy the **API Read Access Token**.

Then enter it in Home Assistant:

1. Go to **Settings → Devices & services → Home Keeper Media**.
2. Open the menu of the entry, and select **Reconfigure**.
3. Paste the token into **API read access token**.
4. Select **Submit**.

Home Keeper Media checks the token with TMDB before it stores it. If TMDB refuses the token
later, Home Assistant asks for a new one.

## Search for a movie

1. Select **Add item**.
2. Enter the **Movie title**. The **Year** is optional.
3. Select **Search**.
4. Select **Use this** on the correct result.
5. Select the format and the shelf of your copy.
6. Select **Add**.

Select **Change** to go back to the search before you add the item.

The search also finds collections, such as a trilogy. A collection comes after the movies and
has the mark **Box set**. Its description lists its movies. You decide how to record a box
set:

- Add 1 item for the box.
- Add a separate item for each movie.

## Add a movie without the lookup

Leave the search empty and type the **Title**, the **Directors**, the **Year** and the
**Barcode**. Then select **Add**.

An admin with no token sees **To fill in movie details and posters, add a TMDB token.** in the
dialog. **Open the integration** goes to the page of Home Keeper Media in the settings.

## Link an item to TMDB

1. Open the movie.
2. Select **Find details** below the notes.
3. Select **Search**.
4. Select **Use this** on the correct result.
5. Select **Save**.

A linked item has these buttons:

| Button | Result |
|---|---|
| **Update details** | Reads the details again now. |
| **Change match** | Links the item to another record. |
| **Remove link** | Removes the link. |

Home Keeper Media renews the details and the posters before they are 6 months old. With no
token or no connection for too long, the TMDB details go away. A later renewal brings them
back.

## Remove the link

1. Open the item.
2. Select **Remove link**.
3. Confirm with **Remove link**.

The details and the poster from TMDB go away. Your own changes and your own poster stay.

To remove the token of the whole home:

1. Go to **Settings → Devices & services → Home Keeper Media**.
2. Open the menu of the entry, and select **Reconfigure**.
3. Select **Remove the token**, and confirm.

The TMDB details and posters of all items then go away. The titles, the years, the links and
all that you typed or changed stay. A new token brings the details back.

## Attribution

> This product uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by
> TMDB.

The tab and the dashboard card show this notice with the TMDB logo.

**What TMDB gets:** the titles that an admin searches, the numbers of the linked records and
the language of Home Assistant. The browser of the admin reads the small pictures of the
search results from TMDB. All stored posters come from your Home Assistant.

**Automations and AI agents** can use some details from the services that read items:

- The title and the year.
- The directors.
- The genres.
- The description.

Do not use this data to train a model.

## Phone

On a phone, the search and its results are in the same dialog.

![Movie lookup on a phone](../../images/lookup-mobile.png)
