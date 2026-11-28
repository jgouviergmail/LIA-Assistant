'use client';

import { useId, useRef, useState } from 'react';
import {
  History,
  Play,
  Trash2,
  Target,
  CalendarDays,
  ClipboardList,
  ArrowRight,
  Pause,
  Copy,
} from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { FilterChip } from '@/components/ui/filter-chip';
import { InfoBox } from '@/components/ui/info-box';
import { SectionHeader } from '@/components/ui/section-header';
import { RowActions } from '@/components/ui/row-actions';
import { RowSelect } from '@/components/ui/row-select';
import { TimelineDayGroup, TimelineGroup } from '@/components/ui/timeline-group';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from '@/components/ui/dialog';
import { useConfirm } from '@/components/ui/use-confirm';
import { usePressedButton } from '@/hooks/usePressedButton';
import {
  intervalRemainingSeconds,
  formatFocusTime,
  holdsOpenClock,
  intervalDuration,
} from '@/lib/focus/clock';
import { focusPhaseTone } from '@/lib/status-tone';
import { projectLocalDays } from '@/lib/timeline-days';
import {
  duplicateFrom,
  historyEntries,
  preparationFrom,
  sessionGroups,
  type FocusHistoryEntry,
} from '@/lib/focus/history';
import type { FocusController } from '@/hooks/useFocus';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { FocusPreparationSeed, FocusInterval } from '@/types/focus';
import { FocusSavedRecap } from './FocusSaved';
import { FocusDuration } from './FocusDuration';
import { FocusAssessment, FocusRecordDate, FocusNextStep } from './FocusRecord';
import { useFocusSelection } from './FocusHistorySelection';

interface HistoryProps {
  focus: FocusController;
  lng: Language;
  timezone: string;
  onResume: (seed: FocusPreparationSeed, existingId?: string) => void;
}

