/**
 * A work a filmography names opens in the sheet of its kind (ADR-401 amendment 2026-12-17): a
 * film in the current tab's when it shows films, else in Cinema's; a series in Stream's.
 */
import { describe, expect, it } from 'vitest';

import { askFor, type OpenedWork } from '../media-opener';

const FILM: OpenedWork = { ref: { kind: 'movie', tmdb_id: 7 }, title: 'A film', posterUrl: null };
const SERIES: OpenedWork = { ref: { kind: 'tv', tmdb_id: 9 }, title: 'A series', posterUrl: null };

describe('askFor', () => {
  it.each(['tv', 'cinema'] as const)('opens a film from the %s tab in Cinema’s sheet', tab => {
    expect(askFor(FILM, tab)).toEqual({
      kind: 'film',
      film: { tmdb_id: 7, title: 'A film', poster_url: null },
    });
  });

  it('opens a film from Stream in Stream’s sheet, which shows films too', () => {
    expect(askFor(FILM, 'stream')).toEqual({
      kind: 'work',
      ref: { kind: 'movie', tmdb_id: 7 },
      country: null,
    });
  });

  it.each(['tv', 'cinema', 'stream'] as const)('opens a series from %s in Stream’s', tab => {
    expect(askFor(SERIES, tab)).toEqual({
      kind: 'work',
      ref: { kind: 'tv', tmdb_id: 9 },
      country: null,
    });
  });
});
