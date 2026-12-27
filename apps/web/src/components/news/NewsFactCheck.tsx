'use client';

/**
 * A fact-check of an article, as a reader reads it (owner's method, 2026-12-02).
 *
 * Two acts, two screens. The first lists the article's testable claims, each beside the
 * article's own words, and says exactly what a check will and will not verify. The second
 * gives each claim its verdict in the owner's format: the claim, the verdict, the evidence
 * (the fact established, its exact value, its date, its source with a link, primary or
 * not, read on its page or only as the search showed it), the context, the confidence, and
 * what stays unverified.
 *
 * What the SERVER decided is shown as such, apart from what the model wrote: a verdict or a
 * confidence it lowered says so and why, a passage it set aside is counted, a source that
 * gave nothing is named. Every word is drawn as text; a page's address is a link only when a
 * browser may open it.
 *
 * The owner's method (2026-12-05) adds what tells facts from the rest: the check opens on its
 * summary (verified, to correct, unverifiable, flagged), a verdict short of « confirmed » gives
 * the exact information its passages state, and what the article says that is no checked fact
 * — opinions, assertions with nothing to back them, loaded wording, attempts to sway,
 * imprecisions — is shown by kind, each with the article's own words and why.
 */

import { useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Badge, type BadgeProps } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import {
  CircleCheck,
  CircleHelp,
  ExternalLink,
  Flag,
  Gauge,
  ListChecks,
  Megaphone,
  MessageSquare,
  PenLine,
  Puzzle,
  Ruler,
  ScanSearch,
  Tag,
  Target,
  TriangleAlert,
  type LucideIcon,
} from '@/lib/icons';
import { openableUrl } from '@/lib/web-address';
import { factGapsOf, factSourceOf } from '@/lib/news/fact-check';
import type {
  NewsAssistView,
  NewsEvidenceArticle,
  NewsFactClaim,
  NewsFactDocument,
  NewsFactEvidence,
  NewsFactSignal,
  NewsFactVerdict,
  NewsFactVerdictValue,
} from '@/types/news';
import { NewsAssistFacts } from './NewsAssistAnswer';
import { QuotedFigureSign } from './NewsFigureSign';

/** How a fact-check's first act hands over to its second. */
export interface NewsFactChain {
  /** The verdicts are being asked: the research runs. */
  verifying: boolean;
  /** These claims were asked for a check: it follows of itself, once. */
  auto: boolean;
  /** Whether a paid act may be asked now. */
  allowed: boolean;
  onVerify: (claimsJob: string) => void;
}

const VERDICT_TONE: Record<NewsFactVerdictValue, NonNullable<BadgeProps['variant']>> = {
  confirmed: 'success',
  mostly_confirmed: 'info',
  disputed: 'warning',
  mostly_false: 'warning',
  false: 'destructive',
  unverifiable: 'outline',
};

/** What the article says that is no checked fact, in the owner's order. */
const SIGNAL_KINDS: readonly NewsFactSignal['kind'][] = [
  'opinion',
  'unsupported',
  'loaded_wording',
  'influence',
  'imprecision',
];
const SIGNAL_ICONS: Record<NewsFactSignal['kind'], LucideIcon> = {
  opinion: MessageSquare,
  unsupported: CircleHelp,
  loaded_wording: Tag,
  influence: Megaphone,
  imprecision: Ruler,
};
/** How the summary counts a verdict: verified, to correct, or unverifiable. */
const VERDICT_SUMMARY: Record<NewsFactVerdictValue, 'verified' | 'to_correct' | 'unverifiable'> = {
  confirmed: 'verified',
  mostly_confirmed: 'verified',
  disputed: 'to_correct',
  mostly_false: 'to_correct',
  false: 'to_correct',
  unverifiable: 'unverifiable',
};
/** The article a check reads, as it was read: a check reads ONE, the only source it carries. */
type ReadArticle = NewsEvidenceArticle | undefined;
function readArticle(value: NewsAssistView): ReadArticle {
  return value.sources[0];
}

/** The summary's counts, in their reading order. */
const SUMMARY_KEYS = ['verified', 'to_correct', 'unverifiable', 'signals'] as const;
const SUMMARY_TONE = {
  verified: 'success',
  to_correct: 'destructive',
  unverifiable: 'outline',
  signals: 'info',
} as const satisfies Record<string, NonNullable<BadgeProps['variant']>>;

