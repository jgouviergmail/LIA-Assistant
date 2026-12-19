/**
 * The feed's answers, read at the door (ADR-411, ADR-422).
 *
 * Every closed list here mirrors the server's (`domains/feed/schemas.py`, `constants.py`) and is
 * declared in `apps/api/tests/unit/test_web_closed_lists_guard.py`: a kind the server gains is a
 * kind this page lists in the same change. A card's picture is decoration: one the page cannot
 * read is no picture, never a refused feed.
 */
import { z } from '@/lib/zod';

import { runCostSchema } from '@/lib/run-cost';

/** The kinds of the feed, in the server's order (`FeedKind`): the filters' order. */
export const FEED_KINDS = [
  'email',
  'event',
  'task',
  'sms',
  'reminder',
  'birthday',
  'weather',
  'tv',
  'cinema',
  'stream',
  'news',
  'meeting',
  'workboard',
  'health',
  'initiative',
  'discussion',
  'interest',
  'routine',
  'peer_message',
  'peer_share',
] as const;

export const feedKindSchema = z.enum(FEED_KINDS);
export type FeedKind = z.infer<typeof feedKindSchema>;

/** The grounds the person chooses for a kind's cards (`FeedGround`, owner 2026-12-14). */
export const FEED_GROUNDS = ['none', 'blue', 'green', 'red', 'orange', 'violet', 'yellow'] as const;
export const feedGroundSchema = z.enum(FEED_GROUNDS);
export type FeedGround = z.infer<typeof feedGroundSchema>;
/** Every kind's ground, as the server completes it (a kind it does not send wears none). */
const groundsSchema = z.partialRecord(feedKindSchema, feedGroundSchema);
export type FeedGrounds = z.infer<typeof groundsSchema>;

/** What a fact interpolates: a word, a number, a flag, a few words (a film's genres), or nothing. */
const factValueSchema = z.union([
  z.string(),
  z.number(),
  z.boolean(),
  z.null(),
  z.array(z.string()),
]);

export const feedFactSchema = z.object({
  label_key: z.string(),
  values: z.record(z.string(), factValueSchema),
});
export type FeedFact = z.infer<typeof feedFactSchema>;

const newsRefSchema = z.object({
  article_id: z.string().nullable(),
  revision_id: z.string().nullable(),
  saved_id: z.string().nullable(),
});

const healthDaySchema = z.object({
  date: z.string(),
  steps: z.number().nullable(),
  heart_rate: z.number().nullable(),
});

export const feedIllustrationSchema = z.discriminatedUnion('type', [
  z.object({ type: z.literal('image'), url: z.string() }),
  z.object({
    type: z.literal('news'),
    data: z.object({ ref: newsRefSchema, available: z.boolean().nullable() }),
  }),
  z.object({ type: z.literal('weather'), data: z.object({ condition: z.string() }) }),
  z.object({
    type: z.literal('health_series'),
    data: z.object({ focus: z.string(), days: z.array(healthDaySchema) }),
  }),
  z.object({
    type: z.literal('platforms'),
    url: z.string().nullable(),
    data: z.object({ platforms: z.array(z.string()), logos: z.array(z.string()) }),
  }),
]);
export type FeedIllustration = z.infer<typeof feedIllustrationSchema>;

export const FEED_TARGET_TYPES = [
  'calendar_event',
  'mail',
  'task',
  'sms',
  'reminders',
  'contact',
  'weather',
  'media',
  'news_article',
  'meeting',
  'workboard_ticket',
  'health',
  'routines',
  'peer_messages',
  'peer_share',
] as const;

export const feedTargetSchema = z.object({
  type: z.enum(FEED_TARGET_TYPES),
  params: z.record(z.string(), z.string()),
});
export type FeedTarget = z.infer<typeof feedTargetSchema>;

/** An address a card cites, named as its source names it (an interest's sources). */
export const feedLinkSchema = z.object({ label: z.string(), url: z.string() });
export type FeedLink = z.infer<typeof feedLinkSchema>;

export const feedCardSchema = z.object({
  kind: feedKindSchema,
  item_key: z.string(),
  variant: z.string().nullable(),
  occurred_at: z.string().nullable(),
  title: z.string(),
  excerpt: z.string().nullable(),
  facts: z.array(feedFactSchema),
  illustration: feedIllustrationSchema.nullable().catch(null),
  links: z.array(feedLinkSchema),
  target: feedTargetSchema.nullable(),
  /** What the read this card shows cost the platform, where that read is billed (the weather). */
  cost: runCostSchema.nullable(),
  added_at: z.string(),
});
export type FeedCard = z.infer<typeof feedCardSchema>;

export const feedKindTotalSchema = z.object({
  kind: feedKindSchema,
  status: z.enum(['used', 'empty', 'unavailable']),
  total: z.number().int().nullable(),
  truncated: z.boolean(),
  note: z.enum(['preparing']).nullable(),
});
export type FeedKindTotal = z.infer<typeof feedKindTotalSchema>;

export const feedResponseSchema = z.object({
  cards: z.array(feedCardSchema),
  totals: z.array(feedKindTotalSchema),
  built_at: z.string().nullable(),
  next_refresh_at: z.string().nullable(),
  seen_at: z.string().nullable(),
  refresh_minutes: z.number().int(),
  depth_days: z.number().int(),
  cut: z.boolean(),
  grounds: groundsSchema,
});
export type FeedResponse = z.infer<typeof feedResponseSchema>;

export const feedDismissedSchema = z.object({ cards: z.array(feedCardSchema) });
export type FeedDismissed = z.infer<typeof feedDismissedSchema>;

/** The intervals and depths the person chooses among (`FEED_*_CHOICES`). */
export const FEED_REFRESH_MINUTES = [15, 30, 60, 240, 720, 1440] as const;
export const FEED_DEPTH_DAYS = [1, 7, 14, 30] as const;

export const feedPreferencesSchema = z.object({
  refresh_minutes: z.number().int(),
  depth_days: z.number().int(),
  hidden_kinds: z.array(feedKindSchema),
  grounds: groundsSchema,
  seen_at: z.string().nullable(),
});
export type FeedPreferences = z.infer<typeof feedPreferencesSchema>;

/** A card as the API names it to remove or put back. */
export interface FeedEntryRef {
  kind: FeedKind;
  item_key: string;
}