/** One history owns the record, recap, assessment, continuation and individual deletion. */
export function FocusHistory({ focus, lng, timezone, onResume }: HistoryProps) {
  const { t } = useTranslation(lng);
  const { confirm, confirmDialog } = useConfirm();
  const heading = useRef<HTMLHeadingElement>(null);
  const recapOpener = useRef<HTMLButtonElement | null>(null);
  const groupId = useId();
  const [mode, setMode] = useState<'day' | 'session'>('day');
  const [viewing, setViewing] = useState<string | null>(null);
  const data = focus.data!;
  const rows = historyEntries(data, focus.now);
  const recap = data.outcomes.find(row => row.id === viewing);
  const selected = useFocusSelection(focus, rows, lng, () => heading.current?.focus());
  const erase = async (entry: FocusHistoryEntry) => {
    if (
      !(await confirm({
        title: t('focus.delete_session_title'),
        description: t('focus.delete_session_notice'),
        confirmLabel: t('focus.erase'),
      }))
    )
      return;
    const erased = entry.interval
      ? await focus.command(entry.interval, 'delete', undefined, undefined, { delete_saved: true })
      : await focus.removeOutcome(entry.outcome!.id, true);
    if (erased) setViewing(null);
    heading.current?.focus();
  };
  const renderRows = (entries: FocusHistoryEntry[]) => (
    <ul className="divide-y divide-border">
      {entries.map(entry => (
        <HistoryItem
          key={entry.id}
          entry={entry}
          focus={focus}
          lng={lng}
          timezone={timezone}
          timeOnly={mode === 'day'}
          selected={selected.selection.isSelected(entry.id)}
          onToggle={() => selected.selection.toggle(entry.id)}
          onResume={onResume}
          onErase={() => void erase(entry)}
          onView={opener => {
            recapOpener.current = opener;
            setViewing(entry.outcome!.id);
          }}
        />
      ))}
    </ul>
  );
  return (
    <section
      className="min-w-0 space-y-5"
      aria-busy={focus.loading || focus.refreshing || undefined}
    >
      <SectionHeader
        level={2}
        icon={History}
        title={t('focus.history_tab')}
        headingRef={heading}
        description={t('focus.history_hint')}
      />
      <div role="group" aria-label={t('focus.group_by')} className="flex flex-wrap gap-2">
        <FilterChip
          active={mode === 'day'}
          label={t('focus.by_day')}
          icon={CalendarDays}
          onToggle={() => setMode('day')}
        />
        <FilterChip
          active={mode === 'session'}
          label={t('focus.by_session')}
          icon={Target}
          onToggle={() => setMode('session')}
        />
      </div>
      {holdsOpenClock(data.current) && (
        <InfoBox className="bg-card text-sm text-muted-foreground">
          {t('focus.history_current_hint')}
        </InfoBox>
      )}
      {selected.bar}
      {!rows.length && (
        <div className="rounded-surface border bg-card px-4 sm:px-6">
          <EmptyState icon={History} description={t('focus.empty')} />
        </div>
      )}
      {mode === 'day'
        ? projectLocalDays(
            rows,
            lng,
            timezone,
            row => row.date,
            row => row.id
          ).map(group => (
            <TimelineDayGroup
              key={group.key}
              headingId={`${groupId}-${group.key}`}
              heading={group.title}
              level={3}
              dayNumber={group.day}
              month={group.month}
            >
              {renderRows(group.items)}
            </TimelineDayGroup>
          ))
        : sessionGroups(rows).map((group, index) => (
            <TimelineGroup
              key={group.session.id}
              headingId={`${groupId}-${group.session.id}`}
              heading={
                <span className="break-words">
                  <span className="sr-only">{index + 1}. </span>
                  {group.session.title || t('focus.untitled')}
                </span>
              }
              icon={Target}
              level={3}
              presentation="day"
            >
              <div className="overflow-hidden rounded-surface border bg-card shadow-sm">
                {renderRows(group.entries)}
              </div>
            </TimelineGroup>
          ))}
      <HistoryPages focus={focus} lng={lng} />
      <PendingRequests focus={focus} lng={lng} />
      <Dialog
        open={!!recap}
        onOpenChange={open => {
          if (!open) setViewing(null);
        }}
      >
        <DialogContent
          onCloseAutoFocus={event => {
            const opener = recapOpener.current;
            if (opener?.isConnected && opener.getClientRects().length) {
              event.preventDefault();
              opener.focus();
            }
          }}
        >
          <DialogHeader>
            <DialogTitle>{t('focus.recap')}</DialogTitle>
            <DialogDescription>{recap?.session.title}</DialogDescription>
          </DialogHeader>
          {recap && (
            <FocusSavedRecap
              key={recap.id}
              row={recap}
              focus={focus}
              lng={lng}
              timezone={timezone}
              onResume={seed => {
                setViewing(null);
                onResume(seed);
              }}
            />
          )}
        </DialogContent>
      </Dialog>
      {confirmDialog}
      {selected.confirmDialog}
    </section>
  );
}

/**
 * One row read among many: what was worked on, when and how it went on the
 * first lines, the measurements and the next step each on one line below.
 */
