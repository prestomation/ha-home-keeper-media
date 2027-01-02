// The dashboard card `home-keeper-media-card` and its visual editor.
//
// Each user can add the card. It shows the status of the person of the user. An admin can
// set `person` in the config to show another person. The data comes from `get_state`,
// which leaves out what a user cannot read. The card works without Home Keeper: then it
// has no links to the tab.

import { accessOf, personFor } from './access';
import { MediaApi } from './api';
import { renderKeepFocus, watchPress } from './dom';
import { DrawGate } from './gate';
import { formatAgo, setLanguage, t, tn } from './i18n';
import { Live } from './live';
import { button, byline, dataId, href, itemPath, options, personDot, poster, statusPill, tx, txn, type Option } from './markup';
import { PosterSigner } from './poster-signer';
import { TOKENS } from './styles';
import { TMDB_CSS, tmdbNotice } from './tmdb';
import type { HomeAssistant, Item, Lib, Person, RawState } from './types';
import { buildIndex, cardModel, daysBetween, debounce, escapeHTML, locationLabel, matchesSearch, normalizeState, pickRandom, rowOf, todayISO, type Index } from './utils';

/** The parts of the card. Each one is an option, and a part with no option shows. */
export const SECTIONS = ['search', 'started', 'want', 'goal', 'household'] as const;
type Section = (typeof SECTIONS)[number];

export type CardConfig = { type: string; title?: string; person?: string } & Partial<Record<Section, boolean>>;

export const CARD_TAG = 'home-keeper-media-card';
export const EDITOR_TAG = 'home-keeper-media-card-editor';

/** The number of results of the search, and of posters to watch. */
const MAX_HITS = 5;
const MAX_WANT = 12;

const CARD_CSS = `
:host { display: block; ${TOKENS} }
ha-card { display: block; background: var(--ha-card-background, var(--hkm-surface)); border-radius: var(--ha-card-border-radius, 12px); border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--hkm-divider)); color: var(--hkm-text); font-family: var(--hkm-font); overflow: hidden; }
* { box-sizing: border-box; }
a { color: inherit; text-decoration: none; }
a:hover { text-decoration: underline; }
a:focus-visible, button:focus-visible { outline: 2px solid var(--hkm-primary); outline-offset: 2px; }
.c { padding: 16px; display: flex; flex-direction: column; gap: 16px; font-size: 14px; }
.head { display: flex; align-items: center; gap: 10px; }
.head h2 { margin: 0; font-size: 18px; font-weight: 500; flex: 1 1 auto; }
.muted { color: var(--hkm-muted); }
.small { font-size: 12px; }
.eyebrow { font-size: 12px; font-weight: 500; letter-spacing: .6px; text-transform: uppercase; color: var(--hkm-muted); }
.sec { display: flex; flex-direction: column; gap: 8px; }
.search { display: flex; align-items: center; height: 40px; padding: 0 12px; border: 1px solid var(--hkm-outline); border-radius: 20px; background: var(--hkm-surface); }
.search:focus-within { outline: 2px solid var(--hkm-primary); }
.search input { border: none; outline: none; background: transparent; color: var(--hkm-text); font: 14px var(--hkm-font); width: 100%; }
.item { display: flex; align-items: center; gap: 12px; }
.main { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 2px; }
.main b, .main a { font-weight: 500; overflow-wrap: anywhere; }
.hkm-btn { height: 32px; padding: 0 14px; border: none; border-radius: 16px; background: var(--hkm-tonal); color: var(--hkm-tonal-ink); font: 500 13px var(--hkm-font); cursor: pointer; white-space: nowrap; align-self: center; }
.sec > .hkm-btn { align-self: flex-start; }
.hkm-pill { font-size: 11px; background: var(--hkm-chip); border-radius: 10px; padding: 2px 8px; white-space: nowrap; }
.posters { display: grid; grid-template-columns: repeat(auto-fill, minmax(64px, 1fr)); gap: 8px; }
.posters > * { display: block; border-radius: 6px; }
.pick { outline: 3px solid var(--hkm-primary); outline-offset: 2px; }
.goal { display: flex; align-items: center; gap: 14px; }
.ring { flex: 0 0 64px; }
.ring circle { fill: none; stroke-width: 7; }
.ring .bg { stroke: var(--hkm-chip); }
.ring .fg { stroke: var(--hkm-primary); transform: rotate(-90deg); transform-origin: 50% 50%; }
.ring text { fill: var(--hkm-text); font: 700 18px var(--hkm-font); }
.act { display: flex; align-items: center; gap: 8px; line-height: 1.35; }
.hkm-cover { position: relative; display: flex; flex-direction: column; justify-content: space-between; aspect-ratio: 2 / 3; border-radius: 6px; background: var(--c); color: var(--ink); box-shadow: 0 1px 2px rgba(0,0,0,.25); padding: 8px 6px; overflow: hidden; }
.hkm-cover.has-img { padding: 0; }
.hkm-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }
.hkm-cover-title { font-weight: 700; font-size: 11px; line-height: 1.15; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 5; -webkit-box-orient: vertical; }
.hkm-cover-author { font-size: 7px; letter-spacing: .6px; text-transform: uppercase; opacity: .85; }
.hkm-cover-thumb { width: 40px; flex: 0 0 40px; padding: 4px 3px; }
.hkm-cover-thumb .hkm-cover-title { font-size: 6px; }
.hkm-dot { width: 24px; height: 24px; flex: 0 0 24px; border-radius: 12px; background: var(--p); color: #fff; font-size: 11px; font-weight: 700; display: inline-flex; align-items: center; justify-content: center; }
.err { color: var(--hkm-error-ink); }
${TMDB_CSS}
`;

