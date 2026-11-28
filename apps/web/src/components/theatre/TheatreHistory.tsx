'use client';

import { useId, useRef, useState } from 'react';
import { Bookmark, CalendarDays, ClipboardList, Clock, Copy, History, Target } from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { FilterChip } from '@/components/ui/filter-chip';
import { SectionHeader } from '@/components/ui/section-header';
import { EmptyState } from '@/components/ui/empty-state';
import { Pagination } from '@/components/ui/pagination';
import { TimelineDayGroup, TimelineGroup } from '@/components/ui/timeline-group';
import { RowSelect } from '@/components/ui/row-select';
import { formatDate } from '@/lib/format';
import { projectLocalDays } from '@/lib/timeline-days';
import { stillReadable } from '@/lib/retention';
import { trainingPhaseTone } from '@/lib/status-tone';
import { useTranslation } from '@/i18n/client';
import { useTrainingWord } from './TrainingWords';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import type { TrainingWorkspace } from '@/types/training';
import { TheatreDelete } from './TheatreDelete';
import { TheatreUsage } from './TheatreUsage';
import { useTrainingOutcomes } from '@/hooks/useTrainingOutcomes';
import { TheatreSavedActions } from './TheatreSavedActions';
import { TrainingCommandStatus } from './TrainingCommandStatus';
import { useTheatreSelection } from './TheatreHistorySelection';

type Entry = TrainingWorkspace['history'][number];

/** Group this published page alone; each repetition keeps its own native consumption. */
function exercises(entries: Entry[]) {
  const groups = new Map<string, Entry[]>();
  for (const entry of entries) {
    const group = groups.get(entry.exercise_id) ?? [];
    group.push(entry);
    groups.set(entry.exercise_id, group);
  }
  return Array.from(groups, ([id, rows]) => ({ id, title: rows[0].title, rows }));
}

