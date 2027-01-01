---
title: Project intent
summary: The long-term goal of Home Keeper Media, and the rules that are special to it.
---

# Project intent

Home Keeper Media gives a home 1 library for all its physical and digital media. A household can
find each disc on its shelf and see the status of each person.

The tenets of Home Keeper apply here too. Read the
[intent of Home Keeper](https://github.com/prestomation/ha-home-keeper/blob/main/docs/INTENT.md)
before you recommend an option for a feature request. This page has only what is special here.

## Long-term goal

- Movies, video games and music (CD and vinyl) are in 1 list, with 1 search.
- Each kind has its own fields and its own lookup.
- The kind `other` holds all other media. The user types what it is, such as "Vinyl" or "Board
  game".

The first version is complete for the kind `movie` and has the kind `other`. Later versions add
the kinds `game` and `music`.

## Rules of this project

1. **The general word is "item".** A name, a service and a storage key use it for each kind. Use
   the name of a kind only for a part that 1 kind has.
2. **A new kind changes no old data.** It is 1 more entry in the core, with its fields and its
   lookup.
3. **A home has 1 set of shelves.** If Home Keeper Library is installed, both integrations use the
   same rooms and shelves.
4. **A lookup is a choice of the user.** The user gives their own token for an outside service.
   Each item can also be typed by hand.
5. **Support about 1 year of Home Assistant.** The
   [intent of Home Keeper](https://github.com/prestomation/ha-home-keeper/blob/main/docs/INTENT.md)
   has this rule for each integration of the family. Use a newer feature when it is there, and work
   without it when it is not. Ask for the feature, not for a version number. A new feature alone is
   no reason to raise the minimum. Test both ways. `ci/oldest-ha.env` has the minimum.
