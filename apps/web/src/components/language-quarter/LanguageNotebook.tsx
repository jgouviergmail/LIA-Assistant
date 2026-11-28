'use client';

import { useId, useRef, useState, type ReactNode } from 'react';
import { toast } from 'sonner';
import {
  BookMarked,
  CheckCheck,
  Pencil,
  Plus,
  Repeat,
  RotateCcw,
  Trash2,
  Volume2,
} from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { FilterChip } from '@/components/ui/filter-chip';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { Pagination } from '@/components/ui/pagination';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { RowSelect } from '@/components/ui/row-select';
import { SearchInput } from '@/components/ui/search-input';
import { SectionHeader } from '@/components/ui/section-header';
import { SelectionBar } from '@/components/ui/selection-bar';
import { Skeleton } from '@/components/ui/skeleton';
import { useConfirm } from '@/components/ui/use-confirm';
import { SectionToolbar } from '@/components/settings/SectionToolbar';
import { useNotebook, useNotebookDoors, type NotebookFilters } from '@/hooks/useLanguageNotebook';
import { useLanguageVoice } from '@/hooks/useLanguageVoice';
import { usePageSelection } from '@/hooks/usePageSelection';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { skippedSentence } from '@/lib/batch-report';
import { formatDate } from '@/lib/format';
import { languageRefusalKey } from '@/lib/language-quarter/refusal';
import { memoryStateTone } from '@/lib/status-tone';
import type {
  LanguageLearner,
  NotebookEntry,
  NotebookKind,
  NotebookPage,
  NotebookStatus,
} from '@/types/language';
import { LanguageReadFailure } from './LanguageReadFailure';
import { NotebookEntryDialog, type EntryDraft } from './NotebookEntryDialog';

const KINDS: readonly NotebookKind[] = ['word', 'expression', 'grammar', 'culture'];
const STATES: readonly NotebookStatus[] = ['new', 'learning', 'review', 'mature', 'known'];
const NO_FILTER: NotebookFilters = { kind: null, status: null, query: '' };

type Doors = ReturnType<typeof useNotebookDoors>;
type Confirm = ReturnType<typeof useConfirm>['confirm'];

interface NotebookProps {
  lng: Language;
  learner: LanguageLearner;
  timezone: string;
  /** The server-synchronised instant entries are due against. */
  now: number;
  /** Entries due now, exactly; null while it is read. */
  dueTotal: number | null;
  onReview: () => void;
  /** Read again what a change to the notebook moves elsewhere (the review queue). */
  onChanged: () => Promise<unknown>;
}

/** When an entry comes back: set aside, due now, or on a day of the person's calendar. */
function dueLine(
  entry: NotebookEntry,
  now: number,
  t: TextTranslator,
  lng: Language,
  zone: string
) {
  if (entry.status === 'known') return t('languageQuarter.notebook.setAside');
  if (Date.parse(entry.due_at) <= now) return t('languageQuarter.notebook.dueNow');
  const date = formatDate(entry.due_at, lng, { dateStyle: 'medium', timeZone: zone });
  return t('languageQuarter.notebook.next', { date });
}

function filtered(filters: NotebookFilters): boolean {
  return Boolean(filters.kind || filters.status || filters.query.trim());
}

/** What a row offers: change it, set it aside or bring it back, remove it. */
function rowActions(
  entry: NotebookEntry,
  t: TextTranslator,
  act: { edit: () => void; known: () => void; remove: () => void }
): RowAction[] {
  const aside = entry.status === 'known';
  return [
    {
      key: 'edit',
      icon: Pencil,
      label: t('languageQuarter.notebook.edit', { term: entry.term }),
      menuText: t('languageQuarter.notebook.editShort'),
      onSelect: act.edit,
    },
    {
      key: 'known',
      icon: aside ? RotateCcw : CheckCheck,
      label: t(aside ? 'languageQuarter.notebook.again' : 'languageQuarter.notebook.markKnown', {
        term: entry.term,
      }),
      menuText: t(
        aside ? 'languageQuarter.notebook.againShort' : 'languageQuarter.notebook.markKnownShort'
      ),
      onSelect: act.known,
    },
    {
      key: 'delete',
      icon: Trash2,
      tone: 'destructive',
      label: t('languageQuarter.notebook.delete', { term: entry.term }),
      menuText: t('languageQuarter.notebook.deleteShort'),
      onSelect: act.remove,
    },
  ];
}

