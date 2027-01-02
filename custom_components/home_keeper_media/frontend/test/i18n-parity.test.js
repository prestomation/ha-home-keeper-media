import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { DEFAULT_LOCALE, LOCALES } from '../src/locales/index.ts';

// Translation gates: key parity, placeholder parity, untranslated leaks, plural
// completeness and key usage. Key usage reads `src/*.ts` off disk, so this file is
// a `*-parity` test that the mutation run skips (see vitest.stryker.config.mjs).

const EN = LOCALES[DEFAULT_LOCALE];
const OTHER = Object.keys(LOCALES).filter((l) => l !== DEFAULT_LOCALE);
const PLURAL = /^(.*)\.(zero|one|two|few|many|other)$/;

// Names of disc formats. They are the same in each language.
const IDENTICAL = new Set(['format.4k_bluray', 'format.bluray', 'format.dvd']);

// Words that are the same as in English in 1 language. Each one was read by itself.
const COGNATES = {
  ca: ['field.format', 'filter.format', 'format.digital'],
  cs: ['action.export'],
  da: ['common.version', 'field.format', 'field.note', 'field.person', 'field.status', 'filter.format', 'filter.status', 'format.digital', 'import.problems.one', 'import.section_statuses'],
  de: ['action.export', 'common.version', 'field.barcode', 'field.format', 'field.genres', 'field.name', 'field.person', 'field.status', 'filter.format', 'filter.status', 'format.digital', 'import.section_statuses'],
  es: ['format.digital'],
  fi: ['card.title', 'nav.label'],
  fr: ['common.version', 'count.minutes.one', 'count.minutes.other', 'editor.sections', 'field.format', 'field.genres', 'field.note', 'field.runtime', 'filter.format'],
  it: ['card.title', 'field.area', 'field.cast', 'nav.label', 'shelves.area'],
  nb: ['field.format', 'field.person', 'field.status', 'filter.format', 'filter.status', 'format.digital', 'import.problems.one', 'import.section_statuses'],
  nl: ['card.title', 'count.items.one', 'count.items.other', 'field.cast', 'field.genres', 'field.status', 'filter.status', 'import.section_items', 'import.section_statuses', 'nav.items', 'nav.label'],
  pl: ['card.title', 'field.format', 'field.status', 'filter.format', 'filter.status', 'import.problems.one', 'import.section_statuses', 'nav.label'],
  'pt-BR': ['count.items.one', 'field.status', 'filter.status', 'format.digital', 'import.section_statuses'],
  sv: ['action.export', 'common.version', 'field.format', 'field.person', 'field.status', 'filter.format', 'filter.status', 'format.digital', 'import.problems.one', 'import.section_statuses'],
};

const tokens = (s) => [...new Set(String(s).match(/\{\w+\}/g) ?? [])].sort();

describe.each(OTHER)('locale %s', (lang) => {
  const table = LOCALES[lang];

  it('has every English key and no extra key except plural forms', () => {
    // A language with no form "one", such as Chinese, has only "other".
    const forms = new Intl.PluralRules(lang).resolvedOptions().pluralCategories;
    const unused = (k) => EN[k.replace(/\.one$/, '.other')] !== undefined && k.endsWith('.one') && !forms.includes('one');
    expect(Object.keys(EN).filter((k) => !(k in table) && !unused(k))).toEqual([]);
    const extra = Object.keys(table).filter((k) => !(k in EN));
    const bad = extra.filter((k) => {
      const m = k.match(PLURAL);
      return !m || EN[`${m[1]}.other`] === undefined;
    });
    expect(bad).toEqual([]);
  });

  it('keeps the placeholder tokens', () => {
    for (const key of Object.keys(table)) {
      const m = key.match(PLURAL);
      const source = EN[key] ?? (m ? EN[`${m[1]}.other`] : undefined);
      expect(tokens(table[key]), `${lang} ${key}`).toEqual(tokens(source));
    }
  });

  it('has no value that is the same as English', () => {
    const allowed = new Set([...IDENTICAL, ...(COGNATES[lang] ?? [])]);
    const leaks = Object.keys(EN).filter((k) => table[k] === EN[k] && !allowed.has(k));
    expect(leaks).toEqual([]);
  });

  it('has every plural category that the language uses', () => {
    const cats = new Intl.PluralRules(lang).resolvedOptions().pluralCategories;
    const bases = new Set(Object.keys(EN).filter((k) => k.endsWith('.one')).map((k) => k.slice(0, -4)));
    const missing = [];
    for (const base of bases) for (const c of cats) if (table[`${base}.${c}`] === undefined) missing.push(`${base}.${c}`);
    expect(missing).toEqual([]);
  });
});

describe('key usage', () => {
  const rel = 'custom_components/home_keeper_media/frontend/src';
  const dir = existsSync(resolve(process.cwd(), rel)) ? resolve(process.cwd(), rel) : resolve(process.cwd(), 'src');
  const SRC = readdirSync(dir)
    .filter((f) => f.endsWith('.ts'))
    .map((f) => readFileSync(`${dir}/${f}`, 'utf8'))
    .join('\n');
  const base = (key) => key.match(PLURAL)?.[1];
  // Each quoted text with the form of a key: a known first part, a dot and a name.
  const groups = [...new Set(Object.keys(EN).map((key) => key.split('.')[0]))].join('|');
  const QUOTED = new Set([...SRC.matchAll(new RegExp(`'((?:${groups})\\.[a-z0-9_]+)'`, 'g'))].map((m) => m[1]));
  // A dynamic key, such as t(`prefix.${x}`). Each key with that prefix counts as used.
  const DYN = [...new Set([...SRC.matchAll(/\bt[nx]?n?\(\s*`([^`$]*)\$\{/g)].map((m) => m[1]))];

  it('has each key that the source names', () => {
    const known = new Set(Object.keys(EN).map((key) => base(key) ?? key));
    expect([...QUOTED].filter((key) => !known.has(key))).toEqual([]);
  });

  it('has the forms "one" and "other" for each count', () => {
    const counts = [...SRC.matchAll(/\b(?:tn|txn)\(\s*'([^']+)'/g)].map((m) => m[1]);
    expect(counts.length).toBeGreaterThan(5);
    expect(counts.filter((key) => EN[`${key}.other`] === undefined || EN[`${key}.one`] === undefined)).toEqual([]);
  });

  it('uses every key', () => {
    const used = (key) => QUOTED.has(base(key) ?? key) || DYN.some((prefix) => key.startsWith(prefix));
    expect(Object.keys(EN).filter((key) => !used(key))).toEqual([]);
  });

  it('has keys for each dynamic prefix', () => {
    expect(DYN).toContain('status.');
    for (const prefix of DYN) expect(Object.keys(EN).some((key) => key.startsWith(prefix)), prefix).toBe(true);
  });
});
