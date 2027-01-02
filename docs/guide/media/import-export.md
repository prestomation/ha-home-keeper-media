# Import and export

Export your library to a file, and import such a file into Home Keeper Media. Only admins can
do this.

![The result of the check of an import file](../../images/import-desktop.png)

## Export your data

1. Open **Settings** in the **Media** tab.
2. Select **Export**.

Your browser saves a JSON file with the date in its name. The file has these records:

- Rooms, bookcases and shelves.
- Items with their shared notes and wishlist entries.
- Copies, with price and value.
- Loans, with the names of the other people.
- Statuses and the settings of each person.

The file has your private notes. The private notes of other people stay out, and the tab shows
their number.

**The file has no pictures and no TMDB details.** It has the link, the title and the year of
each linked item, and each value that you typed. After an import, a home with a TMDB token
reads the details again. A backup of Home Assistant has the pictures too.

## Import a file

1. Select **Import** on the **Items** page or the **Settings** page.
2. Select **Choose file**. The file must be 15 MB or smaller.
3. Read the **Preview**.
4. Select **Import**.
5. Read the totals, then select **Import** again.
6. Select **Close**.

## Check a file before the import

The **Preview** shows what the import will do. It changes nothing.

| Column | Meaning |
|---|---|
| **New** | Records that the import adds. |
| **Changed** | Records that the import changes. |
| **Left out** | Records that the import cannot take. |

Select the line with the number of problems to see each problem.

## What an import does not change

- Records that are not in the file stay.
- A person who does not share their status stays that way.
- A to-do list that is not in Home Assistant is not set.
- While Home Keeper Library owns the places, the places that you have keep their values.

You can import the same file again with no more changes.

## Phone

On a phone, the import dialog opens from the bottom of the screen.

![Import and export on a phone](../../images/import-mobile.png)