/** One entry: its words in their languages, where its memory stands, when it comes back. */
function NotebookRow({
  entry,
  learner,
  lng,
  timezone,
  now,
  selected,
  speak,
  actions,
  onToggle,
}: {
  entry: NotebookEntry;
  learner: LanguageLearner;
  lng: Language;
  timezone: string;
  now: number;
  selected: boolean;
  speak: ((text: string) => void) | null;
  actions: RowAction[];
  onToggle: () => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <li className="flex items-start gap-3 px-3 py-3 sm:px-4">
      <RowSelect
        checked={selected}
        onToggle={onToggle}
        label={t('languageQuarter.notebook.select', { term: entry.term })}
      />
      <div className="min-w-0 flex-1 space-y-1">
        <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <span lang={learner.language} className="break-words font-medium">
            {entry.term}
          </span>
          <span lang={learner.explanation_language} className="break-words text-muted-foreground">
            — {entry.gloss}
          </span>
        </p>
        {entry.example && (
          <p lang={learner.language} className="break-words text-sm italic text-muted-foreground">
            {entry.example}
          </p>
        )}
        {entry.note && (
          <p lang={learner.explanation_language} className="break-words text-sm">
            {entry.note}
          </p>
        )}
        <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <Badge variant={memoryStateTone(entry.status)}>
            {t(`languageQuarter.notebook.states.${entry.status}`)}
          </Badge>
          <span>{t(`languageQuarter.notebook.kinds.${entry.kind}`)}</span>
          <span>{dueLine(entry, now, t, lng, timezone)}</span>
        </p>
      </div>
      <div className="flex shrink-0 items-center gap-1">
        {speak && (
          <Button
            variant="ghost"
            size="icon"
            aria-label={t('languageQuarter.card.listen', { text: entry.term })}
            title={t('languageQuarter.card.listen', { text: entry.term })}
            onClick={() => speak(entry.term)}
          >
            <Volume2 className="size-4" aria-hidden="true" />
          </Button>
        )}
        <RowActions
          menuLabel={t('languageQuarter.notebook.actions', { term: entry.term })}
          actions={actions}
        />
      </div>
    </li>
  );
}

/** What to look for: words, a kind, a memory state. */
function NotebookFilterBar({
  lng,
  filters,
  onChange,
}: {
  lng: Language;
  filters: NotebookFilters;
  onChange: (next: Partial<NotebookFilters>) => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-3">
      <SearchInput
        aria-label={t('languageQuarter.notebook.search')}
        placeholder={t('languageQuarter.notebook.search')}
        clearLabel={t('languageQuarter.notebook.clearSearch')}
        defaultValue={filters.query}
        onSearchChange={query => onChange({ query })}
      />
      <div
        role="group"
        aria-label={t('languageQuarter.notebook.kindFilter')}
        className="flex flex-wrap gap-2"
      >
        <FilterChip
          active={filters.kind === null}
          label={t('languageQuarter.notebook.allKinds')}
          onToggle={() => onChange({ kind: null })}
        />
        {KINDS.map(kind => (
          <FilterChip
            key={kind}
            active={filters.kind === kind}
            label={t(`languageQuarter.notebook.kinds.${kind}`)}
            onToggle={() => onChange({ kind: filters.kind === kind ? null : kind })}
          />
        ))}
      </div>
      <div
        role="group"
        aria-label={t('languageQuarter.notebook.stateFilter')}
        className="flex flex-wrap gap-2"
      >
        <FilterChip
          active={filters.status === null}
          label={t('languageQuarter.notebook.allStates')}
          onToggle={() => onChange({ status: null })}
        />
        {STATES.map(status => (
          <FilterChip
            key={status}
            active={filters.status === status}
            label={t(`languageQuarter.notebook.states.${status}`)}
            onToggle={() => onChange({ status: filters.status === status ? null : status })}
          />
        ))}
      </div>
    </div>
  );
}

