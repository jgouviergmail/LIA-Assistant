/**
 * The « + »'s pickers: something the person already holds joins the message as a COPY.
 *
 * One dialog for every source — the knowledge-space documents (ADR-295), the
 * kept answers and the generated files (2026-10-24): it searches the source by
 * name, states a cut page against its exact total, bounds the selection by
 * the room left in the message, and turns each pick into an attachment through
 * the source's copy endpoint. A pick the API refuses is told by its reason;
 * the others still land. Each source brings its words, its rows and its copy.
 */

'use client';

import { useCallback, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { FileWarning, type LucideIcon } from '@/lib/icons';
import { toast } from 'sonner';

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
import type { AddServerAttachmentOutcome, ServerAttachmentMeta } from '@/hooks/useFileUpload';
import type { NeedlePageState } from '@/hooks/useNeedlePage';
import { getApiErrorCode } from '@/lib/api-error';
import { attachmentMeta, type AttachmentCreated } from '@/lib/attach-sources';
import { cn } from '@/lib/utils';

/** The i18n KEYS a source names its dialog with. */
export interface PickerWords {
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
  remaining: string;
  attach: string;
  alreadyAttached: string;
  attachError: string;
}

export interface AttachSourcePickerDialogProps<T> {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Attachments the message can still take (the per-message cap minus the strip). */
  remaining: number;
  /** Hand a created attachment to the composer's strip. */
  onAttached: (meta: ServerAttachmentMeta) => AddServerAttachmentOutcome;
  icon: LucideIcon;
  itemIcon: LucideIcon;
  words: PickerWords;
  needle: string;
  onNeedleChange: (needle: string) => void;
  page: NeedlePageState<T>;
  idOf: (item: T) => string;
  labelOf: (item: T) => string;
  metaOf: (item: T) => ReactNode;
  /** The name the strip shows; the created copy's own when absent. */
  nameOf?: (item: T) => string;
  copy: (item: T) => Promise<AttachmentCreated>;
  /** The refusals the copy endpoint names, as i18n keys. */
  refusals?: Readonly<Record<string, string>>;
  /**
   * Why an item cannot be picked, as an i18n key, or null when it can: the
   * row says it and its checkbox is off — the person learns it before trying,
   * never from a refusal (a document whose original is gone, ADR-395).
   */
  unavailableOf?: (item: T) => string | null;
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

function PickerRows<T>({
  props,
  selected,
  full,
  attaching,
  onToggle,
}: {
  props: AttachSourcePickerDialogProps<T>;
  selected: T[];
  full: boolean;
  attaching: boolean;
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
        const checked = selected.some(pick => idOf(pick) === id);
        const inputId = `attach-source-${id}`;
        const unavailable = props.unavailableOf?.(item) ?? null;
        const reasonId = `${inputId}-unavailable`;
        return (
          <li key={id}>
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
                disabled={unavailable !== null || (!checked && (full || attaching))}
                aria-describedby={unavailable ? reasonId : undefined}
                onChange={() => onToggle(item)}
              />
              <ItemIcon
                className={cn(
                  'h-4 w-4 shrink-0',
                  unavailable ? 'text-muted-foreground' : 'text-primary'
                )}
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
                    <FileWarning
                      className="mt-px h-3 w-3 shrink-0 text-warning"
                      aria-hidden="true"
                    />
                    {t(unavailable)}
                  </span>
                )}
              </span>
            </label>
          </li>
        );
      })}
    </ul>
  );
}

export function AttachSourcePickerDialog<T>(props: AttachSourcePickerDialogProps<T>) {
  const { open, onOpenChange, remaining, onAttached, words, page, idOf, onNeedleChange } = props;
  const { t } = useTranslation();
  const [selected, setSelected] = useState<T[]>([]);
  const [attaching, setAttaching] = useState(false);
  const full = selected.length >= remaining;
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

  const attach = async () => {
    setAttaching(true);
    let attached = 0;
    for (const item of selected) {
      try {
        const created = await props.copy(item);
        const outcome = onAttached(attachmentMeta(created, props.nameOf?.(item)));
        if ('error' in outcome) {
          toast.error(
            outcome.error === 'max_attachments'
              ? t('chat.attachments.max_attachments', { max: outcome.max })
              : t(words.alreadyAttached)
          );
          break;
        }
        attached += 1;
      } catch (err) {
        const code = getApiErrorCode(err);
        const key = code ? props.refusals?.[code] : undefined;
        toast.error(t(key ?? words.attachError, { name: props.labelOf(item) }));
      }
    }
    setAttaching(false);
    if (attached > 0) close(false);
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

        <div className="min-h-[200px] max-h-[320px] overflow-y-auto rounded-lg border">
          {props.stage ?? (
            <PickerRows
              props={props}
              selected={selected}
              full={full}
              attaching={attaching}
              onToggle={toggle}
            />
          )}
        </div>

        {!props.stage && page.total > page.items.length && (
          <p className="text-xs text-muted-foreground">
            {t(words.moreHint, { shown: page.items.length, total: page.total })}
          </p>
        )}
        <p className="text-xs text-muted-foreground" aria-live="polite">
          {t(words.remaining, { count: remaining - selected.length })}
        </p>

        <DialogFooter>
          <Button variant="outline" onClick={() => close(false)} disabled={attaching}>
            {t('common.cancel')}
          </Button>
          {/* Busy, never disabled while it works: the press that started it keeps
              its focus (a refused pick leaves the dialog open), and `isLoading`
              guards a second press. */}
          <Button
            onClick={() => void attach()}
            disabled={selected.length === 0}
            isLoading={attaching}
          >
            {t(words.attach, { count: selected.length })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
