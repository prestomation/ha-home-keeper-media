// What a user can do. The backend checks each command too, so these rules only hide a control
// that gives an error.

import type { Lib } from './types';

export interface Access {
  /** Change the library: the items, the copies, the loans, the wishlist and the files. */
  edit: boolean;
  /** Change the rooms, the bookcases and the shelves. Home Keeper Library can own them. */
  places: boolean;
  /** The pages of Home Keeper are only for an admin. */
  openTab: boolean;
}

export function accessOf(lib: Lib): Access {
  const edit = lib.me.is_admin;
  return { edit, places: edit && lib.places === 'own', openTab: edit && lib.tab };
}

/** True if the user can change the status and the settings of *personId*. */
export function canSetPerson(lib: Lib, personId: string): boolean {
  return lib.me.is_admin || lib.me.person_id === personId;
}

/** The person to show: *wanted* if the user can change that person, or else the user. */
export function personFor(lib: Lib, wanted: string | null | undefined): string | null {
  return wanted && canSetPerson(lib, wanted) ? wanted : lib.me.person_id;
}
