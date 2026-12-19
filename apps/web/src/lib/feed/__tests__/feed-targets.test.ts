/**
 * Where a card of the feed leads (ADR-422): on the address its section already reads, and
 * nowhere when the instance does not offer that section now.
 */
import { describe, expect, it } from 'vitest';

import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { feedTargetHref, type TargetContext } from '@/lib/feed/targets';

const on = { enabled: true, family: 'x' };
const off = { enabled: false, family: 'x' };

/** Every section offered, as an instance with all its switches on answers `/config`. */
const EVERYTHING = appConfigFixture({
  features: {
    workbench_enabled: true,
    media_enabled: true,
    news_enabled: true,
    meetings_enabled: true,
    workboard_enabled: true,
    sms_enabled: true,
  },
  capabilities: { workbench: on, media: on, news: on, meetings: on, workboard: on, sms: on },
});

function ctx(config = EVERYTHING): TargetContext {
  return { lng: 'en', zone: 'Europe/Paris', config };
}

describe('feedTargetHref', () => {
  it('opens nothing for a card that opens nothing', () => {
    expect(feedTargetHref(null, ctx())).toBeNull();
  });

  it('opens a News article in News, as News opens it: the article at its revision', () => {
    expect(
      feedTargetHref(
        { type: 'news_article', params: { article_id: 'a 1', revision_id: 'r 1' } },
        ctx()
      )
    ).toBe('/en/dashboard/news/a%201?revision=r%201');
    expect(feedTargetHref({ type: 'news_article', params: { saved_id: 's 1' } }, ctx())).toBe(
      '/en/dashboard/news/saved/s%201'
    );
  });

  it('opens nothing for a News article it cannot name whole', () => {
    // Measured 2026-12-16: the article alone, without its revision, opened News' own
    // « no longer available » page, the reader names an article by both.
    expect(feedTargetHref({ type: 'news_article', params: { id: 'a-1' } }, ctx())).toBeNull();
    expect(
      feedTargetHref({ type: 'news_article', params: { article_id: 'a-1' } }, ctx())
    ).toBeNull();
  });

  it('opens an item on the address its section reads', () => {
    expect(feedTargetHref({ type: 'meeting', params: { id: 'm-1' } }, ctx())).toBe(
      '/en/dashboard/meetings/m-1'
    );
    expect(feedTargetHref({ type: 'workboard_ticket', params: { id: 't-1' } }, ctx())).toBe(
      '/en/dashboard/workboard/t-1'
    );
    expect(feedTargetHref({ type: 'sms', params: { id: 's-1' } }, ctx())).toBe(
      '/en/dashboard/sms?message=s-1'
    );
  });

  it('opens Media through its own link reader, never a link it would not read', () => {
    expect(
      feedTargetHref(
        {
          type: 'media',
          params: { tab: 'tv', channel: 'tf1', start: '2026-12-14T20:10:00+00:00' },
        },
        ctx()
      )
    ).toBe('/en/dashboard/media?channel=tf1&at=2026-12-14T20%3A10%3A00%2B00%3A00');
    expect(feedTargetHref({ type: 'media', params: { tab: 'cinema', film: '603' } }, ctx())).toBe(
      '/en/dashboard/media?tab=cinema&film=603'
    );
    expect(
      feedTargetHref({ type: 'media', params: { tab: 'stream', kind: 'tv', id: '1399' } }, ctx())
    ).toBe('/en/dashboard/media?tab=stream&kind=tv&work=1399');
    // A film id Media would not read opens the tab, never another film.
    expect(feedTargetHref({ type: 'media', params: { tab: 'cinema', film: 'x' } }, ctx())).toBe(
      '/en/dashboard/media?tab=cinema'
    );
  });

  it('opens an appointment in the Tools on its day, and nothing without the Tools', () => {
    const event = {
      type: 'calendar_event' as const,
      params: { id: 'e-1', calendar_id: 'work', start_at: '2026-12-14T23:30:00Z' },
    };
    const href = feedTargetHref(event, ctx());
    expect(href).toContain('event=e-1');
    // 23:30 UTC is already the 15th in Paris: the calendar opens on the person's day.
    expect(href).toContain('day=2026-12-15');

    const noTools = appConfigFixture({
      features: { workbench_enabled: true },
      capabilities: { workbench: off },
    });
    expect(feedTargetHref(event, ctx(noTools))).toBeNull();
  });

  it('opens nothing in a section the instance does not offer now', () => {
    const closed = appConfigFixture({
      features: { meetings_enabled: true, workboard_enabled: false },
      capabilities: { meetings: off },
    });
    expect(feedTargetHref({ type: 'meeting', params: { id: 'm-1' } }, ctx(closed))).toBeNull();
    expect(
      feedTargetHref({ type: 'workboard_ticket', params: { id: 't-1' } }, ctx(closed))
    ).toBeNull();
  });

  it('still opens a News article: the archive is served whatever the switches (ADR-280)', () => {
    const switchedOff = appConfigFixture({
      features: { news_enabled: true },
      capabilities: { news: off },
    });
    expect(
      feedTargetHref(
        { type: 'news_article', params: { article_id: 'a-1', revision_id: 'r-1' } },
        ctx(switchedOff)
      )
    ).toBe('/en/dashboard/news/a-1?revision=r-1');
  });

  it('opens what a peer shared where it landed', () => {
    expect(feedTargetHref({ type: 'peer_share', params: { kind: 'access' } }, ctx())).toBe(
      '/en/dashboard/relations'
    );
    expect(feedTargetHref({ type: 'peer_share', params: { kind: 'image' } }, ctx())).toMatch(
      /generated-assets/
    );
    expect(feedTargetHref({ type: 'peer_share', params: { kind: 'unknown' } }, ctx())).toBeNull();
    // A kind named like what every object inherits is no kind of share.
    expect(
      feedTargetHref({ type: 'peer_share', params: { kind: 'constructor' } }, ctx())
    ).toBeNull();
  });
});
