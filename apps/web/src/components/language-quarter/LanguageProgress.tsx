'use client';

import { useId, useRef } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import {
  ArrowDown,
  ArrowUp,
  BarChart3,
  BookMarked,
  CalendarDays,
  Flag,
  Gauge,
  Minus,
  PenLine,
  Repeat,
  type LucideIcon,
} from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Disclosure } from '@/components/ui/disclosure';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { SectionHeader } from '@/components/ui/section-header';
import { Skeleton } from '@/components/ui/skeleton';
import { useLanguageProgress } from '@/hooks/useLanguageNotebook';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { formatDate, formatNumber, formatPercent } from '@/lib/format';
import { correctionTrendTone, memoryStateTone } from '@/lib/status-tone';
import type { LanguageLearner, NotebookStatus, ProgressView } from '@/types/language';
import { LanguageReadFailure } from './LanguageReadFailure';

const STATES: readonly NotebookStatus[] = ['new', 'learning', 'review', 'mature', 'known'];
type WeekMeasure = 'entries_added' | 'reviews' | 'sessions';
const MEASURES: readonly WeekMeasure[] = ['entries_added', 'reviews', 'sessions'];
type Trend = 'fewer' | 'more' | 'same';
/** How a trend is drawn beside its words; its tone is the shared one (`correctionTrendTone`). */
const TREND_ICON: Readonly<Record<Trend, LucideIcon>> = {
  fewer: ArrowDown,
  more: ArrowUp,
  same: Minus,
};

function trendOf(before: number, now: number): Trend {
  if (now < before) return 'fewer';
  return now > before ? 'more' : 'same';
}

/** Tooltip pinned to the popover tokens, so it follows the theme (as `SeriesChart` does). */
/** An axis tick at 10 px: a character's width, and the room left before the plot. */
const AXIS_CHAR_WIDTH = 7;
const AXIS_PADDING = 14;

const TOOLTIP_STYLE: React.CSSProperties = {
  backgroundColor: 'var(--color-popover)',
  borderColor: 'var(--color-border)',
  borderRadius: '6px',
  color: 'var(--color-popover-foreground)',
};
const TOOLTIP_ITEM_STYLE: React.CSSProperties = { color: 'var(--color-popover-foreground)' };

