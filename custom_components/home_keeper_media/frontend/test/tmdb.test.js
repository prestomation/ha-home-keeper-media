import { describe, expect, it } from 'vitest';
import { ATTRIBUTION, TMDB_LOGO_SVG, TMDB_URL, tmdbNotice, tmdbPage } from '../src/tmdb.ts';

describe('the notice of TMDB', () => {
  it('has the sentence of the terms, word for word', () => {
    expect(ATTRIBUTION).toBe('This product uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.');
  });
  it('shows the logo with a link, and the sentence in English', () => {
    const box = document.createElement('div');
    box.innerHTML = tmdbNotice();
    expect(box.querySelector('a').href).toBe(TMDB_URL);
    expect(box.querySelector('a').rel).toBe('noopener noreferrer');
    expect(decodeURIComponent(box.querySelector('img').src)).toBe(`data:image/svg+xml,${TMDB_LOGO_SVG}`);
    expect(box.querySelector('img').alt).toBe('TMDB');
    expect([box.querySelector('span').lang, box.querySelector('span').textContent]).toEqual(['en', ATTRIBUTION]);
  });
  it('makes the address of a movie', () => {
    expect(tmdbPage({ source: 'tmdb', id: '7/?' })).toBe('https://www.themoviedb.org/movie/7%2F%3F');
  });
});
