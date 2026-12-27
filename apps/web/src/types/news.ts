/** News wire contracts: private records, immutable references and explicit preparation outcomes. */
import type { NewsCategory } from '@/lib/news/categories';

export type NewsSourceKind = 'rss' | 'atom' | 'json_feed' | 'html_listing';
export type NewsSourceState =
  'unread' | 'healthy' | 'empty' | 'degraded' | 'blocked' | 'unsupported' | 'expired';

export interface NewsPreferences {
  version: number;
  enabled: boolean;
  frequency_minutes: number | null;
  digest_enabled: boolean;
  topics_enabled: boolean;
  grouping_enabled: boolean;
  /** File the account's articles under categories, where the instance offers it. */
  categories_enabled: boolean;
  /** Set advertising and sponsored articles aside from every reading of the feed. */
  curation_enabled: boolean;
  /** The categories « my categories » selects. */
  favourite_categories: NewsCategory[];
  topics_max: number;
  retention_days: number;
  tombstone_days: number;
  sweep_seconds: number;
  account_daily_eur: string;
}
export type NewsPreferencesPatch = Partial<Omit<NewsPreferences, 'version'>>;
export interface NewsLimits {
  sources: number;
  topics: number;
  topics_max_bound: number;
  retention_max_days: number;
  sweep_min_seconds: number;
  sweep_max_seconds: number;
  account_daily_max_eur: string;
  terms_per_topic: number;
  /** A topic term this short matches a whole word only; a longer one, where a word starts. */
  topic_whole_word_characters: number;
  label_characters: number;
  source_url_characters: number;
  frequency_min_minutes: number;
  frequency_max_minutes: number;
  frequency_default_minutes: number;
  saved_articles: number;
  saved_bytes: number;
  retention_days: number;
  search_characters: number;
  page_size: number;
  account_daily_eur: string;
  background_share: string;
  optional_share: string;
  comparison_articles?: number;
  question_characters?: number;
  /** How many articles « sum up » reads at most: a page's, at its longest. */
  point_articles?: number;
  assist_evidence_bytes?: number;
  /** How many hours back « the essentials » read: the feed's day. */
  assist_day_hours?: number;
  /** How many public pages an explanation's research keeps at most. */
  assist_web_sources?: number;
  /** How many searches an explanation makes around its article, one per angle. */
  assist_web_searches?: number;
  /** Whether this instance files articles under categories and judges advertising now. */
  labelling?: boolean;
  /** How many articles are judged per account and day at most. */
  labelling_daily_articles?: number;
}
export interface NewsSource {
  id: string;
  source_id: string;
  version: number;
  label: string;
  url: string;
  kind: NewsSourceKind;
  paused: boolean;
  frequency_minutes: number | null;
  state: NewsSourceState;
  last_attempt_at: string | null;
  last_success_at: string | null;
  retry_at: string | null;
  article_count: number;
  refresh_requested_at: string | null;
}
export type NewsSourcePatch = Partial<
  Pick<NewsSource, 'paused' | 'frequency_minutes'> & { label: string | null }
>;
export interface NewsTopicRules {
  enabled: boolean;
  label: string;
  include: string[];
  exclude: string[];
  subscription_ids: string[];
}
export interface NewsTopic {
  id: string;
  version: number;
  rules: NewsTopicRules;
}
export interface NewsSourceCandidate {
  receipt: string;
  url: string;
  kind: NewsSourceKind;
  article_count: number;
  expires_at: string;
  samples: { url: string; published_at: string | null }[];
}
export interface NewsDiscovery {
  status: 'ready' | 'multiple' | 'blocked' | 'unavailable' | 'unsupported' | 'timed_out';
  candidates: NewsSourceCandidate[];
  attempted_candidates: number;
  limited: boolean;
}

export type NewsContentRef =
  | { article_id: string; revision_id: string; saved_id?: null }
  | { saved_id: string; article_id?: null; revision_id?: null };
