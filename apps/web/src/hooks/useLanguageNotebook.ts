'use client';

import { useApiQuery } from './useApiQuery';
import { useStoreDoor } from './useStoreDoor';
import type {
  EntryCreate,
  EntryEdit,
  EntryKnown,
  EntryRevision,
  NotebookBulkErase,
  NotebookEntry,
  NotebookKind,
  NotebookPage,
  NotebookStatus,
  ProgressView,
  ReviewOutcome,
  ReviewQueue,
  ReviewRequest,
} from '@/types/language';
import type { BulkErasure } from '@/types/private-bulk';
import type { PracticeLanguage } from '@/types/training';

/** The learning store is private: no shared cache ever holds a notebook. */
const PRIVATE = { cache: 'no-store' as const };

/** How the person narrowed the notebook. */
export interface NotebookFilters {
  kind: NotebookKind | null;
  status: NotebookStatus | null;
  query: string;
}

/** One page of a language's notebook as the person filtered it; it carries the notebook's bounds. */
export function useNotebook(language: PracticeLanguage, filters: NotebookFilters, offset: number) {
  return useApiQuery<NotebookPage>('/language/notebook', {
    componentName: 'LanguageNotebook',
    config: PRIVATE,
    params: {
      language,
      kind: filters.kind ?? undefined,
      status: filters.status ?? undefined,
      q: filters.query.trim() || undefined,
      offset,
    },
  });
}

/** The words due now, then the new ones today's allowance opens, in review order. */
export function useReviewSession(language: PracticeLanguage, enabled: boolean) {
  return useApiQuery<ReviewQueue>('/language/review-queue', {
    componentName: 'LanguageReviewSession',
    config: PRIVATE,
    params: { language },
    enabled,
  });
}

/** What the person built in one language: notebook, reviews, weeks, sessions and level. */
export function useLanguageProgress(language: PracticeLanguage) {
  return useApiQuery<ProgressView>('/language/progress', {
    componentName: 'LanguageProgress',
    config: PRIVATE,
    params: { language },
  });
}

/**
 * The notebook's write doors, each at the revision its entry was read. None throws; the last
 * refusal is kept to be said until the next act, whichever door it came from.
 *
 * @param reread - What to read again once a write is answered (the page, the review queue).
 */
export function useNotebookDoors(reread: () => Promise<unknown>) {
  const add = useStoreDoor<EntryCreate, NotebookEntry>('POST', 'LanguageEntryAdd', reread);
  const edit = useStoreDoor<EntryEdit, NotebookEntry>('PATCH', 'LanguageEntryEdit', reread);
  const known = useStoreDoor<EntryKnown, NotebookEntry>('POST', 'LanguageEntryKnown', reread);
  const remove = useStoreDoor<EntryRevision, void>('DELETE', 'LanguageEntryDelete', reread);
  const removeMany = useStoreDoor<NotebookBulkErase, BulkErasure>(
    'POST',
    'LanguageEntryBulkDelete',
    reread
  );
  const doors = [add, edit, known, remove, removeMany];
  const forget = () => doors.forEach(door => door.forget());
  return {
    add: (entry: EntryCreate) => {
      forget();
      return add.send('/language/notebook', entry);
    },
    edit: (entry: NotebookEntry, change: Omit<EntryEdit, 'revision'>) => {
      forget();
      return edit.send(`/language/notebook/${entry.id}`, { ...change, revision: entry.revision });
    },
    known: (entry: NotebookEntry, value: boolean) => {
      forget();
      return known.send(`/language/notebook/${entry.id}/known`, {
        revision: entry.revision,
        known: value,
      });
    },
    remove: (entry: NotebookEntry) => {
      forget();
      return remove.send(`/language/notebook/${entry.id}`, { revision: entry.revision });
    },
    removeMany: (entries: readonly NotebookEntry[]) => {
      forget();
      return removeMany.send('/language/notebook/bulk-delete', {
        items: entries.map(entry => ({ id: entry.id, revision: entry.revision })),
      });
    },
    forget,
    refusal: doors.find(door => door.refusal !== null)?.refusal ?? null,
    busy: doors.some(door => door.busy),
  };
}

/**
 * One graded review of an entry, idempotent on its command: the same card resent after a lost
 * answer is replayed, never counted twice. The review keeps its own snapshot of the queue, so
 * nothing is read again between two cards.
 */
export function useReviewDoor() {
  const door = useStoreDoor<ReviewRequest, ReviewOutcome>('POST', 'LanguageReview', settled);
  return {
    review: (entry: NotebookEntry, request: ReviewRequest) =>
      door.send(`/language/notebook/${entry.id}/reviews`, request),
    refusal: door.refusal,
    busy: door.busy,
    forget: door.forget,
  };
}

/** Nothing to read again: the caller decides when its snapshot is stale. */
async function settled(): Promise<void> {}
