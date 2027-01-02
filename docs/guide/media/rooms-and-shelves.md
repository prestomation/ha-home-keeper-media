# Rooms and shelves

A room has bookcases, and a bookcase has shelves. Each physical copy can have a shelf, so you
can find each disc. A TV cabinet or a drawer unit can be a bookcase.

![A room with its bookcases and shelves, and the books on them](../../images/shelves-desktop.png)

## Add a room, a bookcase and a shelf

1. Open **Rooms and shelves**.
2. Select **Add room**.
3. Enter the **Name**. The **Area** links the room to a Home Assistant area and is optional.
4. Select **Add**.
5. Select **Add bookcase**.
6. Enter the **Name** and the number of **Shelves**.
7. Select **Add**.

To add 1 more shelf later, select **Add shelf** on the bookcase.

The name of a shelf is a link. It opens the list of the items on that shelf.

## Edit and delete a place

- Select **Edit** on a room or a bookcase.
- Select **Rename** on a shelf.
- Select **Delete** to delete a place.

The tab asks before it deletes. It shows how many bookcases and shelves go with the place. The
copies stay in the library and then have no shelf.

## Copies with no shelf

The page shows the number of physical copies with no shelf. Select the number to see these
items. Select **Set shelf** to
[put many of them on a shelf](items.md#put-many-items-on-a-shelf).

## Shelves that you share with Home Keeper Library

If Home Keeper Library is installed, both integrations use 1 set of rooms, bookcases and
shelves. Home Keeper Library owns them. Change them in its **Library** tab. The **Media** tab
shows **Open Home Keeper Library** for this.

**When you install Home Keeper Library**, your rooms and shelves move to it. A place with the
same name in the same parent becomes 1 place. Your copies stay on their shelves.

**When you remove or disable Home Keeper Library**, your places stay in Home Keeper Media.
Change them in the **Media** tab from then on. The shelves no longer show a number of books.

**When you remove Home Keeper Media**, the places and the books stay in Home Keeper Library.

While Home Keeper Library loads, the page shows that it is not ready. Change the places after
it starts.

If an admin deletes a shared shelf, the copies on it have no shelf.

## Books on a shelf

A shared shelf with books shows a link such as **12 books**. The link opens the books of
that shelf in Home Keeper Library. A shelf with only books has the text **No items** above
its board.

Home Keeper Library 0.5.0 or later also shows the number of media items on each shelf.

## Phone

On a phone, the rooms are a row at the top. Select a room to see its bookcases.

![Rooms and shelves on a phone](../../images/shelves-mobile.png)
