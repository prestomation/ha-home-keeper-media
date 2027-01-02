// A render that keeps the focus, the caret and the typed text. Each control has a stable
// `data-k` attribute for this.

import type { DrawGate } from './gate';

/** The input types that keep what the user types. */
const TEXT_TYPES = ['text', 'search', 'number', 'date'];

type Control = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

/** The mark of the record that *el* changes, or an empty text (`flow.markOf`). */
export const recordOf = (el: Element): string => el.closest<HTMLElement>('[data-of]')?.dataset.of ?? '';

/** The markup that each container shows. */
const drawn = new WeakMap<HTMLElement, string>();

/** A caller changed a part of *container* itself, so the next render is a full one. */
export const forgetRender = (container: HTMLElement): boolean => drawn.delete(container);

/** True if *control* still has the value of its markup. */
function isUnchanged(control: Control): boolean {
  if (control instanceof HTMLSelectElement) {
    const first = control.querySelector<HTMLOptionElement>('option[selected]') ?? control.options[0];
    return !first || control.value === first.value;
  }
  if (control instanceof HTMLInputElement && ['checkbox', 'radio'].includes(control.type)) return control.checked === control.defaultChecked;
  return control.value === control.defaultValue;
}

/** The elements from the child of *top* down to *el*. */
function pathTo(top: Node, el: Element): Element[] {
  const path: Element[] = [];
  for (let node: Element | null = el; node && node !== top; node = node.parentElement) path.unshift(node);
  return path;
}

/**
 * Give *to* the attributes of *from*. The value of a field is for `keepControl`. An equal
 * attribute stays, because a new `min` removes the part of a date that the user typed.
 */
function copyAttributes(to: Element, from: Element): void {
  for (const name of to.getAttributeNames()) if (!from.hasAttribute(name) && name !== 'value') to.removeAttribute(name);
  for (const name of from.getAttributeNames()) {
    const value = from.getAttribute(name)!;
    if (name !== 'value' && to.getAttribute(name) !== value) to.setAttribute(name, value);
  }
}

const optionsOf = (select: HTMLSelectElement): string => JSON.stringify([...select.options].map((row) => [row.value, row.text]));

/** True if *old* can stay on the page as the control *neu*. */
function isSame(old: HTMLElement, neu: HTMLElement | null): neu is HTMLElement {
  if (!neu || recordOf(old) !== recordOf(neu)) return false;
  if (old instanceof HTMLInputElement && neu instanceof HTMLInputElement) return old.type === neu.type && TEXT_TYPES.includes(old.type);
  return old instanceof HTMLSelectElement && neu instanceof HTMLSelectElement && optionsOf(old) === optionsOf(neu);
}

/** Show the new value in a control that stays, if the user typed nothing. */
function keepControl(old: HTMLElement, neu: HTMLElement): void {
  if (old instanceof HTMLSelectElement) old.value = (neu as HTMLSelectElement).value;
  else if (old instanceof HTMLInputElement) {
    const value = (neu as HTMLInputElement).defaultValue;
    // A date with an empty part has no value, and its parts go away with a new one.
    if (!old.validity.badInput && (isUnchanged(old) || old.value === value)) old.value = old.defaultValue = value;
  }
}

/**
 * Set the nodes of *next* into *container*, but keep the element *old* on the page. It takes
 * the place of *neu*. The elements on the path to it change in place. A new element loses the
 * place of the caret, the half of a date that is there, and the open list of a select. The
 * result is false, with no change, if the 2 paths have different tags.
 */
function replaceKeeping(container: HTMLElement, next: DocumentFragment, old: HTMLElement, neu: HTMLElement): boolean {
  const oldPath = pathTo(container, old);
  const newPath = pathTo(next, neu);
  if (oldPath.length !== newPath.length || oldPath.some((el, i) => el.tagName !== newPath[i].tagName)) return false;
  let parent: ParentNode = next;
  oldPath.forEach((here, i) => {
    const there = newPath[i];
    const nodes = [...parent.childNodes];
    const at = nodes.indexOf(there);
    for (const node of [...here.parentNode!.childNodes]) if (node !== here) node.remove();
    here.before(...nodes.slice(0, at));
    here.after(...nodes.slice(at + 1));
    copyAttributes(here, there);
    parent = there;
  });
  keepControl(old, neu);
  return true;
}

/**
 * Set *html* into *container*, and give the focus back to the same control. The field or the
 * select with the focus stays on the page as it is (`replaceKeeping`). So a change of the
 * data does not remove what the user types. The text for 1 record never goes to another one
 * (`recordOf`). A text area with `data-keep` keeps its text also without the focus, as long
 * as the new HTML has a text area with the same value of `data-keep`. An element with
 * `data-scroll` stays at its place in the same way. Equal markup changes nothing.
 */
