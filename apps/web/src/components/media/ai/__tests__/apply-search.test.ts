/**
 * What a search in plain words does to a panel's choices: what it named replaces, what it did
 * not name stays, a day or moments land on a view that reads them, and nothing it set acts out
 * of sight; on the cinema, genres named on the person's list land on the cinema's listing.
 */
import { describe, expect, it } from 'vitest';
import type { TvSearchFilters } from '@/types/media';
import type { TvFilterState } from '../../TvFilters';
import { searchedCinemaChoices, searchedTvChoices, searchedStreamChoices } from '../apply-search';

function choices(overrides: Partial<TvFilterState> = {}): TvFilterState {
  return {
    view: null,
    day: null,
    search: '',
    onlyFavorites: true,
    channels: [],
    genres: [],
    slices: [],
    ...overrides,
  };
}

function named(overrides: Partial<TvSearchFilters> = {}): TvSearchFilters {
  return {
    view: null,
    day: null,
    genres: [],
    slices: [],
    channels: [],
    search: null,
    ...overrides,
  };
}

it('applies Stream controls without mixing movie and series genre identities', () => {
  expect(
    searchedStreamChoices(
      {
        country: 'GB',
        view: 'recent',
        kind: 'movie',
        platform: 'netflix',
        genres: [{ kind: 'movie', tmdb_id: 18 }],
        origin: null,
      },
      {
        view: null,
        kind: 'tv',
        platform: 'prime',
        genres: [{ kind: 'tv', tmdb_id: 18 }],
        origin: 'fr',
        title_words: 'Dark',
      }
    )
  ).toMatchObject({
    country: 'GB',
    view: 'recent',
    kind: 'tv',
    platform: 'prime',
    genres: [{ kind: 'tv', tmdb_id: 18 }],
    origin: 'fr',
  });
});

describe('a search on the guide', () => {
  it('sets what it named and keeps the view and the day it did not name', () => {
    const next = searchedTvChoices(
      choices({ view: 'prime', day: '2026-11-28', genres: ['news'] }),
      named({ genres: ['documentary'], channels: [{ source_id: 'arte.fr', name: 'Arte' }] }),
      'prime'
    );

    expect(next).toEqual({
      view: 'prime',
      day: '2026-11-28',
      search: '',
      onlyFavorites: false,
      channels: [{ source_id: 'arte.fr', name: 'Arte' }],
      genres: ['documentary'],
      slices: [],
    });
  });

  it('lands a day named under « live » on the whole day, which reads it', () => {
    const next = searchedTvChoices(choices({ view: 'live' }), named({ day: '2026-11-28' }), 'live');

    expect(next).toMatchObject({ view: 'day', day: '2026-11-28' });
  });

  it('lands moments named on the default prime time on the whole day, where they are drawn', () => {
    const next = searchedTvChoices(choices(), named({ slices: ['afternoon'] }), 'prime');

    expect(next.view).toBe('day');
    expect(next.slices).toEqual(['afternoon']);
  });

  it('keeps no moment a view it was asked for cannot read', () => {
    const next = searchedTvChoices(
      choices(),
      named({ view: 'prime', slices: ['evening'] }),
      'prime'
    );

    expect(next.view).toBe('prime');
    expect(next.slices).toEqual([]);
  });

  it('keeps no day for a view that reads none', () => {
    const next = searchedTvChoices(
      choices({ view: 'day', day: '2026-11-28' }),
      named({ view: 'live' }),
      'day'
    );

    expect(next).toMatchObject({ view: 'live', day: null });
  });

  it('reads a day before the guide said its default view', () => {
    const next = searchedTvChoices(choices(), named({ day: '2026-11-29' }), null);

    expect(next).toMatchObject({ view: 'day', day: '2026-11-29' });
  });
});

describe('a search on the cinema', () => {
  it('sets the view, the genres and the origin it named', () => {
    expect(searchedCinemaChoices('all', { view: 'upcoming', genres: [35], origin: 'kr' })).toEqual({
      view: 'upcoming',
      genres: [35],
      origin: 'kr',
    });
  });

  it('keeps the view it did not name', () => {
    expect(searchedCinemaChoices('gems', { view: null, genres: [18], origin: null })).toEqual({
      view: 'gems',
      genres: [18],
      origin: null,
    });
  });

  it('lands genres named on the person s list on the cinema s listing', () => {
    expect(searchedCinemaChoices('watchlist', { view: null, genres: [35], origin: null })).toEqual({
      view: 'all',
      genres: [35],
      origin: null,
    });
  });

  it('lands an origin named on the person s list on the cinema s listing too', () => {
    expect(searchedCinemaChoices('watchlist', { view: null, genres: [], origin: 'asia' })).toEqual({
      view: 'all',
      genres: [],
      origin: 'asia',
    });
  });

  it('opens the person s list with no genre nor origin, which it does not read', () => {
    expect(searchedCinemaChoices('all', { view: 'watchlist', genres: [35], origin: 'fr' })).toEqual(
      { view: 'watchlist', genres: [], origin: null }
    );
  });
});
