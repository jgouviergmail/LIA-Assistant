'use client';

/**
 * The inbox analysis folded to its bar, just above the mailbox (mock-ups « Replié » and
 * « Téléphone, replié »): one line that unfolds the panel, saying what the inbox holds by
 * category, the mail to look at first, and when the mailbox was last read. A phone's bar keeps
 * the counts that fit, and says how many mails the others hold.
 */
import { forwardRef } from 'react';

import { AssistStars } from '@/components/selection-assist/AssistStars';
import { useTranslation } from '@/i18n/client';
import { getIntlLocale, type Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { ChevronRight } from '@/lib/icons';
import { formatDate } from '@/lib/format';
import { cn } from '@/lib/utils';
import {
  analysisAtWork,
  analysisStopped,
  barCounts,
  firstToSee,
  heldCategories,
  type CategoryCount,
} from '@/lib/workbench/mail-analysis';
import type { MailAnalysisPanel } from '@/types/mail-analysis';

import { CATEGORY_LOOK } from './category-look';

const PREFIX = 'workbench.mail.analysis';
/** The counts a phone's bar has room for. */
const PHONE_COUNTS = 4;

export interface AnalysisFoldedBarProps {
  lng: Language;
  zone: string | undefined;
  panel: MailAnalysisPanel;
  onUnfold: () => void;
}

function CountChip({ item, words }: { item: CategoryCount; words: string | null }) {
  const look = CATEGORY_LOOK[item.category];
  const Icon = look.icon;
  return (
    <span
      className={cn(
        'inline-flex h-6 shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border px-1.5 text-xs font-semibold tabular-nums',
        look.tile
      )}
    >
      <Icon className="size-3" aria-hidden="true" />
      {words ?? item.count}
    </span>
  );
}

/** Everything the bar says, in words, in the app's language: its accessible name. */
function barName(
  t: TextTranslator,
  lng: Language,
  panel: MailAnalysisPanel,
  readTime: string | null
): string {
  const parts = heldCategories(panel.counts).map(item =>
    t(`${PREFIX}.count_${item.category}`, { count: item.count })
  );
  const stopped = analysisStopped(panel);
  if (panel.counts.pending > 0) {
    const waiting = stopped ? 'count_waiting' : 'count_pending';
    parts.push(t(`${PREFIX}.${waiting}`, { count: panel.counts.pending }));
  }
  if (stopped) parts.push(t(`${PREFIX}.bar_stopped`));
  const summary =
    parts.length > 0
      ? new Intl.ListFormat(getIntlLocale(lng), { type: 'conjunction' }).format(parts)
      : t(`${PREFIX}.bar_none`);
  // Its name starts with the word it shows, then says what LIA does here (WCAG 2.5.3).
  const title = t(`${PREFIX}.heading_name`);
  return readTime
    ? t(`${PREFIX}.bar_name_read`, { title, summary, time: readTime })
    : t(`${PREFIX}.bar_name`, { title, summary });
}

export const AnalysisFoldedBar = forwardRef<HTMLButtonElement, AnalysisFoldedBarProps>(
  function AnalysisFoldedBar({ lng, zone, panel, onUnfold }, ref) {
    const { t } = useTranslation(lng);
    const held = heldCategories(panel.counts);
    const narrow = barCounts(panel.counts, PHONE_COUNTS);
    const first = firstToSee(panel.rows);
    const readTime = panel.read.synced_at
      ? formatDate(panel.read.synced_at, lng, {
          hour: '2-digit',
          minute: '2-digit',
          timeZone: zone,
        })
      : null;
    return (
      <button
        ref={ref}
        type="button"
        aria-expanded={false}
        aria-label={barName(t, lng, panel, readTime)}
        onClick={onUnfold}
        className="flex h-10 w-full min-w-0 items-center gap-2 rounded-surface border bg-card pl-1.5 pr-2.5 text-left transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <AssistStars className="size-4 shrink-0" aria-hidden="true" />
        <span className="shrink-0 whitespace-nowrap text-sm font-semibold">
          {t(`${PREFIX}.heading`)}
        </span>
        <span className="hidden min-w-0 items-center gap-1.5 lg:flex">
          {held.map(item => (
            <CountChip
              key={item.category}
              item={item}
              words={t(`${PREFIX}.count_${item.category}`, { count: item.count })}
            />
          ))}
        </span>
        <span className="flex min-w-0 items-center gap-1 overflow-hidden lg:hidden">
          {narrow.shown.map(item => (
            <CountChip key={item.category} item={item} words={null} />
          ))}
        </span>
        {first && (
          <span className="hidden min-w-0 flex-1 truncate text-sm text-muted-foreground xl:inline">
            <span
              className="mx-1.5 inline-block h-4 w-px bg-border align-middle"
              aria-hidden="true"
            />
            {t(`${PREFIX}.first`)}{' '}
            <b className="font-semibold text-foreground">
              {first.sender_name || first.sender_address}
            </b>{' '}
            {first.summary}
          </span>
        )}
        <span className="min-w-0 flex-1" />
        {narrow.others > 0 && (
          <span className="shrink-0 whitespace-nowrap text-xs text-muted-foreground lg:hidden">
            {t(`${PREFIX}.others`, { count: narrow.others })}
          </span>
        )}
        {analysisStopped(panel) ? (
          <span className="hidden shrink-0 whitespace-nowrap text-xs text-muted-foreground sm:inline">
            {t(`${PREFIX}.stopped_short`)}
          </span>
        ) : (
          analysisAtWork(panel) && (
            <span className="hidden shrink-0 whitespace-nowrap text-xs text-muted-foreground sm:inline">
              {t(`${PREFIX}.at_work`)}
            </span>
          )
        )}
        {readTime && (
          <span className="hidden shrink-0 text-xs tabular-nums text-muted-foreground sm:inline">
            {readTime}
          </span>
        )}
      </button>
    );
  }
);
