'use client';

/**
 * What a meeting says about its format and its lineage (ADR-259), kept out of
 * the panels hotspot: the title a fact of the header wears (its icon, then its
 * word), the format fact (name, how it was chosen, the model's reason when it
 * chose), and the links between minutes written from the same transcript.
 */

import { FileText, GitBranch, type LucideIcon } from '@/lib/icons';

import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { MeetingDetail } from '@/types/meetings';

type FormatFacts = Pick<
  MeetingDetail,
  'template_name' | 'template_selection' | 'template_selection_reason'
>;

/**
 * One fact of the header. On a phone it reads on one line: its word, the language's label
 * separator, then its value at its right, word and value on ONE baseline, a long value
 * folding under its own start (owner requests 2026-11-25 and 2026-11-26); from `sm` the
 * value stands under its word and the separator is gone.
 */
export const FACT_ROW = 'flex flex-wrap items-baseline gap-x-1.5 sm:block';
export const FACT_VALUE = 'min-w-0 flex-1 text-sm';

/**
 * The title of one fact of the header: its icon, in the theme colour, then its word. The
 * WORD is what the row's baseline reads: an icon first in line would lend its bottom edge
 * instead and lift the word above its value, so the icon is centred beside it.
 */
export function FactTitle({
  icon: Icon,
  label,
  lng,
}: {
  icon: LucideIcon;
  label: string;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  return (
    <dt className="flex items-baseline gap-1.5 text-xs text-muted-foreground">
      <Icon className="h-3.5 w-3.5 shrink-0 self-center text-primary" aria-hidden="true" />
      <span>
        {label}
        <span className="sm:hidden">{t('common.label_separator')}</span>
      </span>
    </dt>
  );
}

/** The « Format » fact of the header list; nothing when the meeting has no template yet. */
export function MeetingFormatFact({ lng, meeting }: { lng: Language; meeting: FormatFacts }) {
  const { t } = useTranslation(lng);
  if (!meeting.template_name) return null;
  return (
    <div className={FACT_ROW}>
      <FactTitle icon={FileText} label={t('meetings.detail.format')} lng={lng} />
      <dd className={FACT_VALUE}>
        <span>{meeting.template_name}</span>
        {meeting.template_selection && (
          <>
            <span className="text-muted-foreground"> · </span>
            <span className="text-muted-foreground">
              {t(`meetings.detail.format_selection.${meeting.template_selection}`)}
            </span>
          </>
        )}
      </dd>
      {meeting.template_selection === 'auto' && meeting.template_selection_reason && (
        <dd className="basis-full text-xs text-muted-foreground">
          {meeting.template_selection_reason}
        </dd>
      )}
    </div>
  );
}

type Lineage = Pick<MeetingDetail, 'source_meeting_id' | 'derived_count'>;

/** The links between minutes sharing one transcript; nothing when there are none. */
export function MeetingLineage({
  lng,
  meeting,
  onOpenMeeting,
}: {
  lng: Language;
  meeting: Lineage;
  onOpenMeeting: (id: string) => void;
}) {
  const { t } = useTranslation(lng);
  const source = meeting.source_meeting_id;
  if (source === null && meeting.derived_count === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
      <GitBranch className="h-4 w-4 text-primary" aria-hidden="true" />
      {source !== null && (
        <Button
          type="button"
          variant="link"
          size="sm"
          className="h-auto p-0"
          onClick={() => onOpenMeeting(source)}
        >
          {t('meetings.detail.derived_from')}
        </Button>
      )}
      {meeting.derived_count > 0 && (
        <span>{t('meetings.detail.derived_count', { count: meeting.derived_count })}</span>
      )}
    </div>
  );
}