function HistoryItem({
  entry,
  focus,
  lng,
  timezone,
  timeOnly,
  selected,
  onToggle,
  onResume,
  onErase,
  onView,
}: HistoryProps & {
  entry: FocusHistoryEntry;
  /** Under a day heading the row states the hour alone. */
  timeOnly: boolean;
  /** Whether the row is in the page's selection. */
  selected: boolean;
  onToggle: () => void;
  onErase: () => void;
  onView: (opener: HTMLButtonElement | null) => void;
}) {
  const { t } = useTranslation(lng);
  const words = entry.content;
  const title = words.intention || t('focus.untitled');
  return (
    // The selection box stands in its own gutter: every datum of the row shares
    // ONE left edge, the actions stay on the right, and a rule closes the title's
    // band (owner rules 2026-11-18).
    <li className="flex min-w-0 items-start gap-1 p-4 sm:px-5">
      <RowSelect
        checked={selected}
        onToggle={onToggle}
        label={t('focus.select_entry', { title })}
      />
      <div className="min-w-0 flex-1 space-y-3">
        <div className="flex min-w-0 items-start justify-between gap-3 border-b pb-3">
          <div className="min-w-0 space-y-1">
            <h4 className="break-words font-semibold">{title}</h4>
            {entry.session.title !== words.intention && (
              <p className="break-words text-xs text-muted-foreground">
                {t('focus.part_of_session', { title: entry.session.title })}
              </p>
            )}
          </div>
          {/* The icons centre on the title's first line, not on its block. */}
          <div className="-my-1.5 shrink-0">
            <HistoryEntryActions
              entry={entry}
              focus={focus}
              lng={lng}
              onResume={onResume}
              onView={onView}
              onErase={onErase}
            />
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <FocusRecordDate date={entry.date} timezone={timezone} lng={lng} timeOnly={timeOnly} />
          {entry.interval && !entry.outcome && (
            <HistoryState interval={entry.interval} now={focus.now} lng={lng} />
          )}
          <FocusAssessment value={words.self_report} lng={lng} />
        </div>
        <FocusDuration
          compact
          duration={
            entry.outcome
              ? entry.outcome.duration
              : entry.interval
                ? intervalDuration(entry.interval, focus.data!.server_now, focus.now)
                : null
          }
          plannedSeconds={entry.interval?.duration_seconds}
          lng={lng}
        />
        {words.next_step && (
          <dl>
            <FocusNextStep compact text={words.next_step} lng={lng} />
          </dl>
        )}
      </div>
    </li>
  );
}

