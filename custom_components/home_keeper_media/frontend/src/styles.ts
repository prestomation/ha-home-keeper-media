// The styles of the tab. Every rule reads a `--hkm-*` token. Each token resolves
// to a Home Assistant theme variable, with the mock color as the fallback, so a
// dark theme works. Cover and spine colors are artwork and stay literal.

export const TOKENS = `
  --hkm-primary: var(--primary-color, #0277bd);
  --hkm-on-primary: var(--text-primary-color, #ffffff);
  --hkm-bg: var(--primary-background-color, #fafafa);
  --hkm-surface: var(--card-background-color, var(--ha-card-background, #ffffff));
  --hkm-text: var(--primary-text-color, #212121);
  --hkm-muted: var(--secondary-text-color, #616161);
  --hkm-divider: var(--divider-color, #e0e0e0);
  --hkm-outline: color-mix(in srgb, var(--hkm-text) 26%, transparent);
  --hkm-tonal: color-mix(in srgb, var(--hkm-primary) 13%, var(--hkm-surface));
  --hkm-tonal-ink: color-mix(in srgb, var(--hkm-primary) 72%, var(--hkm-text));
  --hkm-chip: color-mix(in srgb, var(--hkm-text) 7%, var(--hkm-surface));
  --hkm-warn: var(--warning-color, #ef8f00);
  --hkm-warn-soft: color-mix(in srgb, var(--hkm-warn) 15%, var(--hkm-surface));
  --hkm-warn-ink: color-mix(in srgb, var(--hkm-warn) 58%, var(--hkm-text));
  --hkm-error: var(--error-color, #d32f2f);
  --hkm-error-soft: color-mix(in srgb, var(--hkm-error) 13%, var(--hkm-surface));
  --hkm-error-ink: color-mix(in srgb, var(--hkm-error) 75%, var(--hkm-text));
  --hkm-ok: var(--success-color, #2e7d32);
  --hkm-ok-soft: color-mix(in srgb, var(--hkm-ok) 14%, var(--hkm-surface));
  --hkm-ok-ink: color-mix(in srgb, var(--hkm-ok) 75%, var(--hkm-text));
  --hkm-ring-read: #43a047;
  --hkm-ring-reading: #fb8c00;
  --hkm-star: #f9a825;
  --hkm-wood: color-mix(in srgb, #8d6e63 70%, var(--hkm-surface));
  --hkm-dim: rgba(0, 0, 0, 0.45);
  --hkm-shadow: rgba(0, 0, 0, 0.3);
  --hkm-radius: 12px;
  --hkm-font: var(--ha-font-family-body, Roboto, 'Noto Sans', sans-serif);
`;