export type NewsContentKind = 'full' | 'excerpt' | 'unavailable';
export type NewsTranslationPart = 'metadata' | 'body';
export type NewsJobState =
  'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled' | 'uncertain' | 'alias';
export interface NewsQuery {
  surface?: 'feed' | 'saved';
  topics_only?: boolean;
  source_ids?: string[];
  topic_ids?: string[];
  /** Articles filed under any of these. */
  categories?: NewsCategory[];
  /** Articles filed under any of the account's favourite categories. */
  my_categories?: boolean;
  /** The articles judged advertising, instead of the regular selection. */
  set_aside?: boolean;
  search?: string | null;
  read?: 'all' | 'read' | 'unread';
  hidden?: boolean;
  translation?: 'all' | 'ready' | 'pending' | 'unavailable';
  content_kind?: NewsContentKind | null;
  source_language?: string | null;
  since?: string | null;
  until?: string | null;
  order?: 'newest' | 'oldest';
  limit?: number;
  cursor?: string | null;
}
/** A part of an article a list shows (the API's `NewsListedPart`). */
export type NewsListedPart = 'title' | 'preview';
export interface NewsItem {
  has_image: boolean | null;
  has_source: boolean;
  id: string;
  ref: NewsContentRef;
  subscription_id: string | null;
  source_label: string;
  title: string | null;
  preview: string | null;
  /**
   * The shown parts whose translation holds a figure its checks could not find in the
   * publisher's words: said beside the words (`NewsFigureSign`); empty when nothing is in doubt,
   * absent from an older API.
   */
  figures_to_check?: NewsListedPart[];
  translation: 'ready' | 'pending' | 'unavailable';
  published_at: string | null;
  first_seen_at: string;
  content_kind: NewsContentKind;
  source_language: string | null;
  is_read: boolean;
  updated_since_read: boolean;
  state_version: number;
  saved_id: string | null;
  /** What the article is filed under; empty while it is not judged. */
  categories: NewsCategory[];
  /** Judged advertising or sponsored content; null while it is not judged. */
  commercial: boolean | null;
  order_at: string;
}
export interface NewsPageData {
  language: string;
  items: NewsItem[];
  total: number;
  unread: number;
  /** Articles without words in the reader's language, excluded from text search. */
  unsearchable: number;
  /** Of those, the ones only the person can retry from the article (`untranslatedCounts`). */
  untranslatable: number;
  /** Readable articles not judged yet: no category can match them. */
  unlabelled: number;
  /** Advertising the account's curation set aside from this selection. */
  set_aside: number;
  by_source: Record<string, number>;
  by_translation: Record<string, number>;
  snapshot_at: string;
  selection_version: string;
  next_cursor: string | null;
}
export interface NewsBlock {
  id: string;
  kind: 'heading' | 'paragraph' | 'list_item' | 'quote' | 'caption';
  text: string;
}
/**
 * What the checks of a translation could not vouch for in one shown block, said beside it and
 * never in its place: a figure in doubt, with the publisher's own words, or words left in
 * another language than the reader's. The API's `NewsFigureMark` and `NewsLanguageMark`
 * (`test_news_marks_frontend_sync.py` holds the two to each other).
 */
export type NewsBlockMark =
  | { kind: 'figures'; block_id: string; original: string }
  | { kind: 'language'; block_id: string; language: string };
