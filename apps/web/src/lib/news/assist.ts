/**
 * Reading an answer of the News assistant: where it stands, what it cost, and which articles
 * each of its points rests on.
 *
 * An answer is a retained, paid record: reading it starts nothing. Its points quote the
 * articles they were written from; the articles a point names are the ones its quotations
 * come from, in the order they are cited, each once.
 */

import type { LLMUsage } from '@/types/llm-usage';
import {
  NEWS_CONTEXT_DIMENSIONS,
  type NewsAIInsight,
  type NewsAIPoint,
  type NewsAIQuote,
  type NewsAssistView,
  type NewsContextDimension,
  type NewsEvidenceArticle,
  type NewsJob,
  type NewsWebContext,
  type NewsWebSource,
} from '@/types/news';

/** Where an answer stands for its reader. */
export type NewsAssistPhase =
  /** Being written: asked, not answered yet. */
  | 'working'
  /** Written and still authorized: shown. */
  | 'ready'
  /** Written, but its articles changed or left: withheld by the server. */
  | 'stale'
  /** The act ended without an answer; a new attempt can be asked. */
  | 'failed'
  /** The act's outcome is unknown: asking again is a second paid act. */
  | 'uncertain';

/** What an act wrote, whichever act it is: the common answer, or a fact-check's own. */
function written(view: NewsAssistView): boolean {
  return Boolean(view.answer || view.claims || view.fact_check);
}

export function assistPhase(view: NewsAssistView): NewsAssistPhase {
  // The server sends an answer only for a written act whose articles are still the ones read.
  if (written(view) && !view.stale) return 'ready';
  switch (view.job.state) {
    case 'queued':
    case 'running':
      return 'working';
    case 'uncertain':
      // Nothing was written that could be withheld: the unknown outcome is what there is to say.
      return 'uncertain';
    case 'succeeded':
      return view.stale ? 'stale' : 'failed';
    default:
      return 'failed';
  }
}

/** Whether an act that ended without an answer may be asked again as the same act. */
export function assistRetryable(view: NewsAssistView): boolean {
  // The server takes a new attempt of a failed or cancelled act only, once its cost is settled.
  return (view.job.state === 'failed' || view.job.state === 'cancelled') && view.job.usage.final;
}

/**
 * What an act cost, in the shape the application shows a cost in; `null` until every call is
 * settled (an unknown usage is never shown as zero).
 */
export function assistUsage(job: NewsJob): LLMUsage | null {
  const { usage } = job;
  if (!usage.final) return null;
  return {
    // The provider counts cache reads inside its input: they are shown apart, once.
    tokens_in: Math.max(0, usage.input_tokens - usage.cache_read_tokens),
    tokens_out: usage.output_tokens,
    tokens_cache: usage.cache_read_tokens,
    cost_eur: Number(usage.billed_eur),
    model_name: null,
  };
}

/** The articles a set of quotations comes from: each once, in the order they are cited. */
export function quotedArticles(
  quotes: readonly NewsAIQuote[],
  sources: readonly NewsEvidenceArticle[]
): NewsEvidenceArticle[] {
  const seen = new Set<number>();
  const found: NewsEvidenceArticle[] = [];
  for (const quote of quotes) {
    if (seen.has(quote.article)) continue;
    seen.add(quote.article);
    const source = sources.find(item => item.id === quote.article);
    if (source) found.push(source);
  }
  return found;
}

/** The public pages a set of quotations comes from: each once, in the order they are cited. */
export function quotedPages(
  quotes: readonly NewsAIQuote[],
  web: NewsWebContext | null | undefined
): NewsWebSource[] {
  const pages = web?.sources ?? [];
  const seen = new Set<number>();
  const found: NewsWebSource[] = [];
  for (const quote of quotes) {
    if (seen.has(quote.article)) continue;
    seen.add(quote.article);
    const page = pages.find(item => item.id === quote.article);
    if (page) found.push(page);
  }
  return found;
}

/**
 * The three parts of an explanation, in reading order (owner, 2026-12-02): the context of
 * the subject, the subject itself as the article tells it, then where it may lead.
 */
export const EXPLANATION_PARTS = ['context', 'article', 'outlook'] as const;
export type NewsExplanationPart = (typeof EXPLANATION_PARTS)[number];

/** One part of an explanation: what it quotes, then what the model adds of its own. */
export interface NewsExplanationGroup {
  part: NewsExplanationPart;
  points: NewsAIPoint[];
  insights: NewsAIInsight[];
}

/** The part the model's own words belong to: what it knows is context, what it foresees is outlook. */
const INSIGHT_PART: Record<NewsAIInsight['kind'], NewsExplanationPart> = {
  knowledge: 'context',
  between_lines: 'article',
  impact: 'outlook',
  scenario: 'outlook',
  to_watch: 'outlook',
  expert_view: 'outlook',
};

