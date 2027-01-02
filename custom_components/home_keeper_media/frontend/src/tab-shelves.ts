// The rooms, and the drawing of each bookcase with its shelves.
//
// Home Keeper Library owns the places while it is installed. The page then shows them, and
// a link opens the page in the library where the user changes them.

import { t } from './i18n';
import { booksLink, button, dataId, href, itemPath, LIBRARY_BASE, nav, navBar, shelfItemsPath, tx, txn } from './markup';
import type { ViewCtx } from './tab-types';
import type { Bookcase, Shelf } from './types';
import { buildPath, escapeHTML, itemsOn, posterColors, shelvesOfRoom, spineSize } from './utils';

/** The number of spines that a shelf draws. */
const MAX_SPINES = 60;

const link = (key: string, act: string, k: string, id: string, cls = ''): string =>
  `<button type="button" class="hkm-link${cls}" data-act="${act}" ${dataId(id)} data-k="${escapeHTML(k)}">${tx(key)}</button>`;

function shelfRow(ctx: ViewCtx, shelf: Shelf, canEdit: boolean): string {
  const items = itemsOn(ctx.idx, [shelf.id]);
  const spines = items
    .slice(0, MAX_SPINES)
    .map((item) => {
      const { w, h } = spineSize(item.id);
      const title = escapeHTML(item.title);
      return `<a class="hkm-spine" ${nav(itemPath(item.id))} style="width:${w}px;height:${h}px;background:${posterColors(item.id).bg}" title="${title}" aria-label="${title}"></a>`;
    })
    .join('');
  const edit = canEdit ? link('action.rename', 'edit-shelf', `es-${shelf.id}`, shelf.id) + link('action.delete', 'delete-shelf', `ds-${shelf.id}`, shelf.id, ' danger') : '';
  return `<div class="hkm-shelf" data-shelf="${escapeHTML(shelf.id)}">
    <div class="hkm-shelf-books">${spines || `<span class="hkm-muted small">${tx(shelf.library_books ? 'shelves.no_items' : 'shelves.empty_shelf')}</span>`}</div>
    <div class="hkm-board"></div>
    <div class="hkm-shelf-label">
      <a class="hkm-shelf-name" ${nav(shelfItemsPath(shelf.id))} data-k="sh-${escapeHTML(shelf.id)}">${escapeHTML(shelf.name)}</a>
      <span class="hkm-muted">${txn('count.items', items.length)}</span>${booksLink(shelf)}
      <span class="hkm-spacer"></span>${edit}
    </div>
  </div>`;
}

function bookcaseCard(ctx: ViewCtx, bookcase: Bookcase, canEdit: boolean): string {
  const shelves = ctx.lib.shelves.filter((shelf) => shelf.bookcase_id === bookcase.id);
  const edit = canEdit
    ? button(t('action.add_shelf'), 'add-shelf', 'tonal', `as-${bookcase.id}`, dataId(bookcase.id)) +
      link('action.edit', 'edit-bookcase', `eb-${bookcase.id}`, bookcase.id) +
      link('action.delete', 'delete-bookcase', `db-${bookcase.id}`, bookcase.id, ' danger')
    : '';
  return `<div class="hkm-case">
    <div class="hkm-card-head"><h2>${escapeHTML(bookcase.name)}</h2><span class="hkm-muted">${escapeHTML(bookcase.note)}</span><span class="hkm-spacer"></span>${edit}</div>
    <div class="hkm-case-body">${shelves.map((shelf) => shelfRow(ctx, shelf, canEdit)).join('') || `<span class="hkm-muted">${tx('shelves.no_shelves')}</span>`}</div>
  </div>`;
}

/** The line that says who keeps the places, if it is not this integration. */
function ownerNote(ctx: ViewCtx, roomId: string): string {
  if (ctx.lib.places === 'own' || !ctx.isAdmin) return '';
  if (ctx.lib.places === 'waiting') return `<div class="hkm-banner warn" data-k="places-waiting">${tx('shelves.waiting')}</div>`;
  const path = `${LIBRARY_BASE}/shelves${roomId && `/${encodeURIComponent(roomId)}`}`;
  return `<div class="hkm-banner info" data-k="places-shared">${tx('shelves.shared')} <a href="${escapeHTML(path)}" data-k="places-link">${tx('shelves.open_library')}</a></div>`;
}

/** The rooms and shelves. */
export function renderShelves(ctx: ViewCtx): string {
  const canEdit = ctx.isAdmin && ctx.lib.places === 'own';
  const { rooms } = ctx.lib;
  const room = rooms.find((r) => r.id === ctx.route.id) ?? rooms[0];
  const count = (roomId: string): number => itemsOn(ctx.idx, shelvesOfRoom(ctx.lib, roomId)).length;
  const list = rooms
    .map((r) => {
      const on = r === room;
      return `<a class="hkm-roombtn${on ? ' on' : ''}" ${nav(buildPath({ view: 'shelves', id: r.id }))} data-k="room-${escapeHTML(r.id)}"${on ? ' aria-current="page"' : ''}><span>${escapeHTML(r.name)}</span><span class="hkm-muted">${count(r.id)}</span></a>`;
    })
    .join('');
  const aside = `<section class="hkm-rooms" aria-label="${tx('shelves.rooms')}"><span class="hkm-eyebrow">${tx('shelves.rooms')}</span>${list}${canEdit ? button(t('action.add_room'), 'add-room', 'text', 'add-room') : ''}</section>`;
  const loose = ctx.idx.copiesByShelf.get('')?.length ?? 0;
  const noShelf = loose
    ? `<div class="hkm-banner"><a href="${escapeHTML(href('/items;shelf=none'))}" data-act="nav" data-path="/items;shelf=none" data-k="loose">${txn('shelves.no_shelf_count', loose)}</a><span class="hkm-spacer"></span>${ctx.isAdmin && ctx.lib.shelves.length ? button(t('action.set_shelf'), 'set-shelf', 'tonal', 'set-shelf') : ''}</div>`
    : '';
  const note = ownerNote(ctx, room?.id ?? '');
  const top = `${navBar(ctx.lib, ctx.route)}${note}`;
  if (!room) {
    return `${top}<div class="hkm-places">${aside}<section class="hkm-room"><div class="hkm-empty">${tx('shelves.no_rooms')}</div>${noShelf}</section></div>`;
  }
  const cases = ctx.lib.bookcases.filter((c) => c.room_id === room.id);
  const area = room.area_id ? t('shelves.area', { area: ctx.areaName(room.area_id) }) : '';
  const edit = canEdit
    ? `<span class="hkm-head-actions">${button(t('action.add_bookcase'), 'add-bookcase', 'tonal', 'add-bookcase', dataId(room.id))}${link('action.edit', 'edit-room', 'edit-room', room.id)}${link('action.delete', 'delete-room', 'delete-room', room.id, ' danger')}</span>`
    : '';
  return `${top}
  <div class="hkm-places">
    ${aside}
    <section class="hkm-room">
      <div class="hkm-card-head"><h1>${escapeHTML(room.name)}</h1><span class="hkm-muted">${txn('count.items', count(room.id))}${area && ` · ${escapeHTML(area)}`}</span><span class="hkm-spacer"></span>${edit}</div>
      ${cases.map((c) => bookcaseCard(ctx, c, canEdit)).join('') || `<div class="hkm-empty">${tx('shelves.no_bookcases')}</div>`}
      ${noShelf}
    </section>
  </div>`;
}