/** The mark of a figure in doubt alone: the only one an article read by an answer carries. */
export type NewsFigureMark = Extract<NewsBlockMark, { kind: 'figures' }>;
/** The blocks a view shows outside its body, as a mark names them. */
export const NEWS_TITLE_BLOCK = 'news_title';
export const NEWS_PREVIEW_BLOCK = 'news_preview';
export interface NewsLocaleView {
  language: string;
  title: string | null;
  preview: string;
  preview_truncated: boolean;
  blocks: NewsBlock[];
  content_kind: NewsContentKind;
  translated_at: string;
  treatment?: 'original' | 'translated' | 'mixed';
  /** Absent when nothing is in doubt. */
  marks?: NewsBlockMark[];
}
export interface NewsPreparation {
  state: 'waiting' | 'ready' | 'stale' | 'refused' | null;
  job_id: string | null;
  has_view: boolean;
}
export interface NewsArticleView {
  has_image: boolean;
  ref: NewsContentRef;
  metadata: NewsLocaleView | null;
  body: NewsLocaleView | null;
  preparations: Record<NewsTranslationPart, NewsPreparation>;
  source_label: string;
  authors: string[];
  source_url: string | null;
  source_language: string | null;
  published_at: string | null;
  modified_at: string | null;
  content_kind: NewsContentKind;
  state_version: number;
  is_read: boolean;
  updated_since_read: boolean;
  saved_id: string | null;
  /** What the article is filed under; empty while not judged, and on a kept copy. */
  categories: NewsCategory[];
  /** Judged advertising or sponsored content; null while it is not judged. */
  commercial: boolean | null;
}
export interface NewsUsage {
  reported_eur: string;
  billed_eur: string;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  final: boolean;
}
export interface NewsJob {
  replaces_job_id: string | null;
  job_id: string;
  state: NewsJobState;
  call_ids: string[];
  reserved_eur: string;
  usage: NewsUsage;
}
export interface NewsTranslationCommand {
  replacement?: { job_id: string; acknowledge_extra_cost: true };
  ref: NewsContentRef;
  part: NewsTranslationPart;
  command_id: string;
  retry_refused?: boolean;
}
export interface NewsStateView {
  version: number;
  read_revision_id: string | null;
  hidden: boolean;
}

/** What « mark all read » changed: the exact count, zero when everything was read already. */
export interface NewsReadAll {
  marked: number;
}

/** What a person asks explicitly; a digest is also written on a schedule (the feed's brief). */
export type NewsAssistAction =
  | 'summarize'
  | 'explain'
  | 'question'
  | 'compare'
  | 'digest'
  /** A fact-check's two acts: the article's testable claims, then their verdicts. */
  | 'claims'
  | 'fact_check';
export type NewsAutomaticAssist = 'digest' | 'classify' | 'group';
export interface NewsAssistCommand {
  command_id: string;
  action: NewsAssistAction;
  refs: NewsContentRef[];
  scope?: 'body' | 'preview';
  question?: string | null;
  /** The act that listed the claims a `fact_check` verifies; that act alone. */
  claims_job_id?: string;
  retry_job_id?: string;
  replacement?: { job_id: string; acknowledge_extra_cost: true };
}
export type NewsFactDomain = 'news' | 'statistics' | 'law' | 'science' | 'transparency' | 'climate';
/** What a passage of a reference source may establish, as the registry declares it. */
export type NewsFactNature = 'primary' | 'agency' | 'secondary' | 'comparison' | 'lead' | 'index';
export type NewsFactVerdictValue =
  'confirmed' | 'mostly_confirmed' | 'disputed' | 'mostly_false' | 'false' | 'unverifiable';
export type NewsFactConfidence = 'high' | 'medium' | 'low';
export interface NewsFactClaim {
  id: number;
  statement: string;
  kind: 'figure' | 'date' | 'place' | 'person' | 'quote' | 'event';
  block: string;
  /** The article's own words, as the article spells them. */
  quote: string;
  domains: NewsFactDomain[];
  sources: string[];
  queries: string[];
}
/**
 * What the article says that is no checked fact (owner's method, 2026-12-05): an opinion, an
 * assertion with nothing to back it, a loaded wording, an attempt to sway, an imprecision —
 * with the article's own words and why it is flagged. Never a verdict on its truth.
 */
