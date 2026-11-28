'use client';

/**
 * The panels of the meeting page (ADR-258): facts, progress, failure,
 * minutes with their toolbar, transcript. Each one small (CC discipline);
 * the page composes them and owns the draft.
 */

import { useState } from 'react';
import {
  AudioLines,
  CalendarDays,
  CircleAlert,
  ClipboardList,
  Clock3,
  Coins,
  Download,
  FileText,
  Hourglass,
  Mail,
  MapPin,
  Pencil,
  RefreshCw,
  Replace,
  RotateCcw,
  Save,
  ScrollText,
  Trash2,
  X,
  type LucideIcon,
} from '@/lib/icons';

import {
  FACT_ROW,
  FACT_VALUE,
  FactTitle,
  MeetingFormatFact,
} from '@/components/meetings/MeetingDetailLinks';
import { MeetingProgress } from '@/components/meetings/MeetingProgress';
import { MeetingReportEditor } from '@/components/meetings/MeetingReportEditor';
import { MeetingReportView } from '@/components/meetings/MeetingReportView';
import { MeetingStatusBadge } from '@/components/meetings/MeetingStatusBadge';
import { Alert } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { type MeetingActions, meetingErrorLabel } from '@/components/meetings/useMeetingActions';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { apiEndpointUrl } from '@/lib/api-client';
import { formatEuro } from '@/lib/format';
import { meetingPdfEndpoint } from '@/lib/meetings/api';
import { isLiveFormat } from '@/lib/meetings/audio-format';
import { formatElapsed } from '@/lib/meetings/format';
import type { MeetingDetail, MeetingReport, TranscriptTurn } from '@/types/meetings';

function Fact({
  icon,
  label,
  value,
  lng,
}: {
  icon: LucideIcon;
  label: string;
  value: string | null | undefined;
  lng: Language;
}) {
  if (!value) return null;
  return (
    <div className={FACT_ROW}>
      <FactTitle icon={icon} label={label} lng={lng} />
      <dd className={FACT_VALUE}>{value}</dd>
    </div>
  );
}

function timeRange(lng: Language, meeting: MeetingDetail): string {
  const time = new Intl.DateTimeFormat(lng, {
    timeStyle: 'short',
    timeZone: meeting.client_timezone,
  });
  const start = time.format(new Date(meeting.started_at));
  return meeting.stopped_at ? `${start} – ${time.format(new Date(meeting.stopped_at))}` : start;
}

export function MeetingFacts({ lng, meeting }: { lng: Language; meeting: MeetingDetail }) {
  const { t } = useTranslation(lng);
  const date = new Intl.DateTimeFormat(lng, {
    dateStyle: 'full',
    timeZone: meeting.client_timezone,
  }).format(new Date(meeting.started_at));
  // The total alone (owner request 2026-11-25): what each paid unit cost, and a unit with
  // no administered price, stay said on the minutes' card of the chat.
  const costValue =
    meeting.total_cost_eur === null ? null : formatEuro(meeting.total_cost_eur, 4, lng);
  return (
    <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <Fact lng={lng} icon={CalendarDays} label={t('meetings.detail.date')} value={date} />
      <Fact
        lng={lng}
        icon={Clock3}
        label={t('meetings.detail.time')}
        value={timeRange(lng, meeting)}
      />
      <Fact
        lng={lng}
        icon={Hourglass}
        label={t('meetings.detail.duration')}
        value={
          meeting.audio_duration_seconds ? formatElapsed(meeting.audio_duration_seconds) : null
        }
      />
      <Fact
        lng={lng}
        icon={MapPin}
        label={t('meetings.detail.location')}
        value={meeting.location_label}
      />
      <Fact
        lng={lng}
        icon={AudioLines}
        label={t('meetings.detail.engine')}
        value={meeting.stt_provider ? t(`meetings.banner.engine.${meeting.stt_provider}`) : null}
      />
      <Fact lng={lng} icon={Coins} label={t('meetings.detail.cost')} value={costValue} />
      <MeetingFormatFact lng={lng} meeting={meeting} />
    </dl>
  );
}

