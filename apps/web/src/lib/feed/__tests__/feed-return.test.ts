/**
 * Coming back to the feed where the person left it (ADR-422 amendment 2026-12-17): the point a
 * card leaves, the visit's phases as the person moves, whether the item the card opened is still
 * the one shown, and the card the page comes back to. Pure.
 */
import { describe, expect, it } from 'vitest';

import {
  anchorIndex,
  arrivalOpen,
  nextPhase,
  returnPoint,
  sliceReaching,
  targetAddress,
} from '@/lib/feed/return';
import type { FeedCard } from '@/lib/feed/schemas';
import { feedCardKey } from '@/lib/feed/view';

function card(kind: FeedCard['kind'], key: string): FeedCard {
  return {
    kind,
    item_key: key,
    variant: null,
    occurred_at: null,
    title: `${kind} ${key}`,
    excerpt: null,
    facts: [],
    illustration: null,
    links: [],
    cost: null,
    target: null,
    added_at: '2026-12-17T08:00:00Z',
  };
}

const A = card('news', 'a');
const B = card('cinema', 'b');
const C = card('event', 'c');
const SHOWN = [A, B, C];

describe('targetAddress', () => {
  it('reads a card’s address without its language, its query kept', () => {
    expect(targetAddress('/en/dashboard/media?tab=cinema&film=12')).toEqual({
      pathname: '/dashboard/media',
      params: [
        ['tab', 'cinema'],
        ['film', '12'],
      ],
    });
    expect(targetAddress('/dashboard/weather')).toEqual({
      pathname: '/dashboard/weather',
      params: [],
    });
  });
});

describe('returnPoint', () => {
  it('names the card and its neighbours, and the destination the card opens', () => {
    const point = returnPoint({
      card: B,
      shown: SHOWN,
      offset: 240,
      kind: 'cinema',
      query: 'dune',
      seenAt: '2026-12-16T20:00:00Z',
      href: '/en/dashboard/media?tab=cinema&film=12',
    });

    expect(point).toEqual({
      anchors: [feedCardKey(B), feedCardKey(C), feedCardKey(A)],
      offset: 240,
      kind: 'cinema',
      query: 'dune',
      seenAt: '2026-12-16T20:00:00Z',
      target: {
        pathname: '/dashboard/media',
        params: [
          ['tab', 'cinema'],
          ['film', '12'],
        ],
      },
      destination: 'media',
    });
  });

  it('keeps the neighbours a card has, at either end of the list', () => {
    const first = returnPoint({
      card: A,
      shown: SHOWN,
      offset: 0,
      kind: null,
      query: '',
      seenAt: null,
      href: '/dashboard/news/x',
    });
    expect(first?.anchors).toEqual([feedCardKey(A), feedCardKey(B)]);
  });

  it('leaves no point for an address that is no destination of the dashboard', () => {
    const point = returnPoint({
      card: A,
      shown: SHOWN,
      offset: 0,
      kind: null,
      query: '',
      seenAt: null,
      href: '/somewhere/else',
    });
    expect(point).toBeNull();
  });
});

describe('nextPhase', () => {
  it('follows the person into the card’s destination, and back to the feed', () => {
    expect(nextPhase('leaving', 'media', '/en/dashboard/media')).toBe('away');
    expect(nextPhase('away', 'media', '/en/dashboard/media')).toBe('away');
    expect(nextPhase('away', 'tools', '/dashboard/tools/mail')).toBe('away');
    expect(nextPhase('away', 'media', '/en/dashboard/feed')).toBe('returning');
  });

  it('stays put on the feed until the page has come back to its card', () => {
    expect(nextPhase('leaving', 'media', '/dashboard/feed')).toBe('leaving');
    expect(nextPhase('returning', 'media', '/dashboard/feed')).toBe('returning');
  });

  it('ends the visit anywhere else', () => {
    expect(nextPhase('leaving', 'media', '/dashboard/chat')).toBeNull();
    expect(nextPhase('away', 'media', '/dashboard/chat')).toBeNull();
    expect(nextPhase('returning', 'media', '/dashboard/chat')).toBeNull();
    expect(nextPhase('away', 'media', null)).toBeNull();
  });
});

describe('arrivalOpen', () => {
  const target = targetAddress('/dashboard/tools/calendar?day=2026-12-17&cal=c1&event=e1');

  it('holds while the item the card named is the one shown, in any language', () => {
    const here = new URLSearchParams('event=e1&day=2026-12-17&cal=c1&view=week');
    expect(arrivalOpen(target, '/en/dashboard/tools/calendar', here)).toBe(true);
  });

  it('ends once the item is closed, another one opened, or the page left', () => {
    expect(
      arrivalOpen(target, '/dashboard/tools/calendar', new URLSearchParams('day=2026-12-17&cal=c1'))
    ).toBe(false);
    expect(
      arrivalOpen(
        target,
        '/dashboard/tools/calendar',
        new URLSearchParams('day=2026-12-17&cal=c1&event=e2')
      )
    ).toBe(false);
    expect(arrivalOpen(target, '/dashboard/tools/mail', new URLSearchParams('event=e1'))).toBe(
      false
    );
  });
});

describe('anchorIndex and sliceReaching', () => {
  it('finds the card, else the first neighbour still in the feed, else none', () => {
    const anchors = [feedCardKey(B), feedCardKey(C), feedCardKey(A)];
    expect(anchorIndex(SHOWN, anchors)).toBe(1);
    expect(anchorIndex([A, C], anchors)).toBe(1);
    expect(anchorIndex([A], anchors)).toBe(0);
    expect(anchorIndex([card('news', 'z')], anchors)).toBe(-1);
  });

  it('draws as many slices as the card’s place needs', () => {
    expect(sliceReaching(-1, 30)).toBe(30);
    expect(sliceReaching(0, 30)).toBe(30);
    expect(sliceReaching(29, 30)).toBe(30);
    expect(sliceReaching(30, 30)).toBe(60);
    expect(sliceReaching(75, 30)).toBe(90);
  });
});