function HistoryState({
  interval,
  now,
  lng,
}: {
  interval: FocusInterval;
  now: number;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const paused = interval.phase === 'paused';
  return (
    <Badge
      variant={focusPhaseTone(interval.phase)}
      className="max-w-full gap-1.5 whitespace-normal tabular-nums"
    >
      {paused && <Pause className="size-3.5 shrink-0" aria-hidden="true" />}
      {paused
        ? t('focus.paused_remaining', {
            time: formatFocusTime(intervalRemainingSeconds(interval, now)),
          })
        : t(`focus.phases.${interval.phase}`)}
    </Badge>
  );
}

/** Reading an existing recap, completing it and preparing a new step are distinct acts. */
function HistoryEntryActions({
  entry,
  focus,
  lng,
  onResume,
  onView,
  onErase,
}: Pick<HistoryProps, 'focus' | 'lng' | 'onResume'> & {
  entry: FocusHistoryEntry;
  onView: (opener: HTMLButtonElement | null) => void;
  onErase: () => void;
}) {
  const { t } = useTranslation(lng);
  const actions = useRef<HTMLDivElement>(null);
  const unfinished =
    entry.interval && ['prepared', 'active', 'paused'].includes(entry.interval.phase);
  const busy = ['busy', 'uncertain'].includes(focus.status);
  const mayResume = canContinueHistory(entry, focus);
  const seed = preparationFrom(entry, focus.data!.bounds.duration_default);
  // One name for the row, said by every act that names it.
  const title = entry.content.intention || t('focus.untitled');
  const blocked = busy || !mayResume;
  return (
    <div ref={actions}>
      <RowActions
        menuLabel={t('focus.entry_actions', { title })}
        actions={[
          ...(entry.outcome || (entry.interval && !unfinished)
            ? [
                {
                  key: 'view',
                  icon: ClipboardList,
                  label: t(entry.outcome ? 'focus.view_recap' : 'focus.complete_recap'),
                  disabled: !entry.outcome && (busy || !!focus.data!.current),
                  onSelect: () => {
                    if (entry.outcome) {
                      const opener = Array.from(
                        actions.current?.querySelectorAll('button') ?? []
                      ).find(button => button.getClientRects().length > 0);
                      onView(opener ?? null);
                    } else onResume(seed, entry.interval!.id);
                  },
                },
              ]
            : []),
          {
            key: 'resume',
            icon: unfinished ? Play : ArrowRight,
            label: t(
              unfinished ? `focus.open_phase.${entry.interval!.phase}` : 'focus.prepare_next_step'
            ),
            disabled: blocked,
            onSelect: () => {
              if (entry.interval?.phase === 'paused') {
                void focus.command(entry.interval, 'resume').then(ok => {
                  if (ok) onResume(seed, entry.interval!.id);
                });
              } else onResume(seed, unfinished ? entry.interval!.id : undefined);
            },
          },
          // A finished session can be run again as a new, independent one.
          ...(unfinished
            ? []
            : [
                {
                  key: 'duplicate',
                  icon: Copy,
                  label: t('focus.duplicate_named', { title }),
                  menuText: t('focus.duplicate'),
                  disabled: blocked,
                  onSelect: () => onResume(duplicateFrom(entry, focus.data!.bounds)),
                },
              ]),
          {
            key: 'delete',
            icon: Trash2,
            label: t('focus.erase_named', { title }),
            menuText: t('common.delete'),
            tone: 'destructive',
            disabled: busy,
            onSelect: onErase,
          },
        ]}
      />
    </div>
  );
}

/**
 * Existing work stays readable while disabled; restarting a paused clock is a new
 * act. Only an open clock (a prepared or running session) blocks resuming another
 * or preparing a new one; a paused session never does (owner rule 2026-11-19).
 */
function canContinueHistory(entry: FocusHistoryEntry, focus: FocusController): boolean {
  const clockHeld = holdsOpenClock(focus.data?.current);
  if (entry.interval?.phase === 'paused') return !!focus.data?.can_create && !clockHeld;
  if (entry.interval && ['prepared', 'active'].includes(entry.interval.phase)) return true;
  return !!focus.data?.can_create && !clockHeld;
}

function HistoryPages({ focus, lng }: { focus: FocusController; lng: Language }) {
  const { t } = useTranslation(lng);
  const page = usePressedButton<'previous' | 'next'>(focus.loading);
  const data = focus.data!;
  if (data.history_total <= data.history_limit && data.history_offset === 0) return null;
  // Never `disabled`: the press that reads a page, or reaches the first or the last one,
  // still holds the focus. Only the pressed one says its page is on its way; a page beyond an
  // end is refused, focusable.
  const first = data.history_offset === 0;
  const last = data.history_offset + data.history_limit >= data.history_total;
  return (
    <div className="space-y-3 border-t pt-4">
      <p className="text-xs text-muted-foreground">{t('focus.paged_history')}</p>
      <nav className="flex flex-wrap items-center gap-2" aria-label={t('focus.history_tab')}>
        <Button
          variant="outline"
          {...page(
            'previous',
            () => focus.setHistoryOffset(Math.max(0, data.history_offset - data.history_limit)),
            first
          )}
        >
          {t('focus.previous')}
        </Button>
        <Button
          variant="outline"
          {...page(
            'next',
            () => focus.setHistoryOffset(data.history_offset + data.history_limit),
            last
          )}
        >
          {t('focus.next')}
        </Button>
      </nav>
    </div>
  );
}

/** Completed proposals are absent; an unfinished request still has an explicit cancel control. */
function PendingRequests({ focus, lng }: { focus: FocusController; lng: Language }) {
  const { t } = useTranslation(lng);
  // Only the cancel pressed spins, while its request is on its way; the others refuse.
  const cancel = usePressedButton<string>(
    ['busy', 'uncertain'].includes(focus.status),
    focus.status === 'busy'
  );
  const pending = focus.data!.attempts.filter(row => row.phase !== 'closed' && !row.revoked);
  return pending.map(row => (
    <div key={row.id} className="space-y-3 rounded-lg border bg-card p-4 text-sm">
      <p role="status">{t('focus.attempts.pending')}</p>
      <Button variant="outline" {...cancel(row.id, () => void focus.cancelAttempt(row.id))}>
        {t('focus.cancel_coach')}
      </Button>
    </div>
  ));
}
