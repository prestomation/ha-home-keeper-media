import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { forgetRender, readForm, renderKeepFocus, watchPress } from '../src/dom.ts';

let root;
let box;
const el = (key) => root.querySelector(`[data-k="${key}"]`);
beforeEach(() => {
  const host = document.createElement('div');
  document.body.replaceChildren(host);
  root = host.attachShadow({ mode: 'open' });
  root.innerHTML = '<div id="box"></div><button data-k="out">x</button>';
  box = root.querySelector('#box');
});

describe('renderKeepFocus', () => {
  const html = '<input type="text" data-k="a" value="old"><input type="checkbox" data-k="c"><div data-scroll></div>';
  it('keeps the text, the caret and the focus', () => {
    renderKeepFocus(root, box, html);
    el('a').focus();
    el('a').value = 'typed';
    el('a').setSelectionRange(2, 3);
    renderKeepFocus(root, box, html);
    expect([root.activeElement, el('a').value, el('a').selectionStart, el('a').selectionEnd]).toEqual([el('a'), 'typed', 2, 3]);
  });
  it('takes the new value of a field with no focus, and of a checkbox', () => {
    renderKeepFocus(root, box, html);
    el('a').value = 'typed';
    el('c').focus();
    renderKeepFocus(root, box, html.replace('data-k="c"', 'data-k="c" checked'));
    expect([el('a').value, el('c').checked, root.activeElement]).toEqual(['old', true, el('c')]);
  });
  it('keeps the place of each list, and starts a new list at its start', () => {
    const bars = '<div data-scroll="a"></div><div data-scroll="b"></div>';
    renderKeepFocus(root, box, bars);
    [box.children[0].scrollLeft, box.children[1].scrollTop] = [30, 40];
    renderKeepFocus(root, box, `${bars}<div data-scroll="c"></div>`);
    expect([...box.children].map((row) => [row.scrollLeft, row.scrollTop])).toEqual([[30, 0], [0, 40], [0, 0]]);
  });
  it('leaves the focus alone if it is outside or the control is gone', () => {
    renderKeepFocus(root, box, html);
    el('out').focus();
    renderKeepFocus(root, box, html);
    expect(root.activeElement).toBe(el('out'));
    el('a').focus();
    renderKeepFocus(root, box, '');
    expect(root.activeElement).toBeNull();
  });
  it('keeps a typed text only for the same record', () => {
    const field = (of) => `<div data-of="${of}"><input type="text" data-k="t" value="old ${of}"></div>`;
    renderKeepFocus(root, box, field('1'));
    el('t').focus();
    el('t').value = 'typed';
    renderKeepFocus(root, box, field('1'));
    expect(el('t').value).toBe('typed');
    renderKeepFocus(root, box, field('2'));
    expect([el('t').value, root.activeElement]).toEqual(['old 2', el('t')]);
  });
  it('keeps the text of a text area only for the same record', () => {
    const area = (keep) => `<textarea data-keep="${keep}" data-k="t">old</textarea>`;
    renderKeepFocus(root, box, area('1'));
    el('t').value = 'typed';
    renderKeepFocus(root, box, area('1'));
    expect(el('t').value).toBe('typed');
    renderKeepFocus(root, box, area('2'));
    expect(el('t').value).toBe('old');
  });
});

describe('a render with a focused control', () => {
  const page = (value, more = '', of = '1', type = 'number') => `${more}<section class="c${value}"><b>${value}</b><p data-of="${of}"><i>${more}</i><input type="${type}" data-k="n" value="${value}" max="9${value}"><u>${value}</u></p>${more}</section>`;

  it('keeps the same number or date, and draws all around it', () => {
    for (const [type, old, typed, next] of [['number', '1', '15', '2'], ['date', '2024-01-01', '0002-01-04', '2025-01-01'], ['text', 'a', 'ab', 'c']]) {
      renderKeepFocus(root, box, page(old, '', '1', type));
      const field = el('n');
      field.focus();
      field.value = typed;
      renderKeepFocus(root, box, page(next, '<em></em>', '1', type));
      expect([el('n') === field, root.activeElement === field, field.value]).toEqual([true, true, typed]);
      const fresh = document.createElement('div');
      fresh.innerHTML = page(next, '<em></em>', '1', type);
      fresh.querySelector('input').setAttribute('value', old);
      expect(box.innerHTML).toBe(fresh.innerHTML);
      field.blur();
    }
  });
  it('shows a new value in a focused field that the user did not change', () => {
    renderKeepFocus(root, box, page('1'));
    const field = el('n');
    field.focus();
    renderKeepFocus(root, box, page('2'));
    expect([el('n') === field, field.value]).toEqual([true, '2']);
    // The browser has no value for half a date, and says so.
    Object.defineProperty(field, 'validity', { value: { badInput: true } });
    renderKeepFocus(root, box, page('3'));
    expect(field.value).toBe('2');
  });
  it('keeps the typed value after its save', () => {
    renderKeepFocus(root, box, page('1'));
    el('n').focus();
    el('n').value = '5';
    renderKeepFocus(root, box, page('5'));
    renderKeepFocus(root, box, page('6'));
    expect(el('n').value).toBe('6');
  });
  it('takes a new field for another record, another type or another place', () => {
    for (const next of [page('2', '', '2'), page('2', '', '1', 'text'), `<div>${page('2')}</div>`]) {
      renderKeepFocus(root, box, page('1'));
      const field = el('n');
      field.focus();
      renderKeepFocus(root, box, next);
      expect([el('n') === field, root.activeElement === el('n')]).toEqual([false, true]);
    }
  });
  it('keeps the same select with its new choice, if its options are the same', () => {
    const select = (on, rows = ['a', 'b']) => `<select data-k="s">${rows.map((row) => `<option value="${row}"${row === on ? ' selected' : ''}>${row}</option>`).join('')}</select><b>${on}</b>`;
    renderKeepFocus(root, box, select('a'));
    const old = el('s');
    old.focus();
    renderKeepFocus(root, box, select('b'));
    expect([el('s') === old, old.value]).toEqual([true, 'b']);
    renderKeepFocus(root, box, select('b', ['a', 'b', 'c']));
    expect([el('s') === old, el('s').value, root.activeElement === el('s')]).toEqual([false, 'b', true]);
  });
});