/** The parts that a config shows. */
export function sectionsOn(config: CardConfig): Record<Section, boolean> {
  return Object.fromEntries(SECTIONS.map((name) => [name, config[name] !== false])) as Record<Section, boolean>;
}

const section = (title: string, body: string): string => `<div class="sec"><span class="eyebrow">${escapeHTML(title)}</span>${body}</div>`;
const muted = (key: string): string => `<span class="muted">${tx(key)}</span>`;

export class HomeKeeperMediaCard extends HTMLElement {
  private _hass?: HomeAssistant;
  private _api?: MediaApi;
  private _config: CardConfig = { type: `custom:${CARD_TAG}` };
  private _lib: Lib | null = null;
  private _idx: Index | null = null;
  private _error = '';
  private _q = '';
  private _pick: string | null = null;
  private readonly _live = new Live<RawState>({
    subscribe: (changed) => this._api!.subscribe(changed),
    onReady: (ready) => this._api!.onReady(ready),
    read: () => this._api!.getState(),
    show: (raw) => {
      this._lib = normalizeState(raw);
      this._idx = buildIndex(this._lib);
      this._error = '';
      this._render();
    },
    fail: (err) => this._fail(err),
  });
  private readonly _signer = new PosterSigner();
  /** Each render goes through it, so a press always gets its click. */
  private readonly _gate = new DrawGate();
  private _stopPress: (() => void) | null = null;
  private _lang = '';
  private readonly _root: ShadowRoot;
  private readonly _body: HTMLElement;
  private readonly _search = debounce(() => this._render(), 150);

  constructor() {
    super();
    this._root = this.attachShadow({ mode: 'open' });
    this._root.innerHTML = `<style>${CARD_CSS}</style><ha-card><div class="c"></div></ha-card>`;
    this._body = this._root.querySelector('.c')!;
    this._root.addEventListener('click', (ev) => void this._onClick(ev as MouseEvent));
    this._root.addEventListener('input', (ev) => {
      this._q = (ev.target as HTMLInputElement).value;
      this._search();
    });
  }

  // ── What a dashboard calls ─────────────────────────────────────────────────

  setConfig(config: CardConfig): void {
    if (!config || typeof config !== 'object') throw new Error('Invalid configuration');
    this._config = { ...config };
    this._render();
  }

  getCardSize(): number {
    return 6;
  }