/** The selection of one page, the bar that removes it, each removal answered. */
function useNotebookSelection(
  entries: readonly NotebookEntry[],
  doors: Doors,
  confirm: Confirm,
  t: TextTranslator
): {
  clear: () => void;
  isSelected: (id: string) => boolean;
  toggle: (id: string) => void;
  bar: ReactNode;
} {
  const selection = usePageSelection(entries.map(entry => entry.id));
  const erase = async () => {
    const chosen = entries.filter(entry => selection.isSelected(entry.id));
    if (!chosen.length || doors.busy) return;
    const accepted = await confirm({
      title: t('languageQuarter.notebook.bulkTitle', { count: chosen.length }),
      description: t('languageQuarter.notebook.bulkNotice'),
      confirmLabel: t('languageQuarter.notebook.deleteSelected'),
      destructive: true,
    });
    if (!accepted) return;
    const answer = await doors.removeMany(chosen);
    if (!answer.ok || !answer.value) return;
    const report = answer.value;
    if (report.deleted.length)
      toast.success(t('languageQuarter.notebook.bulk.deleted', { count: report.deleted.length }));
    if (report.skipped.length)
      toast.info(skippedSentence(t, 'languageQuarter.notebook.bulk', report.skipped));
    selection.clear();
  };
  const bar = selection.chosen.length ? (
    <SelectionBar
      regionLabel={t('languageQuarter.notebook.selection')}
      countLabel={t('languageQuarter.notebook.selected', { count: selection.chosen.length })}
      selectAllLabel={t('languageQuarter.notebook.selectPage')}
      clearLabel={t('languageQuarter.notebook.clearSelection')}
      pageState={selection.pageState}
      onSelectAll={selection.selectAll}
      onClear={selection.clear}
    >
      <Button
        type="button"
        size="sm"
        variant="destructive"
        isLoading={doors.busy}
        onClick={() => void erase()}
      >
        <Trash2 className="mr-1 size-4" aria-hidden="true" />
        {t('languageQuarter.notebook.deleteSelected')}
      </Button>
    </SelectionBar>
  ) : null;
  return {
    clear: selection.clear,
    isSelected: selection.isSelected,
    toggle: selection.toggle,
    bar,
  };
}

function NotebookSkeleton() {
  return (
    <div className="space-y-3">
      <LoadingAnnouncement />
      {[0, 1, 2].map(key => (
        <Skeleton key={key} className="h-20 w-full" />
      ))}
    </div>
  );
}

/** The notebook's bar: how many entries, the review of what is due, and adding one. */
function NotebookToolbar({
  lng,
  page,
  filters,
  dueTotal,
  onReview,
  onAdd,
}: {
  lng: Language;
  page: NotebookPage | undefined;
  filters: NotebookFilters;
  dueTotal: number | null;
  onReview: () => void;
  onAdd: () => void;
}) {
  const { t } = useTranslation(lng);
  const counted = filtered(filters)
    ? 'languageQuarter.notebook.found'
    : 'languageQuarter.notebook.count';
  return (
    <SectionToolbar
      count={page && t(counted, { count: page.total })}
      primary={{
        key: 'review',
        icon: Repeat,
        label: dueTotal
          ? t('languageQuarter.notebook.review', { count: dueTotal })
          : t('languageQuarter.notebook.nothingDue'),
        blocked: !dueTotal,
        onSelect: () =>
          dueTotal ? onReview() : toast.info(t('languageQuarter.notebook.nothingDueHint')),
      }}
      secondary={[
        {
          key: 'add',
          icon: Plus,
          label: t('languageQuarter.notebook.addEntry'),
          pinned: true,
          onSelect: onAdd,
        },
      ]}
      menuLabel={t('languageQuarter.notebook.moreActions')}
    />
  );
}

/** The pages of the notebook (the primitive shows none for one page); a turn clears the selection. */
function NotebookPager({
  page,
  offset,
  onOffset,
}: {
  page: NotebookPage | undefined;
  offset: number;
  onOffset: (offset: number) => void;
}) {
  if (!page) return null;
  const size = page.bounds.page_size;
  return (
    <Pagination
      currentPage={Math.floor(offset / size) + 1}
      totalPages={Math.ceil(page.total / size)}
      totalItems={page.total}
      onPageChange={next => onOffset((next - 1) * size)}
    />
  );
}

/**
 * A language's notebook: every word and expression the sessions kept or the person added, found
 * by its words, its kind or its memory state, changed, set aside as known, removed one by one or
 * a page at a time, and the review of what is due now one gesture away.
 */
