// A render that keeps the focus, the caret and the typed text. Each control has a stable
// `data-k` attribute for this.

/** The input types that keep what the user types. */
const TEXT_TYPES = ['text', 'search', 'number', 'date'];

/** The mark of the record that *el* changes, or an empty text (`flow.markOf`). */
export const recordOf = (el: Element): string => el.closest<HTMLElement>('[data-of]')?.dataset.of ?? '';

/**
 * Set *html* into *container*, and give the focus back to the same control. The focused
 * text field keeps its value, so a change of the data does not remove what the user types.
 * The text for 1 record never goes to another one (`recordOf`). A text area with `data-keep` keeps its text also without the focus, as long as the new
 * HTML has a text area with the same value of `data-keep`. An element with `data-scroll` stays
 * at its place in the same way.
 */
export function renderKeepFocus(root: ShadowRoot, container: HTMLElement, html: string): void {
  const active = root.activeElement as HTMLElement | null;
  const inside = Boolean(active && container.contains(active));
  const key = inside ? active?.dataset.k : undefined;
  let sel: [number | null, number | null] | null = null;
  let typed: string | null = null;
  if (inside && active instanceof HTMLInputElement && TEXT_TYPES.includes(active.type)) {
    typed = active.value;
    if (['text', 'search'].includes(active.type)) sel = [active.selectionStart, active.selectionEnd];
  } else if (inside && active instanceof HTMLTextAreaElement) {
    typed = active.value;
    sel = [active.selectionStart, active.selectionEnd];
  }
  const record = active && recordOf(active);
  const places = new Map([...container.querySelectorAll<HTMLElement>('[data-scroll]')].map((el) => [el.dataset.scroll, [el.scrollLeft, el.scrollTop]]));
  const kept = new Map([...container.querySelectorAll<HTMLTextAreaElement>('textarea[data-keep]')].map((el) => [el.dataset.keep, el.value]));
  container.innerHTML = html;
  for (const el of container.querySelectorAll<HTMLTextAreaElement>('textarea[data-keep]')) el.value = kept.get(el.dataset.keep) ?? el.value;
  for (const el of container.querySelectorAll<HTMLElement>('[data-scroll]')) [el.scrollLeft, el.scrollTop] = places.get(el.dataset.scroll) ?? [0, 0];
  if (!key) return;
  const el = container.querySelector<HTMLElement>(`[data-k="${CSS.escape(key)}"]`);
  if (!el) return;
  const text = el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement ? el : null;
  const same = recordOf(el) === record;
  if (typed !== null && same && text && text.type === (active as HTMLInputElement).type) text.value = typed;
  el.focus({ preventScroll: true });
  if (sel && same && text) text.setSelectionRange(sel[0], sel[1]);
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
