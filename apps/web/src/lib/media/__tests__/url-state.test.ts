import { describe, expect, it } from 'vitest';
import { mediaSearch, readMediaLink, type MediaLink } from '../url-state';

const read = (query: string) => readMediaLink(new URLSearchParams(query));

describe('the media address', () => {
  it('keeps a Stream identity and its explicit region separate from a saved preference', () => {
    expect(read('?tab=stream&view=recent&kind=tv&work=42&country=gb')).toEqual({
      tab: 'stream',
      view: 'recent',
      work: { kind: 'tv', tmdb_id: 42 },
      country: 'GB',
    });
    expect(read('?tab=stream&view=watchlist&kind=movie&work=42')).toEqual({
      tab: 'stream',
      view: 'watchlist',
      work: { kind: 'movie', tmdb_id: 42 },
      country: null,
    });
  });

  it.each([
    'work=42',
    'kind=series&work=42',
    'kind=tv&work=true',
    'kind=movie&work=-1',
    'kind=tv&work=2147483648',
  ])('does not infer a Stream identity from %s', part => {
    expect(read(`?tab=stream&${part}&country=ZZ`)).toEqual({
      tab: 'stream',
      view: null,
      country: null,
    });
  });

  it('round-trips both Stream namespaces without a legacy film fallback', () => {
    const links: MediaLink[] = [
      { tab: 'stream', view: null, country: null },
      { tab: 'stream', view: 'gems', country: 'CN', work: { kind: 'movie', tmdb_id: 42 } },
      { tab: 'stream', view: 'all', country: 'FR', work: { kind: 'tv', tmdb_id: 42 } },
    ];
    for (const link of links) expect(read(mediaSearch(link))).toEqual(link);
  });
  it('opens the TV guide on the person’s own view when it says nothing', () => {
    expect(read('')).toEqual({ tab: 'tv', view: null, day: null, broadcast: null });
  });

  it('reads a tab, a view and a day it can name', () => {
    expect(read('?tab=cinema&view=upcoming')).toEqual({ tab: 'cinema', view: 'upcoming' });
    // The person's own list is a view of the cinema tab, never of the guide.
    expect(read('?tab=cinema&view=watchlist')).toEqual({ tab: 'cinema', view: 'watchlist' });
    expect(read('?view=watchlist')).toEqual({ tab: 'tv', view: null, day: null, broadcast: null });
    expect(read('?view=grid&day=2026-11-28')).toEqual({
      tab: 'tv',
      view: 'grid',
      day: '2026-11-28',
      broadcast: null,
    });
  });

  it('reads a broadcast it names by its channel and its start with an offset', () => {
    // What the airing alert writes: the start's « + » survives as %2B.
    expect(
      read('?view=day&day=2026-11-27&channel=arte.fr&at=2026-11-27T23%3A20%3A00%2B00%3A00')
    ).toEqual({
      tab: 'tv',
      view: 'day',
      day: '2026-11-27',
      broadcast: { channel: 'arte.fr', start: '2026-11-27T23:20:00+00:00' },
    });
    expect(read('?channel=TF1.fr&at=2026-11-26T20:10:00Z')).toMatchObject({
      tab: 'tv',
      broadcast: { channel: 'TF1.fr', start: '2026-11-26T20:10:00Z' },
    });
  });

  it.each([
    ['no start', '?channel=TF1.fr'],
    ['no channel', '?at=2026-11-26T20:10:00Z'],
    ['a start with no offset', '?channel=TF1.fr&at=2026-11-26T20:10:00'],
    ['a « + » lost to a space', '?channel=TF1.fr&at=2026-11-26T20:10:00+00:00'],
    ['no date at all', '?channel=TF1.fr&at=tonight'],
    ['the cinema tab', '?tab=cinema&channel=TF1.fr&at=2026-11-26T20:10:00Z'],
  ])('names no broadcast with %s', (_why, query) => {
    const link = read(query);
    expect(link.tab === 'tv' ? link.broadcast : null).toBeNull();
  });

  it('drops what it cannot name rather than failing', () => {
    expect(read('?tab=radio&view=upcoming&day=tomorrow')).toEqual({
      tab: 'tv',
      view: null,
      day: null,
      broadcast: null,
    });
    // A cinema view is not a TV view, and a day means nothing to the cinema.
    expect(read('?tab=cinema&view=prime&day=2026-11-28')).toEqual({ tab: 'cinema', view: null });
  });

  it('writes back exactly what it reads', () => {
    const links: MediaLink[] = [
      { tab: 'tv', view: null, day: null, broadcast: null },
      { tab: 'tv', view: 'day', day: '2026-11-27', broadcast: null },
      {
        tab: 'tv',
        view: 'prime',
        day: '2026-11-27',
        broadcast: { channel: 'arte.fr', start: '2026-11-27T19:55:00+00:00' },
      },
      { tab: 'cinema', view: null },
      { tab: 'cinema', view: 'gems' },
      { tab: 'cinema', view: 'watchlist' },
      { tab: 'cinema', view: 'best_rated', film: 42 },
    ];
    for (const link of links) expect(read(mediaSearch(link))).toEqual(link);
    expect(mediaSearch({ tab: 'tv', view: null, day: null })).toBe('');
  });

  it('opens the exact cinema film independently of the listing', () => {
    expect(read('?tab=cinema&view=best_rated&film=42')).toEqual({
      tab: 'cinema',
      view: 'best_rated',
      film: 42,
    });
  });

  it.each(['0', '-1', '1.5', '12oops', '1e3', '9007199254740992', ''])(
    'ignores an invalid film identity (%s)',
    value => {
      expect(read(`?tab=cinema&film=${value}`)).toEqual({ tab: 'cinema', view: null });
    }
  );
});
