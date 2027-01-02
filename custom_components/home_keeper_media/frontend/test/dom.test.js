import { beforeEach, describe, expect, it } from 'vitest';
import { readForm, renderKeepFocus } from '../src/dom.ts';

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

describe('readForm', () => {
  it('reads each field with a name', () => {
    box.innerHTML = '<form><input name="a" value="1"><input type="checkbox" name="b" checked><input type="radio" name="r" value="x"><input type="radio" name="r" value="y" checked><select name="s"><option value="2" selected></select><textarea name="t">3</textarea><input value="no name"><input type="file" name="f"><button name="z"></button></form>';
    expect(readForm(box.firstElementChild)).toEqual({ a: '1', b: true, r: 'y', s: '2', t: '3' });
  });
});