/**
 * What the article says that is no checked fact, by kind (owner's method, 2026-12-05): each
 * passage in the article's own words, with why it is flagged. Never a verdict on its truth.
 */
function Signals({
  article,
  signals = [],
  withdrawn = 0,
  cut = 0,
}: {
  article: ReadArticle;
  /** Absent on a list made before them (2026-12-05): read as none, like the counts. */
  signals?: readonly NewsFactSignal[];
  withdrawn?: number;
  /** Kept beyond the bound and left out: said, never silently dropped. */
  cut?: number;
}) {
  const { t } = useTranslation();
  if (signals.length === 0 && withdrawn === 0) return null;
  const kinds = SIGNAL_KINDS.filter(kind => signals.some(signal => signal.kind === kind));
  return (
    <section className="space-y-3" aria-label={t('news.fact.signals.title')}>
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        <Flag className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {t('news.fact.signals.title')}
      </h3>
      {signals.length > 0 ? (
        <p className="text-xs text-muted-foreground">{t('news.fact.signals.intro')}</p>
      ) : null}
      {kinds.map(kind => {
        const Icon = SIGNAL_ICONS[kind];
        const items = signals.filter(signal => signal.kind === kind);
        return (
          <div
            key={kind}
            role="group"
            aria-label={t(`news.fact.signals.kinds.${kind}`)}
            className="space-y-1.5"
          >
            <h4 className="flex items-center gap-1.5 text-sm font-semibold">
              <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
              {t(`news.fact.signals.kinds.${kind}`)}
            </h4>
            <ul className="space-y-2">
              {items.map(signal => (
                <li
                  key={`${signal.block}:${signal.quote}`}
                  className="space-y-1 rounded-lg border bg-background p-3 text-sm"
                >
                  <p className="leading-relaxed">
                    <q className="italic">{signal.quote}</q>{' '}
                    <QuotedFigureSign
                      article={article}
                      block={signal.block}
                      className="align-middle"
                    />
                  </p>
                  <p className="leading-relaxed text-muted-foreground">{signal.why}</p>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
      {cut > 0 ? (
        <p className="text-xs text-muted-foreground">
          {t('news.fact.signals.cut', { count: cut, shown: signals.length })}
        </p>
      ) : null}
      {withdrawn > 0 ? (
        <p className="text-xs text-muted-foreground">
          {t('news.fact.signals.withdrawn', { count: withdrawn })}
        </p>
      ) : null}
    </section>
  );
}

/** The check at a glance: what it verified, what it corrects, what it could not settle. */
function FactSummary({
  verdicts,
  signals,
}: {
  verdicts: readonly NewsFactVerdict[];
  signals: number;
}) {
  const { t } = useTranslation();
  const counts = {
    verified: verdicts.filter(item => VERDICT_SUMMARY[item.verdict] === 'verified').length,
    to_correct: verdicts.filter(item => VERDICT_SUMMARY[item.verdict] === 'to_correct').length,
    unverifiable: verdicts.filter(item => VERDICT_SUMMARY[item.verdict] === 'unverifiable').length,
    signals,
  };
  const shown = SUMMARY_KEYS.filter(key => counts[key] > 0);
  if (shown.length === 0) return null;
  return (
    <ul aria-label={t('news.fact.summary.label')} className="flex flex-wrap gap-1.5">
      {shown.map(key => (
        <li key={key}>
          <Badge variant={SUMMARY_TONE[key]}>
            {t(`news.fact.summary.${key}`, { count: counts[key] })}
          </Badge>
        </li>
      ))}
    </ul>
  );
}

/**
 * A part of a verdict under its own titled line: an icon in the theme colour, never grey,
 * the title in the text's own case (owner request 2026-12-18: small capitals were skimmed).
 */
function Part({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <h4 className="flex items-center gap-1.5 text-sm font-semibold">
        <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {title}
      </h4>
      {children}
    </div>
  );
}

/**
 * One claim, with the article's own words that state it — and, beside them, a figure to check:
 * a claim is judged on what the article says, and those words are a translation's.
 */
function ClaimWords({ claim, article }: { claim: NewsFactClaim; article: ReadArticle }) {
  const { t } = useTranslation();
  return (
    <>
      <p className="font-medium">{claim.statement}</p>
      <p className="text-xs text-muted-foreground">
        <span className="font-medium">{t('news.fact.in_article')}</span>
        {' · '}
        <q>{claim.quote}</q>{' '}
        <QuotedFigureSign article={article} block={claim.block} className="align-middle" />
      </p>
    </>
  );
}

/** The first act: the claims the article states, and what a check will leave out. */
export function NewsFactClaims({
  value,
  lng,
  chain,
}: {
  value: NewsAssistView;
  lng: Language;
  chain?: NewsFactChain;
}) {
  const { t } = useTranslation();
  const started = useRef<string | null>(null);
  const found = value.claims;
  const job = value.job.job_id;
  const count = found?.claims.length ?? 0;
  const auto = chain?.auto ?? false;
  const onVerify = chain?.onVerify;
  useEffect(() => {
    // The check the person asked for follows its claims of itself, once per list.
    if (!auto || count === 0 || !onVerify || started.current === job) return;
    started.current = job;
    onVerify(job);
  }, [auto, count, job, onVerify]);
  if (!found) return null;
  const article = readArticle(value);
  const notes = [
    found.unchecked > 0
      ? t('news.fact.unchecked', {
          count: found.unchecked,
          max: formatNumber(found.checked_max, lng),
        })
      : null,
    found.withdrawn > 0 ? t('news.fact.withdrawn_claims', { count: found.withdrawn }) : null,
    found.capped ? t('news.fact.capped') : null,
  ].filter(note => note !== null);
  return (
    <div className="min-w-0 space-y-3 break-words [overflow-wrap:anywhere]">
      {count === 0 ? (
        <p role="status">{t('news.fact.claims_none')}</p>
      ) : (
        <>
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <ListChecks className="size-4 shrink-0 text-primary" aria-hidden="true" />
            {t('news.fact.claims_title', { count })}
          </h3>
          <ol className="space-y-2">
            {found.claims.map(claim => (
              <li key={claim.id} className="space-y-1 rounded-lg border bg-card p-3">
                <ClaimWords claim={claim} article={article} />
              </li>
            ))}
          </ol>
        </>
      )}
      {notes.map(note => (
        <p key={note} className="text-xs text-muted-foreground">
          {note}
        </p>
      ))}
      <Signals
        article={article}
        signals={found.signals}
        withdrawn={found.signals_withdrawn}
        cut={found.signals_cut}
      />
      {count > 0 && chain ? <Handover chain={chain} job={job} /> : null}
      <NewsAssistFacts value={value} lng={lng} />
    </div>
  );
}

/** Between the two acts: the research under way, or the press that starts it. */
function Handover({ chain, job }: { chain: NewsFactChain; job: string }) {
  const { t } = useTranslation();
  if (chain.verifying || chain.auto) {
    return (
      <div className="space-y-2">
        <p role="status" className="text-sm text-muted-foreground">
          {t('news.fact.verifying')}
        </p>
        <div className="space-y-2" aria-hidden="true">
          <Skeleton className="h-4 w-11/12" />
          <Skeleton className="h-4 w-4/5" />
        </div>
      </div>
    );
  }
  if (!chain.allowed) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <VerifyButton onVerify={() => chain.onVerify(job)} />
      <span className="text-xs text-muted-foreground">{t('news.fact.verify_cost')}</span>
    </div>
  );
}

/**
 * The press that asks the verdicts: it gives way to the research at once, and hands the
 * keyboard on to what stands in its place (`useHandOnLeave`), never to the page.
 */
function VerifyButton({ onVerify }: { onVerify: () => void }) {
  const { t } = useTranslation();
  const own = useRef<HTMLButtonElement>(null);
  useHandOnLeave(own);
  return (
    <Button ref={own} size="sm" onClick={onVerify}>
      <ScanSearch aria-hidden="true" />
      {t('news.fact.verify')}
    </Button>
  );
}

/** One passage kept: what it establishes, its value and date, its source, its own words. */
function Evidence({ item, value }: { item: NewsFactEvidence; value: NewsAssistView }) {
  const { t } = useTranslation();
  const document = value.fact?.research.documents.find(page => page.id === item.document);
  return (
    // A rule rather than a card inside the verdict's card: one frame per claim reads at
    // a glance, nested frames did not (owner request 2026-12-18).
    <li className="space-y-1.5 border-l-2 pl-3">
      <p className="leading-relaxed">{item.fact}</p>
      <dl className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
        {item.value ? (
          <div className="flex gap-1.5">
            <dt className="text-muted-foreground">{t('news.fact.value')}</dt>
            <dd className="font-medium tabular-nums">{item.value}</dd>
          </div>
        ) : null}
        <div className="flex gap-1.5">
          <dt className="text-muted-foreground">{t('news.fact.date')}</dt>
          <dd className={item.date ? 'font-medium' : 'italic text-muted-foreground'}>
            {item.date ?? t('news.fact.undated')}
          </dd>
        </div>
      </dl>
      {document ? <EvidenceSource document={document} value={value} /> : null}
      <p className="border-l-2 pl-2 text-xs text-muted-foreground">
        <span className="sr-only">{t('news.fact.quote')} : </span>
        <q>{item.quote}</q>
      </p>
    </li>
  );
}

/** Where a passage comes from: the source, what it may establish, how its words were read. */
function EvidenceSource({
  document,
  value,
}: {
  document: NewsFactDocument;
  value: NewsAssistView;
}) {
  const { t } = useTranslation();
  const source = factSourceOf(value, document.source);
  const href = openableUrl(document.url);
  const name = source?.name ?? document.source;
  return (
    <p className="flex flex-wrap items-center gap-1.5 text-xs">
      {href ? (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={t('news.fact.open_source', { source: name })}
          title={document.title}
          className="inline-flex min-h-7 items-center gap-1 rounded-lg font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {name}
          <ExternalLink className="size-3 shrink-0" aria-hidden="true" />
        </a>
      ) : (
        // An address no browser should open is named, never linked.
        <span className="font-medium">{name}</span>
      )}
      {source ? (
        <Badge variant={source.nature === 'primary' ? 'default' : 'outline'}>
          {t(`news.fact.nature.${source.nature}`)}
        </Badge>
      ) : null}
      <span className="text-muted-foreground">{t(`news.fact.read.${document.read}`)}</span>
    </p>
  );
}

/** One claim's verdict, in the owner's format. */
function Verdict({
  claim,
  settled,
  value,
}: {
  claim: NewsFactClaim;
  settled: NewsFactVerdict;
  value: NewsAssistView;
}) {
  const { t } = useTranslation();
  return (
    <li
      aria-label={t('news.fact.claim_number', { number: claim.id })}
      className="space-y-4 rounded-lg border bg-background p-3 sm:p-4"
    >
      <div className="space-y-1">
        <h3 className="sr-only">{t('news.fact.claim_number', { number: claim.id })}</h3>
        <div className="flex items-start gap-2">
          <Target className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
          <div className="min-w-0 space-y-1">
            <ClaimWords claim={claim} article={readArticle(value)} />
          </div>
        </div>
      </div>
      <VerdictLine settled={settled} />
      {settled.correction ? (
        <Part icon={PenLine} title={t('news.fact.correction')}>
          <p className="rounded-lg border border-success/40 bg-success/5 px-3 py-2 leading-relaxed">
            <CircleCheck
              className="mr-1.5 inline size-4 -translate-y-px text-success"
              aria-hidden="true"
            />
            {settled.correction}
          </p>
        </Part>
      ) : null}
      <EvidencePart settled={settled} value={value} />
      {settled.context ? (
        <Part icon={Puzzle} title={t('news.fact.context')}>
          <p>{settled.context}</p>
        </Part>
      ) : null}
      <ConfidencePart settled={settled} />
      <UnverifiedPart claim={claim.id} settled={settled} value={value} />
    </li>
  );
}

/** The verdict the evidence allows, and what the model had written when it says less. */
function VerdictLine({ settled }: { settled: NewsFactVerdict }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-1">
      <p className="flex flex-wrap items-center gap-2">
        <span className="sr-only">{t('news.fact.verdict_label')} : </span>
        {/* The answer a reader scans for: one size up from the other chips. */}
        <Badge variant={VERDICT_TONE[settled.verdict]} size="lg">
          {t(`news.fact.verdicts.${settled.verdict}`)}
        </Badge>
      </p>
      {settled.lowered ? (
        <p className="text-xs text-muted-foreground">
          {t(`news.fact.lowered.${settled.lowered}`, {
            stated: settled.stated ? t(`news.fact.verdicts.${settled.stated}`) : '',
          })}
        </p>
      ) : null}
    </div>
  );
}

/** The passages kept, and how many the server set aside. */
function EvidencePart({ settled, value }: { settled: NewsFactVerdict; value: NewsAssistView }) {
  const { t } = useTranslation();
  return (
    <Part icon={ScanSearch} title={t('news.fact.evidence')}>
      {settled.evidence.length > 0 ? (
        <ul className="space-y-2">
          {settled.evidence.map(item => (
            <Evidence
              key={`${item.document}:${item.block}:${item.quote}`}
              item={item}
              value={value}
            />
          ))}
        </ul>
      ) : (
        <p className="text-muted-foreground">{t('news.fact.evidence_none')}</p>
      )}
      {settled.withdrawn > 0 ? (
        <p className="text-xs text-muted-foreground">
          {t('news.fact.withdrawn_evidence', { count: settled.withdrawn })}
        </p>
      ) : null}
    </Part>
  );
}

/** The confidence the evidence allows, and the model's own when the server capped it. */
function ConfidencePart({ settled }: { settled: NewsFactVerdict }) {
  const { t } = useTranslation();
  const stated = settled.confidence_stated;
  return (
    <Part icon={Gauge} title={t('news.fact.confidence_label')}>
      <p>
        <span className="font-medium">{t(`news.fact.confidence.${settled.confidence}`)}</span>
        {settled.confidence_reason ? <> · {settled.confidence_reason}</> : null}
      </p>
      {stated !== null && stated !== settled.confidence ? (
        <p className="text-xs text-muted-foreground">
          {t('news.fact.confidence_capped', { stated: t(`news.fact.confidence.${stated}`) })}
        </p>
      ) : null}
    </Part>
  );
}

/** What stays uncertain: the model's words, then the sources that gave this claim nothing. */
function UnverifiedPart({
  claim,
  settled,
  value,
}: {
  claim: number;
  settled: NewsFactVerdict;
  value: NewsAssistView;
}) {
  const { t } = useTranslation();
  const gaps = factGapsOf(value, claim);
  if (!settled.unverified && gaps.length === 0) return null;
  return (
    <Part icon={TriangleAlert} title={t('news.fact.unverified')}>
      {settled.unverified ? <p>{settled.unverified}</p> : null}
      {gaps.length > 0 ? (
        <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
          {gaps.map(gap => (
            <li key={`${gap.source}:${gap.reason}`}>
              {t(`news.fact.gaps.${gap.reason}`, {
                source: factSourceOf(value, gap.source)?.name ?? gap.source,
              })}
            </li>
          ))}
        </ul>
      ) : null}
    </Part>
  );
}

/** The second act: one verdict per claim, then what became of the research. */
export function NewsFactVerdicts({ value, lng }: { value: NewsAssistView; lng: Language }) {
  const { t } = useTranslation();
  const check = value.fact_check;
  const fact = value.fact;
  if (!check || !fact) return null;
  const research = fact.research;
  const signals = fact.signals ?? [];
  const cut = fact.signals_cut ?? 0;
  return (
    <div className="min-w-0 space-y-3 break-words [overflow-wrap:anywhere]">
      {/* Every passage flagged is counted, the ones left out beyond the bound included. */}
      <FactSummary verdicts={check.verdicts} signals={signals.length + cut} />
      <ol className="space-y-3">
        {fact.claims.map(claim => {
          const settled = check.verdicts.find(verdict => verdict.claim === claim.id);
          return settled ? (
            <Verdict key={claim.id} claim={claim} settled={settled} value={value} />
          ) : null;
        })}
      </ol>
      <p className="text-xs text-muted-foreground">
        {research.status === 'used'
          ? t('news.fact.research.used', { count: research.searches })
          : t(`news.fact.research.${research.status}`)}
      </p>
      <Signals article={readArticle(value)} signals={signals} cut={cut} />
      <NewsAssistFacts value={value} lng={lng} />
    </div>
  );
}
