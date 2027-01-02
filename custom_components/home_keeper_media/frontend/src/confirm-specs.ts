// The words of each confirm dialog. Each function names the record, says with the real
// counts what goes with it, and gives the button the name of the action.

import type { ConfirmContent } from './confirm-dialog';
import { t } from './i18n';
import type { Bookcase, Copy, ImportReply, Item, Lib, Loan, Person, Room, Shelf } from './types';
import { shelvesOfRoom, type Index } from './utils';

/** The lines, and then the line that says that nothing undoes it. */
const lines = (...parts: string[]): string => [...parts, t('confirm.cannot_undo')].join('\n');

const count = (key: string, n: number): string => t(`confirm.n_${key}`, { n });

/** An action on 1 item, with 1 sentence that has its title. */
function forItem(key: string, title: string, label: string): ConfirmContent {
  return { title: label, body: lines(t(`confirm.${key}`, { title })), confirmLabel: label };
}

export function deleteItem(lib: Lib, item: Item): ConfirmContent {
  const loans = lib.loans.filter((loan) => loan.item_id === item.id).length;
  return {
    title: t('confirm.delete_name', { name: item.title }),
    body: lines(
      t('confirm.goes_with'),
      count('copies', item.copies.length),
      count('loans', loans),
      count('statuses', Object.keys(item.statuses).length),
    ),
    confirmLabel: t('action.delete_item'),
  };
}

export function deleteCopy(idx: Index, copy: Copy): ConfirmContent {
  return forItem('copy', idx.item.get(copy.item_id)!.title, t('action.delete_copy'));
}

export function deleteLoan(loan: Loan): ConfirmContent {
  return forItem('loan', loan.title, t('action.delete_loan'));
}

export function removeWish(item: Item): ConfirmContent {
  return forItem('wish', item.title, t('action.remove_from_wishlist'));
}

export function clearStatus(item: Item, person: Person): ConfirmContent {
  const label = t('item.clear_status');
  return { title: label, body: lines(t('confirm.status', { title: item.title, name: person.name })), confirmLabel: label };
}

export function removePoster(item: Item): ConfirmContent {
  return forItem('poster', item.title, t('poster.remove'));
}

/** A new picture deletes the one that the user gave before. */
export function replacePoster(item: Item): ConfirmContent {
  return forItem('poster_new', item.title, t('poster.change'));
}

export function unlinkItem(item: Item): ConfirmContent {
  return forItem('unlink', item.title, t('lookup.unlink'));
}

/** The line for the copies that lose their shelf. */
function unshelved(idx: Index, shelfIds: string[]): string {
  return count('unshelved', shelfIds.reduce((sum, id) => sum + (idx.copiesByShelf.get(id)?.length ?? 0), 0));
}

export function deleteRoom(lib: Lib, idx: Index, room: Room): ConfirmContent {
  const shelves = shelvesOfRoom(lib, room.id);
  const cases = lib.bookcases.filter((bookcase) => bookcase.room_id === room.id).length;
  return {
    title: t('confirm.delete_name', { name: room.name }),
    body: lines(t('confirm.goes_with'), count('bookcases', cases), count('shelves', shelves.length), '', unshelved(idx, shelves)),
    confirmLabel: t('action.delete_room'),
  };
}

export function deleteBookcase(lib: Lib, idx: Index, bookcase: Bookcase): ConfirmContent {
  const shelves = lib.shelves.filter((shelf) => shelf.bookcase_id === bookcase.id).map((shelf) => shelf.id);
  return {
    title: t('confirm.delete_name', { name: bookcase.name }),
    body: lines(t('confirm.goes_with'), count('shelves', shelves.length), '', unshelved(idx, shelves)),
    confirmLabel: t('action.delete_bookcase'),
  };
}

export function deleteShelf(idx: Index, shelf: Shelf): ConfirmContent {
  return {
    title: t('confirm.delete_name', { name: shelf.name }),
    body: lines(unshelved(idx, [shelf.id])),
    confirmLabel: t('action.delete_shelf'),
  };
}

/** The text of a form that the user did not save. */
export function discardForm(): ConfirmContent {
  return { title: t('confirm.discard_title'), body: t('confirm.discard'), confirmLabel: t('action.discard') };
}

/** The import, with the totals of the test run. */
export function importFile(reply: ImportReply): ConfirmContent {
  const total = (name: 'created' | 'updated' | 'dropped'): number =>
    Object.values(reply.counts).reduce((sum, row) => sum + row[name], 0);
  return {
    title: t('import.title'),
    body: lines(...(['created', 'updated', 'dropped'] as const).map((name) => `${t(`import.${name}`)}: ${total(name)}`)),
    confirmLabel: t('action.import'),
  };
}
