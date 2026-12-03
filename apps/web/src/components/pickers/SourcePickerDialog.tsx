/**
 * The pickers of what the person already holds: one dialog, an act of its own for each caller.
 *
 * `SourcePickerDialog` searches a source by name, states a cut page against its exact total,
 * bounds the selection by what its act takes, and hands the picks to that act: a row is picked
 * (a document, a file) or OPENS a step (a drive's folder, `openOf`), and a source whose next page
 * is read on demand says so (`more`). The chat's « + » attaches a COPY of each pick to the message
 * (`components/chat/AttachSourcePickerDialog`); Rédaction opens ONE document as a draft
 * (`components/writing/WritingImportPickers`, 2026-12-03). This module calls no route of its own:
 * what a pick becomes is its caller's, behind its caller's door (ADR-280).
 */

'use client';

import { useCallback, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronRight, FileWarning, type LucideIcon } from '@/lib/icons';

import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { EmptyState } from '@/components/ui/empty-state';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { SearchInput } from '@/components/ui/search-input';
import type { NeedlePageState } from '@/hooks/useNeedlePage';
import { cn } from '@/lib/utils';

/** The i18n KEYS a source names its dialog with. */
export interface SourceWords {
  title: string;
  description: string;
  searchPlaceholder: string;
  /**
   * The search box's accessible name when the placeholder is kept short for a
   * phone: it states the scope and BEGINS with the placeholder's words, so a
   * voice-control user can say what they see (WCAG 2.5.3). Defaults to the
   * placeholder.
   */
  searchLabel?: string;
  loading: string;
  empty: string;
  emptySearch: string;
  error: string;
  moreHint: string;
  /** The room the act leaves, read with `count`; the line is left out without it. */
  remaining?: string;
}

/** What the dialog's button does with the picks. */
export interface SourcePickerAct<T> {
  /** How many picks it takes at once. */
  limit: number;
  /** Its button's words (an i18n key, read with the number picked as `count`). */
  label: string;
  /** Takes the picks, saying itself what went wrong; resolves whether the dialog closes. */
  run: (picked: T[]) => Promise<boolean>;
}

/** What every picker shows: its source, its rows, and how a row reads. */
export interface SourceRowsProps<T> {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  icon: LucideIcon;
  itemIcon: LucideIcon;
  words: SourceWords;
  needle: string;
  onNeedleChange: (needle: string) => void;
  page: NeedlePageState<T>;
  idOf: (item: T) => string;
  labelOf: (item: T) => string;
  metaOf: (item: T) => ReactNode;
  /**
   * Why an item cannot be picked, as an i18n key, or null when it can: the
   * row says it and its checkbox is off — the person learns it before trying,
   * never from a refusal (a document whose original is gone, ADR-395).
   */
  unavailableOf?: (item: T) => string | null;
  /** A row that OPENS a step rather than being picked (a drive's folder): its action. */
  openOf?: (item: T) => (() => void) | null;
  /** The icon of a row that opens; the item's icon when absent. */
  openIcon?: LucideIcon;
  /** More rows than the page holds, read when asked (a drive's next page). */
  more?: { onMore: () => void; loading: boolean };
  /** Controls above the search (a gallery's family, the space a list is narrowed to). */
  toolbar?: ReactNode;
  /**
   * What the dialog shows INSTEAD of the rows, when the source has a step
   * before them (the knowledge spaces before their documents). The selection
   * lives in the dialog, so it is kept from one step to the next.
   */
  stage?: ReactNode;
  /** Changes when the search starts over (a new step): the box comes back empty. */
  searchKey?: string;
}

export interface SourcePickerDialogProps<T> extends SourceRowsProps<T> {
  act: SourcePickerAct<T>;
}

/** The rows a first read pictures: about what the scroll box shows. */
const SKELETON_ROWS = [0, 1, 2, 3] as const;

/**
 * The rows coming, at their own geometry: announced ONCE, the bars decorative
 * (the `Skeleton` contract). A `pick` row leads with its checkbox; an `open`
 * row (a step before the rows, a space) ends on its chevron. Shared by every
 * list the dialog shows, so a step and its rows load the same way.
 */
