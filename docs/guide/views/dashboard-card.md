# Dashboard card

The card **Home Keeper Media** shows the media of 1 person on a dashboard. Each user can use
it.

![The card on a dashboard](../../images/card-desktop.png)

## Add the card

1. Open a dashboard and select **Edit dashboard**.
2. Select **Add card**.
3. Select **Home Keeper Media**.
4. Select **Save**.

## Options

| Editor label | YAML option | Effect |
|---|---|---|
| **Title** | `title` | The heading of the card. The default is **Media:** and the name of the person. |
| **Person** | `person` | The person that an admin sees. The default is **Current user**. |
| **Search** | `search` | A field that finds up to 5 items. |
| **Started** | `started` | The items that the person started, each with **Finished**. |
| **Want** | `want` | Up to 12 posters of wanted items, and **Random pick**. |
| **Yearly goal** | `goal` | The number of items finished this year, and the goal. |
| **Household** | `household` | The 5 latest statuses of other people. |

Each part is on by default. Set its option to `false` to hide it. The `person` option takes the
ID of a person, which is the `id` attribute of the `person` entity.

```yaml
type: custom:home-keeper-media-card
title: Movie night
person: alex
household: false
```

## Status and rating on the card

- Select **Finished** on a started item to finish it.
- Search for an item with no status, then select **Want**.
- Select **Random pick** to get 1 wanted item and its place.

A search result shows the place of the item. **Household** shows the rating that another person
gave. To set your own rating, use the service `home_keeper_media.set_status`. An admin can
also set it in the **Media** tab.

## What other people see

A user who is not an admin sees the card of their own person. If the user has no linked
person, the card asks for one.

**Household** shows only people with **Shared status** on. It shows their started, finished and
stopped items.

For an admin, the titles link to the items in the **Media** tab.

## Phone

The card uses the width of the screen.

![Dashboard card on a phone](../../images/card-mobile.png)