export function ProcessingPanel({
  lng,
  meeting,
  actions,
}: {
  lng: Language;
  meeting: MeetingDetail;
  actions: MeetingActions;
}) {
  const { t } = useTranslation(lng);
  // A retry is visible as soon as a claim was spent or a previous attempt left
  // its reason (a queued row after a failure, a running second attempt). A row
  // released without consuming an attempt (usage limit) has a reason but no
  // claim to count: the reason alone is shown.
  const spent = meeting.attempts;
  const previousError = meeting.last_error_code;
  const retrying = spent > 1 || previousError !== null;
  return (
    <section className="rounded-lg border border-primary/30 bg-primary/5 p-4">
      <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold">
        <RefreshCw className="h-4 w-4 animate-spin text-primary" aria-hidden="true" />
        {t('meetings.detail.progress_title')}
      </h2>
      <MeetingProgress lng={lng} status={meeting.status} stage={meeting.stage} />
      {retrying && (
        <p className="mt-2 text-xs text-muted-foreground">
          {spent >= 1 && (
            <span className="font-medium text-foreground">
              {t('meetings.detail.attempt_of', { attempt: spent, max: meeting.max_attempts })}
            </span>
          )}
          {previousError !== null && (
            <>
              {spent >= 1 && ' · '}
              <span>{t('meetings.detail.previous_attempt')}</span>{' '}
              <span>{meetingErrorLabel(t, previousError)}</span>
            </>
          )}
        </p>
      )}
      {meeting.worker_stale ? (
        <div className="mt-3 space-y-3">
          <Alert variant="warning">{t('meetings.detail.worker_stale_hint')}</Alert>
          <Button
            type="button"
            size="sm"
            variant="destructive"
            onClick={() => void actions.remove()}
          >
            <Trash2 className="mr-1 h-4 w-4" aria-hidden="true" />
            {t('meetings.detail.delete')}
          </Button>
        </div>
      ) : (
        <p className="mt-2 text-xs text-muted-foreground">{t('meetings.detail.processing_hint')}</p>
      )}
    </section>
  );
}

