'use client';

/**
 * An answer of the News assistant, as a reader reads it (owner, 2026-12-01 and 2026-12-02).
 *
 * Each kind of answer has the shape of what it is:
 *
 * - « the essentials » (a digest): a briefing — one line per sentence, beside the picture of
 *   the article the point rests on, with the sources it names;
 * - « in brief »: the article's facts and figures, as a list;
 * - « explain » (the owner's method, 2026-12-05): three parts — the subject's context, by
 *   the dimension each piece tells (history, politics, the economy…: what public searches found
 *   around it, each point naming the page it comes from, opened outside LIA); the information
 *   itself, said plainly for a newcomer, as the article states it, then decoded for the expert;
 *   and where it may lead — then one sentence on what became of the research. What the MODEL
 *   adds of its own (what it knows, its reading between the lines, the consequences and
 *   scenarios it foresees, what to follow, its expert view) stands apart from what is quoted,
 *   in a frame that says whose words these are;
 * - a comparison: its points under what the sources agree on, where they differ and what one
 *   leaves out;
 * - an answer to a question: its paragraphs.
 *
 * The literal quotations stay one press away (« the passages »): they are the proof, not the
 * reading. Under the answer: what it was written from, when, and what it cost — on one line.
 *
 * Every word is drawn as text: neither a publisher's nor a model's markup is interpreted, and
 * a page's address is a link only when a browser may open it. An article's title or passage
 * whose translation holds a figure to check says so beside it (`QuotedFigureSign`); a public
 * page's words were never translated here.
 */

import Link from 'next/link';
import { useId, useState, type ComponentType } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { LLMUsageBadge } from '@/components/ui/llm-usage-badge';
import { useAuth } from '@/hooks/useAuth';
import type { Language } from '@/i18n/settings';
import { accountTimezone } from '@/lib/account-timezone';
import { formatDate, formatNumber } from '@/lib/format';
import {
  BrainCircuit,
  CheckCheck,
  CircleOff,
  Coins,
  Cpu,
  ExternalLink,
  FlaskConical,
  Gavel,
  Globe,
  Globe2,
  History,
  Landmark,
  Layers,
  Leaf,
  Lightbulb,
  Newspaper,
  Palette,
  Quote,
  ScanSearch,
  Split,
  Telescope,
  Users,
  type LucideIcon,
} from '@/lib/icons';
import {
  assistUsage,
  contextByDimension,
  explanationParts,
  informationBlocks,
  pointsByKind,
  quotedArticles,
  quotedPages,
  type NewsExplanationGroup,
  type NewsExplanationPart,
  type NewsInformationBlock,
} from '@/lib/news/assist';
import { newsArticleHref } from '@/lib/news/navigation';
import { cn } from '@/lib/utils';
import { openableUrl } from '@/lib/web-address';
import {
  NEWS_TITLE_BLOCK,
  type NewsAIInsight,
  type NewsAIPoint,
  type NewsAIQuote,
  type NewsAssistView,
  type NewsContextDimension,
} from '@/types/news';
import { NewsBriefPoint } from './NewsBriefPoint';
import { QuotedFigureSign } from './NewsFigureSign';

const KIND_ICONS: Record<NewsAIPoint['kind'], LucideIcon> = {
  agreement: CheckCheck,
  difference: Split,
  omission: CircleOff,
  reported: Quote,
  explanation: Lightbulb,
  decoding: ScanSearch,
  context: Globe,
  outlook: Telescope,
};
const PART_ICONS: Record<NewsExplanationPart, LucideIcon> = {
  article: Newspaper,
  context: Globe,
  outlook: Telescope,
};
const DIMENSION_ICONS: Record<NewsContextDimension, LucideIcon> = {
  historical: History,
  political: Landmark,
  geopolitical: Globe2,
  economic: Coins,
  social: Users,
  technological: Cpu,
  scientific: FlaskConical,
  legal: Gavel,
  environmental: Leaf,
  cultural: Palette,
  other: Layers,
};
const BLOCK_ICONS: Record<NewsInformationBlock, LucideIcon> = {
  plain: Lightbulb,
  reported: Quote,
  decoding: ScanSearch,
};
/** The model's own words, in their reading order whatever order it wrote them in. */
const INSIGHT_ORDER: readonly NewsAIInsight['kind'][] = [
  'knowledge',
  'between_lines',
  'impact',
  'scenario',
  'to_watch',
  'expert_view',
];
const CHIP =
  'inline-flex min-h-7 max-w-full items-center gap-1.5 rounded-full border bg-background px-2.5 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';