describe('a render with equal markup', () => {
  const html = '<button data-k="b">B</button><input data-k="t" value="a"><input type="checkbox" data-k="c" checked><select data-k="s"><option value="1">1</option><option value="2">2</option></select><select data-k="s2"><option>1</option><option selected>2</option></select><select></select>';

  it('changes nothing on the page', () => {
    renderKeepFocus(root, box, html);
    const button = el('b');
    el('t').focus();
    el('t').value = 'typed';
    renderKeepFocus(root, box, html);
    expect([el('b') === button, el('t').value]).toEqual([true, 'typed']);
    forgetRender(box);
    renderKeepFocus(root, box, html);
    expect(el('b')).not.toBe(button);
  });
  it('takes back a change that was not saved', () => {
    for (const [key, name, value] of [['t', 'value', 'x'], ['c', 'checked', false], ['s', 'value', '2'], ['s2', 'value', '1']]) {
      renderKeepFocus(root, box, html);
      const before = el(key)[name];
      el(key)[name] = value;
      renderKeepFocus(root, box, html);
      expect(el(key)[name], key).toBe(before);
    }
  });
});

describe('watchPress', () => {
  const gate = { press: vi.fn(), lift: vi.fn(), click: vi.fn(), cancel: vi.fn() };
  const names = () => Object.entries(gate).flatMap(([name, fn]) => fn.mock.calls.map(() => name));
  const fire = (target, type, more = {}) => {
    Object.values(gate).forEach((fn) => fn.mockClear());
    target.dispatchEvent(Object.assign(new Event(type, { bubbles: true, composed: true }), more));
    return names();
  };
  let stop;
  beforeEach(() => {
    box.innerHTML = '<button data-k="b"></button><input data-k="t"><input type="checkbox" data-k="c">';
    stop = watchPress(root, gate);
  });
  afterEach(() => stop());

  it('sees a press in the element, and its end at each place', () => {
    expect(fire(el('b'), 'pointerdown', { button: 0 })).toEqual(['press']);
    expect(fire(el('b'), 'pointerdown', { button: 2 })).toEqual([]);
    expect(fire(document.body, 'pointerdown', { button: 0 })).toEqual([]);
    expect(fire(document.body, 'pointerup')).toEqual(['lift']);
    expect(fire(window, 'pointerup')).toEqual(['lift']);
    expect(fire(document.body, 'pointercancel')).toEqual(['cancel']);
    expect(fire(el('b'), 'click')).toEqual(['click']);
    expect(fire(window, 'blur')).toEqual(['cancel']);
    expect(fire(el('b'), 'blur')).toEqual([]);
    expect(fire(window, 'pointermove', { buttons: 1 })).toEqual([]);
    expect(fire(window, 'pointermove', { buttons: 0 })).toEqual(['lift']);
  });
  it('sees the space bar on a button', () => {
    const key = (k2, type, name = ' ') => fire(el(k2), type, { key: name });
    expect([key('b', 'keydown'), key('c', 'keydown'), key('t', 'keydown'), key('b', 'keydown', 'a')]).toEqual([['press'], ['press'], [], []]);
    expect([key('b', 'keyup'), key('b', 'keyup', 'a')]).toEqual([['lift'], []]);
  });
  it('stops', () => {
    stop();
    expect([...fire(el('b'), 'pointerdown', { button: 0 }), ...fire(window, 'pointerup')]).toEqual([]);
  });
});

describe('readForm', () => {
  it('reads each field with a name', () => {
    box.innerHTML = '<form><input name="a" value="1"><input type="checkbox" name="b" checked><input type="radio" name="r" value="x"><input type="radio" name="r" value="y" checked><select name="s"><option value="2" selected></select><textarea name="t">3</textarea><input value="no name"><input type="file" name="f"><button name="z"></button></form>';
    expect(readForm(box.firstElementChild)).toEqual({ a: '1', b: true, r: 'y', s: '2', t: '3' });
  });
});