  getGridOptions(): Record<string, number | string> {
    return { columns: 6, min_columns: 4, rows: 'auto' };
  }

  static getConfigElement(): HTMLElement {
    return document.createElement(EDITOR_TAG);
  }

  static getStubConfig(): Partial<CardConfig> {
    return {};
  }

  set hass(hass: HomeAssistant) {
    const first = !this._hass;
    this._hass = hass;
    if (this._api) this._api.setHass(hass);
    else this._api = new MediaApi(hass);
    const lang = hass.locale?.language || hass.language || 'en';
    if (lang !== this._lang) {
      this._lang = lang;
      setLanguage(lang);
      if (!first) this._render();
    }
    if (first) this._start();
  }

  connectedCallback(): void {
    this._stopPress = watchPress(this._root, this._gate);
    this._start();
  }

  disconnectedCallback(): void {
    this._stopPress?.();
    this._gate.stop();
    this._live.disconnect();
    this._signer.stop();
    this._search.cancel();
  }

  // ── Data ───────────────────────────────────────────────────────────────────

  private _start(): void {
    if (!this._hass || !this.isConnected) return;
    this._render();
    void this._live.connect();
  }

  private async _fail(err: unknown): Promise<void> {
    this._error = await this._api!.errorText(err);
    this._render();
  }