/**
 * A source's name beside its sign: the name gives way first, down to a few letters; past that
 * the sign takes the line below, never the name's place.
 */
const SOURCE_ROW = 'flex min-w-0 max-w-full flex-wrap items-center gap-x-1.5 gap-y-0.5';
const SOURCE_NAME = 'min-w-0 max-w-max flex-[1_1_8rem]';

/** What every layout of an answer is given. */
interface LayoutProps {
  value: NewsAssistView;
  lng: Language;
  /** Whether the literal quotations are shown under each point. */
  passages: boolean;
}

/** The articles a point rests on, each a link to it; a single-article answer names none. */
function PointSources({
  quotes,
  value,
  lng,
}: {
  quotes: readonly NewsAIQuote[];
  value: NewsAssistView;
  lng: Language;
}) {
  const { t } = useTranslation();
  if (value.sources.length < 2) return null;
  const cited = quotedArticles(quotes, value.sources);
  if (cited.length === 0) return null;
  return (
    <ul aria-label={t('news.ai.sources')} className="flex flex-wrap gap-1.5">
      {cited.map(article => (
        // Its source AND its title: two articles of one publisher are two different links.
        <li key={article.id} className={cn(SOURCE_ROW, 'sm:max-w-[24rem]')}>
          <Link
            href={newsArticleHref(lng, article.ref)}
            prefetch={false}
            title={article.title}
            className={cn(CHIP, SOURCE_NAME)}
          >
            <span className="shrink-0 font-medium">{article.source_label}</span>{' '}
            <span aria-hidden="true">·</span> <span className="truncate">{article.title}</span>
          </Link>
          <QuotedFigureSign article={article} block={NEWS_TITLE_BLOCK} />
        </li>
      ))}
    </ul>
  );
}

