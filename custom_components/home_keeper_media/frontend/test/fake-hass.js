// A fake `hass` for the DOM tests. It answers from `replies`, records each message, and
// `push` sends a "changed" message to each subscription.
import { vi } from 'vitest';
import { ALEX, JO, SAM, state as fixture } from './fixture.js';

const person = (id, name) => ({ entity_id: `person.${name.toLowerCase()}`, state: 'home', attributes: { id, friendly_name: name } });

export function fakeHass({ state = fixture(), replies = {}, ...rest } = {}) {
  const subs = new Set();
  const stop = vi.fn();
  const send = vi.fn(async (msg) => {
    const command = msg.type.replace('home_keeper_media/', '');
    if (command in replies) {
      const reply = typeof replies[command] === 'function' ? await replies[command](msg) : replies[command];
      if (reply instanceof Error) throw reply;
      return reply;
    }
    if (command === 'get_state') return structuredClone(state);
    if (command === 'auth/sign_path') return { path: `${msg.path}?authSig=t${msg.expires}` };
    if (command === 'list_todo_entities') return { lists: [{ entity_id: 'todo.shop', name: 'Shop' }, { entity_id: 'todo.gifts', name: 'Gifts' }] };
    if (command === 'add_item') return { item: { id: 'i-new' } };
    return {};
  });
  const hass = {
    language: 'en',
    config: { currency: 'EUR' },
    panels: { 'home-keeper': {} },
    states: Object.fromEntries([person(ALEX, 'Alex'), person(SAM, 'Sam'), person(JO, 'Jo')].map((row) => [row.entity_id, row])),
    areas: { living_room: { area_id: 'living_room', name: 'Lounge' } },
    connection: {
      sendMessagePromise: send,
      subscribeMessage: vi.fn(async (cb) => {
        subs.add(cb);
        return () => {
          subs.delete(cb);
          stop();
        };
      }),
    },
    ...rest,
  };
  return {
    hass,
    send,
    state,
    subs,
    push: () => subs.forEach((cb) => cb({ type: 'changed' })),
    /** The messages of 1 command, with no `type`. */
    calls: (command) => send.mock.calls.map(([msg]) => msg).filter((msg) => msg.type === `home_keeper_media/${command}`).map(({ type: _type, ...fields }) => fields),
  };
}

/** Let the promises and the timers of 0 ms run. */
export async function flush(times = 6) {
  for (let i = 0; i < times; i += 1) await new Promise((done) => setTimeout(done, 0));
}