export function LanguageNotebook({
  lng,
  learner,
  timezone,
  now,
  dueTotal,
  onReview,
  onChanged,
}: NotebookProps) {
  const { t, i18n } = useTranslation(lng);
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const [filters, setFilters] = useState<NotebookFilters>(NO_FILTER);
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<NotebookEntry | 'new' | null>(null);
  const notebook = useNotebook(learner.language, filters, offset);
  const doors = useNotebookDoors(() => Promise.all([notebook.refetch(), onChanged()]));
  const reading = useLanguageVoice(learner.language, learner.variant);
  const { confirm, confirmDialog } = useConfirm();
  const page = notebook.data;
  const entries = page ? page.items : [];
  const selection = useNotebookSelection(entries, doors, confirm, t);
  const narrow = (next: Partial<NotebookFilters>) => {
    setFilters(current => ({ ...current, ...next }));
    setOffset(0);
  };
  const open = (target: NotebookEntry | 'new') => {
    doors.forget();
    setEditing(target);
  };
  const remove = async (entry: NotebookEntry) => {
    const accepted = await confirm({
      title: t('languageQuarter.notebook.deleteTitle', { term: entry.term }),
      description: t('languageQuarter.notebook.deleteNotice'),
      confirmLabel: t('languageQuarter.notebook.deleteShort'),
      destructive: true,
    });
    if (accepted) await doors.remove(entry);
  };
  const save = async (draft: EntryDraft) => {
    const answer =
      editing !== null && editing !== 'new'
        ? await doors.edit(editing, draft)
        : await doors.add({ ...draft, language: learner.language });
    return answer.ok;
  };
  return (
    <section className="space-y-5" aria-labelledby={headingId}>
      <SectionHeader
        id={headingId}
        headingRef={heading}
        level={2}
        icon={BookMarked}
        title={t('languageQuarter.notebook.title')}
        description={t('languageQuarter.notebook.intro', {
          language: t(`languageQuarter.names.${learner.language}`),
        })}
      />
      <NotebookToolbar
        lng={lng}
        page={page}
        filters={filters}
        dueTotal={dueTotal}
        onReview={onReview}
        onAdd={() => open('new')}
      />
      {editing === null && doors.refusal != null && (
        <InfoBox variant="error" role="alert" className="bg-card text-sm text-destructive">
          {t(languageRefusalKey(doors.refusal, key => i18n.exists(key)))}
        </InfoBox>
      )}
      <NotebookFilterBar lng={lng} filters={filters} onChange={narrow} />
      <LanguageReadFailure
        reads={[notebook]}
        lng={lng}
        onRecovered={() => heading.current?.focus()}
      />
      {selection.bar}
      {!page && !notebook.error && <NotebookSkeleton />}
      {page && !entries.length && (
        <EmptyState
          icon={BookMarked}
          reason={filtered(filters) ? 'no-match' : 'no-data'}
          description={t(
            filtered(filters)
              ? 'languageQuarter.notebook.noMatch'
              : 'languageQuarter.notebook.empty'
          )}
        />
      )}
      {entries.length > 0 && (
        <ul
          className="divide-y rounded-lg border bg-card"
          aria-label={t('languageQuarter.notebook.list')}
          aria-busy={notebook.loading || notebook.refreshing || undefined}
        >
          {entries.map(entry => (
            <NotebookRow
              key={entry.id}
              entry={entry}
              learner={learner}
              lng={lng}
              timezone={timezone}
              now={now}
              selected={selection.isSelected(entry.id)}
              speak={reading.available ? reading.speak : null}
              onToggle={() => selection.toggle(entry.id)}
              actions={rowActions(entry, t, {
                edit: () => open(entry),
                known: () => void doors.known(entry, entry.status !== 'known'),
                remove: () => void remove(entry),
              })}
            />
          ))}
        </ul>
      )}
      <NotebookPager
        page={page}
        offset={offset}
        onOffset={next => {
          setOffset(next);
          selection.clear();
        }}
      />
      {page && (
        <NotebookEntryDialog
          lng={lng}
          language={learner.language}
          explanation={learner.explanation_language}
          bounds={page.bounds}
          editing={editing}
          busy={doors.busy}
          refusal={doors.refusal}
          onSave={save}
          onClose={() => setEditing(null)}
        />
      )}
      {confirmDialog}
    </section>
  );
}
