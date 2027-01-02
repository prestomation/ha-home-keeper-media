import { describe, expect, it } from 'vitest';
import { TMDB_LOGO_SVG, tmdbNotice, tmdbPage } from '../src/tmdb.ts';
import { normalizeState } from '../src/utils.ts';
import { NOTICE, state } from './fixture.js';

describe('the notice of TMDB', () => {
  it('shows the logo with a link, and the sentence of the backend', () => {
    const box = document.createElement('div');
    box.innerHTML = tmdbNotice(normalizeState(state()));
    expect(box.querySelector('a').href).toBe('https://www.themoviedb.org/');
    expect(box.querySelector('a').rel).toBe('noopener noreferrer');
    expect(decodeURIComponent(box.querySelector('img').src)).toBe(`data:image/svg+xml,${TMDB_LOGO_SVG}`);
    expect(box.querySelector('img').alt).toBe('TMDB');
    expect([box.querySelector('span').lang, box.querySelector('span').textContent]).toEqual(['en', NOTICE]);
    expect(tmdbNotice({ sources: {} })).toBe('');
  });
  it('makes the address of a movie and of a box set', () => {
    expect(tmdbPage({ source: 'tmdb', id: '7/?' })).toBe('https://www.themoviedb.org/movie/7%2F%3F');
    expect(tmdbPage({ source: 'tmdb', id: 'collection-9' })).toBe('https://www.themoviedb.org/collection/9');
  });
});