export function renderKeepFocus(root: ShadowRoot, container: HTMLElement, html: string): void {
  const focused = root.activeElement as HTMLElement | null;
  const active = focused && container.contains(focused) ? focused : null;
  const isText = active instanceof HTMLTextAreaElement || (active instanceof HTMLInputElement && TEXT_TYPES.includes(active.type));
  if (drawn.get(container) === html) {
    const controls = [...container.querySelectorAll<Control>('input, select, textarea:not([data-keep])')];
    if (controls.every((el) => (isText && el === active) || isUnchanged(el))) return;
  }
  drawn.set(container, html);
  const key = active?.dataset.k;
  const record = active && recordOf(active);
  const hasCaret = active instanceof HTMLTextAreaElement || (active instanceof HTMLInputElement && ['text', 'search'].includes(active.type));
  const sel = hasCaret ? ([active.selectionStart, active.selectionEnd] as const) : null;
  const find = (top: ParentNode): HTMLElement | null => (key ? top.querySelector<HTMLElement>(`[data-k="${CSS.escape(key)}"]`) : null);
  const places = new Map([...container.querySelectorAll<HTMLElement>('[data-scroll]')].map((el) => [el.dataset.scroll, [el.scrollLeft, el.scrollTop]]));
  const kept = new Map([...container.querySelectorAll<HTMLTextAreaElement>('textarea[data-keep]')].map((el) => [el.dataset.keep, el.value]));
  const next = document.createElement('template');
  next.innerHTML = html;
  const neu = find(next.content);
  if (!active || !isSame(active, neu) || !replaceKeeping(container, next.content, active, neu)) container.replaceChildren(next.content);
  for (const el of container.querySelectorAll<HTMLTextAreaElement>('textarea[data-keep]')) el.value = kept.get(el.dataset.keep) ?? el.value;
  for (const el of container.querySelectorAll<HTMLElement>('[data-scroll]')) [el.scrollLeft, el.scrollTop] = places.get(el.dataset.scroll) ?? [0, 0];
  const el = find(container);
  if (!el || el === root.activeElement) return;
  const text = el as HTMLInputElement | HTMLTextAreaElement;
  const same = isText && el.tagName === active!.tagName && text.type === (active as HTMLInputElement).type && recordOf(el) === record;
  if (same) text.value = (active as HTMLInputElement).value;
  el.focus({ preventScroll: true });
  if (same && sel) text.setSelectionRange(sel[0], sel[1]);
}

/** Give *gate* each press in *root*. The release can come outside the page. The result stops this. */
export function watchPress(root: ShadowRoot, gate: DrawGate): () => void {
  const end = new AbortController();
  const on = <E extends Event>(target: EventTarget, type: string, run: (ev: E) => void): void =>
    target.addEventListener(type, run as (ev: Event) => void, { capture: true, signal: end.signal });
  on<PointerEvent>(root, 'pointerdown', (ev) => ev.button === 0 && gate.press());
  on(window, 'pointerup', () => gate.lift());
  on(window, 'pointercancel', () => gate.cancel());
  on(window, 'click', () => gate.click());
  // The browser can take the release, such as for a menu or for another window.
  on(window, 'blur', (ev) => ev.target === ev.currentTarget && gate.cancel());
  on<PointerEvent>(window, 'pointermove', (ev) => ev.buttons === 0 && gate.lift());
  // The space bar presses a button too. Its click comes with the release.
  on<KeyboardEvent>(root, 'keydown', (ev) => ev.key === ' ' && (ev.target as Element).matches('button, [type=checkbox]') && gate.press());
  on<KeyboardEvent>(window, 'keyup', (ev) => ev.key === ' ' && gate.lift());
  return () => end.abort();
}

const CONTROLS = 'a[href], button, input, select, textarea, summary';

/** Tab goes from the last control of *modal* to the first one, and back. */
export function holdFocus(modal: HTMLElement, ev: KeyboardEvent): void {
  const controls = [...modal.querySelectorAll<HTMLElement>(CONTROLS)].filter(
    (el) => !el.matches(':disabled') && !el.closest('[hidden], details:not([open]) > :not(summary)'),
  );
  const end = ev.shiftKey ? controls[0] : controls[controls.length - 1];
  if (ev.target !== end) return;
  ev.preventDefault();
  (ev.shiftKey ? controls[controls.length - 1] : controls[0]).focus();
}

/** The value of each field of a form by name. A checkbox gives true or false. */
export type Values = Record<string, string | boolean>;

/**
 * Read the fields of *form*. A group of checkboxes with values is not in the result.
 * `form.elements` is no option: in the page of Home Assistant, a loop over it throws
 * "Method not implemented".
 */
export function readForm(form: HTMLFormElement): Values {
  const out: Values = {};
  for (const el of form.querySelectorAll<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>('input, select, textarea')) {
    if (!el.name || el.type === 'file') continue;
    if (el instanceof HTMLInputElement && el.type === 'checkbox') out[el.name] = el.checked;
    else if (!(el instanceof HTMLInputElement && el.type === 'radio') || el.checked) out[el.name] = el.value;
  }
  return out;
}
