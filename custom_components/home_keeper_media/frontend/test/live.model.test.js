import * as fc from 'fast-check';
import { runs } from './fast-check-setup.js';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Live, RETRY_MS } from '../src/live.ts';

// The commands run in each order that fast-check finds: the data changes, the element leaves
// and comes back, the connection is lost, a read or a subscription fails, and the replies come
// late. The model knows only the data of the backend. At the end, the element must show it.

/** A backend that answers when the test says so. */
function backend() {
  const world = { version: 0, shown: null, errors: 0, subs: new Set(), ready: new Set(), jobs: [], online: true };
  const later = (run) =>
    new Promise((done, fail) => world.jobs.push(() => (world.online ? done(run()) : fail(new Error('offline')))));
  world.live = new Live({
    subscribe: (changed) =>
      later(() => {
        world.subs.add(changed);
        return () => world.subs.delete(changed);
      }),
    onReady: (ready) => {
      world.ready.add(ready);
      return () => world.ready.delete(ready);
    },
    read: () => later(() => world.version),
    show: (version) => { world.shown = version; },
    fail: () => { world.errors += 1; },
  });
  return world;
}

const settle = async () => {
  for (let i = 0; i < 12; i += 1) await Promise.resolve();
};

const command = (name, check, run) => ({ check, run, toString: () => name });
const always = () => true;
const COMMANDS = [
  command('connect', (m) => !m.on, (m, w) => { m.on = true; void w.live.connect(); }),
  command('disconnect', (m) => m.on, (m, w) => { m.on = false; w.live.disconnect(); expect(vi.getTimerCount()).toBe(0); }),
  command('change', always, (m, w) => { w.version += 1; if (w.online) for (const changed of w.subs) changed(); }),
  command('refresh', always, (m, w) => { void w.live.refresh(); }),
  command('answer', always, async (m, w) => { w.jobs.shift()?.(); await settle(); }),
  command('lose the connection', (m) => m.online, (m, w) => { m.online = w.online = false; }),
  command('get the connection', (m) => !m.online, (m, w) => { m.online = w.online = true; for (const ready of w.ready) ready(); }),
  command('wait', always, async () => { vi.advanceTimersByTime(RETRY_MS); await settle(); }),
];

beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
afterEach(() => vi.useRealTimers());

describe('Live', () => {
  it('shows the last state of the backend in the end', async () => {
    await fc.assert(
      fc.asyncProperty(fc.commands(COMMANDS.map((c) => fc.constant(c)), { maxCommands: 40, size: 'max' }), async (commands) => {
        const world = backend();
        const model = { on: false, online: true };
        await fc.asyncModelRun(() => ({ model, real: world }), commands);
        // Everything works again, and nothing else happens.
        world.online = true;
        for (const ready of world.ready) ready();
        for (let i = 0; i < 4; i += 1) {
          while (world.jobs.length) {
            world.jobs.shift()();
            await settle();
          }
          vi.advanceTimersByTime(RETRY_MS);
          await settle();
        }
        expect(world.subs.size).toBe(model.on ? 1 : 0);
        expect(world.ready.size).toBe(model.on ? 1 : 0);
        if (!model.on) expect(vi.getTimerCount()).toBe(0);
        if (model.on) {
          expect(world.shown).toBe(world.version);
          world.version += 1;
          for (const changed of world.subs) changed();
          world.jobs.shift()();
          await settle();
          expect(world.shown).toBe(world.version);
        }
      }),
      { numRuns: runs(400) },
    );
  });

  it('runs 1 read at a time, and 1 more for all changes in it', async () => {
    const world = backend();
    void world.live.connect();
    world.jobs.shift()();
    await settle();
    expect(world.jobs).toHaveLength(1);
    for (let i = 0; i < 3; i += 1) void world.live.refresh();
    expect(world.jobs).toHaveLength(1);
    world.version = 7;
    world.jobs.shift()();
    await settle();
    expect(world.jobs).toHaveLength(1);
    world.jobs.shift()();
    await settle();
    expect([world.jobs.length, world.shown]).toEqual([0, 7]);
  });

  it('shows an error and tries again after some time, and not without the element', async () => {
    const world = backend();
    world.online = false;
    void world.live.connect();
    for (let i = 0; i < 2; i += 1) {
      world.jobs.shift()();
      await settle();
    }
    expect([world.errors, world.subs.size]).toEqual([1, 0]);
    vi.advanceTimersByTime(RETRY_MS - 1);
    await settle();
    expect(world.jobs).toHaveLength(0);
    world.online = true;
    vi.advanceTimersByTime(1);
    await settle();
    while (world.jobs.length) {
      world.jobs.shift()();
      await settle();
    }
    expect([world.shown, world.subs.size, vi.getTimerCount()]).toEqual([0, 1, 0]);
  });

  it('shows nothing that comes after the element left', async () => {
    const world = backend();
    void world.live.connect();
    world.jobs.shift()();
    await settle();
    world.live.disconnect();
    world.jobs.shift()();
    await settle();
    expect(world.shown).toBeNull();
    await world.live.refresh();
    expect(world.jobs).toHaveLength(0);
  });
});