/** One headline figure: what it counts, the exact value, what it is out of. */
function Figure({
  icon: Icon,
  label,
  value,
  hint,
}: {
  icon: LucideIcon;
  label: string;
  value: string;
  hint?: string;
}) {
  return (
    <div className="min-w-0 rounded-lg border bg-background p-3">
      <p className="flex items-center gap-2 text-xs text-muted-foreground">
        <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {label}
      </p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

/** A heading for one block of the progress, its icon in the theme colour. */
function BlockTitle({ icon: Icon, children }: { icon: LucideIcon; children: string }) {
  return (
    <h3 className="flex items-center gap-2 font-semibold">
      <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
      {children}
    </h3>
  );
}

/** The notebook by memory state: one bar per state, named and counted, one hue. */
function MemoryBars({ progress, lng }: { progress: ProgressView; lng: Language }) {
  const { t } = useTranslation(lng);
  const counts = STATES.map(state => ({ state, count: progress.notebook.by_status[state] ?? 0 }));
  const largest = Math.max(1, ...counts.map(item => item.count));
  return (
    <ul className="space-y-2" aria-label={t('languageQuarter.progress.byState')}>
      {counts.map(({ state, count }) => (
        <li
          key={state}
          className="grid grid-cols-[minmax(0,8rem)_minmax(0,1fr)_3rem] items-center gap-3 text-sm"
        >
          <Badge variant={memoryStateTone(state)} className="justify-self-start">
            {t(`languageQuarter.notebook.states.${state}`)}
          </Badge>
          <span className="h-2 rounded-full bg-muted" aria-hidden="true">
            <span
              className="block h-2 rounded-full bg-primary"
              style={{ width: `${(count / largest) * 100}%` }}
            />
          </span>
          <span className="text-end tabular-nums">{formatNumber(count, lng)}</span>
        </li>
      ))}
    </ul>
  );
}

/** One measure over the last weeks: a small chart of its own scale, never a second axis. */
function WeekChart({
  progress,
  measure,
  lng,
}: {
  progress: ProgressView;
  measure: WeekMeasure;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const label = t(`languageQuarter.progress.measures.${measure}`);
  const rows = progress.weeks.map(week => ({
    week: formatDate(week.week_start, lng, { day: 'numeric', month: 'short', timeZone: 'UTC' }),
    value: week[measure],
  }));
  const total = rows.reduce((sum, row) => sum + row.value, 0);
  // The axis is as wide as its widest number, written as the reader writes it: never clipped.
  const widest = formatNumber(Math.max(0, ...rows.map(row => row.value)), lng).length;
  const axisWidth = AXIS_PADDING + Math.max(2, widest) * AXIS_CHAR_WIDTH;
  return (
    <figure className="min-w-0 space-y-2 rounded-lg border bg-background p-3">
      <figcaption className="flex items-baseline justify-between gap-2 text-sm">
        <span className="font-medium">{label}</span>
        <span className="tabular-nums text-muted-foreground">
          {t('languageQuarter.progress.inWeeks', {
            value: formatNumber(total, lng),
            count: rows.length,
          })}
        </span>
      </figcaption>
      <div className="h-32" aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--color-border)" strokeDasharray="2 4" />
            <XAxis
              dataKey="week"
              tick={{ fontSize: 10, fill: 'var(--color-muted-foreground)' }}
              tickLine={false}
              axisLine={{ stroke: 'var(--color-border)' }}
              interval="preserveStartEnd"
            />
            <YAxis
              allowDecimals={false}
              width={axisWidth}
              tickFormatter={value => formatNumber(Number(value), lng)}
              tick={{ fontSize: 10, fill: 'var(--color-muted-foreground)' }}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              cursor={{ fill: 'var(--color-muted)' }}
              contentStyle={TOOLTIP_STYLE}
              itemStyle={TOOLTIP_ITEM_STYLE}
              formatter={value => [formatNumber(Number(value), lng), label]}
            />
            <Bar
              dataKey="value"
              fill="var(--color-primary)"
              radius={[4, 4, 0, 0]}
              maxBarSize={28}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

/** The same weeks as a table: every figure readable without the charts. */
function WeekTable({ progress, lng }: { progress: ProgressView; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">{t('languageQuarter.progress.weeksTable')}</caption>
        <thead>
          <tr className="border-b text-start text-muted-foreground">
            <th scope="col" className="py-2 pe-3 text-start font-medium">
              {t('languageQuarter.progress.week')}
            </th>
            {MEASURES.map(measure => (
              <th key={measure} scope="col" className="py-2 ps-3 text-end font-medium">
                {t(`languageQuarter.progress.measures.${measure}`)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {progress.weeks.map(week => (
            <tr key={week.week_start} className="border-b last:border-b-0">
              <th scope="row" className="py-2 pe-3 text-start font-normal">
                {formatDate(week.week_start, lng, { dateStyle: 'medium', timeZone: 'UTC' })}
              </th>
              {MEASURES.map(measure => (
                <td key={measure} className="py-2 ps-3 text-end tabular-nums">
                  {formatNumber(week[measure], lng)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Each correction category, before and now: fewer is progress, said with an icon and words. */
function CorrectionTrend({ progress, lng }: { progress: ProgressView; lng: Language }) {
  const { t } = useTranslation(lng);
  const { recent, previous } = progress.corrections;
  const categories = [...new Set([...Object.keys(previous), ...Object.keys(recent)])].sort(
    (a, b) => (recent[b] ?? 0) - (recent[a] ?? 0) || a.localeCompare(b)
  );
  if (!categories.length)
    return (
      <p className="text-sm text-muted-foreground">{t('languageQuarter.progress.noCorrections')}</p>
    );
  return (
    <ul
      className="divide-y rounded-lg border bg-background"
      aria-label={t('languageQuarter.progress.corrections')}
    >
      {categories.map(category => {
        const before = previous[category] ?? 0;
        const now = recent[category] ?? 0;
        const direction = trendOf(before, now);
        const Icon = TREND_ICON[direction];
        return (
          <li
            key={category}
            className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm"
          >
            <span className="min-w-0 flex-1 basis-40">
              {t(`languageQuarter.debrief.categories.${category}`)}
            </span>
            <span className="tabular-nums text-muted-foreground">
              {t('languageQuarter.progress.beforeNow', {
                before: formatNumber(before, lng),
                now: formatNumber(now, lng),
              })}
            </span>
            <Badge variant={correctionTrendTone(direction)}>
              <Icon className="mr-1 size-3.5" aria-hidden="true" />
              {t(`languageQuarter.progress.trend.${direction}`)}
            </Badge>
          </li>
        );
      })}
    </ul>
  );
}

function headlines(progress: ProgressView, lng: Language, t: TextTranslator) {
  const { notebook, reviews, sessions } = progress;
  return [
    {
      key: 'notebook',
      icon: BookMarked,
      label: t('languageQuarter.progress.entries'),
      value: formatNumber(notebook.total, lng),
      hint: t('languageQuarter.progress.dueNow', { count: notebook.due_now }),
    },
    {
      key: 'reviews',
      icon: Repeat,
      label: t('languageQuarter.progress.reviews'),
      value: formatNumber(reviews.last_7_days, lng),
      hint: t('languageQuarter.progress.reviewsMonth', { count: reviews.last_30_days }),
    },
    {
      key: 'recall',
      icon: Gauge,
      label: t('languageQuarter.progress.recall'),
      value:
        reviews.recall_rate_30_days === null
          ? '—'
          : formatPercent(reviews.recall_rate_30_days, lng),
      hint: t(
        reviews.recall_rate_30_days === null
          ? 'languageQuarter.progress.recallNone'
          : 'languageQuarter.progress.recallHint'
      ),
    },
    {
      key: 'sessions',
      icon: CalendarDays,
      label: t('languageQuarter.progress.sessions'),
      value: formatNumber(sessions.total, lng),
      hint: t('languageQuarter.progress.sessionsMonth', { count: sessions.last_30_days }),
    },
    {
      key: 'objectives',
      icon: Flag,
      label: t('languageQuarter.progress.objectives'),
      value: t('languageQuarter.progress.outOf', {
        value: formatNumber(sessions.objectives_met, lng),
        total: formatNumber(sessions.objectives_total, lng),
      }),
    },
  ];
}

/**
 * What the person built in one language: the notebook by memory state, how often and how well
 * they reviewed, the last eight weeks, their sessions and objectives, the corrections that grow
 * rarer, and a level change when the last sessions at the declared level all agree.
 */
export function LanguageProgress({
  lng,
  learner,
  onLevel,
}: {
  lng: Language;
  learner: LanguageLearner;
  /** Opens the profile, where the level is changed. */
  onLevel: () => void;
}) {
  const { t } = useTranslation(lng);
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const read = useLanguageProgress(learner.language);
  const progress = read.data;
  return (
    <section className="space-y-5" aria-labelledby={headingId}>
      <SectionHeader
        id={headingId}
        headingRef={heading}
        level={2}
        icon={BarChart3}
        title={t('languageQuarter.progress.title')}
        description={t('languageQuarter.progress.intro', {
          language: t(`languageQuarter.names.${learner.language}`),
        })}
      />
      <LanguageReadFailure reads={[read]} lng={lng} onRecovered={() => heading.current?.focus()} />
      {!progress && !read.error && (
        <>
          <LoadingAnnouncement />
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-56 w-full" />
        </>
      )}
      {progress && (
        <>
          {progress.level.suggestion && progress.level.current && (
            <InfoBox role="status" className="flex flex-wrap items-center gap-3 bg-card text-sm">
              <Gauge className="size-4 shrink-0 text-primary" aria-hidden="true" />
              <span className="min-w-0 flex-1">
                {t(`languageQuarter.progress.level.${progress.level.suggestion}`, {
                  level: progress.level.current,
                })}
              </span>
              <Button variant="outline" className="min-h-11" onClick={onLevel}>
                {t('languageQuarter.progress.level.change')}
              </Button>
            </InfoBox>
          )}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
            {headlines(progress, lng, t).map(({ key, ...figure }) => (
              <Figure key={key} {...figure} />
            ))}
          </div>
          <Card>
            <CardContent className="space-y-4 p-4 sm:p-6">
              <BlockTitle icon={BookMarked}>{t('languageQuarter.progress.byState')}</BlockTitle>
              <MemoryBars progress={progress} lng={lng} />
            </CardContent>
          </Card>
          <Card>
            <CardContent className="space-y-4 p-4 sm:p-6">
              <BlockTitle icon={CalendarDays}>{t('languageQuarter.progress.weeks')}</BlockTitle>
              <div className="grid gap-3 md:grid-cols-3">
                {MEASURES.map(measure => (
                  <WeekChart key={measure} progress={progress} measure={measure} lng={lng} />
                ))}
              </div>
              <Disclosure icon={CalendarDays} title={t('languageQuarter.progress.weeksTable')}>
                <div className="border-t pt-3">
                  <WeekTable progress={progress} lng={lng} />
                </div>
              </Disclosure>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="space-y-4 p-4 sm:p-6">
              <BlockTitle icon={PenLine}>{t('languageQuarter.progress.corrections')}</BlockTitle>
              <p className="text-sm text-muted-foreground">
                {t('languageQuarter.progress.correctionsHint')}
              </p>
              <CorrectionTrend progress={progress} lng={lng} />
            </CardContent>
          </Card>
        </>
      )}
    </section>
  );
}
