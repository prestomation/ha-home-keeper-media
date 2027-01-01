// Title candidates from the text of a cover, a spine or a back. Pure functions.
//
// The rules use no AI and no list of titles. The largest text that is not a format
// word, a code or a rating is the best candidate. A search then finds the item.

import type { Candidate, TextLine } from './types';

/** Words of the package, not of the title. A line of only these words is not a title. */
const PACKAGE_WORDS = new Set(
  `dvd video bluray blu ray disc disk discs uhd 4k ultra hd hdr dolby digital dts surround
  stereo mono ntsc pal region widescreen fullscreen anamorphic letterbox vhs hifi cd compact
  audio lp collectors collector edition special features feature deluxe limited anniversary
  steelbook remastered unrated extended rated pg r u ma g nr m tv mature teen everyone esrb
  pegi cero usk bbfc fsk ps1 ps2 ps3 ps4 ps5 playstation xbox 360 one series nintendo switch
  wii ds 3ds gamecube sega sony microsoft ea activision universal paramount mgm warner bros
  disney pictures home entertainment studios volume vol season box set includes exclusive to
  only on recommended for audiences persons under years and over parental guidance general
  exhibition classification isbn penguin harpercollins collins`
    .trim()
    .split(/\s+/),
);
const SMALL_WORDS = new Set('the a an of and in on to with'.split(' '));
const MIN_CONF = 0.5;
const MAX_LINES = 6;

/** The text for a comparison: small letters, no accents, no marks. */
export function normalizeText(text: string): string {
  return text
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .replace(/ß/g, 'ss')
    .replace(/ø/g, 'o')
    .replace(/[’'`´]/g, '')
    .replace(/[&+]/g, ' and ')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
}

/** True if a line has only package words, a code, a web address or digits. */
export function isNoise(text: string): boolean {
  const words = normalizeText(text).split(' ').filter(Boolean);
  if ((text.match(/\p{L}/gu) ?? []).length < 2 || !words.length) return true;
  if (
    words.some((w) => PACKAGE_WORDS.has(w)) &&
    words.every((w) => PACKAGE_WORDS.has(w) || SMALL_WORDS.has(w) || /^\d{1,3}$/.test(w))
  ) {
    return true;
  }
  const isCode = /^[A-Z]{0,8}[\s-]*\d[\dA-Z\s./-]{2,}$/.test(text.trim());
  if (isCode && !/^\D*(19|20)\d\d$/.test(text.trim())) return true;
  return /(https?:|www\.|\.com\b|©|\(c\)|\d:\d\d)/i.test(text);
}

/** True if `b` continues `a`: in the same row, or in the next row. */
function continues(a: TextLine, b: TextLine, minRatio: number): boolean {
  const small = Math.min(a.h, b.h);
  const large = Math.max(a.h, b.h);
  if (small / large < minRatio) return false;
  const overlapX = Math.min(a.x + a.w / 2, b.x + b.w / 2) - Math.max(a.x - a.w / 2, b.x - b.w / 2);
  const overlapY = Math.min(a.y + a.h / 2, b.y + b.h / 2) - Math.max(a.y - a.h / 2, b.y - b.h / 2);
  if (overlapY > 0.5 * small) return -overlapX < 1.1 * large;
  return overlapX > 0.3 * Math.min(a.w, b.w) && -overlapY < 0.75 * large;
}

/** The lines in reading order: rows from the top, and each row from the left. */
export function readingOrder(lines: TextLine[]): TextLine[] {
  const rows: Array<{ y: number; h: number; lines: TextLine[] }> = [];
  for (const line of [...lines].sort((a, b) => a.y - b.y)) {
    const row = rows.find((r) => Math.abs(r.y - line.y) < 0.5 * Math.max(r.h, line.h));
    if (row) row.lines.push(line);
    else rows.push({ y: line.y, h: line.h, lines: [line] });
  }
  return rows.flatMap((r) => r.lines.sort((a, b) => a.x - b.x));
}

/** Groups of lines that are near each other and have about the same size. */
function blocks(lines: TextLine[], minRatio: number): TextLine[][] {
  const left = new Set([...lines].sort((a, b) => b.h - a.h));
  const out: TextLine[][] = [];
  for (const first of left) {
    left.delete(first);
    const block = [first];
    for (const line of block) {
      for (const other of left) {
        if (!continues(line, other, minRatio)) continue;
        left.delete(other);
        block.push(other);
      }
    }
    out.push(readingOrder(block));
  }
  return out;
}

const area = (line: TextLine): number => line.w * line.h;

/** The title candidates, best first, with at most `max` items and no doubles. */
export function titleCandidates(lines: TextLine[], max = 6): Candidate[] {
  const good = lines.filter((l) => l.conf >= MIN_CONF && l.w > 0 && l.h > 0 && !isNoise(l.text));
  const tallest = Math.max(0, ...good.map((l) => l.h));
  const largest = Math.max(0, ...good.map(area));
  const out = new Map<string, Candidate>();
  const add = (block: TextLine[], weight: number): void => {
    if (block.length > MAX_LINES) return;
    const text = block.map((l) => l.text).join(' ').replace(/\s+/g, ' ').trim();
    const key = normalizeText(text);
    const letters = key.replace(/ /g, '').length;
    if (letters < 2) return;
    const total = block.reduce((sum, l) => sum + area(l), 0);
    const mean = (value: (l: TextLine) => number): number =>
      block.reduce((sum, l) => sum + value(l) * area(l), 0) / total;
    let score = weight * (mean((l) => l.h) / tallest) * mean((l) => l.conf) ** 2;
    score *= Math.sqrt(Math.min(1, total / largest));
    if (letters < 4) score *= 0.6;
    if (key.split(' ').length > 9) score *= 0.5;
    if ((out.get(key)?.score ?? -1) < score) out.set(key, { text, score });
  };
  for (const block of blocks(good, 0.6)) add(block, 1.05);
  for (const block of blocks(good, 0.3)) add(block, 0.95);
  for (const line of good) add([line], 0.9);
  return [...out.values()].sort((a, b) => b.score - a.score).slice(0, max);
}

/** All the text in reading order, 1 line for each row, for the AI. */
export function plainText(lines: TextLine[], maxLength = 2000): string {
  return readingOrder(lines.filter((l) => l.conf >= MIN_CONF))
    .map((l) => l.text)
    .join('\n')
    .slice(0, maxLength);
}
