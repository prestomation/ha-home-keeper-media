import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PosterSigner, posterUrls } from '../src/poster-signer.ts';
import { RESIGN_MS, SIGN_RETRY_MS, SIGN_SECONDS } from '../src/utils.ts';

const settle = async () => {
  for (let i = 0; i < 25; i += 1) await null;
};
/** A page with these posters. */
const page = (...paths) => ({ isConnected: true, querySelectorAll: vi.fn(() => paths.map((poster) => ({ dataset: { poster } }))) });

let signer;
let draw;
let api;
beforeEach(() => {
  vi.useFakeTimers({ now: 1e12 });
  posterUrls._entries.clear();
  signer = new PosterSigner();
  draw = vi.fn();
  api = { signPath: vi.fn(async (path) => `${path}?s`) };
});
afterEach(() => vi.useRealTimers());

const wire = async (root = page('/a')) => {
  signer.wire(root, api, draw);
  await settle();
};

describe('PosterSigner', () => {
  it('signs each poster, and draws 1 time', async () => {
    const root = page('/a', '/b');
    await wire(root);
    expect(root.querySelectorAll).toHaveBeenCalledWith('[data-poster]');
    expect(api.signPath.mock.calls).toEqual([['/a', SIGN_SECONDS], ['/b', SIGN_SECONDS]]);
    expect([draw.mock.calls.length, vi.getTimerCount()]).toEqual([1, 0]);
    expect(posterUrls.get('/a', Date.now())).toBe('/a?s');
  });

  it('signs again with no other render before the address ends', async () => {
    await wire();
    await wire();
    expect([draw.mock.calls.length, vi.getTimerCount()]).toEqual([1, 1]);
    await vi.advanceTimersByTimeAsync(RESIGN_MS - 1);
    expect(api.signPath).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    expect([api.signPath.mock.calls.length, draw.mock.calls.length]).toEqual([2, 2]);
  });

  it('tries again after an error, and starts no timer with no poster', async () => {
    api.signPath.mockRejectedValue(new Error('no'));
    await wire();
    expect(draw).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(SIGN_RETRY_MS);
    expect(api.signPath).toHaveBeenCalledTimes(2);
    await wire(page());
    expect(vi.getTimerCount()).toBe(0);
  });

  it('has 1 timer after 2 renders', async () => {
    await wire();
    await wire();
    await wire();
    expect(vi.getTimerCount()).toBe(1);
  });

  it('does nothing more for an old render', async () => {
    let sign;
    api.signPath.mockImplementationOnce(() => new Promise((resolve) => { sign = resolve; }));
    await wire();
    const next = vi.fn();
    signer.wire(page(), api, next);
    sign('/a?s');
    await settle();
    expect([draw.mock.calls.length, next.mock.calls.length, vi.getTimerCount()]).toEqual([0, 0, 0]);
  });

  it('does nothing more after the element left the page', async () => {
    await wire();
    await wire();
    signer.stop();
    expect(vi.getTimerCount()).toBe(0);
    draw.mockClear();
    // The reply comes after the stop: with a new address, and with none.
    await vi.advanceTimersByTimeAsync(RESIGN_MS);
    for (const reply of [Promise.resolve('/a?t'), Promise.reject(new Error('no'))]) {
      api.signPath.mockReturnValueOnce(reply);
      signer.wire(page('/a', '/c'), api, draw);
      signer.stop();
      await settle();
      posterUrls._entries.clear();
    }
    expect([draw.mock.calls.length, vi.getTimerCount()]).toEqual([0, 0]);
  });

  it('starts nothing for an element that is not on the page, and stops what runs', async () => {
    await wire();
    await wire();
    api.signPath.mockClear();
    await wire({ ...page('/c'), isConnected: false });
    expect([api.signPath.mock.calls.length, draw.mock.calls.length, vi.getTimerCount()]).toEqual([0, 1, 0]);
  });
});
