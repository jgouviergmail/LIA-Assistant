/** Independent reader wire examples; no producer implementation is invoked to invent expectations. */
import type { NewsArticleView, NewsPageData } from '../../src/types/news';
import { newsSource } from './news';

export const readingArticle = '7895b6ec-4975-44fd-85c3-349819c5b33b';
export const readingRevision = '697ebd8f-279a-440e-b63b-d1762764a09a';
/** Synthetic 20×50 portrait: no publisher asset or external fetch. */
export const readingPortrait = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAABQAAAAyCAIAAADTHmxxAAAARklEQVR4nO3QoQHAMBDDwFQzdM4OlikDY6ovtfgRPe+31zTGchXr8ORWLMOCrFiGBVmxDAuyYhkWZMUyLMiKZViQFct+DTtT2AGQEZs2XAAAAABJRU5ErkJggg==',
  'base64'
);
export const readingTitle = 'A patient observation of a changing ocean';
export const readingText =
  'The researchers observed the same coastline for twelve years. These measurements describe this location; they do not establish a global trend.';
export const readingView: NewsArticleView = {
  has_image: false,
  ref: { article_id: readingArticle, revision_id: readingRevision },
  metadata: {
    language: 'en',
    title: readingTitle,
    preview: 'A new study reports a complete series of local measurements.',
    preview_truncated: false,
    blocks: [],
    content_kind: 'full',
    translated_at: '2026-12-01T10:00:00Z',
  },
  body: {
    language: 'en',
    title: readingTitle,
    preview: '',
    preview_truncated: false,
    blocks: [{ id: 'ocean', kind: 'paragraph', text: readingText }],
    content_kind: 'full',
    translated_at: '2026-12-01T10:00:00Z',
  },
  preparations: {
    metadata: { state: 'ready', job_id: null, has_view: true },
    body: { state: 'ready', job_id: null, has_view: true },
  },
  source_label: 'Public Science',
  authors: ['Ada Example'],
  source_url: 'https://science.example/ocean',
  source_language: 'fr',
  published_at: '2026-12-01T08:30:00Z',
  modified_at: null,
  content_kind: 'full',
  state_version: 0,
  is_read: false,
  updated_since_read: false,
  saved_id: null,
  categories: [],
  commercial: null,
};
export const readingPage: NewsPageData = {
  language: 'en',
  total: 1,
  unread: 1,
  unsearchable: 0,
  untranslatable: 0,
  unlabelled: 0,
  set_aside: 0,
  by_source: { [newsSource.id]: 1 },
  by_translation: { ready: 1 },
  snapshot_at: '2026-12-01T10:00:00Z',
  selection_version: 'fixture-one',
  next_cursor: null,
  items: [
    {
      id: readingArticle,
      has_image: false,
      has_source: true,
      ref: readingView.ref,
      subscription_id: newsSource.id,
      source_label: 'Public Science',
      title: readingTitle,
      preview: 'A new study reports a complete series of local measurements.',
      figures_to_check: [],
      translation: 'ready',
      published_at: '2026-12-01T08:30:00Z',
      first_seen_at: '2026-12-01T09:00:00Z',
      content_kind: 'full',
      source_language: 'fr',
      is_read: false,
      updated_since_read: false,
      state_version: 0,
      saved_id: null,
      categories: [],
      commercial: null,
      order_at: '2026-12-01T08:30:00Z',
    },
  ],
};
