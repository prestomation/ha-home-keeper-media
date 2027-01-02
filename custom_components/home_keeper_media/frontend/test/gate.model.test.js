import * as fc from 'fast-check';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CLICK_MS, DrawGate, MAX_PRESS_MS, TYPED_MS, TypedChange } from '../src/gate.ts';
import { limit, runs } from './fast-check-setup.js';

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

// The model knows when the user holds a control, and when the browser can still send the
// click. A render in this time takes the control away, and the click is lost.

const step = (name, run) => ({
  check: () => true,
  run: (m, r) => {
    run(m, r);
    expect(r.log).toEqual(m.log);
  },
  toString: () => name,
});
const open = (m) => {
  m.held = false;
  m.left = null;
  m.log.push(...m.waiting.values());
  m.waiting.clear();
};
const LAYERS = ['page', 'dialog'];

const COMMANDS = [
  fc.constantFrom(...LAYERS).map((layer) =>
    step(`draw ${layer}`, (m, r) => {
      m.n += 1;
      const name = `${layer} ${m.n}`;
      m.waiting.delete(layer);
      if (m.held) m.waiting.set(layer, name);
      else m.log.push(name);
      r.gate.draw(layer, () => r.log.push(name));
    }),
  ),
  fc.constant(step('press', (m, r) => {
    Object.assign(m, { held: true, lifted: false, left: MAX_PRESS_MS });
    r.gate.press();
  })),
  fc.constant(step('lift', (m, r) => {
    // A second release does not make the wait longer.
    if (m.held && !m.lifted) Object.assign(m, { lifted: true, left: CLICK_MS });
    r.gate.lift();
  })),
  fc.constant(step('click', (m, r) => {
    if (m.held) Object.assign(m, { held: false, left: 0 });
    r.gate.click();
    // The action of the click draws in the same moment.
    m.waiting.delete('page');
    m.log.push('action');
    r.gate.draw('page', () => r.log.push('action'));
  })),
  fc.constant(step('cancel', (m, r) => {
    open(m);
    r.gate.cancel();
  })),
  fc.constant(step('stop', (m, r) => {
    m.waiting.clear();
    open(m);
    r.gate.stop();
  })),
  fc.constantFrom(0, 1, CLICK_MS - 1, CLICK_MS, MAX_PRESS_MS - 1).map((ms) =>
    step(`wait ${ms}`, (m, r) => {
      if (m.left !== null) {
        m.left -= ms;
        if (m.left <= 0) open(m);
      }
      vi.advanceTimersByTime(ms);
    }),
  ),
];

describe('DrawGate', () => {
  it('holds each render during a press, and runs the last one of each layer after it', () => {
    fc.assert(
      fc.property(fc.commands(COMMANDS, { maxCommands: 40, size: 'max' }), (commands) => {
        vi.clearAllTimers();
        const r = { log: [] };
        r.gate = new DrawGate();
        fc.modelRun(() => ({ model: { held: false, lifted: false, left: null, waiting: new Map(), log: [], n: 0 }, real: r }), commands);
      }),
      { numRuns: runs(600) },
    );
  }, limit(30_000));

  it('waits for the click only 1 time, and not without a press', () => {
    const gate = new DrawGate();
    const run = vi.fn();
    gate.lift();
    gate.click();
    expect(vi.getTimerCount()).toBe(0);
    gate.press();
    gate.draw('page', run);
    gate.lift();
    vi.advanceTimersByTime(CLICK_MS - 1);
    gate.lift();
    expect(run).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(run).toHaveBeenCalledTimes(1);
    gate.press();
    gate.cancel();
    expect(vi.getTimerCount()).toBe(0);
  });

  it('runs a render that a waiting render starts', () => {
    const gate = new DrawGate();
    const log = [];
    gate.press();
    gate.draw('page', () => gate.draw('page', () => log.push('inner')));
    gate.cancel();
    expect(log).toEqual(['inner']);
  });
});

describe('TypedChange', () => {
  it('sends the last complete value after the user stops, or leaves the field', () => {
    const log = [];
    const typed = new TypedChange();
    const set = (name, done = true) => typed.set(() => log.push(name), done);
    set('a');
    vi.advanceTimersByTime(TYPED_MS - 1);
    set('b');
    vi.advanceTimersByTime(TYPED_MS - 1);
    expect(log).toEqual([]);
    vi.advanceTimersByTime(1);
    expect(log).toEqual(['b']);
    // A date that is not complete takes the place of the one before it, and waits for the end.
    set('c');
    set('half', false);
    vi.advanceTimersByTime(TYPED_MS * 9);
    expect(log).toEqual(['b']);
    typed.flush();
    typed.flush();
    set('d');
    typed.flush();
    expect(vi.getTimerCount()).toBe(0);
    expect(log).toEqual(['b', 'half', 'd']);
  });

  it('can get a new change during a save', () => {
    const log = [];
    const typed = new TypedChange();
    typed.set(() => typed.set(() => log.push('next'), true), true);
    typed.flush();
    vi.advanceTimersByTime(TYPED_MS);
    expect(log).toEqual(['next']);
  });
});
