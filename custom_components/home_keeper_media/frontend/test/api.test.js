import { describe, expect, it, vi } from 'vitest';
import * as api from '../src/api.ts';
import { fakeHass } from './fake-hass.js';

const make = (options) => {
  const fake = fakeHass(options);
  return { ...fake, api: new api.MediaApi(fake.hass) };
};

describe('commands', () => {
  it('sends each field that has a value', async () => {
    const f = make();
    await f.api.call('update_item', { item_id: 'i', year: null, title: undefined });
    expect(f.send).toHaveBeenCalledWith({ type: 'home_keeper_media/update_item', item_id: 'i', year: null });
  });
  it('uses the newest hass', async () => {
    const f = make();
    const other = fakeHass();
    f.api.setHass(other.hass);
    await f.api.getState();
    expect([f.calls('get_state').length, other.calls('get_state').length]).toEqual([0, 1]);
  });
  it('looks up a movie, with a year only if there is one', async () => {
    const f = make({ replies: { lookup: { results: [{ title: 'A' }], attribution: 'tmdb' } } });
    expect(await f.api.lookup('a', null)).toEqual([{ title: 'A' }]);
    await f.api.lookup('a', 1999);
    expect(f.calls('lookup')).toEqual([{ kind: 'movie', query: 'a' }, { kind: 'movie', query: 'a', year: 1999 }]);
  });
  it('calls back only for a change, until the stop', async () => {
    const f = make();
    const seen = vi.fn();
    const stop = await f.api.subscribe(seen);
    f.push();
    f.subs.forEach((cb) => cb({ type: 'other' }));
    expect(seen).toHaveBeenCalledTimes(1);
    stop();
    f.push();
    expect(seen).toHaveBeenCalledTimes(1);
  });
});

describe('import', () => {
  it('sends a small document over the websocket', async () => {
    const f = make({ replies: { import_data: { dry_run: true } } });
    expect(await f.api.importData({ a: 1 }, true)).toEqual({ dry_run: true });
    expect(f.calls('import_data')).toEqual([{ document: { a: 1 }, dry_run: true }]);
  });
  it('sends a large document over REST, by its size in bytes', async () => {
    const callApi = vi.fn(async () => ({ service_response: { ok: true } }));
    const f = make({ callApi });
    const document = { notes: 'é'.repeat(api.MAX_WS_IMPORT_BYTES / 2) };
    expect(await f.api.importData(document, false)).toEqual({ ok: true });
    expect(callApi).toHaveBeenCalledWith('POST', 'services/home_keeper_media/import_data?return_response', { document, dry_run: false });
    expect(f.calls('import_data')).toEqual([]);
  });
});

describe('poster', () => {
  const file = new File(['x'], 'a.png', { type: 'image/png' });
  it('sends the picture as the body', async () => {
    const fetchWithAuth = vi.fn(async () => new Response('{}'));
    await make({ fetchWithAuth }).api.uploadPoster('i/1', file);
    expect(fetchWithAuth).toHaveBeenCalledWith('/api/home_keeper_media/posters/i%2F1', { method: 'POST', headers: { 'Content-Type': 'image/png' }, body: file });
  });
  it('gives the message of an error', async () => {
    const reply = (body, init) => make({ fetchWithAuth: async () => new Response(body, init) }).api.uploadPoster('i', file);
    await expect(reply('{"message":"Too large"}', { status: 413 })).rejects.toThrow('Too large');
    await expect(reply('<html>', { status: 502, statusText: 'Bad Gateway' })).rejects.toThrow('502 Bad Gateway');
    await expect(make().api.uploadPoster('i', file)).rejects.toThrow('fetchWithAuth');
  });
});

describe('errorText', () => {
  const err = { code: 'room_not_found', message: 'No room', translation_key: 'room_not_found', translation_domain: 'home_keeper_media', translation_placeholders: { id: 'r' } };
  it('reads the text in the language of the user', async () => {
    const localize = vi.fn(() => 'Kein Raum');
    const load = vi.fn(async () => localize);
    expect(await make({ loadBackendTranslation: load }).api.errorText(err)).toBe('Kein Raum');
    expect(load).toHaveBeenCalledWith('exceptions', 'home_keeper_media');
    expect(localize).toHaveBeenCalledWith('component.home_keeper_media.exceptions.room_not_found.message', { id: 'r' });
  });
  it('falls back to the message', async () => {
    expect(await make().api.errorText(err)).toBe('No room');
    expect(await make({ loadBackendTranslation: async () => () => '' }).api.errorText(err)).toBe('No room');
    expect(await make({ loadBackendTranslation: async () => Promise.reject(new Error('x')) }).api.errorText(err)).toBe('No room');
    const { api: a } = make();
    // `hass.callApi` gives these for an import over REST.
    const rest = (body) => a.errorText({ error: 'Response error: 400', status_code: 400, body });
    expect([await rest({ message: 'Too old' }), await rest('400: Bad Request'), await rest(null), await rest({})]).toEqual(['Too old', 'Response error: 400', 'Response error: 400', 'Response error: 400']);
    expect([await a.errorText(new Error('boom')), await a.errorText('plain'), await a.errorText(null)]).toEqual(['boom', 'plain', 'null']);
  });
});