export const STYLES = `
:host { display: block; ${TOKENS} color: var(--hkm-text); font-family: var(--hkm-font); font-size: 14px; }
* { box-sizing: border-box; }
.hkm-root { padding: 12px 0 32px; display: flex; flex-direction: column; gap: 16px; max-width: 1240px; margin: 0 auto; }
a { color: var(--hkm-primary); }
h1 { font-size: 26px; font-weight: 500; margin: 0; line-height: 1.2; }
h2 { font-size: 17px; font-weight: 500; margin: 0; }
p { margin: 0; }
.hkm-muted { color: var(--hkm-muted); }
.small { font-size: 12px; }
.block { display: block; }
.hkm-spacer { flex: 1 1 8px; }
.hkm-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
.hkm-eyebrow { font-size: 12px; font-weight: 500; letter-spacing: .6px; text-transform: uppercase; color: var(--hkm-muted); }
.hkm-loading, .hkm-empty { color: var(--hkm-muted); padding: 32px 0; text-align: center; }
.hkm-error { color: var(--hkm-error-ink); background: var(--hkm-error-soft); border-radius: 8px; padding: 8px 12px; }
.hkm-foot { color: var(--hkm-muted); font-size: 12px; text-align: right; }

/* Buttons */
button { font: inherit; color: inherit; }
.hkm-btn { height: 40px; padding: 0 20px; border: none; border-radius: 20px; font: 500 14px var(--hkm-font); display: inline-flex; align-items: center; justify-content: center; gap: 8px; cursor: pointer; white-space: nowrap; }
.hkm-btn.primary { background: var(--hkm-primary); color: var(--hkm-on-primary); }
.hkm-btn.tonal { background: var(--hkm-tonal); color: var(--hkm-tonal-ink); }
.hkm-btn.text { background: none; color: var(--hkm-tonal-ink); padding: 0 12px; }
.hkm-btn.outline { background: var(--hkm-surface); color: var(--hkm-tonal-ink); border: 1px solid var(--hkm-outline); }
.hkm-btn.danger { background: none; color: var(--hkm-error-ink); border: 1px solid color-mix(in srgb, var(--hkm-error) 40%, transparent); }
.hkm-btn.danger-primary { background: var(--hkm-error); color: #fff; }
.hkm-btn[disabled] { opacity: .5; cursor: default; }
.hkm-btn:focus-visible, .hkm-navchip:focus-visible, .hkm-seg:focus-visible, .hkm-tile:focus-visible, .hkm-row:focus-visible, .hkm-choice:focus-visible { outline: 2px solid var(--hkm-primary); outline-offset: 2px; }
.hkm-link { background: none; border: none; padding: 4px 6px; color: var(--hkm-primary); cursor: pointer; font-size: 13px; }
.hkm-link.danger { color: var(--hkm-error-ink); }
.hkm-link.plain { padding: 0; color: var(--hkm-text); font-size: inherit; text-align: left; }
.hkm-iconbtn { width: 40px; height: 40px; border: none; border-radius: 20px; background: none; display: inline-flex; align-items: center; justify-content: center; cursor: pointer; color: var(--hkm-muted); }
.hkm-back { align-self: flex-start; display: inline-flex; align-items: center; gap: 4px; background: none; border: none; color: var(--hkm-primary); cursor: pointer; font-weight: 500; padding: 4px 0; }

/* Navigation */
.hkm-navrow { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.hkm-nav { display: flex; flex-wrap: wrap; gap: 8px; }
.hkm-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.hkm-navchip { height: 36px; display: inline-flex; align-items: center; gap: 6px; padding: 0 16px; border-radius: 18px; background: var(--hkm-surface); border: 1px solid var(--hkm-outline); color: var(--hkm-text); font-weight: 500; cursor: pointer; white-space: nowrap; }
.hkm-navchip.on { background: var(--hkm-primary); border-color: var(--hkm-primary); color: var(--hkm-on-primary); }
.hkm-badge { background: var(--hkm-chip); color: var(--hkm-text); border-radius: 10px; padding: 1px 8px; font-size: 12px; font-weight: 500; }
.hkm-badge.warn { background: var(--hkm-warn-soft); color: var(--hkm-warn-ink); }

/* Filters */
.hkm-filterbar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
.hkm-segs { display: inline-flex; flex-wrap: wrap; border: 1px solid var(--hkm-outline); border-radius: 18px; overflow: hidden; background: var(--hkm-surface); }
.hkm-seg { height: 34px; padding: 0 14px; border: none; border-left: 1px solid var(--hkm-divider); background: none; font: 500 13px var(--hkm-font); color: var(--hkm-text); cursor: pointer; display: inline-flex; align-items: center; gap: 6px; }
.hkm-seg:first-child { border-left: none; }
.hkm-seg.on { background: var(--hkm-tonal); color: var(--hkm-tonal-ink); }
.hkm-seg-n { color: var(--hkm-muted); font-weight: 400; }
.hkm-seg.on .hkm-seg-n { color: inherit; opacity: .8; }
.hkm-search { flex: 1 1 260px; display: flex; align-items: center; gap: 8px; height: 36px; padding: 0 12px; border: 1px solid var(--hkm-outline); border-radius: 8px; background: var(--hkm-surface); color: var(--hkm-muted); }
.hkm-search input { border: none; outline: none; flex: 1; min-width: 0; font: 14px var(--hkm-font); background: transparent; color: var(--hkm-text); }
.hkm-menus { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.hkm-menu { position: relative; height: 32px; display: inline-flex; align-items: center; gap: 6px; padding: 0 10px 0 12px; border: 1px solid var(--hkm-outline); border-radius: 8px; background: var(--hkm-surface); }
.hkm-menu-label { font: 500 12px var(--hkm-font); letter-spacing: .4px; text-transform: uppercase; color: var(--hkm-muted); }
.hkm-menu select { border: none; background: transparent; font: 700 12px var(--hkm-font); color: var(--hkm-text); max-width: 180px; cursor: pointer; outline: none; }
.hkm-menu select option { color: #212121; }
.hkm-toggle { display: inline-flex; border: 1px solid var(--hkm-outline); border-radius: 8px; overflow: hidden; }
.hkm-toggle button { width: 40px; height: 32px; border: none; border-left: 1px solid var(--hkm-divider); background: var(--hkm-surface); display: flex; align-items: center; justify-content: center; color: var(--hkm-muted); cursor: pointer; }
.hkm-toggle button:first-child { border-left: none; }
.hkm-toggle button.on { background: var(--hkm-tonal); color: var(--hkm-tonal-ink); }
.hkm-summary { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-height: 22px; }

/* Covers */
.hkm-cover { position: relative; display: flex; flex-direction: column; justify-content: space-between; aspect-ratio: 2 / 3; border-radius: 4px 8px 8px 4px; background: var(--c); color: var(--ink); box-shadow: 0 1px 2px rgba(0,0,0,.25), inset 6px 0 0 rgba(0,0,0,.12); padding: 14px 12px 12px 18px; overflow: hidden; }
.hkm-cover.has-img { padding: 0; background: var(--hkm-chip); }
.hkm-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }
.hkm-cover-title { font-family: Fraunces, Georgia, 'Times New Roman', serif; font-weight: 700; font-size: 17px; line-height: 1.15; overflow-wrap: anywhere; display: -webkit-box; -webkit-line-clamp: 5; -webkit-box-orient: vertical; overflow: hidden; }
.hkm-cover-author { font-size: 11px; letter-spacing: .8px; text-transform: uppercase; opacity: .85; }
.hkm-cover-badge { position: absolute; bottom: 8px; right: 8px; background: rgba(255,255,255,.92); color: #01579b; font-size: 10px; font-weight: 500; padding: 2px 6px; border-radius: 8px; }
.hkm-cover-thumb { width: 40px; flex: 0 0 40px; padding: 4px 3px 3px 7px; border-radius: 2px 4px 4px 2px; box-shadow: 0 1px 2px rgba(0,0,0,.25), inset 3px 0 0 rgba(0,0,0,.12); }
.hkm-cover-thumb .hkm-cover-title { font-size: 6px; -webkit-line-clamp: 6; overflow-wrap: normal; word-break: normal; }
.hkm-cover-thumb.blank { background: var(--hkm-chip); box-shadow: none; }
.hkm-cover-large { width: 100%; max-width: 240px; padding: 22px 18px 18px 28px; }
.hkm-cover-large .hkm-cover-title { font-size: 26px; }
.hkm-cover-large .hkm-cover-author { font-size: 13px; }

/* Grid and rows */
.hkm-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 20px 16px; }
.hkm-tile { display: flex; flex-direction: column; gap: 6px; color: var(--hkm-text); text-decoration: none; border-radius: 8px; min-width: 0; }
.hkm-tile-title { font-weight: 500; font-size: 14px; line-height: 1.25; }
.hkm-tile-author { font-size: 12px; color: var(--hkm-muted); }
.hkm-tile-meta { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.hkm-tile-meta:empty { display: none; }
.hkm-tile-readers { display: flex; align-items: center; gap: 8px; min-height: 24px; padding-left: 2px; }
.hkm-loc { font-size: 11px; color: var(--hkm-text); border: 1px solid var(--hkm-divider); border-radius: 10px; padding: 1px 8px; background: var(--hkm-surface); }
.hkm-dot { width: 20px; height: 20px; flex: 0 0 20px; border-radius: 10px; background: var(--p, #00695c); color: #fff; font-size: 10px; font-weight: 700; display: inline-flex; align-items: center; justify-content: center; }
.hkm-dot.ring-read { box-shadow: 0 0 0 2px var(--hkm-surface), 0 0 0 4px var(--hkm-ring-read); }
.hkm-dot.ring-reading { box-shadow: 0 0 0 2px var(--hkm-surface), 0 0 0 4px var(--hkm-ring-reading); }
.hkm-ring { width: 16px; height: 16px; flex: 0 0 16px; border-radius: 8px; border: 3px solid var(--hkm-ring-read); }
.hkm-ring.ring-reading { border-color: var(--hkm-ring-reading); }
.hkm-pill { align-self: flex-start; font-size: 11px; background: var(--hkm-chip); color: var(--hkm-text); border-radius: 10px; padding: 2px 8px; white-space: nowrap; }
.hkm-tile .hkm-pill { white-space: normal; max-width: 100%; }
.hkm-pill.loan, .hkm-pill.soon, .hkm-pill.warn, .hkm-pill.st-reading { background: var(--hkm-warn-soft); color: var(--hkm-warn-ink); }
.hkm-pill.late { background: var(--hkm-error-soft); color: var(--hkm-error-ink); }
.hkm-pill.ok, .hkm-pill.st-read { background: var(--hkm-ok-soft); color: var(--hkm-ok-ink); }
.hkm-pill.st-want { background: var(--hkm-tonal); color: var(--hkm-tonal-ink); }
.hkm-rows, .hkm-list { display: flex; flex-direction: column; }
.hkm-row, .hkm-listrow { display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-bottom: 1px solid var(--hkm-divider); color: var(--hkm-text); text-decoration: none; background: var(--hkm-surface); }
.hkm-rows { border: 1px solid var(--hkm-divider); border-radius: var(--hkm-radius); overflow: hidden; }
.hkm-row:last-child, .hkm-listrow:last-child { border-bottom: none; }
.hkm-row-main { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.hkm-row-title { font-weight: 500; }
.hkm-row-sub { font-size: 13px; color: var(--hkm-muted); }
.hkm-row-loc { font-size: 12px; color: var(--hkm-muted); }
.hkm-row-hint { font-size: 12px; color: var(--hkm-warn-ink); }
.hkm-olrow { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 10px 12px; border-bottom: 1px solid var(--hkm-divider); background: var(--hkm-surface); }
.hkm-olrow:last-child { border-bottom: none; }
.hkm-olrow-book { flex: 1 1 260px; min-width: 0; display: flex; align-items: center; gap: 12px; color: var(--hkm-text); text-decoration: none; }
.hkm-olrow-book:focus-visible { outline: 2px solid var(--hkm-primary); outline-offset: 2px; }
.hkm-olrow-acts { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.hkm-row-dots { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
.hkm-more { display: flex; justify-content: center; }
.hkm-legend { display: flex; gap: 16px; align-items: center; color: var(--hkm-muted); font-size: 12px; flex-wrap: wrap; border-top: 1px solid var(--hkm-divider); padding-top: 12px; }
.hkm-legend > span { display: inline-flex; align-items: center; gap: 6px; }

/* Cards and boxes */
.hkm-card { background: var(--hkm-surface); border: 1px solid var(--hkm-divider); border-radius: var(--hkm-radius); padding: 16px; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.hkm-card > .hkm-btn, .hkm-copy .hkm-box-actions { align-self: flex-start; }
.hkm-banner .hkm-btn.tonal { background: var(--hkm-surface); }
.hkm-card-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.hkm-head-actions { display: inline-flex; align-items: center; gap: 12px; flex-wrap: nowrap; }
.hkm-banner { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 10px 14px; border-radius: 10px; background: var(--hkm-tonal); color: var(--hkm-tonal-ink); }
.hkm-banner.warn { background: var(--hkm-warn-soft); color: var(--hkm-warn-ink); }
.hkm-banner.ol { background: var(--hkm-surface); color: var(--hkm-text); border: 1px solid var(--hkm-divider); border-left: 4px solid var(--hkm-warn); }
.hkm-banner-text { flex: 1 1 220px; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.hkm-banner-text span { color: var(--hkm-muted); font-size: 13px; }
.hkm-banner-acts { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.hkm-note { border-radius: 8px; padding: 10px 12px; font-size: 13px; }
.hkm-note.ok { background: var(--hkm-ok-soft); color: var(--hkm-ok-ink); }
.hkm-note.warn { background: var(--hkm-warn-soft); color: var(--hkm-warn-ink); }
.hkm-sendrow { display: flex; align-items: center; gap: 10px; }
.hkm-sendrow[hidden] { display: none; }
.hkm-ol-form { display: flex; flex-direction: column; align-items: flex-start; gap: 12px; }
.hkm-ol-form .hkm-fields { align-self: stretch; }
.hkm-spin { width: 18px; height: 18px; border-radius: 50%; border: 2px solid var(--hkm-tonal); border-top-color: var(--hkm-primary); animation: hkm-spin 1s linear infinite; flex: 0 0 auto; }
@keyframes hkm-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .hkm-spin { animation: none; } }
.hkm-sendlist { display: flex; flex-direction: column; border: 1px solid var(--hkm-divider); border-radius: 10px; }
.hkm-sendlist > * { padding: 8px 12px; border-top: 1px solid var(--hkm-divider); }
.hkm-sendlist > *:first-child { border-top: none; }
.hkm-sendlist .hkm-check span { display: flex; flex-direction: column; gap: 1px; min-width: 0; overflow-wrap: anywhere; }
.hkm-sendlist .hkm-check small { color: var(--hkm-muted); font-size: 12px; }
.hkm-banner.info { background: var(--hkm-surface); color: var(--hkm-text); border: 1px solid var(--hkm-divider); }
.hkm-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.hkm-chip { font-size: 12px; background: var(--hkm-chip); border-radius: 12px; padding: 3px 10px; }
.hkm-kv { display: flex; justify-content: space-between; gap: 12px; padding: 4px 0; border-bottom: 1px dashed var(--hkm-divider); }
.hkm-kv > span:first-child { color: var(--hkm-muted); }
.hkm-two { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: 16px; align-items: start; }

/* Detail */
.hkm-detail { display: grid; grid-template-columns: 240px minmax(0, 1fr); gap: 24px; align-items: start; }
.hkm-detail-cover { display: flex; flex-direction: column; gap: 8px; }
.hkm-cover-actions { display: flex; flex-wrap: wrap; gap: 4px; }
.hkm-detail-info { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.hkm-subtitle { font-size: 16px; color: var(--hkm-muted); }
.hkm-byline { font-size: 15px; }
.hkm-desc { color: var(--hkm-muted); line-height: 1.5; max-width: 70ch; }
.hkm-boxes { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 12px; }
.hkm-box { border: 1px solid var(--hkm-divider); border-radius: 10px; padding: 12px; display: flex; flex-direction: column; gap: 4px; background: var(--hkm-surface); }
.hkm-box.late { border-color: var(--hkm-error); }
.hkm-box-main { font-weight: 500; }
.hkm-box-sub { font-size: 13px; color: var(--hkm-muted); }
.hkm-box-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.hkm-box-actions .hkm-btn { height: 32px; padding: 0 14px; font-size: 13px; }
.hkm-task { display: inline-flex; align-items: center; gap: 4px; font-size: 13px; }
.hkm-reading { display: flex; flex-wrap: wrap; gap: 12px 20px; align-items: center; }
.hkm-stars { display: inline-flex; }
.hkm-star { width: 32px; height: 32px; border: none; background: none; padding: 4px; cursor: pointer; }
.hkm-star svg { fill: none; stroke: var(--hkm-muted); stroke-width: 1.5; }
.hkm-star.on svg { fill: var(--hkm-star); stroke: var(--hkm-star); }
.hkm-fields { display: flex; flex-wrap: wrap; gap: 12px; }
.hkm-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--hkm-muted); flex: 1 1 180px; min-width: 0; }
.hkm-field.small { flex: 0 1 140px; }
.hkm-field.wide { flex: 1 1 100%; }
.hkm-field input, .hkm-field select, .hkm-field textarea, .hkm-input, .hkm-notes-form textarea, .hkm-isbn input { height: 40px; padding: 0 10px; border: 1px solid var(--hkm-outline); border-radius: 8px; background: var(--hkm-surface); color: var(--hkm-text); font: 14px var(--hkm-font); width: 100%; min-width: 0; }
.hkm-field textarea, .hkm-notes-form textarea { height: auto; padding: 8px 10px; resize: vertical; }
.hkm-input.narrow { width: 90px; }
.hkm-inline { display: inline-flex; align-items: center; gap: 6px; color: var(--hkm-muted); }
.hkm-inline select { border: 1px solid var(--hkm-outline); border-radius: 8px; height: 32px; background: var(--hkm-surface); color: var(--hkm-text); padding: 0 6px; }
.hkm-check { display: flex; align-items: flex-start; gap: 8px; cursor: pointer; line-height: 1.35; }
.hkm-check input { width: 18px; height: 18px; margin: 1px 0 0; accent-color: var(--hkm-primary); flex: 0 0 auto; }
.hkm-check.big { font-size: 15px; padding: 8px 0; }
.hkm-household { display: flex; flex-direction: column; gap: 8px; }
.hkm-hh { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.hkm-hh-name { min-width: 60px; font-weight: 500; }
.hkm-bar { width: 120px; height: 6px; border-radius: 3px; background: var(--hkm-chip); overflow: hidden; display: inline-block; }
.hkm-bar > span { display: block; height: 100%; background: var(--hkm-warn); }
.hkm-subtabs { display: flex; flex-wrap: wrap; gap: 4px; border-bottom: 1px solid var(--hkm-divider); }
.hkm-subtab { height: 40px; padding: 0 14px; border: none; border-bottom: 2px solid transparent; background: none; font-weight: 500; color: var(--hkm-muted); cursor: pointer; display: inline-flex; align-items: center; gap: 6px; }
.hkm-subtab.on { color: var(--hkm-primary); border-bottom-color: var(--hkm-primary); }
.hkm-md-plain { white-space: pre-wrap; line-height: 1.5; }
.hkm-notes-form { display: flex; flex-direction: column; gap: 8px; }
.hkm-copy { display: flex; flex-direction: column; gap: 2px; padding-bottom: 8px; }
.hkm-detail-actions { display: flex; flex-wrap: wrap; gap: 8px; }

/* Rooms and shelves */
.hkm-places { display: grid; grid-template-columns: 220px minmax(0, 1fr); gap: 20px; align-items: start; }
.hkm-rooms { display: flex; flex-direction: column; gap: 4px; position: sticky; top: 8px; }
.hkm-roombtn { display: flex; justify-content: space-between; align-items: center; height: 40px; padding: 0 12px; border: none; border-radius: 8px; background: none; cursor: pointer; text-align: left; color: var(--hkm-text); font-weight: 500; }
.hkm-roombtn.on { background: var(--hkm-tonal); color: var(--hkm-tonal-ink); }
.hkm-room { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.hkm-case { background: var(--hkm-surface); border: 1px solid var(--hkm-divider); border-radius: var(--hkm-radius); padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.hkm-case-body { display: flex; flex-direction: column; gap: 14px; }
.hkm-shelf { display: flex; flex-direction: column; }
.hkm-shelf-books { display: flex; align-items: flex-end; gap: 2px; min-height: 84px; padding: 0 8px; overflow: hidden; }
.hkm-spine { display: block; flex: 0 0 auto; border-radius: 2px 2px 0 0; box-shadow: inset -2px 0 0 rgba(0,0,0,.18), inset 0 6px 0 rgba(255,255,255,.08); }
.hkm-spine:hover { transform: translateY(-3px); }
.hkm-board { height: 8px; border-radius: 2px; background: var(--hkm-wood); }
.hkm-shelf-label { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; padding-top: 6px; }
.hkm-shelf-name { font-weight: 500; }
.hkm-others { display: flex; flex-wrap: wrap; gap: 4px 16px; }

/* Scan */
.hkm-scan { display: flex; flex-direction: column; gap: 0; max-width: 560px; width: 100%; margin: 0 auto; background: var(--hkm-surface); border: 1px solid var(--hkm-divider); border-radius: var(--hkm-radius); overflow: hidden; }
.hkm-scan-head { height: 56px; display: flex; align-items: center; gap: 8px; padding: 0 8px; border-bottom: 1px solid var(--hkm-divider); font-size: 18px; font-weight: 500; }
.hkm-scan-body { padding: 16px; display: flex; flex-direction: column; gap: 20px; }
.hkm-step { display: flex; flex-direction: column; gap: 8px; }
.hkm-sub { font-size: 13px; color: var(--hkm-muted); margin-top: 4px; }
.hkm-choices { display: flex; flex-wrap: wrap; gap: 8px; }
.hkm-choice { min-height: 44px; min-width: 44px; padding: 0 16px; border-radius: 10px; border: 1px solid var(--hkm-outline); background: var(--hkm-surface); cursor: pointer; font-weight: 500; color: var(--hkm-text); }
.hkm-choice.on { background: var(--hkm-primary); border-color: var(--hkm-primary); color: var(--hkm-on-primary); }
.hkm-radio { display: flex; gap: 12px; align-items: flex-start; padding: 12px; border: 1px solid var(--hkm-divider); border-radius: 10px; cursor: pointer; }
.hkm-radio.on { border-color: var(--hkm-primary); background: var(--hkm-tonal); }
.hkm-radio input { margin-top: 3px; accent-color: var(--hkm-primary); }
.hkm-radio > span { display: flex; flex-direction: column; gap: 2px; }
.hkm-scan-foot { padding: 12px 16px 16px; display: flex; gap: 8px; justify-content: flex-end; border-top: 1px solid var(--hkm-divider); flex-wrap: wrap; }
.hkm-scan-foot .hkm-btn { flex: 1 1 160px; }
.hkm-cam { position: relative; background: #111; aspect-ratio: 4 / 3; max-height: 52vh; width: 100%; overflow: hidden; }
.hkm-cam-video, .hkm-cam-video video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.hkm-frame { position: absolute; left: 12%; right: 12%; top: 30%; bottom: 30%; border: 3px solid rgba(255,255,255,.92); border-radius: 12px; box-shadow: 0 0 0 999px rgba(0,0,0,.35); }
.hkm-cam-paused { position: absolute; top: 12px; left: 12px; z-index: 1; padding: 4px 10px; border-radius: 999px; background: rgba(0,0,0,.75); color: #fff; font-size: 12px; font-weight: 600; }
.hkm-cam-hint { position: absolute; left: 0; right: 0; bottom: 12px; text-align: center; color: #fff; font-weight: 500; text-shadow: 0 1px 2px #000; }
.hkm-iconbtn.torch { position: absolute; top: 10px; right: 10px; background: rgba(0,0,0,.45); color: #fff; }
.hkm-iconbtn.torch.on { background: #fff; color: #111; }
.hkm-cam-restart { position: absolute; inset: 0; z-index: 2; display: flex; align-items: center; justify-content: center; padding: 24px; border: 0; background: rgba(0,0,0,.8); color: #fff; font: inherit; font-weight: 500; font-size: 1.05rem; text-align: center; cursor: pointer; }
.hkm-cam-debug { margin: 0; padding: 8px 12px; background: var(--hkm-chip); color: var(--hkm-text); font-family: monospace; font-size: 11px; line-height: 1.4; white-space: pre-wrap; word-break: break-all; }
.hkm-cam-msg { margin: 16px; padding: 12px 14px; border-radius: 10px; background: var(--hkm-warn-soft); color: var(--hkm-warn-ink); }
.hkm-tray { display: flex; flex-direction: column; gap: 8px; padding: 12px 16px 16px; }
.hkm-tray-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; font-weight: 500; }
.hkm-isbn { display: flex; gap: 8px; }
.hkm-results { display: flex; flex-direction: column; gap: 8px; }
.hkm-result { display: flex; align-items: center; gap: 10px; flex-wrap: nowrap; padding: 8px; border: 1px solid var(--hkm-divider); border-radius: 10px; }
.hkm-result.dup { border-color: var(--hkm-warn); flex-wrap: wrap; }
.hkm-result.warn { border-style: dashed; }
.hkm-result.late { border-color: var(--hkm-error); }
.hkm-dup { display: flex; flex-wrap: wrap; gap: 6px; width: 100%; padding-left: 50px; }
.hkm-dup .hkm-btn { height: 34px; padding: 0 12px; font-size: 13px; }
.hkm-tray-foot { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; padding-top: 8px; }
.hkm-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.hkm-stat { display: flex; flex-direction: column; align-items: center; padding: 12px 4px; border-radius: 10px; background: var(--hkm-tonal); color: var(--hkm-tonal-ink); }
.hkm-stat b { font-size: 26px; }

/* Loans and wishlist */
.hkm-listrow { position: relative; padding-left: 16px; flex-wrap: wrap; }
.hkm-edge { position: absolute; left: 0; top: 8px; bottom: 8px; width: 4px; border-radius: 2px; background: var(--hkm-divider); }
.hkm-listrow.late .hkm-edge { background: var(--hkm-error); }
.hkm-listrow.soon .hkm-edge { background: var(--hkm-warn); }
.hkm-listrow .hkm-pill, .hkm-result .hkm-pill { align-self: center; }
.hkm-who { display: inline-flex; align-items: center; gap: 6px; }
.hkm-todos { display: flex; flex-direction: column; gap: 6px; }
.hkm-todo { display: inline-flex; align-items: center; gap: 8px; }

/* Tables */
.hkm-tablewrap { overflow-x: auto; }
.hkm-table { width: 100%; border-collapse: collapse; }
.hkm-table th, .hkm-table td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--hkm-divider); vertical-align: middle; }
.hkm-table th { font-size: 12px; font-weight: 500; color: var(--hkm-muted); }
.hkm-table tbody th { color: var(--hkm-text); font-size: 14px; }
.hkm-table .num { text-align: right; }
.hkm-table.small td { font-size: 12px; }
.hkm-details summary { cursor: pointer; color: var(--hkm-primary); }

/* Dialogs */
.hkm-scrim { position: fixed; inset: 0; z-index: 10; background: var(--hkm-dim); display: flex; align-items: center; justify-content: center; padding: 16px; }
.hkm-dialog { width: min(560px, 100%); max-height: calc(100vh - 32px); overflow-y: auto; background: var(--hkm-surface); color: var(--hkm-text); border-radius: 16px; padding: 20px 24px; display: flex; flex-direction: column; gap: 14px; box-shadow: 0 12px 40px var(--hkm-shadow); }
.hkm-dialog.wide { width: min(760px, 100%); }
.hkm-dlg-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.hkm-dlg-body { display: flex; flex-direction: column; gap: 12px; }
.hkm-dlg-actions { display: flex; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }
.hkm-confirm-scrim { position: fixed; inset: 0; z-index: 20; background: var(--hkm-dim); display: flex; align-items: center; justify-content: center; padding: 16px; }
.hkm-confirm { width: min(400px, 100%); max-height: calc(100vh - 32px); overflow-y: auto; background: var(--hkm-surface); color: var(--hkm-text); border-radius: 24px; padding: 24px; box-shadow: 0 12px 40px var(--hkm-shadow); }
.hkm-confirm h2 { margin: 0 0 16px; font-size: 20px; font-weight: 500; overflow-wrap: anywhere; }
.hkm-confirm p { margin: 0 0 24px; color: var(--hkm-muted); white-space: pre-line; overflow-wrap: anywhere; }
.hkm-confirm-actions { display: flex; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }
.hkm-dialog.sheet { width: min(480px, 100%); }
.hkm-dialog.sheet .hkm-dlg-actions { justify-content: space-between; }
.hkm-miss-head { display: flex; gap: 12px; align-items: flex-start; }
.hkm-miss-head .hkm-row-main { gap: 2px; }
.hkm-cover-thumb.miss { height: 58px; background: var(--hkm-warn-soft); border: 2px dashed var(--hkm-warn); box-shadow: none; }
.hkm-dialog.sheet .hkm-field input[name="title"] { height: 48px; font-size: 16px; }
.hkm-miss-more > summary { min-height: 44px; display: flex; align-items: center; gap: 6px; cursor: pointer; color: var(--hkm-primary); font-weight: 500; list-style: none; }
.hkm-miss-more > summary::-webkit-details-marker { display: none; }
.hkm-miss-more > summary::before { content: ''; width: 7px; height: 7px; border: solid currentColor; border-width: 0 2px 2px 0; transform: rotate(-45deg); transition: transform .15s; }
.hkm-miss-more[open] > summary::before { transform: rotate(45deg); }
.hkm-miss-more > .hkm-fields { padding-top: 4px; }
.hkm-miss-cover { flex: 1 1 100%; cursor: pointer; }
.hkm-miss-cover:focus-within { outline: 2px solid var(--hkm-primary); outline-offset: 2px; }
.hkm-file { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 10px 14px; border: 1px solid var(--hkm-divider); border-radius: 10px; flex-wrap: wrap; }
.hkm-file.empty { border-style: dashed; }
.hkm-pills { display: inline-flex; flex-wrap: wrap; gap: 4px; justify-content: flex-end; }
.hkm-inline-form { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 8px 12px; }
.hkm-checklist { display: flex; flex-direction: column; gap: 6px; max-height: 260px; overflow-y: auto; }

/* Phone layout */
@media (max-width: 700px) {
  .hkm-root { padding: 8px 0 24px; gap: 12px; }
  .hkm-navrow { flex-direction: column; flex-wrap: nowrap; align-items: stretch; }
  .hkm-navrow > .hkm-spacer { display: none; }
  .hkm-actions:empty { display: none; }
  .hkm-nav { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }
  .hkm-actions { justify-content: flex-start; }
  .hkm-actions .hkm-btn { flex: 1 1 auto; }
  .hkm-segs { flex-wrap: nowrap; overflow-x: auto; max-width: 100%; }
  .hkm-seg { flex: 0 0 auto; }
  .hkm-search { flex-basis: 100%; height: 44px; }
  .hkm-menus { flex-wrap: nowrap; overflow-x: auto; padding-bottom: 4px; }
  .hkm-menu { flex: 0 0 auto; }
  .hkm-grid { grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: 16px 10px; }
  .hkm-cover { padding: 10px 8px 8px 12px; }
  .hkm-cover-title { font-size: 13px; }
  .hkm-cover-author { font-size: 9px; }
  .hkm-row .hkm-row-dots { display: none; }
  .hkm-detail { grid-template-columns: 1fr; }
  .hkm-reading .hkm-segs { display: grid; grid-template-columns: 1fr 1fr; border-radius: 12px; width: 100%; }
  .hkm-reading .hkm-seg { border-left: none; border-top: 1px solid var(--hkm-divider); justify-content: center; }
  .hkm-reading .hkm-seg:nth-child(-n+2) { border-top: none; }
  .hkm-reading .hkm-seg:nth-child(even) { border-left: 1px solid var(--hkm-divider); }
  .hkm-cover-large .hkm-cover-badge { display: none; }
  .hkm-detail-cover { flex-direction: row; align-items: flex-end; }
  .hkm-cover-large { max-width: 120px; padding: 12px 10px 10px 16px; }
  .hkm-cover-large .hkm-cover-title { font-size: 15px; }
  .hkm-cover-actions { flex-direction: column; align-items: flex-start; }
  h1 { font-size: 22px; }
  .hkm-two { grid-template-columns: 1fr; }
  .hkm-places { grid-template-columns: 1fr; }
  .hkm-rooms { position: static; flex-direction: row; flex-wrap: nowrap; overflow-x: auto; align-items: center; }
  .hkm-rooms .hkm-eyebrow, .hkm-rooms > .hkm-muted { display: none; }
  .hkm-roombtn { flex: 0 0 auto; gap: 8px; border: 1px solid var(--hkm-outline); }
  .hkm-scan { max-width: none; }
  .hkm-cam { aspect-ratio: 3 / 4; }
  .hkm-scrim { align-items: flex-end; padding: 0; }
  .hkm-dialog, .hkm-dialog.wide, .hkm-dialog.sheet { width: 100%; border-radius: 16px 16px 0 0; max-height: 92vh; padding: 16px; }
  .hkm-dialog.sheet .hkm-dlg-actions { flex-direction: column-reverse; align-items: stretch; }
  .hkm-dialog.sheet .hkm-dlg-actions .hkm-btn { height: 48px; }
  .hkm-confirm-actions { flex-direction: column-reverse; align-items: stretch; }
  .hkm-confirm-actions .hkm-btn { height: 48px; }
  .hkm-listrow .hkm-btn { height: 36px; }
  .hkm-table th, .hkm-table td { padding: 6px; }
}
`;
