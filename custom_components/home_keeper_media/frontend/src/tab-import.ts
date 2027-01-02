// The dialog for an import: select a file, read the result of the test run, import.

import { formatNumber, t } from './i18n';
import { button, ICONS, tx, txn } from './markup';
import type { ViewCtx } from './tab-types';
import { escapeHTML } from './utils';

/** The sections of a document, in the order of the table. */
export const SECTIONS = ['rooms', 'bookcases', 'shelves', 'items', 'copies', 'loans', 'statuses', 'people'] as const;
const COLUMNS = ['created', 'updated', 'dropped'] as const;

/** The number of problems that the dialog shows. */
export const MAX_PROBLEMS = 100;

function table(ctx: ViewCtx): string {
  const { reply, done } = ctx.ui.import;
  if (!reply) return '';
  const rows = SECTIONS.filter((name) => reply.counts[name])
    .map((name) => `<tr><th scope="row">${tx(`import.section_${name}`)}</th>${COLUMNS.map((c) => `<td class="num">${formatNumber(reply.counts[name][c])}</td>`).join('')}</tr>`)
    .join('');
  const counts = rows
    ? `<div class="hkm-tablewrap"><table class="hkm-table"><thead><tr><td></td>${COLUMNS.map((c) => `<th scope="col" class="num">${tx(`import.${c}`)}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`
    : `<p class="hkm-muted">${tx('import.no_changes')}</p>`;
  const problems = reply.problems.length
    ? `<details class="hkm-details" data-k="import-problems"><summary>${txn('import.problems', reply.problems.length)}</summary><ul class="hkm-problems">${reply.problems.slice(0, MAX_PROBLEMS).map((p) => `<li><code>${escapeHTML(p.path)}</code> ${escapeHTML(p.message)}</li>`).join('')}</ul></details>`
    : '';
  return `<span class="hkm-eyebrow">${tx(done ? 'import.result' : 'import.preview')}</span>${counts}${problems}`;
}

/** True if the test run found records to add or to change. */
export function hasChanges(ctx: ViewCtx): boolean {
  return Object.values(ctx.ui.import.reply?.counts ?? {}).some((row) => row.created + row.updated > 0);
}

/** The import dialog. */
export function renderImport(ctx: ViewCtx): string {
  const s = ctx.ui.import;
  const pick = button(t(s.fileName ? 'import.change_file' : 'import.choose_file'), 'import-pick', s.fileName ? 'text' : 'tonal', 'import-pick');
  const ready = s.reply && !s.busy && hasChanges(ctx);
  const go = s.done
    ? button(t('action.close'), 'import-close', 'primary', 'import-done')
    : button(t('action.import'), 'import-run', 'primary', 'import-run', ready ? '' : 'disabled');
  return `<div class="hkm-scrim" data-act="import-scrim">
    <section class="hkm-dialog wide" role="dialog" aria-modal="true" aria-labelledby="hkm-import-title" data-scroll>
      <div class="hkm-dlg-head"><h2 id="hkm-import-title">${tx('import.title')}</h2><button type="button" class="hkm-iconbtn" data-act="import-close" data-k="import-x" aria-label="${tx('action.close')}">${ICONS.close}</button></div>
      <p class="hkm-muted small">${tx('import.hint')}</p>
      ${s.done ? '' : `<div class="hkm-file${s.fileName ? '' : ' empty'}"><span>${s.fileName ? escapeHTML(s.fileName) : tx('import.file_hint')}</span>${pick}</div>
      <input type="file" accept=".json,application/json" data-chg="import-file" data-k="import-file" aria-label="${tx('import.choose_file')}" hidden />`}
      ${s.busy ? `<div class="hkm-muted" role="status">${tx('import.working')}</div>` : ''}
      ${s.error ? `<div class="hkm-error" role="alert">${escapeHTML(s.error)}</div>` : ''}
      ${table(ctx)}
      <div class="hkm-dlg-actions">${s.done ? '' : button(t('action.cancel'), 'import-close', 'text', 'import-cancel')}${go}</div>
    </section>
  </div>`;
}