export interface NewsFactSignal {
  kind: 'opinion' | 'unsupported' | 'loaded_wording' | 'influence' | 'imprecision';
  block: string;
  quote: string;
  why: string;
}
/** What a fact-check's first act admitted, with exact counts of what a check verifies. */
export interface NewsClaimsResult {
  language: string;
  claims: NewsFactClaim[];
  /** What the article says that is no fact to check; absent on a list made before them. */
  signals?: NewsFactSignal[];
  /** Signals the server set aside: words not in the article, a kind off the list. */
  signals_withdrawn?: number;
  /** Signals left out beyond the bound: the most telling are shown, the rest counted. */
  signals_cut?: number;
  /** How many claims one check verifies at most: the bound `unchecked` is counted against. */
  checked_max: number;
  listed: number;
  unchecked: number;
  withdrawn: number;
  capped: boolean;
}
export interface NewsFactDocument {
  id: number;
  claim: number;
  source: string;
  url: string;
  title: string;
  /** Whether the page itself was read, or only what the search showed of it. */
  read: 'page' | 'excerpt';
  blocks: { id: string; kind: string; text: string }[];
}
export interface NewsFactGap {
  claim: number;
  source: string;
  reason: 'search_failed' | 'no_result' | 'not_searched' | 'timed_out';
}
export interface NewsFactResearch {
  status: 'used' | 'empty' | 'unavailable' | 'disabled';
  provider: 'brave' | 'searxng' | null;
  searched_at: string | null;
  searches: number;
  documents: NewsFactDocument[];
  gaps: NewsFactGap[];
}
export interface NewsFactInputs {
  claims_job: string;
  claims: NewsFactClaim[];
  research: NewsFactResearch;
  /** What the first act flagged beside its claims, shown with the verdicts. */
  signals?: NewsFactSignal[];
  /** What the first act left out beyond the bound, said again beside the verdicts. */
  signals_cut?: number;
}
export interface NewsFactEvidence {
  document: number;
  block: string;
  /** The passage, as its page spells it. */
  quote: string;
  fact: string;
  value: string | null;
  /** Shown only when the page carries its year; `null` reads « undated ». */
  date: string | null;
}
export interface NewsFactVerdict {
  claim: number;
  verdict: NewsFactVerdictValue;
  /** What the model wrote; `null` when it wrote no verdict for this claim. */
  stated: NewsFactVerdictValue | null;
  /** Why the verdict says less than the model's. */
  lowered: 'no_evidence' | 'single_source' | 'no_answer' | null;
  evidence: NewsFactEvidence[];
  /** How many passages the server set aside (not found in their page, or not evidence). */
  withdrawn: number;
  context: string | null;
  confidence: NewsFactConfidence;
  confidence_stated: NewsFactConfidence | null;
  confidence_reason: string | null;
  unverified: string | null;
  /** The exact information as the kept passages state it, when there is one to give. */
  correction?: string | null;
}
export interface NewsFactCheckResult {
  language: string;
  verdicts: NewsFactVerdict[];
}
export interface NewsFactSource {
  key: string;
  name: string;
  nature: NewsFactNature;
  site: string;
}
export interface NewsAIQuote {
  article: number;
  block: string;
  quote: string;
}
/**
 * The dimensions an explanation's context is told by (the owner's method, 2026-12-05); the
 * server spells every one as listed, anything else as `other`.
 */
export const NEWS_CONTEXT_DIMENSIONS = [
  'historical',
  'political',
  'geopolitical',
  'economic',
  'social',
  'technological',
  'scientific',
  'legal',
  'environmental',
  'cultural',
  'other',
] as const;
export type NewsContextDimension = (typeof NEWS_CONTEXT_DIMENSIONS)[number];
export interface NewsAIPoint {
  /**
   * What a point is: what a source reports, what it means, what a comparison found, and —
   * in an explanation alone — what the web says around it (context), the article decoded for
   * the expert (decoding, 2026-12-05) and what may follow (outlook).
   */
  kind:
    | 'reported'
    | 'explanation'
    | 'decoding'
    | 'agreement'
    | 'difference'
    | 'omission'
    | 'context'
    | 'outlook';
  text: string;
  quotes: NewsAIQuote[];
  /** For a point of context: the dimension it tells; absent on an answer written before. */
  dimension?: string | null;
}
/**
 * What the model adds from itself to an explanation: the background it knows (`knowledge`),
 * its reading between the lines (`between_lines`), a possible consequence (`impact`), an
 * evolution it foresees (`scenario`), what to follow (`to_watch`) and its own view
 * (`expert_view`). Never a sourced point: it quotes nothing, and a screen always says whose
 * words these are.
 */
