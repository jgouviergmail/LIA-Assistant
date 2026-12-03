import { describe, expect, it } from 'vitest';
import { newsAvailable, newsAiAvailable, newsRecordsAvailable } from '../availability';
import { offeredDestinations } from '@/components/dashboard/offered-destinations';

describe('News capability and records', () => {
  it('keeps archive navigation under either off switch, with no spending offer', () => {
    const config = {
      features: { news_enabled: false, news_ai_enabled: false },
      capabilities: { news: { enabled: false, family: 'media' } },
    };
    expect(newsAvailable(config)).toBe(false);
    expect(newsAiAvailable(config)).toBe(false);
    expect(newsRecordsAvailable(config)).toBe(true);
    expect(offeredDestinations(config).some(destination => destination.segment === 'news')).toBe(
      true
    );
  });
  it('requires both operator switches for optional AI and closes an older unknown API', () => {
    expect(newsRecordsAvailable(null)).toBe(false);
    expect(newsRecordsAvailable({ features: {} })).toBe(false);
    const config = {
      features: { news_enabled: true, news_ai_enabled: true },
      capabilities: {
        news: { enabled: true, family: 'media' },
        news_ai: { enabled: false, family: 'media' },
      },
    };
    expect(newsAvailable(config)).toBe(true);
    expect(newsAiAvailable(config)).toBe(false);
  });
});
