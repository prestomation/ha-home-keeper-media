import en from '../src/locales/en.json';
import { describe, expect, it } from 'vitest';
import * as specs from '../src/confirm-specs.ts';
import { buildIndex, normalizeState } from '../src/utils.ts';
import { state } from './fixture.js';

const lib = normalizeState(state());
const idx = buildIndex(lib);
const [harbor, , , wish] = lib.items;
const END = '\nYou cannot undo this.';

describe('the words of each confirm dialog', () => {
  it('counts what goes with an item', () => {
    expect(specs.deleteItem(lib, harbor)).toEqual({
      title: 'Delete "The Glass Harbor"?',
      body: `These go with it:\nCopies: 1\nLoans: 1\nPeople with a status: 2${END}`,
      confirmLabel: 'Delete item',
    });
    expect(specs.deleteItem(lib, wish).body).toBe(`These go with it:\nCopies: 0\nLoans: 0\nPeople with a status: 1${END}`);
  });

  it('names the item, and the button has the name of the action', () => {
    const one = (body, label) => ({ title: label, body: body + END, confirmLabel: label });
    expect(specs.deleteCopy(idx, lib.copies[0])).toEqual(one('Delete this copy of "The Glass Harbor"? The item and its status stay.', 'Delete copy'));
    expect(specs.deleteLoan(lib.loans[1])).toEqual(one('Delete the loan of "Winter Signal"? The item stays.', 'Delete loan'));
    expect(specs.removeWish(wish)).toEqual(one('Remove "Paper Comet" from the wishlist? The item stays.', 'Remove from wishlist'));
    expect(specs.removePoster(harbor)).toEqual(one('Remove the poster of "The Glass Harbor"?', 'Remove poster'));
    expect(specs.replacePoster(harbor)).toEqual(one('Replace your poster of "The Glass Harbor"? The old picture is deleted.', 'Change poster'));
    expect(specs.unlinkItem(harbor)).toEqual(one('Remove the link of "The Glass Harbor" and all details that come from the lookup? Your own changes stay.', 'Remove link'));
    expect(specs.clearStatus(harbor, lib.people[0])).toEqual(one('Delete the status, rating, dates and private notes of Alex for "The Glass Harbor"?', 'Clear status'));
  });

  it('counts what a place takes with it', () => {
    const [room, attic] = lib.rooms;
    expect(specs.deleteRoom(lib, idx, room)).toEqual({
      title: 'Delete "Living room"?',
      body: `These go with it:\nBookcases: 1\nShelves: 3\n\nCopies that then have no shelf: 2${END}`,
      confirmLabel: 'Delete room',
    });
    expect(specs.deleteRoom(lib, idx, attic).body).toBe(`These go with it:\nBookcases: 0\nShelves: 0\n\nCopies that then have no shelf: 0${END}`);
    expect(specs.deleteBookcase(lib, idx, lib.bookcases[0])).toEqual({
      title: 'Delete "Wall case"?',
      body: `These go with it:\nShelves: 3\n\nCopies that then have no shelf: 2${END}`,
      confirmLabel: 'Delete bookcase',
    });
    expect(specs.deleteBookcase(lib, idx, { id: 'x', name: 'X' }).body).toContain('Shelves: 0\n\nCopies that then have no shelf: 0');
    expect(specs.deleteShelf(idx, lib.shelves[0])).toEqual({
      title: 'Delete "Top"?',
      body: `Copies that then have no shelf: 2${END}`,
      confirmLabel: 'Delete shelf',
    });
  });

  it('asks before the text of a form is lost', () => {
    expect(specs.discardForm()).toEqual({ title: en['confirm.discard_title'], body: en['confirm.discard'], confirmLabel: en['action.discard'] });
  });

  it('adds up the counts of an import', () => {
    const counts = { items: { created: 2, updated: 1, dropped: 0 }, copies: { created: 3, updated: 0, dropped: 4 } };
    expect(specs.importFile({ counts })).toEqual({ title: 'Import', body: `New: 5\nChanged: 1\nLeft out: 4${END}`, confirmLabel: 'Import' });
  });
});