export function TheatreHistory({
  theatre,
  lng,
  timezone,
  onOpen,
  onOpenSaved,
  onDuplicate,
}: {
  theatre: TheatreController;
  lng: Language;
  timezone: string;
  onOpen: (id: string) => void;
  /** Open a kept outcome; a feature that keeps none (the language quarter) passes none. */
  onOpenSaved?: (id: string) => void;
  /** Open a new exercise prepared with a rehearsal's settings, whatever its phase. */
  onDuplicate: (id: string) => void;
}) {
  const { t } = useTranslation(lng);
  const say = useTrainingWord();
  const heading = useRef<HTMLHeadingElement>(null);
  const groupId = useId();
  const [mode, setMode] = useState<'day' | 'exercise'>('day');
  const outcomes = useTrainingOutcomes(theatre, null);
  const data = theatre.workspace.data!;
  // A new exercise needs the feature on and no voice connection still closing.
  const mayCreate = data.can_create && !data.unfinished_live;
  const visible = data.history.filter(entry => stillReadable(entry.expires_at, theatre.now));
  const selected = useTheatreSelection(theatre, visible, lng, () => heading.current?.focus());
  if (!theatre.workspaceTrusted) return <p role="status">{t('theatre.read_error')}</p>;
  // Under a day heading the day is already said: a row states the hour alone.
  const DateIcon = mode === 'day' ? Clock : CalendarDays;
  const renderRows = (entries: Entry[]) => (
    <ul className="divide-y divide-border">
      {entries.map(entry => (
        // The selection box stands in its own gutter: every datum of the row shares
        // ONE left edge, the actions stay on the right (owner rule 2026-11-18).
        <li key={entry.id} className="flex min-w-0 items-start gap-1 p-4 sm:px-5">
          <RowSelect
            checked={selected.selection.isSelected(entry.id)}
            onToggle={() => selected.selection.toggle(entry.id)}
            label={t('theatre.select_entry', { title: entry.title })}
          />
          <div className="min-w-0 flex-1 space-y-3">
            {/* A rule closes the title's band, its actions included (owner rule 2026-11-18). */}
            <div className="flex items-start justify-between gap-3 border-b pb-3">
              <div className="min-w-0">
                <h4 className="break-words font-semibold">{entry.title}</h4>
              </div>
              {/* The icons centre on the title's first line, not on its block. */}
              <div className="-my-1.5 shrink-0">
                {entry.kind === 'saved' &&
                entry.saved_outcome_id &&
                entry.saved_revision !== null ? (
                  <TheatreSavedActions
                    identity={entry.saved_outcome_id}
                    revision={entry.saved_revision}
                    title={entry.title}
                    outcomes={outcomes}
                    lng={lng}
                    onRemoved={() => heading.current?.focus()}
                    actions={
                      onOpenSaved
                        ? [
                            {
                              key: 'open_saved',
                              icon: Bookmark,
                              label: t('theatre.saved.open'),
                              onSelect: () => onOpenSaved(entry.saved_outcome_id!),
                            },
                          ]
                        : []
                    }
                  />
                ) : (
                  <TheatreDelete
                    theatre={theatre}
                    attempt={entry}
                    title={entry.title}
                    lng={lng}
                    focusTarget={heading}
                    actions={[
                      {
                        key: 'open',
                        icon: ClipboardList,
                        label: t(say('theatre.open_repetition')),
                        onSelect: () => onOpen(entry.id),
                      },
                      ...(entry.saved_outcome_id && onOpenSaved
                        ? [
                            {
                              key: 'open_saved',
                              icon: Bookmark,
                              label: t('theatre.saved.open'),
                              onSelect: () => onOpenSaved(entry.saved_outcome_id!),
                            },
                          ]
                        : []),
                      // Every rehearsal, finished or not, can be run again as a new exercise with
                      // its settings, changed or not (owner request 2026-11-24).
                      {
                        key: 'duplicate',
                        icon: Copy,
                        label: t(say('theatre.duplicate_named'), { title: entry.title }),
                        menuText: t(say('theatre.duplicate')),
                        disabled: !mayCreate,
                        onSelect: () => onDuplicate(entry.id),
                      },
                    ]}
                  />
                )}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                <DateIcon className="size-4 shrink-0" aria-hidden="true" />
                <time dateTime={entry.created_at} className="tabular-nums">
                  {formatDate(entry.created_at, lng, {
                    dateStyle: mode === 'day' ? undefined : 'medium',
                    timeStyle: 'short',
                    timeZone: timezone,
                  })}
                </time>
              </span>
              {theatre.feature === 'language' && entry.expires_at && (
                <time className="text-xs text-muted-foreground" dateTime={entry.expires_at}>
                  {t('languageQuarter.expires')}{' '}
                  {formatDate(entry.expires_at, lng, {
                    dateStyle: 'medium',
                    timeStyle: 'short',
                    timeZone: timezone,
                  })}
                </time>
              )}
              <Badge
                variant={trainingPhaseTone(entry.kind === 'saved' ? 'saved' : entry.phase)}
                className="max-w-full whitespace-normal"
              >
                {t(
                  entry.kind === 'saved' ? 'theatre.saved.title' : `theatre.phases.${entry.phase}`
                )}
              </Badge>
            </div>
            <TheatreUsage usage={entry.usage} lng={lng} compact />
          </div>
        </li>
      ))}
    </ul>
  );
  return (
    <section
      className="min-w-0 space-y-5"
      aria-busy={theatre.workspace.loading || theatre.workspace.refreshing}
    >
      <SectionHeader
        level={2}
        icon={History}
        title={t('theatre.history')}
        description={t(say('theatre.history_hint'))}
        headingRef={heading}
      />
      <TrainingCommandStatus commands={outcomes.commands} lng={lng} />
      <div role="group" aria-label={t('theatre.group_by')} className="flex flex-wrap gap-2">
        <FilterChip
          active={mode === 'day'}
          label={t('theatre.by_day')}
          icon={CalendarDays}
          onToggle={() => setMode('day')}
        />
        <FilterChip
          active={mode === 'exercise'}
          label={t(say('theatre.by_exercise'))}
          icon={Target}
          onToggle={() => setMode('exercise')}
        />
      </div>
      {selected.bar}
      {!data.history.length && (
        <div className="rounded-surface border bg-card px-4 sm:px-6">
          <EmptyState
            icon={History}
            reason="no-data"
            description={t(say('theatre.history_empty'))}
          />
        </div>
      )}
      {mode === 'day'
        ? projectLocalDays(
            visible,
            lng,
            timezone,
            row => row.created_at,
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
        : exercises(visible).map(group => (
            <TimelineGroup
              key={group.id}
              headingId={`${groupId}-${group.id}`}
              heading={group.title}
              icon={Target}
              level={3}
              presentation="day"
            >
              <div className="overflow-hidden rounded-surface border bg-card shadow-sm">
                {renderRows(group.rows)}
              </div>
            </TimelineGroup>
          ))}
      {visible.length === data.history.length && (
        <Pagination
          currentPage={Math.floor(data.history_offset / data.history_limit) + 1}
          totalPages={Math.ceil(data.history_total / data.history_limit)}
          totalItems={data.history_total}
          onPageChange={page => theatre.setOffset((page - 1) * data.history_limit)}
        />
      )}
      {selected.confirmDialog}
    </section>
  );
}
