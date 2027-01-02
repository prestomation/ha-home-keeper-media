// A render that keeps the focus, the caret and the typed text. Each control has a stable
// `data-k` attribute for this.

/** The input types that keep what the user types. */
const TEXT_TYPES = ['text', 'search', 'number', 'date'];

/**
 * Set *html* into *container*, and give the focus back to the same control. The focused
 * text field keeps its value, so a change of the data does not remove what the user types.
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
  const scroll = container.querySelector('[data-scroll]')?.scrollTop ?? 0;
  container.innerHTML = html;
  const box = container.querySelector('[data-scroll]');
  if (box) box.scrollTop = scroll;
  if (!key) return;
  const el = container.querySelector<HTMLElement>(`[data-k="${CSS.escape(key)}"]`);
  if (!el) return;
  const text = el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement ? el : null;
  if (typed !== null && text && text.type === (active as HTMLInputElement).type) text.value = typed;
  el.focus({ preventScroll: true });
  if (sel && text) text.setSelectionRange(sel[0], sel[1]);
}

/** The value of each field of a form by name. A checkbox gives true or false. */
export type Values = Record<string, string | boolean>;

/** Read the fields of *form*. A group of checkboxes with values is not in the result. */
export function readForm(form: HTMLFormElement): Values {
  const out: Values = {};
  for (const el of form.elements) {
    if (!(el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement)) continue;
    if (!el.name || el.type === 'file') continue;
    if (el instanceof HTMLInputElement && el.type === 'checkbox') out[el.name] = el.checked;
    else if (!(el instanceof HTMLInputElement && el.type === 'radio') || el.checked) out[el.name] = el.value;
  }
  return out;
}
