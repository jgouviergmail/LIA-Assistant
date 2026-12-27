/** The home as a News journey reads it: the News card, filled, and no other. */
import { homeBriefing } from './dashboard-home';
import { feedBrief, feedItems } from './news-feed';
import { readingPage } from './news-reading';
import {
  BRIEFING_SECTION_NAMES,
  type BriefingResponse,
  type CardSection,
  type NewsData,
} from '../../src/types/briefing';

/** The home's News card: a brief, four articles, what waits and what is wrong. */
export function newsCard(): CardSection<NewsData> {
  return {
    status: 'ok',
    generated_at: '2026-12-01T10:00:00Z',
    from_cache: false,
    error_code: null,
    error_message: null,
    last_attempt_at: null,
    stale_generated_at: null,
    data: {
      collection: 'paused',
      page: {
        ...readingPage,
        unread: 99,
        total: 105,
        unsearchable: 20,
        // Of those, two refusals nothing will retry by itself (production, 2026-12-13).
        untranslatable: 2,
        // The newest articles as the feed draws them: the first pictured, one without a picture.
        items: [readingPage.items[0], ...feedItems.slice(1, 4)].map((item, index) => ({
          ...item,
          has_image: index !== 2,
        })),
      },
      brief: feedBrief,
      sources: {
        total: 4,
        paused: 1,
        unavailable: 2,
        unread: 1,
        last_success_at: '2026-12-01T09:00:00Z',
      },
    },
  };
}

/** The home with every other card hidden: a journey about News reads nothing else. */
export function newsHome(): BriefingResponse {
  const bundle = homeBriefing();
  for (const name of BRIEFING_SECTION_NAMES) {
    const section = bundle.cards[name];
    if (section) {
      section.status = 'hidden';
      section.data = null;
    }
  }
  bundle.cards.news = newsCard();
  bundle.greeting = { text: 'Good morning.', generated_at: '2026-12-01T10:00:00Z', usage: null };
  bundle.synthesis = null;
  return bundle;
}