export function FailedPanel({
  lng,
  meeting,
  actions,
}: {
  lng: Language;
  meeting: MeetingDetail;
  actions: MeetingActions;
}) {
  const { t } = useTranslation(lng);
  // The processing asked again is on its way: its Retry says so and refuses another. Once
  // queued, the panel leaves, and the keyboard its Retry held goes on.
  const [retrying, setRetrying] = useState(false);
  async function retry() {
    setRetrying(true);
    try {
      await actions.retry();
    } finally {
      setRetrying(false);
    }
  }
  return (
    <section className="rounded-lg border border-destructive/40 bg-destructive/10 p-4">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-destructive">
        <CircleAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
        {t('meetings.detail.failed_title')}
      </h2>
      {meeting.last_error_code && (
        <p className="mt-1 text-sm">{meetingErrorLabel(t, meeting.last_error_code)}</p>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        {meeting.audio_purged_at === null && (
          <RetryButton
            type="button"
            size="sm"
            variant="default"
            busy={retrying}
            onRetry={() => void retry()}
          >
            <RefreshCw className="mr-1 h-4 w-4" aria-hidden="true" />
            {t('meetings.detail.retry')}
          </RetryButton>
        )}
        <Button type="button" size="sm" variant="destructive" onClick={() => void actions.remove()}>
          <Trash2 className="mr-1 h-4 w-4" aria-hidden="true" />
          {t('meetings.detail.delete')}
        </Button>
      </div>
    </section>
  );
}

interface MinutesPanelProps {
  lng: Language;
  meeting: MeetingDetail;
  report: MeetingReport;
  draft: MeetingReport | null;
  regenerating: boolean;
  isActing: boolean;
  onDraftChange: (draft: MeetingReport | null) => void;
  actions: MeetingActions;
  /** Opens the « Change the format » dialog (ADR-259). */
  onChangeFormat: () => void;
}

function MinutesToolbar({
  lng,
  meeting,
  report,
  draft,
  regenerating,
  isActing,
  onDraftChange,
  actions,
  onChangeFormat,
}: MinutesPanelProps) {
  const { t } = useTranslation(lng);
  if (draft !== null) {
    return (
      <>
        <Button
          type="button"
          size="sm"
          onClick={() => void actions.save(draft)}
          isLoading={isActing}
        >
          <Save className="mr-1 h-4 w-4" aria-hidden="true" />
          {t('common.save')}
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={() => onDraftChange(null)}>
          <X className="mr-1 h-4 w-4" aria-hidden="true" />
          {t('common.cancel')}
        </Button>
      </>
    );
  }
  const canRebuild = !isActing && !regenerating && meeting.has_transcript;
  return (
    <>
      <Button
        type="button"
        size="sm"
        variant="default"
        aria-disabled={regenerating}
        onClick={() => !regenerating && onDraftChange(structuredClone(report))}
      >
        <Pencil className="mr-1 h-4 w-4" aria-hidden="true" />
        {t('meetings.detail.edit')}
      </Button>
      {/* Short words on the bar (owner request 2026-11-24); the sentence stays on hover. */}
      <Button type="button" size="sm" variant="outline" asChild>
        <a
          href={apiEndpointUrl(meetingPdfEndpoint(meeting.id))}
          target="_blank"
          rel="noopener"
          title={t('meetings.detail.pdf_hint')}
        >
          <Download className="mr-1 h-4 w-4" aria-hidden="true" />
          {t('meetings.detail.pdf')}
        </a>
      </Button>
      <Button
        type="button"
        size="sm"
        variant="outline"
        onClick={() => !isActing && void actions.email()}
        aria-disabled={isActing}
        title={t('meetings.detail.email_hint')}
      >
        <Mail className="mr-1 h-4 w-4" aria-hidden="true" />
        {t('meetings.detail.email')}
      </Button>
      <Button
        type="button"
        size="sm"
        variant="outline"
        aria-disabled={!canRebuild}
        onClick={() => canRebuild && void actions.regenerate()}
        title={t('meetings.detail.regenerate_hint')}
      >
        <RefreshCw className="mr-1 h-4 w-4" aria-hidden="true" />
        {t('meetings.detail.regenerate')}
      </Button>
      <Button
        type="button"
        size="sm"
        variant="outline"
        aria-disabled={!canRebuild}
        onClick={() => canRebuild && onChangeFormat()}
        title={t('meetings.detail.change_format_hint')}
      >
        <Replace className="mr-1 h-4 w-4" aria-hidden="true" />
        {t('meetings.detail.change_format')}
      </Button>
      {meeting.report_is_edited && (
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => void actions.resetReport()}
        >
          <RotateCcw className="mr-1 h-4 w-4" aria-hidden="true" />
          {t('meetings.detail.reset')}
        </Button>
      )}
    </>
  );
}

export function MinutesPanel(props: MinutesPanelProps) {
  const { lng, meeting, report, draft, onDraftChange } = props;
  const { t } = useTranslation(lng);
  return (
    <section className="space-y-4 rounded-surface border border-border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold">
          <FileText className="h-4 w-4 text-primary" aria-hidden="true" />
          {t('meetings.detail.minutes_title')}
        </h2>
        <span className="ml-auto flex flex-wrap gap-2">
          <MinutesToolbar {...props} />
        </span>
      </div>
      {meeting.email_sent_at && (
        <p className="text-xs text-muted-foreground">
          {t('meetings.detail.email_sent', {
            when: new Intl.DateTimeFormat(lng, { dateStyle: 'medium', timeStyle: 'short' }).format(
              new Date(meeting.email_sent_at)
            ),
          })}
        </p>
      )}
      {meeting.index_state && (
        <p className="text-xs text-muted-foreground">
          {t(`meetings.detail.index_${meeting.index_state}`)}
        </p>
      )}
      {draft !== null ? (
        <MeetingReportEditor lng={lng} value={draft} onChange={onDraftChange} />
      ) : (
        <MeetingReportView lng={lng} report={report} />
      )}
    </section>
  );
}

function TranscriptList({ lng, turns }: { lng: Language; turns: TranscriptTurn[] }) {
  const { t } = useTranslation(lng);
  return (
    <ol className="max-h-96 space-y-2 overflow-y-auto rounded-lg border border-border bg-background p-3 text-sm">
      {turns.map((turn, index) => (
        <li key={`${turn.start}-${index}`} className="grid grid-cols-[3.5rem_4rem_1fr] gap-2">
          <span className="tabular-nums text-muted-foreground">{formatElapsed(turn.start)}</span>
          <span className="font-medium">{turn.speaker}</span>
          <span>{turn.text}</span>
        </li>
      ))}
      {turns.length === 0 && (
        <li className="text-muted-foreground">{t('meetings.detail.transcript_deleted')}</li>
      )}
    </ol>
  );
}

export function TranscriptPanel({
  lng,
  meeting,
  shown,
  onToggle,
  actions,
}: {
  lng: Language;
  meeting: MeetingDetail;
  shown: boolean;
  onToggle: () => void;
  actions: MeetingActions;
}) {
  const { t } = useTranslation(lng);
  return (
    <section className="space-y-3 rounded-surface border border-border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold">
          <ScrollText className="h-4 w-4 text-primary" aria-hidden="true" />
          {t('meetings.detail.transcript_title')}
        </h2>
        {meeting.has_transcript && (
          <span className="ml-auto flex flex-wrap gap-2">
            <Button type="button" size="sm" variant="outline" onClick={onToggle}>
              {t(shown ? 'meetings.detail.transcript_hide' : 'meetings.detail.transcript_show')}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="text-destructive"
              onClick={() => void actions.deleteTranscript()}
            >
              <Trash2 className="mr-1 h-4 w-4" aria-hidden="true" />
              {t('meetings.detail.delete_transcript')}
            </Button>
          </span>
        )}
      </div>
      {!meeting.has_transcript && (
        <p className="text-sm text-muted-foreground">{t('meetings.detail.transcript_deleted')}</p>
      )}
      {shown && meeting.transcript && <TranscriptList lng={lng} turns={meeting.transcript} />}
    </section>
  );
}

/** Every speaker unnamed → the minutes carry the numbering notice. */
function speakersUnnamed(report: MeetingReport | null): boolean {
  return (
    report !== null &&
    report.participants.length > 0 &&
    report.participants.every(participant => participant.name === null)
  );
}

export function MeetingHeader({
  lng,
  meeting,
  report,
}: {
  lng: Language;
  meeting: MeetingDetail;
  report: MeetingReport | null;
}) {
  const { t } = useTranslation(lng);
  return (
    <header className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight">
          <ClipboardList className="h-6 w-6 text-primary" aria-hidden="true" />
          {report?.title ?? t('meetings.list.untitled')}
        </h1>
        <MeetingStatusBadge
          lng={lng}
          status={meeting.status}
          stage={meeting.stage}
          size="default"
        />
        {/* A file the person imported, not a recording LIA heard (2026-10-24). */}
        {!isLiveFormat(meeting.audio_format) && (
          <Badge size="sm">{t('meetings.detail.imported_badge')}</Badge>
        )}
        {report && (
          <Badge size="sm">
            {t(
              meeting.report_is_edited
                ? 'meetings.detail.edited_badge'
                : 'meetings.detail.generated_badge'
            )}
          </Badge>
        )}
      </div>
      {/* A rule parts the title from what is known of the meeting (owner request
          2026-11-25). */}
      <div className="border-t pt-3">
        <MeetingFacts lng={lng} meeting={meeting} />
      </div>
      {meeting.audio_gaps > 0 && (
        <p className="text-sm text-warning">
          {t('meetings.detail.gaps_notice', { count: meeting.audio_gaps })}
        </p>
      )}
      {speakersUnnamed(report) && (
        <p className="text-sm text-muted-foreground">{t('meetings.detail.no_names_notice')}</p>
      )}
    </header>
  );
}

/** What a READY meeting shows under its minutes: the transcript and the delete. */
export function ReadyTail({
  lng,
  meeting,
  shown,
  onToggle,
  actions,
}: {
  lng: Language;
  meeting: MeetingDetail;
  shown: boolean;
  onToggle: () => void;
  actions: MeetingActions;
}) {
  const { t } = useTranslation(lng);
  return (
    <>
      <TranscriptPanel
        lng={lng}
        meeting={meeting}
        shown={shown}
        onToggle={onToggle}
        actions={actions}
      />
      <div className="flex justify-end">
        <Button type="button" size="sm" variant="destructive" onClick={() => void actions.remove()}>
          <Trash2 className="mr-1 h-4 w-4" aria-hidden="true" />
          {t('meetings.detail.delete')}
        </Button>
      </div>
    </>
  );
}
