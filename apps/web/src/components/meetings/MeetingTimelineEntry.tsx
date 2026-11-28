'use client';

import { MeetingOpenLink } from './MeetingNavigation';
import {
  AudioLines,
  BookOpen,
  CheckCheck,
  Clock3,
  Coins,
  FileText,
  Info,
  Users,
  type LucideIcon,
} from '@/lib/icons';
import type { ReactNode, RefObject } from 'react';
import { MeetingRowDelete } from './MeetingRowDelete';
import { Disclosure } from '@/components/ui/disclosure';
import { MeetingStatusBadge } from './MeetingStatusBadge';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatEuro } from '@/lib/format';
import { formatElapsed } from '@/lib/meetings/format';
import { isSelectable } from '@/lib/meetings/selection';
import type { MeetingTimelineItem } from '@/lib/meetings/timeline';
import type { MeetingSummary } from '@/types/meetings';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

interface FactProps {
  icon: LucideIcon;
  label: string;
  children: ReactNode;
  wide?: boolean;
}
function Fact({ icon: Icon, label, children, wide }: FactProps) {
  return (
    <div className={wide ? 'basis-full' : ''}>
      <dt className="sr-only">{label}</dt>
      <dd className="flex min-w-0 items-start gap-1.5">
        <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
        <span className="min-w-0 [overflow-wrap:anywhere]">{children}</span>
      </dd>
    </div>
  );
}

/** Data only: the desktop and folded mobile views share this renderer, never another fetch. */
function RecordingFacts({ meeting, lng }: { meeting: MeetingSummary; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <dl className="flex min-w-0 flex-wrap gap-x-4 gap-y-2 text-xs leading-relaxed text-muted-foreground">
      {meeting.audio_duration_seconds !== null &&
        Number.isFinite(meeting.audio_duration_seconds) && (
          <Fact icon={Clock3} label={t('meetings.detail.duration')}>
            {formatElapsed(meeting.audio_duration_seconds)}
          </Fact>
        )}
      {meeting.status === 'ready' && (
        <>
          <Fact
            icon={Users}
            label={t('meetings.list.participants', { count: meeting.participants_count })}
          >
            {t('meetings.list.participants', { count: meeting.participants_count })}
          </Fact>
          <Fact
            icon={CheckCheck}
            label={t('meetings.list.actions', { count: meeting.action_items_count })}
          >
            {t('meetings.list.actions', { count: meeting.action_items_count })}
          </Fact>
        </>
      )}
      {meeting.total_cost_eur !== null && meeting.total_cost_eur > 0 && (
        <Fact icon={Coins} label={t('meetings.detail.cost')}>
          {formatEuro(meeting.total_cost_eur, 4, lng)}
        </Fact>
      )}
      {meeting.template_name && (
        <Fact icon={FileText} label={t('meetings.detail.format')} wide>
          {meeting.template_name}
          {meeting.template_selection && (
            <span> · {t(`meetings.detail.format_selection.${meeting.template_selection}`)}</span>
          )}
        </Fact>
      )}
      {meeting.index_state && (
        <Fact icon={BookOpen} label={t('meetings.list.index_label')} wide>
          {t(`meetings.detail.index_${meeting.index_state}`)}
        </Fact>
      )}
      {meeting.stt_provider && (
        <Fact icon={AudioLines} label={t('meetings.detail.engine')}>
          {t(`meetings.banner.engine.${meeting.stt_provider}`)}
        </Fact>
      )}
      {meeting.source_meeting_id && (
        <Fact icon={FileText} label={t('meetings.detail.derived_from')} wide>
          <MeetingOpenLink
            id={meeting.source_meeting_id}
            href={buildLocalizedPath(
              `/dashboard/meetings/${encodeURIComponent(meeting.source_meeting_id)}`,
              lng
            )}
            className="text-primary underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-ring"
          >
            {t('meetings.detail.derived_from')}
          </MeetingOpenLink>
        </Fact>
      )}
    </dl>
  );
}

/**
 * Start and end on ONE line at every width (owner request 2026-11-24). A meeting that
 * ends on a later day says that day on the line below, so the hours keep their line; only
 * the hour a clock change made ambiguous, which carries its offset, is too long for the
 * desktop column and lets its end wrap, whole.
 */
