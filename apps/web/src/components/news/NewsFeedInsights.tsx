'use client';

/**
 * « The essentials »: what LIA wrote from the person's feed (owner, 2026-12-01), standing under
 * the page's bar, right above the articles it reads (owner, 2026-12-05).
 *
 * Three readings, each switched on in the settings and written on the feed's own cadence:
 *
 * - the brief — the feed's last day in a few lines, each beside the picture of the article
 *   it rests on and naming its sources (the card's title says the window read);
 * - the same event told by several sources — and, one press away, what those sources agree
 *   on, where they differ and what one leaves out (a comparison, asked on purpose);
 * - the person's subjects — which articles speak of them, and why.
 *
 * Opening the card reads what was already written: it never starts a paid act. Only the
 * comparison does, and it is asked by its own button. The card folds; its state is the
 * device's.
 */

import Link from 'next/link';
import { useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { HeadingRule } from '@/components/ui/heading-rule';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { ReadFailure } from '@/components/ui/read-failure';
import { Skeleton } from '@/components/ui/skeleton';
import { useDeviceChoice } from '@/hooks/useDeviceChoice';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { useNewsAssistAct, useNewsFeedAssists } from '@/hooks/useNewsAssist';
import type { Language } from '@/i18n/settings';
import { ChevronDown, Scale, Sparkles, Tags, Waypoints, type LucideIcon } from '@/lib/icons';
import { assistPhase } from '@/lib/news/assist';
import { newsErrorKey } from '@/lib/news/errors';
import { newsArticleHref, newsSettingsHref } from '@/lib/news/navigation';
import { sameLanguage } from '@/lib/language-match';
import { cn } from '@/lib/utils';
import {
  NEWS_TITLE_BLOCK,
  type NewsAssistView,
  type NewsEvidenceArticle,
  type NewsFeedAssist,
  type NewsTopic,
} from '@/types/news';
import { NewsAssistAnswer, NewsAssistFacts } from './NewsAssistAnswer';
import { NewsAssistOutcome } from './NewsAssistOutcome';
import { QuotedFigureSign } from './NewsFigureSign';

const FOLD_KEY = 'lia_news_essentials';
const FOLDS = ['open', 'closed'] as const;

/** The reading shown for an option: its newest answer, else the last one that was written. */
function shownOf(assist: NewsFeedAssist, lng: Language): NewsAssistView | null {
  const written = (view: NewsAssistView | null) =>
    view && assistPhase(view) === 'ready' && sameLanguage(view.language, lng) ? view : null;
  return written(assist.current) ?? written(assist.previous);
}

/** An article a reading names: its source, its title and, after it, a figure to check there. */
function ArticleLink({ article, lng }: { article: NewsEvidenceArticle; lng: Language }) {
  return (
    <Link
      href={newsArticleHref(lng, article.ref)}
      prefetch={false}
      className="block min-w-0 rounded-lg py-1 text-sm transition-colors hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <span className="text-xs font-medium text-muted-foreground">{article.source_label}</span>
      <span className="block break-words font-medium [overflow-wrap:anywhere]">
        {article.title}{' '}
        <QuotedFigureSign article={article} block={NEWS_TITLE_BLOCK} className="align-middle" />
      </span>
    </Link>
  );
}

function Part({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children: React.ReactNode;
}) {
  const heading = useId();
  return (
    <section aria-labelledby={heading} className="min-w-0 space-y-2.5">
      <h3 id={heading} className="flex items-center gap-2 text-sm font-semibold">
        <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {title}
        <HeadingRule />
      </h3>
      {children}
    </section>
  );
}

/**
 * « Compare »: asked once, it gives way to the comparison it asked, and hands the keyboard on
 * to what stands in its place (`useHandOnLeave`), never to the page.
 */
function CompareButton({ loading, onCompare }: { loading: boolean; onCompare: () => void }) {
  const { t } = useTranslation();
  const own = useRef<HTMLButtonElement>(null);
  useHandOnLeave(own);
  return (
    <Button
      ref={own}
      variant="outline"
      size="sm"
      isLoading={loading}
      onClick={onCompare}
      className="shrink-0"
    >
      <Scale aria-hidden="true" />
      {t('news.ai.compare')}
    </Button>
  );
}

/** One event several sources tell, and the comparison of what they say. */
function EventGroup({
  title,
  members,
  lng,
  comparisonLimit,
  allowed,
}: {
  title: string;
  members: NewsEvidenceArticle[];
  lng: Language;
  comparisonLimit: number | undefined;
  allowed: boolean;
}) {
  const { t } = useTranslation();
  const act = useNewsAssistAct(lng);
  // A comparison reads at most its published number of articles: the first ones listed.
  const compared = members.slice(0, comparisonLimit ?? 0);
  const comparable = allowed && compared.length >= 2;
  return (
    <li className="space-y-2 rounded-lg border bg-background p-3">
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
        <p className="min-w-0 flex-1 break-words font-medium [overflow-wrap:anywhere]">{title}</p>
        {comparable && !act.asked ? (
          <CompareButton
            loading={act.loading}
            onCompare={() =>
              void act.ask({
                action: 'compare',
                refs: compared.map(member => member.ref),
                scope: 'preview',
              })
            }
          />
        ) : null}
      </div>
      <ul className="space-y-1">
        {members.map(member => (
          <li key={member.id} className="min-w-0">
            <ArticleLink article={member} lng={lng} />
          </li>
        ))}
      </ul>
      {act.error ? (
        <p role="alert" className="text-sm text-destructive">
          {t(newsErrorKey(act.error))}
        </p>
      ) : null}
      {act.asked ? (
        <div className="border-t pt-3">
          <NewsAssistOutcome act={act} lng={lng} active allowed={allowed} />
        </div>
      ) : null}
    </li>
  );
}

function Events({
  value,
  lng,
  comparisonLimit,
  allowed,
}: {
  value: NewsAssistView;
  lng: Language;
  comparisonLimit: number | undefined;
  allowed: boolean;
}) {
  const { t } = useTranslation();
  const groups = value.answer?.groups ?? [];
  if (groups.length === 0) {
    return <p className="text-sm text-muted-foreground">{t('news.ai.events_none')}</p>;
  }
  return (
    <ul className="space-y-2">
      {groups.map((group, index) => (
        <EventGroup
          key={`${group.title}:${index}`}
          title={group.title}
          members={value.sources.filter(source => group.articles.includes(source.id))}
          lng={lng}
          comparisonLimit={comparisonLimit}
          allowed={allowed}
        />
      ))}
    </ul>
  );
}

/** The articles that speak of each subject the person follows, and why. */
function Subjects({
  value,
  lng,
  topics,
}: {
  value: NewsAssistView;
  lng: Language;
  topics: readonly NewsTopic[];
}) {
  const { t } = useTranslation();
  const matches = value.answer?.matches ?? [];
  if (matches.length === 0) {
    return <p className="text-sm text-muted-foreground">{t('news.ai.subjects_none')}</p>;
  }
  const subjects = [...new Set(matches.map(match => match.subject))];
  return (
    <ul className="space-y-3">
      {subjects.map(subject => (
        <li key={subject} className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {topics.find(topic => topic.id === subject)?.rules.label ?? t('news.ai.subject_gone')}
          </p>
          <ul className="space-y-2">
            {matches
              .filter(match => match.subject === subject)
              .map(match => {
                const article = value.sources.find(source => source.id === match.article);
                return article ? (
                  <li key={match.article} className="min-w-0">
                    <ArticleLink article={article} lng={lng} />
                    <p className="break-words text-sm leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">
                      {match.reason}
                    </p>
                  </li>
                ) : null;
              })}
          </ul>
        </li>
      ))}
    </ul>
  );
}

/**
 * The brief, and — when it was written before the day it is shown in — a sentence saying so:
 * a brief of an earlier day is never read as today's.
 */
function Digest({
  value,
  lng,
  dayHours,
  opened,
}: {
  value: NewsAssistView;
  lng: Language;
  dayHours: number | undefined;
  /** When the card was opened, in epoch milliseconds: the instant the day is counted from. */
  opened: number;
}) {
  const { t } = useTranslation();
  const earlier =
    dayHours !== undefined && Date.parse(value.created_at) < opened - dayHours * 3_600_000;
  return (
    <div className="space-y-2">
      {earlier ? (
        <p role="note" className="text-xs text-muted-foreground">
          {t('news.ai.essentials_earlier', { count: dayHours })}
        </p>
      ) : null}
      <NewsAssistAnswer value={value} lng={lng} />
    </div>
  );
}

function Readings({
  assists,
  lng,
  topics,
  comparisonLimit,
  dayHours,
  opened,
  allowed,
}: {
  assists: readonly NewsFeedAssist[];
  lng: Language;
  topics: readonly NewsTopic[];
  comparisonLimit: number | undefined;
  dayHours: number | undefined;
  opened: number;
  allowed: boolean;
}) {
  const { t } = useTranslation();
  const reading = (action: NewsFeedAssist['action']) => {
    const assist = assists.find(item => item.action === action);
    return assist ? { assist, shown: shownOf(assist, lng) } : null;
  };
  const digest = reading('digest');
  const group = reading('group');
  const classify = reading('classify');
  const waiting = (found: NonNullable<ReturnType<typeof reading>>) =>
    assistPhase(found.assist.current) === 'working'
      ? t('news.ai.states.working')
      : t('news.ai.states.none_yet');
  return (
    <div className="space-y-5">
      {digest ? (
        digest.shown ? (
          <Digest value={digest.shown} lng={lng} dayHours={dayHours} opened={opened} />
        ) : (
          <p role="status" className="text-sm text-muted-foreground">
            {waiting(digest)}
          </p>
        )
      ) : null}
      {group || classify ? (
        // Side by side where the page is wide: the articles stay on the first screen. The
        // person's own subjects first — on the left, or above on a phone — then the events
        // several sources tell (owner, 2026-12-15); the reading order is the drawn one.
        <div className={cn('grid min-w-0 gap-5', group && classify && 'lg:grid-cols-2 lg:gap-8')}>
          {classify ? (
            <Part icon={Tags} title={t('news.ai.subjects_title')}>
              {classify.shown ? (
                <>
                  <Subjects value={classify.shown} lng={lng} topics={topics} />
                  <NewsAssistFacts value={classify.shown} lng={lng} />
                </>
              ) : (
                <p role="status" className="text-sm text-muted-foreground">
                  {waiting(classify)}
                </p>
              )}
            </Part>
          ) : null}
          {group ? (
            <Part icon={Waypoints} title={t('news.ai.events_title')}>
              {group.shown ? (
                <>
                  <Events
                    value={group.shown}
                    lng={lng}
                    comparisonLimit={comparisonLimit}
                    allowed={allowed}
                  />
                  <NewsAssistFacts value={group.shown} lng={lng} />
                </>
              ) : (
                <p role="status" className="text-sm text-muted-foreground">
                  {waiting(group)}
                </p>
              )}
            </Part>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** The card's title — what « the essentials » are the essentials of — and its fold. */
function EssentialsHead({
  id,
  controls,
  open,
  dayHours,
  onToggle,
}: {
  id: string;
  controls: string;
  open: boolean;
  dayHours: number | undefined;
  onToggle: () => void;
}) {
  const { t } = useTranslation();
  return (
    <h2 id={id} className="text-base font-semibold">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={controls}
        onClick={onToggle}
        className="flex w-full items-center gap-2 rounded-surface px-3 py-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring sm:px-4"
      >
        <Sparkles className="size-5 shrink-0 text-primary" aria-hidden="true" />
        <span className="min-w-0 flex-1">
          {t('news.ai.essentials')}
          {dayHours !== undefined ? (
            // The feed's last day: the window every reading of the card was written from.
            // The space stands between the two, so that the name read aloud keeps it.
            <>
              {' '}
              <span className="font-normal text-muted-foreground">
                {t('news.ai.essentials_window', { count: dayHours })}
              </span>
            </>
          ) : null}
        </span>
        <ChevronDown
          className={cn(
            'size-4 shrink-0 text-muted-foreground transition-transform motion-reduce:transition-none',
            open && 'rotate-180'
          )}
          aria-hidden="true"
        />
      </button>
    </h2>
  );
}

export function NewsFeedInsights({
  lng,
  topics,
  comparisonLimit,
  dayHours,
  allowed,
}: {
  lng: Language;
  topics: readonly NewsTopic[];
  /** How many articles a comparison reads; unknown while the limits are unread. */
  comparisonLimit: number | undefined;
  /** How many hours back the brief reads: the feed's day; unknown while the limits are unread. */
  dayHours: number | undefined;
  /** Whether a paid act (a comparison) may be asked now. */
  allowed: boolean;
}) {
  const { t } = useTranslation();
  const [fold, setFold] = useDeviceChoice(FOLD_KEY, FOLDS, 'open');
  const open = fold === 'open';
  const read = useNewsFeedAssists(lng, open);
  const heading = useId();
  const body = useId();
  const region = useRef<HTMLDivElement>(null);
  // The instant the card's day is counted from: read once, so a render never moves it.
  const [opened] = useState(() => Date.now());
  const assists = read.data ?? [];
  // The instance closed the section's AI: what was written stays readable, but a card that
  // holds nothing would only invite to a choice nobody can make.
  if (!allowed && open && assists.length === 0) return null;
  return (
    <section
      aria-labelledby={heading}
      className="rounded-surface border bg-card shadow-[var(--lia-shadow-sm)]"
    >
      <EssentialsHead
        id={heading}
        controls={body}
        open={open}
        dayHours={dayHours}
        onToggle={() => setFold(open ? 'closed' : 'open')}
      />
      {open ? (
        <div
          id={body}
          ref={region}
          tabIndex={-1}
          aria-busy={read.refreshing}
          className="space-y-3 border-t px-3 py-3 sm:px-4 sm:py-4"
        >
          <ReadFailure
            reads={[read]}
            message={t(newsErrorKey(read.error))}
            retryLabel={t('common.retry')}
            onRecovered={() => region.current?.focus()}
          />
          {read.loading ? (
            <>
              <LoadingAnnouncement />
              <div className="space-y-2" aria-hidden="true">
                <Skeleton className="h-4 w-11/12" />
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-3/4" />
              </div>
            </>
          ) : null}
          {!read.error && read.data ? (
            assists.length === 0 ? (
              <p className="text-sm leading-relaxed text-muted-foreground">
                {t('news.ai.essentials_off')}{' '}
                <Link
                  href={newsSettingsHref(lng)}
                  className="font-medium text-primary transition-colors hover:text-foreground focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {t('news.ai.essentials_settings')}
                </Link>
              </p>
            ) : (
              <Readings
                assists={assists}
                lng={lng}
                topics={topics}
                comparisonLimit={comparisonLimit}
                dayHours={dayHours}
                opened={opened}
                allowed={allowed}
              />
            )
          ) : null}
          {read.paused ? (
            <Button
              variant="outline"
              size="sm"
              isLoading={read.refreshing}
              onClick={() =>
                void read.check().catch(() => {
                  /* ReadFailure owns the error. */
                })
              }
            >
              {t('news.jobs.check')}
            </Button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