/**
 * An explanation under the part each of its pieces belongs to: the subject's context (what
 * the web says around it, then what the model knows), what the article says and means, and
 * where it may lead (what the texts support, then the scenarios the model foresees). A point
 * of any other kind is the article's: nothing written is ever dropped by its label.
 */
export function explanationParts(
  points: readonly NewsAIPoint[],
  insights: readonly NewsAIInsight[] = []
): NewsExplanationGroup[] {
  const partOf = (point: NewsAIPoint): NewsExplanationPart =>
    point.kind === 'context' || point.kind === 'outlook' ? point.kind : 'article';
  return EXPLANATION_PARTS.map(part => ({
    part,
    points: points.filter(point => partOf(point) === part),
    insights: insights.filter(insight => INSIGHT_PART[insight.kind] === part),
  })).filter(group => group.points.length > 0 || group.insights.length > 0);
}

/** A dimension as listed; none, or another word, is `other`. */
export function dimensionOf(word: string | null | undefined): NewsContextDimension {
  return NEWS_CONTEXT_DIMENSIONS.find(dimension => dimension === word) ?? 'other';
}

/** One dimension of a subject's context: what pages say of it, then what the model knows. */
export interface NewsContextDimensionGroup {
  dimension: NewsContextDimension;
  points: NewsAIPoint[];
  insights: NewsAIInsight[];
}

/**
 * A subject's context by the dimension each piece tells (the owner's method, 2026-12-05), in
 * the listed order — history before politics before the economy… —, a piece that names none
 * under `other`, last. Nothing is dropped: every piece is under exactly one dimension.
 */
export function contextByDimension(
  points: readonly NewsAIPoint[],
  insights: readonly NewsAIInsight[] = []
): NewsContextDimensionGroup[] {
  return NEWS_CONTEXT_DIMENSIONS.map(dimension => ({
    dimension,
    points: points.filter(point => dimensionOf(point.dimension) === dimension),
    insights: insights.filter(insight => dimensionOf(insight.dimension) === dimension),
  })).filter(group => group.points.length > 0 || group.insights.length > 0);
}

/** The blocks the information itself is told in, in their reading order. */
export const INFORMATION_BLOCKS = ['plain', 'reported', 'decoding'] as const;
export type NewsInformationBlock = (typeof INFORMATION_BLOCKS)[number];

/**
 * The information itself in its blocks: said plainly for a newcomer (`explanation`), what the
 * article states (`reported`, and any other kind of point so nothing is dropped), then decoded
 * for the expert (`decoding`).
 */
export function informationBlocks(
  points: readonly NewsAIPoint[]
): { block: NewsInformationBlock; points: NewsAIPoint[] }[] {
  const blockOf = (point: NewsAIPoint): NewsInformationBlock =>
    point.kind === 'explanation' ? 'plain' : point.kind === 'decoding' ? 'decoding' : 'reported';
  return INFORMATION_BLOCKS.map(block => ({
    block,
    points: points.filter(point => blockOf(point) === block),
  })).filter(group => group.points.length > 0);
}

/**
 * A full stop that more often closes an abbreviation than a sentence: a title or an initial
 * (« M. », « Dr. », « U.S. »), a short ordinal (« 3. Juli »). Read at the end of a piece.
 */
const ABBREVIATION_END =
  /(?:^|[\s(«“"'’.-])(?:\p{L}{1,3}|\d{1,2}|prof|dott|mlle|corp|capt|univ)\.["”»’')\]]*\s*$/iu;

/**
 * A text's sentences, for a reading that gives each its own line.
 *
 * The browser's own segmentation decides where a sentence may end; a break after what reads
 * as an abbreviation is not taken, since a line holding « M. » alone is worse than two
 * sentences sharing one. Where the browser cannot segment, the text stays one piece.
 */
export function sentencesOf(text: string, language: string): string[] {
  const whole = text.trim();
  if (!whole) return [];
  if (typeof Intl.Segmenter !== 'function') return [whole];
  const sentences: string[] = [];
  let held = '';
  for (const { segment } of new Intl.Segmenter(language, { granularity: 'sentence' }).segment(
    whole
  )) {
    held += segment;
    if (ABBREVIATION_END.test(held)) continue;
    if (held.trim()) sentences.push(held.trim());
    held = '';
  }
  if (held.trim()) sentences.push(held.trim());
  return sentences;
}

/** The kinds of point a comparison sorts its findings into, in reading order. */
export const COMPARISON_KINDS = ['agreement', 'difference', 'omission', 'reported'] as const;

/** A comparison's points under each kind it holds, kinds in reading order. */
export function pointsByKind(
  points: readonly NewsAIPoint[]
): { kind: NewsAIPoint['kind']; points: NewsAIPoint[] }[] {
  const order: readonly NewsAIPoint['kind'][] = [...COMPARISON_KINDS, 'explanation'];
  return order
    .map(kind => ({ kind, points: points.filter(point => point.kind === kind) }))
    .filter(group => group.points.length > 0);
}