/** The public pages a point of context rests on: each opens outside LIA, in a new tab. */
function PageSources({ quotes, value }: { quotes: readonly NewsAIQuote[]; value: NewsAssistView }) {
  const { t } = useTranslation();
  const pages = quotedPages(quotes, value.web);
  if (pages.length === 0) return null;
  return (
    <ul aria-label={t('news.ai.web.pages')} className="flex flex-wrap gap-1.5">
      {pages.map(page => {
        const href = openableUrl(page.url);
        const words = (
          <>
            <span className="shrink-0 font-medium">{page.site}</span>{' '}
            <span aria-hidden="true">·</span> <span className="truncate">{page.title}</span>
          </>
        );
        return (
          <li key={page.id} className="min-w-0 max-w-full sm:max-w-[24rem]">
            {href ? (
              <a
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                title={page.title}
                className={CHIP}
              >
                {words}
                <ExternalLink className="size-3 shrink-0" aria-hidden="true" />
                <span className="sr-only">{t('news.ai.web.new_tab')}</span>
              </a>
            ) : (
              // An address no browser should open is named, never linked.
              <span className={CHIP}>{words}</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Who wrote a quoted passage, when the answer rests on more than its one article. */
function quoteOrigin(quote: NewsAIQuote, value: NewsAssistView): string | null {
  const pages = value.web?.sources ?? [];
  const page = pages.find(item => item.id === quote.article);
  if (page) return page.site;
  if (value.sources.length < 2 && pages.length === 0) return null;
  return value.sources.find(item => item.id === quote.article)?.source_label ?? null;
}

/**
 * The literal passages a point quotes, with the article or the page each comes from. A passage
 * of a translated block holding a figure to check says so: a proof is read as it is shown.
 */
function Passages({ quotes, value }: { quotes: readonly NewsAIQuote[]; value: NewsAssistView }) {
  return (
    // Above a row's stretched link: a quotation is read and selected, it opens nothing.
    <ul className="relative z-10 space-y-1.5">
      {quotes.map((quote, index) => {
        const origin = quoteOrigin(quote, value);
        return (
          <li
            key={`${quote.article}:${quote.block}:${index}`}
            className="rounded-lg border bg-background px-3 py-2 text-sm"
          >
            <q className="italic leading-relaxed text-foreground/90">{quote.quote}</q>{' '}
            <QuotedFigureSign
              article={value.sources.find(item => item.id === quote.article)}
              block={quote.block}
              className="align-middle"
            />
            {origin ? (
              <span className="mt-0.5 block text-xs text-muted-foreground">{origin}</span>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

function Point({ point, value, lng, passages }: LayoutProps & { point: NewsAIPoint }) {
  return (
    <li className="space-y-1.5">
      <p className="whitespace-pre-wrap leading-relaxed">{point.text}</p>
      <PointSources quotes={point.quotes} value={value} lng={lng} />
      <PageSources quotes={point.quotes} value={value} />
      {passages ? <Passages quotes={point.quotes} value={value} /> : null}
    </li>
  );
}

/** An answer to a question: its paragraphs, in order. */
function Paragraphs({ value, lng, passages }: LayoutProps) {
  return (
    <ul className="space-y-3">
      {(value.answer?.points ?? []).map((point, index) => (
        <Point key={index} point={point} value={value} lng={lng} passages={passages} />
      ))}
    </ul>
  );
}

/** The sources a line of the briefing names: each opens its article. */
function BriefSources({
  quotes,
  value,
  lng,
}: Omit<LayoutProps, 'passages'> & {
  quotes: readonly NewsAIQuote[];
}) {
  const { t } = useTranslation();
  const cited = quotedArticles(quotes, value.sources);
  if (cited.length === 0) return null;
  // Two articles of one publisher read as one name twice: those show their title too.
  const shared = (label: string) => cited.filter(other => other.source_label === label).length > 1;
  return (
    <ul
      aria-label={t('news.ai.sources')}
      className="relative z-10 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-muted-foreground"
    >
      {cited.map((article, index) => (
        <li key={article.id} className={SOURCE_ROW}>
          <span className={cn('flex items-center gap-1.5', SOURCE_NAME)}>
            {index > 0 ? <span aria-hidden="true">·</span> : null}
            <Link
              href={newsArticleHref(lng, article.ref)}
              prefetch={false}
              // Every link says its article: the publisher is read, the title is its name.
              aria-label={`${article.source_label}, ${article.title}`}
              title={article.title}
              className="flex min-w-0 max-w-[18rem] items-baseline gap-1 rounded-sm transition-colors hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <span className="shrink-0 font-medium">{article.source_label}</span>
              {shared(article.source_label) ? (
                <>
                  {' '}
                  <span className="truncate">{article.title}</span>
                </>
              ) : null}
            </Link>
          </span>
          <QuotedFigureSign article={article} block={NEWS_TITLE_BLOCK} />
        </li>
      ))}
    </ul>
  );
}

/** « The essentials »: one line per sentence, beside the picture of the point's article. */
function Brief({ value, lng, passages }: LayoutProps) {
  return (
    // Two columns where the answer's own box is wide: the feed stays on the first screen.
    <ul className="grid gap-x-6 gap-y-1 @3xl:grid-cols-2">
      {(value.answer?.points ?? []).map((point, index) => {
        const [first] = quotedArticles(point.quotes, value.sources);
        return (
          <NewsBriefPoint
            key={index}
            text={point.text}
            reference={first?.ref ?? null}
            hasImage={first?.has_image ?? null}
            lng={lng}
          >
            <BriefSources quotes={point.quotes} value={value} lng={lng} />
            {passages ? <Passages quotes={point.quotes} value={value} /> : null}
          </NewsBriefPoint>
        );
      })}
    </ul>
  );
}

/** « In brief »: the facts and figures the article states, one per line. */
function Facts({ value, lng, passages }: LayoutProps) {
  return (
    <ul className="space-y-2.5">
      {(value.answer?.points ?? []).map((point, index) => (
        <li key={index} className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-2.5">
          <span aria-hidden="true" className="mt-[0.55em] size-1.5 rounded-full bg-primary" />
          <div className="min-w-0 space-y-1.5">
            <p className="whitespace-pre-wrap leading-relaxed">{point.text}</p>
            <PointSources quotes={point.quotes} value={value} lng={lng} />
            {passages ? <Passages quotes={point.quotes} value={value} /> : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

/**
 * What the model adds of its own to a part: set apart from what is quoted, under words that
 * say whose these are and what they are worth. ONE frame per part (owner request 2026-12-18:
 * five frames in a row read as a wall), each kind inside it under its own words and its own
 * limit, since each kind has its limit.
 */
function Insights({ items }: { items: readonly NewsAIInsight[] }) {
  const { t } = useTranslation();
  const kinds = INSIGHT_ORDER.filter(kind => items.some(item => item.kind === kind));
  return (
    <div className="divide-y divide-dashed rounded-lg border border-dashed bg-background">
      {kinds.map(kind => (
        <div
          key={kind}
          role="group"
          aria-label={t(`news.ai.insights.${kind}`)}
          className="space-y-1.5 px-3 py-2.5"
        >
          <p className="flex items-center gap-1.5 text-xs font-semibold">
            <BrainCircuit className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
            {t(`news.ai.insights.${kind}`)}
          </p>
          <ul className="space-y-1.5">
            {items
              .filter(item => item.kind === kind)
              .map((item, index) => (
                <li key={index} className="whitespace-pre-wrap leading-relaxed">
                  {item.text}
                </li>
              ))}
          </ul>
          <p className="text-xs leading-relaxed text-muted-foreground">
            {t(`news.ai.insights.${kind}_note`)}
          </p>
        </div>
      ))}
    </div>
  );
}

/** A group of points under its heading, then what the model adds of its own to it. */
function Group({
  icon: Icon,
  title,
  points,
  insights = [],
  ...layout
}: LayoutProps & {
  icon: LucideIcon;
  title: string;
  points: readonly NewsAIPoint[];
  insights?: readonly NewsAIInsight[];
}) {
  return (
    <section className="space-y-2">
      <h4 className="flex items-center gap-2 text-sm font-semibold">
        <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {title}
      </h4>
      {points.length > 0 ? (
        <ul className="space-y-3">
          {points.map((point, index) => (
            <Point key={index} point={point} {...layout} />
          ))}
        </ul>
      ) : null}
      {insights.length > 0 ? <Insights items={insights} /> : null}
    </section>
  );
}

/** What became of an explanation's public search: said, whatever it found. */
function WebNote({ value, quoted }: { value: NewsAssistView; quoted: boolean }) {
  const { t } = useTranslation();
  const web = value.web;
  if (!web) return null;
  // Pages were read and none bore on the article: said apart from « nothing found ».
  const outcome = web.status === 'used' && !quoted ? 'unquoted' : web.status;
  return (
    <p className="flex items-start gap-2 rounded-lg border bg-background px-3 py-2 text-xs leading-relaxed text-muted-foreground">
      <Globe className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
      <span>
        {t(`news.ai.web.${outcome}`, {
          count: web.sources.length,
          provider: web.provider ? t(`news.ai.web.providers.${web.provider}`) : '',
        })}
      </span>
    </p>
  );
}

/**
 * A part's sub-heading: a dimension of the context, a block of the information. Read in the
 * text's own colour and case (owner request 2026-12-18): small grey capitals were skimmed over.
 */
function SubHeading({ icon: Icon, title }: { icon: LucideIcon; title: string }) {
  return (
    <h5 className="flex items-center gap-1.5 text-sm font-semibold">
      <Icon className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
      {title}
    </h5>
  );
}

/** Points, then what the model adds of its own to them. */
function Pieces({
  points,
  insights = [],
  ...layout
}: LayoutProps & { points: readonly NewsAIPoint[]; insights?: readonly NewsAIInsight[] }) {
  return (
    <>
      {points.length > 0 ? (
        <ul className="space-y-3">
          {points.map((point, index) => (
            <Point key={index} point={point} {...layout} />
          ))}
        </ul>
      ) : null}
      {insights.length > 0 ? <Insights items={insights} /> : null}
    </>
  );
}

/** Points under a sub-heading, then what the model adds of its own to them. */
function SubGroup({
  icon,
  title,
  plain = false,
  ...pieces
}: LayoutProps & {
  icon: LucideIcon;
  title: string;
  points: readonly NewsAIPoint[];
  insights?: readonly NewsAIInsight[];
  /** Said for a newcomer: set on a tinted ground, read first. */
  plain?: boolean;
}) {
  return (
    <div className={plain ? 'space-y-2 rounded-lg bg-primary/5 px-3 py-2.5' : 'space-y-2'}>
      <SubHeading icon={icon} title={title} />
      <Pieces {...pieces} />
    </div>
  );
}

/**
 * One part of an explanation: the context by its dimensions, the information in its blocks
 * with the model's reading between the lines, the outlook with the model's own views.
 */
function ExplanationPart({ group, ...layout }: LayoutProps & { group: NewsExplanationGroup }) {
  const { t } = useTranslation();
  const Icon = PART_ICONS[group.part];
  let body;
  if (group.part === 'context') {
    const dimensions = contextByDimension(group.points, group.insights);
    // « Other angles » is other than a named dimension: a context naming none (an answer
    // written before 2026-12-05) reads as it did, without a sub-heading.
    body = dimensions.some(({ dimension }) => dimension !== 'other') ? (
      dimensions.map(dimension => (
        <SubGroup
          key={dimension.dimension}
          icon={DIMENSION_ICONS[dimension.dimension]}
          title={t(`news.ai.dimensions.${dimension.dimension}`)}
          points={dimension.points}
          insights={dimension.insights}
          {...layout}
        />
      ))
    ) : (
      <Pieces points={group.points} insights={group.insights} {...layout} />
    );
  } else if (group.part === 'article') {
    body = (
      <>
        {informationBlocks(group.points).map(block => (
          <SubGroup
            key={block.block}
            icon={BLOCK_ICONS[block.block]}
            title={t(`news.ai.explanation.${block.block}`)}
            points={block.points}
            plain={block.block === 'plain'}
            {...layout}
          />
        ))}
        {group.insights.length > 0 ? <Insights items={group.insights} /> : null}
      </>
    );
  } else {
    body = <Pieces points={group.points} insights={group.insights} {...layout} />;
  }
  return (
    // Each part a section of its own, under a rule: the three parts read as three, not as
    // one column of paragraphs (owner request 2026-12-18).
    <section className="space-y-3 border-t pt-4 first:border-t-0 first:pt-0">
      <h4 className="flex items-center gap-2 text-base font-semibold">
        <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {t(`news.ai.parts.${group.part}`)}
      </h4>
      {body}
    </section>
  );
}

/**
 * « Explain »: the subject's context by its dimensions, the information said plainly then
 * decoded, and where it may lead (the owner's method, 2026-12-05).
 */
function Explanation(layout: LayoutProps) {
  const answer = layout.value.answer;
  const parts = explanationParts(answer?.points ?? [], answer?.insights ?? []);
  return (
    <div className="space-y-5">
      {parts.map(group => (
        <ExplanationPart key={group.part} group={group} {...layout} />
      ))}
      {/* Whether a PAGE was quoted: the model's own words on the context quote none. */}
      <WebNote
        value={layout.value}
        quoted={parts.some(group => group.part === 'context' && group.points.length > 0)}
      />
    </div>
  );
}

/** A comparison: its points under what the sources agree on, differ on, or leave out. */
function Comparison(layout: LayoutProps) {
  const { t } = useTranslation();
  return (
    <div className="space-y-4">
      {pointsByKind(layout.value.answer?.points ?? []).map(group => (
        <Group
          key={group.kind}
          icon={KIND_ICONS[group.kind]}
          title={t(`news.ai.kinds.${group.kind}`)}
          points={group.points}
          {...layout}
        />
      ))}
    </div>
  );
}

/** The shape each kind of answer is read in; any other is read as paragraphs. */
const LAYOUTS: Partial<Record<NewsAssistView['action'], ComponentType<LayoutProps>>> = {
  digest: Brief,
  summarize: Facts,
  explain: Explanation,
  compare: Comparison,
};

/** What the answer was written from, when, and what it cost. */
export function NewsAssistFacts({ value, lng }: { value: NewsAssistView; lng: Language }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const usage = assistUsage(value.job);
  const partial = value.total_articles > value.covered_articles;
  return (
    <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-px-10 text-muted-foreground">
      <span>
        {t(partial ? 'news.ai.facts.from_part' : 'news.ai.facts.from', {
          count: value.covered_articles,
          total: formatNumber(value.total_articles, lng),
        })}
      </span>
      <time dateTime={value.created_at}>
        {formatDate(value.created_at, lng, {
          dateStyle: 'medium',
          timeStyle: 'short',
          timeZone: accountTimezone(user),
        })}
      </time>
      {usage ? (
        <LLMUsageBadge usage={usage} label={t('news.ai.facts.cost')} />
      ) : (
        <span>{t('news.ai.facts.cost_pending')}</span>
      )}
    </p>
  );
}

/**
 * A written answer. `quiet` leaves the facts line to the caller (a card that says them
 * elsewhere).
 */
export function NewsAssistAnswer({
  value,
  lng,
  quiet = false,
}: {
  value: NewsAssistView;
  lng: Language;
  quiet?: boolean;
}) {
  const { t } = useTranslation();
  const passagesId = useId();
  // The answer whose passages are open: another answer drawn here starts folded.
  const [opened, setOpened] = useState<string | null>(null);
  const passages = opened === value.job.job_id;
  const answer = value.answer;
  if (!answer) return null;
  const quoted = answer.points.some(point => point.quotes.length > 0);
  const Layout = LAYOUTS[value.action] ?? Paragraphs;
  return (
    // A container: a layout reads the answer's own width, not the window's.
    <div className="@container min-w-0 space-y-3 break-words [overflow-wrap:anywhere]">
      {answer.absent ? (
        <p className="leading-relaxed text-muted-foreground">{t('news.ai.absent')}</p>
      ) : (
        <div id={passagesId}>
          <Layout value={value} lng={lng} passages={passages} />
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        {quiet ? <span /> : <NewsAssistFacts value={value} lng={lng} />}
        {quoted ? (
          <Button
            variant="ghost"
            size="sm"
            aria-expanded={passages}
            aria-controls={passagesId}
            onClick={() => setOpened(passages ? null : value.job.job_id)}
            className="-mr-2 text-xs text-muted-foreground"
          >
            <Quote aria-hidden="true" />
            {t(passages ? 'news.ai.passages_hide' : 'news.ai.passages_show')}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
