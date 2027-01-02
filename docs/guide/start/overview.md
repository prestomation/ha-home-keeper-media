# Home Keeper Media

Home Keeper Media is a Home Assistant integration for the movies and other media of a
home. It records where each copy is, what each person watched, who borrowed a disc and what
to buy next.

**Home Keeper Media requires Home Keeper.** Install and set up
[Home Keeper](https://github.com/prestomation/ha-home-keeper) first. Home Keeper Media adds
a **Media** tab to the Home Keeper panel.

![The items in the Media tab of Home Keeper](../../images/items-desktop.png)

## What the integration records

| Name | What it is |
|---|---|
| Item | A movie or another medium, such as a record or a board game. |
| Copy | 1 disc, box or file of an item. An item can have 0, 1 or more copies. |
| Room | A room of the home. It can link to a Home Assistant area. |
| Bookcase | A piece of furniture in a room. It holds shelves. |
| Shelf | 1 shelf of a bookcase. |
| Status | Want, Started, Finished or Stopped, for 1 person. |
| Loan | A copy that is lent out, or an item that a person borrowed. |
| Wishlist | The items that a person wants to get. |

An item with no copy is valid. Examples are a movie that a person saw in a cinema and an
item on the wishlist.

## Pages of this guide

- [Installation](installation.md)
- [People and privacy](people-and-privacy.md)
- [Items](../media/items.md)
- [Item detail](../media/item-detail.md)
- [Movie lookup](../media/movie-lookup.md)
- [Rooms and shelves](../media/rooms-and-shelves.md)
- [Loans](../media/loans.md)
- [Wishlist](../media/wishlist.md)
- [Import and export](../media/import-export.md)
- [Dashboard card](../views/dashboard-card.md)
- [Services and events](../automation/services.md)

## Admins and users

An admin takes care of the library in the **Media** tab. Only admins see this tab.

Other users use the [dashboard card](../views/dashboard-card.md). They set the status of
their own person there. The entities and some services are open to them too.
[People and privacy](people-and-privacy.md) says what each user can read and change.

## With Home Keeper Library

[Home Keeper Library](https://github.com/prestomation/ha-home-keeper-library) records the
books of a home. If both integrations are installed, they use the same rooms, bookcases and
shelves. See
[shared shelves](../media/rooms-and-shelves.md#shelves-that-you-share-with-home-keeper-library).