function CaptureTimes({ item, lng }: { item: MeetingTimelineItem; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-1.5 gap-y-1 text-sm tabular-nums">
      <span className="inline-flex items-center gap-1.5 font-semibold">
        <Clock3 className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {item.start ? (
          <time
            dateTime={item.meeting.started_at}
            aria-label={t('meetings.list.start_time', { time: item.start })}
          >
            {item.start}
          </time>
        ) : (
          <span>{t('meetings.list.unknown_time')}</span>
        )}
      </span>
      {item.end && (
        <span className="inline-flex min-w-0 items-center gap-1.5 whitespace-nowrap text-sm font-semibold text-muted-foreground">
          <span aria-hidden="true">—</span>
          <time
            dateTime={item.meeting.stopped_at ?? undefined}
            aria-label={t('meetings.list.end_time', {
              time: `${item.end}${item.endDay ? ` · ${item.endDay}` : ''}`,
            })}
          >
            {item.end}
          </time>
        </span>
      )}
      {/* The end's day, already in the end's name: drawn for the eye under the hours. */}
      {item.end && item.endDay && (
        <span
          aria-hidden="true"
          className="basis-full ps-[22px] text-xs font-medium text-muted-foreground"
        >
          {item.endDay}
        </span>
      )}
    </div>
  );
}

export function MeetingTimelineEntry({
  item,
  lng,
  onDelete,
  deleteDisabled,
  deleting,
  focusTarget,
  detailHref,
}: {
  item: MeetingTimelineItem;
  lng: Language;
  onDelete: () => void;
  deleteDisabled: boolean;
  deleting: boolean;
  focusTarget: RefObject<HTMLHeadingElement | null>;
  /** Optional localized return-context URL, supplied by a paged list. */
  detailHref?: string;
}) {
  const { t } = useTranslation(lng);
  const { meeting } = item;
  const title = meeting.title?.trim() || t('meetings.list.untitled');
  const selectable = isSelectable(meeting);
  return (
    <li className="min-w-0 px-3 py-4 sm:px-4 md:grid md:grid-cols-[8rem_minmax(0,1fr)] md:gap-4">
      {/* The status sits on the hours' line, centred on it (owner request 2026-11-24). */}
      <div className="mb-2 flex min-w-0 items-start justify-between gap-2 md:mb-0 md:block md:pt-3">
        <CaptureTimes item={item} lng={lng} />
        {/* A flex box the height of the hours' first line, at its top: the badge is centred on
            that line, never on the day a late end adds below it (an inline box would also add
            its descent under the badge). */}
        <span className="flex min-h-5 max-w-[45%] shrink-0 items-center md:hidden [&>span]:h-auto [&>span]:min-h-5 [&>span]:whitespace-normal [&>span]:py-0.5">
          <MeetingStatusBadge lng={lng} status={meeting.status} stage={meeting.stage} />
        </span>
      </div>
      <div className="min-w-0">
        <div className="flex min-w-0 items-start gap-2">
          <MeetingOpenLink
            id={meeting.id}
            href={
              detailHref ??
              buildLocalizedPath(`/dashboard/meetings/${encodeURIComponent(meeting.id)}`, lng)
            }
            className="min-h-11 min-w-0 flex-1 pb-1 pt-2.5 font-medium leading-relaxed text-primary underline-offset-4 [overflow-wrap:anywhere] hover:underline focus-visible:rounded focus-visible:outline-2 focus-visible:outline-ring md:py-2.5"
          >
            {title}
          </MeetingOpenLink>
          {/* A box the height of the hours' line, at its height: the badge is centred
              on it, whatever its own height. */}
          <span className="mt-3 hidden h-5 max-w-[40%] items-center md:flex [&>span]:h-auto [&>span]:min-h-5 [&>span]:whitespace-normal [&>span]:py-0.5">
            <MeetingStatusBadge lng={lng} status={meeting.status} stage={meeting.stage} />
          </span>
        </div>
        {/* On a phone the facts wait behind a quiet « Details » toggle beside
            the row's delete. It is a line of the card, not a panel of its own:
            no ground and no edge, or a strip stops short of the delete it
            shares the line with (owner, 2026-11-11). Opened, the facts read
            straight on the card, as they do on a desktop; the delete stays
            level with the toggle. */}
        <div className="flex items-start gap-2 md:mt-2 md:items-end">
          <div className="hidden min-w-0 flex-1 md:block">
            <RecordingFacts meeting={meeting} lng={lng} />
          </div>
          <Disclosure
            icon={Info}
            title={t('common.details')}
            className="min-w-0 flex-1 rounded-none border-0 bg-transparent px-0 md:hidden [&>summary]:ml-auto [&>summary]:min-h-11 [&>summary]:w-fit [&>summary]:text-sm [&>summary]:font-semibold [&>summary]:text-muted-foreground"
          >
            <RecordingFacts meeting={meeting} lng={lng} />
          </Disclosure>
          <div className="ml-auto shrink-0">
            <MeetingRowDelete
              lng={lng}
              title={title}
              unavailable={!selectable}
              disabled={deleteDisabled}
              busy={deleting}
              onDelete={onDelete}
              focusTarget={focusTarget}
            />
          </div>
        </div>
      </div>
    </li>
  );
}