export function PickerSkeleton({ label, shape }: { label: string; shape: 'pick' | 'open' }) {
  return (
    <div role="status" aria-label={label}>
      <ul className="divide-y" aria-hidden="true">
        {SKELETON_ROWS.map(row => (
          <li key={row} className="flex items-center gap-3 px-3 py-2.5">
            {shape === 'pick' && <Skeleton className="h-4 w-4 shrink-0 rounded-sm" />}
            <Skeleton className="h-4 w-4 shrink-0 rounded-sm" />
            <div className="min-w-0 flex-1 space-y-1.5">
              <Skeleton className="h-4 w-3/5" />
              <Skeleton className="h-3 w-2/5" />
            </div>
            {shape === 'open' && <Skeleton className="h-4 w-4 shrink-0 rounded-sm" />}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** A read that failed, said where its rows would be; the dialog and its selection stay. */
export function PickerReadError({ text }: { text: string }) {
  return (
    <div className="flex items-center justify-center px-6 py-12 text-center text-sm text-destructive">
      <p>{text}</p>
    </div>
  );
}

/** A row that opens a step: a button ending on its chevron, the way a space opens. */
function OpenRow({
  icon: Icon,
  label,
  meta,
  onOpen,
}: {
  icon: LucideIcon;
  label: string;
  meta: ReactNode;
  onOpen: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex w-full items-center gap-3 px-3 py-2.5 text-left text-sm transition-colors hover:bg-accent/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
    >
      <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
      <span className="min-w-0 flex-1">
        <span className="block truncate">{label}</span>
        <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          {meta}
        </span>
      </span>
      <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
    </button>
  );
}

/** A row that is picked: its checkbox, and why it cannot be when it cannot. */
function PickRow<T>({
  props,
  item,
  checked,
  blocked,
  onToggle,
}: {
  props: SourceRowsProps<T>;
  item: T;
  checked: boolean;
  /** The act takes no more picks, or works: an unticked row waits. */
  blocked: boolean;
  onToggle: (item: T) => void;
}) {
  const { t } = useTranslation();
  const { idOf, labelOf, metaOf, itemIcon: ItemIcon } = props;
  const inputId = `attach-source-${idOf(item)}`;
  const unavailable = props.unavailableOf?.(item) ?? null;
  const reasonId = `${inputId}-unavailable`;
  return (
    <label
      htmlFor={inputId}
      className={cn(
        'flex items-center gap-3 px-3 py-2.5 text-sm transition-colors',
        unavailable ? 'cursor-not-allowed' : 'cursor-pointer hover:bg-accent/50'
      )}
    >
      <Checkbox
        id={inputId}
        checked={checked}
        disabled={unavailable !== null || (!checked && blocked)}
        aria-describedby={unavailable ? reasonId : undefined}
        onChange={() => onToggle(item)}
      />
      <ItemIcon
        className={cn('h-4 w-4 shrink-0', unavailable ? 'text-muted-foreground' : 'text-primary')}
        aria-hidden="true"
      />
      <span className="min-w-0 flex-1">
        <span className={cn('block truncate', unavailable && 'text-muted-foreground')}>
          {labelOf(item)}
        </span>
        <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          {metaOf(item)}
        </span>
        {unavailable && (
          <span
            id={reasonId}
            className="mt-0.5 flex items-start gap-1 text-xs text-muted-foreground"
          >
            <FileWarning className="mt-px h-3 w-3 shrink-0 text-warning" aria-hidden="true" />
            {t(unavailable)}
          </span>
        )}
      </span>
    </label>
  );
}

function PickerRows<T>({
  props,
  selected,
  blocked,
  onToggle,
}: {
  props: SourceRowsProps<T>;
  selected: T[];
  blocked: boolean;
  onToggle: (item: T) => void;
}) {
  const { t } = useTranslation();
  const { page, needle, words, idOf, labelOf, metaOf, itemIcon: ItemIcon } = props;
  if (page.loading && page.items.length === 0) {
    return <PickerSkeleton label={t(words.loading)} shape="pick" />;
  }
  if (page.error) {
    return <PickerReadError text={t(words.error)} />;
  }
  if (page.items.length === 0) {
    return (
      <EmptyState
        icon={ItemIcon}
        description={t(needle ? words.emptySearch : words.empty)}
        reason={needle ? 'no-match' : 'no-data'}
        className="px-6"
      />
    );
  }
  return (
    <ul className="divide-y">
      {page.items.map(item => {
        const id = idOf(item);
        const opens = props.openOf?.(item) ?? null;
        return (
          <li key={id}>
            {opens ? (
              <OpenRow
                icon={props.openIcon ?? ItemIcon}
                label={labelOf(item)}
                meta={metaOf(item)}
                onOpen={opens}
              />
            ) : (
              <PickRow
                props={props}
                item={item}
                checked={selected.some(pick => idOf(pick) === id)}
                blocked={blocked}
                onToggle={onToggle}
              />
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** A next page read when asked, below the rows it continues. */
function MoreRows({ more }: { more: { onMore: () => void; loading: boolean } }) {
  const { t } = useTranslation();
  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      className="self-center"
      isLoading={more.loading}
      onClick={more.onMore}
    >
      {t('chat.attach_picker.more')}
    </Button>
  );
}

export function SourcePickerDialog<T>(props: SourcePickerDialogProps<T>) {
  const { open, onOpenChange, words, page, idOf, onNeedleChange, act } = props;
  const { t } = useTranslation();
  const [selected, setSelected] = useState<T[]>([]);
  const [acting, setActing] = useState(false);
  const full = selected.length >= act.limit;
  const Icon = props.icon;

  const toggle = (item: T) => {
    if (props.unavailableOf?.(item)) return;
    const id = idOf(item);
    setSelected(previous =>
      previous.some(pick => idOf(pick) === id)
        ? previous.filter(pick => idOf(pick) !== id)
        : [...previous, item]
    );
  };

  const close = useCallback(
    (isOpen: boolean) => {
      if (!isOpen) {
        setSelected([]);
        onNeedleChange('');
      }
      onOpenChange(isOpen);
    },
    [onOpenChange, onNeedleChange]
  );

  const run = async () => {
    setActing(true);
    const done = await act.run(selected);
    setActing(false);
    if (done) close(false);
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            {/* Never shrunk by a title that wraps on a phone. */}
            <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            {t(words.title)}
          </DialogTitle>
          <DialogDescription>{t(words.description)}</DialogDescription>
        </DialogHeader>

        {props.toolbar}
        <SearchInput
          key={props.searchKey}
          placeholder={t(words.searchPlaceholder)}
          aria-label={t(words.searchLabel ?? words.searchPlaceholder)}
          onSearchChange={onNeedleChange}
          // ONE loading announcement: the box spins only while rows stay shown
          // (a re-read); a first read is the list's own picture.
          loading={page.loading && page.items.length > 0}
        />

        <div className="flex min-h-[200px] max-h-[320px] flex-col overflow-y-auto rounded-lg border">
          {props.stage ?? (
            <PickerRows
              props={props}
              selected={selected}
              blocked={full || acting}
              onToggle={toggle}
            />
          )}
          {!props.stage && props.more && <MoreRows more={props.more} />}
        </div>

        {!props.stage && page.total > page.items.length && (
          <p className="text-xs text-muted-foreground">
            {t(words.moreHint, { shown: page.items.length, total: page.total })}
          </p>
        )}
        {words.remaining && (
          <p className="text-xs text-muted-foreground" aria-live="polite">
            {t(words.remaining, { count: act.limit - selected.length })}
          </p>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={() => close(false)} disabled={acting}>
            {t('common.cancel')}
          </Button>
          {/* Busy, never disabled while it works: the press that started it keeps
              its focus (a refused pick leaves the dialog open), and `isLoading`
              guards a second press. */}
          <Button onClick={() => void run()} disabled={selected.length === 0} isLoading={acting}>
            {t(act.label, { count: selected.length })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