  /** The person that the card shows. */
  private _person(): string | null {
    return this._lib && personFor(this._lib, this._config.person);
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  /** Draw the card, or wait for the end of a press. */
  private _render(): void {
    this._gate.draw('card', () => this._draw());
  }

  private _draw(): void {
    const lib = this._lib;
    const idx = this._idx;
    const error = this._error ? `<div class="err" role="alert">${escapeHTML(this._error)}</div>` : '';
    if (!lib || !idx) {
      renderKeepFocus(this._root, this._body, error || `<div class="muted">${tx('common.loading')}</div>`);
      return;
    }
    const pid = this._person();
    const person = idx.person.get(pid ?? '');
    const title = this._config.title || (person ? t('card.title', { name: person.name }) : 'Home Keeper Media');
    const owned = lib.items.filter((item) => item.copies.length).length;
    const head = `<div class="head">${personDot(person)}<h2>${escapeHTML(title)}</h2><span class="muted small">${txn('count.items', owned)}</span></div>${error}`;
    const body = pid && person ? this._sections(lib, idx, pid) : `<div class="muted">${tx('common.no_person')}</div>`;
    renderKeepFocus(this._root, this._body, head + body);
    this._signer.wire(this._body, this._api!, () => this._render());
  }

  private _sections(lib: Lib, idx: Index, pid: string): string {
    const on = sectionsOn(this._config);
    const model = cardModel(lib, pid);
    const parts: string[] = [];
    if (on.search) parts.push(this._searchHtml(lib, idx, pid));
    if (on.started) {
      const rows = model.started
        .map((item) => this._row(item, byline(item), button(t('status.done'), 'done', 'tonal', `done-${item.id}`, dataId(item.id))))
        .join('');
      parts.push(section(t('status.started'), rows || muted('card.no_started')));
    }
    if (on.want) parts.push(this._wantHtml(idx, model.want));
    if (on.goal) parts.push(this._goalHtml(idx.person.get(pid)!, lib.today.slice(0, 4)));
    if (on.household) {
      const today = todayISO(new Date());
      const rows = model.household
        .map(({ person, item, row }) => {
          const days = Math.max(0, daysBetween(todayISO(new Date(row.updated_at)), today));
          const facts = [row.rating ? tn('count.stars', row.rating) : '', formatAgo(days)].filter(Boolean).join(' · ');
          return `<div class="act">${personDot(person)}<span>${tx(`card.act_${row.status}`, { name: person.name })} ${this._link(item, `h-${person.id}-`)} <span class="muted">· ${escapeHTML(facts)}</span></span></div>`;
        })
        .join('');
      parts.push(section(t('item.household'), rows || muted('card.no_activity')));
    }
    if (parts.length && lib.items.some((item) => item.ref)) parts.push(tmdbNotice(lib));
    return parts.join('');
  }

  /** The address of the page of an item, or ''. Home Keeper shows its tabs only to an admin. */
  private _href(item: Item): string {
    return this._lib && accessOf(this._lib).openTab ? escapeHTML(href(itemPath(item.id))) : '';
  }

  private _link(item: Item, key: string): string {
    const url = this._href(item);
    const title = escapeHTML(item.title);
    return url ? `<a href="${url}" data-k="${escapeHTML(key + item.id)}"><b>${title}</b></a>` : `<b>${title}</b>`;
  }

  private _row(item: Item, sub: string, action: string): string {
    return `<div class="item">${poster(item, 'thumb')}<div class="main">${this._link(item, 'l-')}<span class="muted small">${escapeHTML(sub)}</span></div>${action}</div>`;
  }

  private _wantHtml(idx: Index, want: Item[]): string {
    const posters = want
      .slice(0, MAX_WANT)
      .map((item) => {
        const url = this._href(item);
        const attrs = `class="${item.id === this._pick ? 'pick' : ''}" title="${escapeHTML(item.title)}"`;
        return url ? `<a href="${url}" ${attrs} aria-label="${escapeHTML(item.title)}" data-k="p-${escapeHTML(item.id)}">${poster(item)}</a>` : `<span ${attrs} role="img" aria-label="${escapeHTML(item.title)}">${poster(item)}</span>`;
      })
      .join('');
    const pick = want.find((item) => item.id === this._pick);
    const where = pick ? this._where(idx, pick) : '';
    const line = pick ? `<span class="small" role="status">${escapeHTML([t('card.pick', { title: pick.title }), where].filter(Boolean).join(' · '))}</span>` : '';
    const body = want.length ? `<div class="posters">${posters}</div>${button(t('card.random'), 'random', 'tonal', 'random')}${line}` : muted('card.no_want');
    return section(`${t('status.want')} · ${want.length}`, body);
  }

  private _goalHtml({ done, yearly_goal: goal }: Person, year: string): string {
    const around = 2 * Math.PI * 26;
    const part = goal ? Math.min(1, done / goal) * around : 0;
    const line = goal ? t('card.goal_of', { done, goal, year }) : t('card.goal_none', { done, year });
    return `<div class="goal"><svg class="ring" width="64" height="64" viewBox="0 0 64 64" aria-hidden="true"><circle class="bg" cx="32" cy="32" r="26"/><circle class="fg" cx="32" cy="32" r="26" stroke-dasharray="${part.toFixed(1)} ${around.toFixed(1)}"/><text x="32" y="38" text-anchor="middle">${done}</text></svg><div class="main"><b>${escapeHTML(line)}</b></div></div>`;
  }

  /** The shelf of the first copy that has one. */
  private _where(idx: Index, item: Item): string {
    return locationLabel(idx, item.copies.find((copy) => copy.shelf_id)?.shelf_id);
  }

  private _searchHtml(lib: Lib, idx: Index, pid: string): string {
    const input = `<label class="search"><input type="search" data-k="q" value="${escapeHTML(this._q)}" placeholder="${tx('card.search')}" aria-label="${tx('card.search')}" /></label>`;
    if (!this._q.trim()) return `<div class="sec">${input}</div>`;
    const rows = lib.items
      .filter((item) => matchesSearch(item, this._q, pid))
      .slice(0, MAX_HITS)
      .map((item) => {
        const status = rowOf(item, pid)?.status;
        const where = this._where(idx, item) || t(item.copies.length ? 'common.no_shelf' : 'item.not_owned');
        const action = status ? statusPill(status) : button(t('status.want'), 'want', 'tonal', `want-${item.id}`, dataId(item.id));
        return this._row(item, where, action);
      })
      .join('');
    return `<div class="sec">${input}${rows || muted('items.no_match')}</div>`;
  }

  // ── Events ─────────────────────────────────────────────────────────────────

  private async _onClick(ev: MouseEvent): Promise<void> {
    const el = (ev.target as HTMLElement).closest<HTMLElement>('[data-act]');
    if (!el) return;
    const { act, id } = el.dataset;
    if (act === 'random') {
      this._pick = pickRandom(cardModel(this._lib!, this._person()!).want, Math.random())?.id ?? null;
      this._render();
    } else if (act === 'want' || act === 'done') {
      try {
        // The backend sets the dates and the count of a finished item.
        await this._api!.call('set_status', { item_id: id, person_id: this._person(), status: act });
        await this._live.refresh();
      } catch (err) {
        await this._fail(err);
      }
    }
  }
}

/** The visual editor: a title, a person and the parts to show. */
export class HomeKeeperMediaCardEditor extends HTMLElement {
  private _config: CardConfig = { type: `custom:${CARD_TAG}` };
  private _hass?: HomeAssistant;

