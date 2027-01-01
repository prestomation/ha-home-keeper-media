import * as fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { isNoise, normalizeText, plainText, readingOrder, titleCandidates } from '../../src/scan-kit/title';
import type { TextLine } from '../../src/scan-kit/types';

const line = (text: string, y: number, h: number, more: Partial<TextLine> = {}): TextLine => ({
  text, y, h, x: 200, w: text.length * h * 0.5, conf: 0.95, ...more,
});
const anyLine = fc.record({
  text: fc.string({ maxLength: 30, unit: 'grapheme' }),
  conf: fc.double({ min: 0, max: 1, noNaN: true }),
  x: fc.double({ min: 0, max: 2000, noNaN: true }),
  y: fc.double({ min: 0, max: 2000, noNaN: true }),
  w: fc.double({ min: 1, max: 2000, noNaN: true }),
  h: fc.double({ min: 1, max: 400, noNaN: true }),
});

describe('normalizeText', () => {
  it.each([
    ['Amélie', 'amelie'], ['Schindler’s List', 'schindlers list'], ['Fast & Furious', 'fast and furious'],
    ['Straße', 'strasse'], ['  WALL·E  ', 'wall e'], ['Smørrebrød', 'smorrebrod'], ['Romeo + Juliet', 'romeo and juliet'],
  ])('%s', (text, want) => expect(normalizeText(text)).toBe(want));
  it('gives the same text the second time', async () => {
    await fc.assert(fc.property(fc.string({ unit: 'grapheme' }), (s) => normalizeText(normalizeText(s)) === normalizeText(s)));
  });
});

describe('isNoise', () => {
  it.each(['Blu-ray Disc', 'WIDESCREEN', '2-Disc Special Edition', 'DVD', 'DOLBY DIGITAL 5.1', 'Rated PG-13', '12345',
    'ABC 12345', 'www.example.com', '© 1999 Example', '1:42:10', 'X', '--', 'D2 34567-9'])('drops %s', (s) => expect(isNoise(s)).toBe(true));
  it.each(['The Matrix', 'Blade Runner 2049', 'Apollo 13', 'The DVD Murders', 'Heat', 'WARGAMES 1983', 'The Of'])(
    'keeps %s', (s) => expect(isNoise(s)).toBe(false));
});

describe('titleCandidates', () => {
  it('takes the largest text that is not a package word', () => {
    const got = titleCandidates([line('BLU-RAY DISC', 20, 90), line('THE MATRIX', 400, 60), line('Keanu Reeves', 900, 20)]);
    expect(got[0].text).toBe('THE MATRIX');
    expect(got.map((c) => c.text)).not.toContain('BLU-RAY DISC');
  });
  it('joins the rows of 1 title, from the top', () => {
    const got = titleCandidates([line('OF THE RINGS', 170, 60), line('THE LORD', 100, 60), line('a film', 800, 15)]);
    expect(got[0].text).toBe('THE LORD OF THE RINGS');
  });
  it('joins the words of 1 row, from the left', () => {
    const got = titleCandidates([line('RUNNER', 100, 50, { x: 330 }), line('BLADE', 102, 50, { x: 180 })]);
    expect(got[0].text).toBe('BLADE RUNNER');
  });
  it('gives each line of a block also alone', () => {
    const texts = titleCandidates([line('DUNE', 100, 60), line('Herbert', 165, 45)]).map((c) => c.text);
    expect(texts).toContain('DUNE');
    expect(texts).toContain('DUNE Herbert');
  });
  it('does not use text that is not sure', () => {
    expect(titleCandidates([line('GARBAGE', 100, 90, { conf: 0.49 })])).toEqual([]);
    expect(titleCandidates([line('GOOD', 100, 90, { conf: 0.5 })])).toHaveLength(1);
  });
  it('puts a sure line before a line that is not sure', () => {
    const got = titleCandidates([line('Alpha', 100, 60, { conf: 0.6 }), line('Gamma', 900, 60, { conf: 0.99 })]);
    expect(got[0].text).toBe('Gamma');
  });
  it('puts a very long block lower', () => {
    const long = titleCandidates([line('a tale told by one man who saw it all happen twice', 100, 50), line('Dune The Second Part', 900, 50)]);
    expect(long[0].text).toBe('Dune The Second Part');
  });
  it('keeps the rules for all input', async () => {
    await fc.assert(fc.property(fc.array(anyLine, { maxLength: 15 }), fc.integer({ min: 0, max: 8 }), (lines, max) => {
      const got = titleCandidates(lines, max);
      expect(got.length).toBeLessThanOrEqual(max);
      const keys = got.map((c) => normalizeText(c.text));
      expect(new Set(keys).size).toBe(keys.length);
      got.forEach((c, i) => {
        expect(c.score).toBeGreaterThanOrEqual(0);
        if (i) expect(c.score).toBeLessThanOrEqual(got[i - 1].score);
        // Each word comes from the picture. The rules never add a word.
        for (const word of c.text.split(' ')) expect(lines.some((l) => l.text.includes(word))).toBe(true);
      });
    }));
  });
  it('does not depend on the order of the lines or on the size of the picture', async () => {
    const lines = [line('THE', 100, 50), line('GODFATHER', 155, 55), line('PART II', 500, 30), line('DVD', 900, 80)];
    const want = titleCandidates(lines).map((c) => c.text);
    await fc.assert(fc.property(fc.shuffledSubarray(lines, { minLength: 4 }), fc.double({ min: 0.2, max: 5, noNaN: true }), (some, k) => {
      const scaled = some.map((l) => ({ ...l, x: l.x * k, y: l.y * k, w: l.w * k, h: l.h * k }));
      expect(titleCandidates(scaled).map((c) => c.text)).toEqual(want);
    }));
  });
});

describe('readingOrder and plainText', () => {
  it('keeps every line', async () => {
    await fc.assert(fc.property(fc.array(anyLine, { maxLength: 20 }), (lines) => {
      const got = readingOrder(lines);
      expect(got).toHaveLength(lines.length);
      expect(new Set(got)).toEqual(new Set(lines));
    }));
  });
  it('gives the sure text from the top, and not more than the limit', () => {
    const lines = [line('two', 200, 20), line('one', 100, 20), line('no', 300, 20, { conf: 0.1 })];
    expect(plainText(lines)).toBe('one\ntwo');
    expect(plainText(lines, 5)).toBe('one\nt');
  });
});