export interface NewsAIInsight {
  kind: 'knowledge' | 'between_lines' | 'impact' | 'scenario' | 'to_watch' | 'expert_view';
  text: string;
  /** For knowledge of the background: the dimension it tells. */
  dimension?: string | null;
}
export interface NewsAIAnswer {
  language: string;
  absent: boolean;
  points: NewsAIPoint[];
  /** The model's own additions to an explanation; absent on an answer written before them. */
  insights?: NewsAIInsight[];
  groups: { title: string; articles: number[]; quotes: NewsAIQuote[] }[];
  matches: {
    article: number;
    subject: string;
    score: number;
    reason: string;
    quotes: NewsAIQuote[];
  }[];
}
export interface NewsEvidenceArticle {
  id: number;
  ref: NewsContentRef;
  title: string;
  source_label: string;
  published_at: string | null;
  scope: 'preview' | 'full' | 'excerpt';
  blocks: NewsBlock[];
  /** Whether the article declared an illustration when it was read; absent on an older record. */
  has_image?: boolean;
  /** The publisher's host, when the article names its public address. */
  site?: string | null;
  /** The figures in doubt of the words it was read in; absent when there is none. */
  marks?: NewsFigureMark[];
}
/** A public page an explanation's search read: its words are quoted, its address is opened. */
export interface NewsWebSource {
  /** Its number among the answer's sources: after the articles', never one of theirs. */
  id: number;
  url: string;
  site: string;
  title: string;
  blocks: NewsBlock[];
  /** What the search that found it was made for; absent on a page read before the angles. */
  angle?: 'coverage' | 'background' | 'analysis' | 'outlook';
}
/** What an explanation's public search became: said, never read as « nothing to say ». */
export interface NewsWebContext {
  /** `omitted`: pages were found, and did not fit beside the article — a cut that is said. */
  status: 'used' | 'empty' | 'unavailable' | 'disabled' | 'omitted';
  provider: 'brave' | 'searxng' | null;
  query: string | null;
  /** Every search made, one per angle; absent on a record written before the angles. */
  queries?: string[];
  searched_at: string | null;
  sources: NewsWebSource[];
}
export interface NewsAssistView {
  job: NewsJob;
  action: NewsAssistAction | NewsAutomaticAssist;
  language: string;
  answer: NewsAIAnswer | null;
  stale: boolean;
  covered_articles: number;
  total_articles: number;
  sources: NewsEvidenceArticle[];
  /** An explanation's public search; absent for every other act and for a withheld answer. */
  web?: NewsWebContext | null;
  /** A fact-check's first act: the claims the server admitted. */
  claims?: NewsClaimsResult | null;
  /** A fact-check's second act: the claims it verified and what the sources returned. */
  fact?: NewsFactInputs | null;
  fact_check?: NewsFactCheckResult | null;
  /** The reference sources a fact-check chose, named and qualified by the server. */
  fact_sources?: NewsFactSource[];
  created_at: string;
}
export interface NewsAssistHistory {
  items: {
    job_id: string;
    action: NewsAssistAction;
    question: string | null;
    scope: 'body' | 'preview';
    state: NewsJobState;
    created_at: string;
  }[];
  total: number;
}
export interface NewsFeedAssist {
  action: NewsAutomaticAssist;
  current: NewsAssistView;
  previous: NewsAssistView | null;
}