  setConfig(config: CardConfig): void {
    // The dashboard gives each change back. A render then would take the focus away.
    const same = this.childElementCount > 0 && JSON.stringify(config) === JSON.stringify(this._config);
    this._config = { ...config };
    if (!same) this._render();
  }

  set hass(hass: HomeAssistant) {
    const first = !this._hass;
    this._hass = hass;
    setLanguage(hass.locale?.language || hass.language || 'en');
    if (first) this._render();
  }

  private _render(): void {
    const people = Object.values(this._hass?.states ?? {})
      .filter((state) => state.entity_id.startsWith('person.') && state.attributes.id)
      .map((state): Option => [String(state.attributes.id), String(state.attributes.friendly_name ?? state.entity_id)])
      .sort((a, b) => a[1].localeCompare(b[1]));
    const on = sectionsOn(this._config);
    const labels: Record<Section, string> = {
      search: t('card.section_search'),
      started: t('status.started'),
      want: t('status.want'),
      goal: t('settings.yearly_goal'),
      household: t('item.household'),
    };
    const toggles = SECTIONS.map(
      (name) => `<label class="row"><input type="checkbox" data-key="${name}"${on[name] ? ' checked' : ''} />${escapeHTML(labels[name])}</label>`,
    ).join('');
    this.innerHTML = `<style>
      .hkm-ed { display: flex; flex-direction: column; gap: 12px; padding: 8px 0; font-family: var(--ha-font-family-body, Roboto, sans-serif); color: var(--primary-text-color, #212121); }
      .hkm-ed label.f { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--secondary-text-color, #616161); }
      .hkm-ed input[type=text], .hkm-ed select { height: 40px; padding: 0 10px; border: 1px solid var(--divider-color, #bdbdbd); border-radius: 8px; background: var(--card-background-color, #fff); color: var(--primary-text-color, #212121); font-size: 14px; }
      .hkm-ed .row { display: flex; gap: 8px; align-items: center; font-size: 14px; }
      .hkm-ed .hint { font-size: 12px; color: var(--secondary-text-color, #616161); }
    </style>
    <div class="hkm-ed">
      <label class="f">${tx('field.title')}<input type="text" data-key="title" value="${escapeHTML(this._config.title)}" /></label>
      <label class="f">${tx('field.person')}<select data-key="person">${options([['', t('editor.person_me')], ...people], this._config.person)}</select></label>
      <span class="hint">${tx('editor.person_hint')}</span>
      <span class="hint">${tx('editor.sections')}</span>
      ${toggles}
    </div>`;
    this.querySelectorAll<HTMLInputElement | HTMLSelectElement>('[data-key]').forEach((el) => {
      el.addEventListener('change', () => this._changed(el));
    });
  }

  private _changed(el: HTMLInputElement | HTMLSelectElement): void {
    const key = el.dataset.key as Section | 'title' | 'person';
    const isToggle = el instanceof HTMLInputElement && el.type === 'checkbox';
    const config: CardConfig = { ...this._config };
    // A default does not go into the config.
    if (isToggle ? el.checked : !el.value) delete config[key];
    else Object.assign(config, { [key]: isToggle ? false : el.value });
    this._config = config;
    this.dispatchEvent(new CustomEvent('config-changed', { detail: { config }, bubbles: true, composed: true }));
  }
}
