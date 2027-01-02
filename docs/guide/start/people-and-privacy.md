# People and privacy

Home Keeper Media uses the people of Home Assistant. Each status, rating and private note
belongs to 1 Home Assistant `person`. Link a user to a person in **Settings → People**.

![The settings of each person in the Media tab](../../images/settings-desktop.png)

## Who can change what

| Operation | Admin | Other user |
|---|---|---|
| Manage items, copies, posters and places | Yes | No |
| Manage loans and the wishlist | Yes | No |
| Use the title search | Yes | No |
| Import and export | Yes | No |
| Set the status of their own person | Yes | Yes |
| Set the status of another person | Yes | No |
| Set **Shared status** and **Yearly goal** for their own person | Yes | Yes |
| Select the **Wishlist to-do list** of a person | Yes | No |
| Read the items and the shelves | Yes | Yes |

Only admins see the **Media** tab. Other users use the
[dashboard card](../views/dashboard-card.md), the entities and the
[services](../automation/services.md). A user with no linked person can read the library. Link
the user to a person to set a status.

## Share your statuses

**Shared status** is on for each person at first. An admin changes it in the **Settings** page
of the **Media** tab. Each user can also change their own with the service
`home_keeper_media.set_person_settings`.

When **Shared status** is off for a person:

- Other users who are not admins cannot read the statuses, ratings and dates of that person.
- The dashboard card does not show that person under **Household**.
- The 2 sensors and the **up next** list of that person are unavailable, also for the person.

Admins can read the statuses of each person.

These fields are only for admins:

- The price and the value of a copy.
- The field **Acquired from** of a copy.
- The name of the borrower or the lender of a loan.
- The to-do list of another person.

A loan with a due date is a task in Home Keeper. The task has the title and the name of the
other person. Each user who can see the tasks of Home Keeper can read them.

## Private notes

Each item has **Shared notes** and **Private notes**. Shared notes are for the whole
household. Private notes are only for the person who wrote them. Admins cannot read the
private notes of another person in the tab or in an export.

**Do not send private notes from an automation or a script that an admin must not read.**
Home Assistant fires a `call_service` event with all data of each service call, and an admin
can listen to it. The **Media** tab saves notes with no such event.

## Goal for the year

The **Yearly goal** is the number of items that a person wants to finish in a year. Enter
it in the **Settings** page of the **Media** tab. The dashboard card shows the count for this
year next to the goal.

## To-do lists of a person

Each person has a to-do list with the name **up next**. It holds the items with the status
**Want**.

| What you do on the list | Result |
|---|---|
| Add a to-do item with the title of an item | That item gets the status **Want**. |
| Add a to-do item with a new title | Home Keeper Media adds the item with that status. |
| Complete a to-do item | The item gets the status **Finished**. |
| Delete a to-do item | The item loses the status **Want**. |

A user can change their own list. An admin and an automation can change each list.

**Assist can change the up next list of each person.** Home Assistant
gives no user with a to-do request from Assist, so Home Keeper Media cannot check who speaks.

- This is true for voice and for chat.
- A new title from Assist also adds an item to the library.
- From a list, Assist gets only the titles, their IDs and their state.

Assist can use only the lists that are exposed to it. Home Assistant exposes a new to-do list
by default. To stop this for a list:

1. Open the to-do list entity of the person.
2. Select the gear icon.
3. Select **Voice assistants**.
4. Turn off **Assist**.

A person can also have a to-do list for things to buy. See
[the to-do list of the wishlist](../media/wishlist.md#the-to-do-list-of-the-wishlist).
