'use client';

/**
 * Several Theatre history entries deleted at once (owner rule 2026-11-18).
 *
 * A rehearsal is kept until its owner deletes it, so the history grows; the
 * person selects entries on a page and deletes them in one confirmed act, each
 * as the row's own delete does: a rehearsal goes with the retries built on it,
 * a selection saved separately stays unless it was selected too. The server
 * answers every entry (ADR-259), and both halves of that answer are said.
 */

import type { ReactNode } from 'react';
import { toast } from 'sonner';
import { Trash2 } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { SelectionBar } from '@/components/ui/selection-bar';
import { useConfirm } from '@/components/ui/use-confirm';
import { usePageSelection } from '@/hooks/usePageSelection';
import type { TheatreController } from '@/hooks/useTheatre';
import { useTranslation } from '@/i18n/client';
import { useTrainingWord } from './TrainingWords';
import type { Language } from '@/i18n/settings';
import { skippedSentence } from '@/lib/batch-report';
import { trainingDeparture } from '@/lib/live/training-departure';
import type { TrainingEraseItem, TrainingWorkspace } from '@/types/training';

type Entry = TrainingWorkspace['history'][number];

/** What deleting one history entry asks of the server, as the row's own delete does. */
export function theatreEraseItem(entry: Entry): TrainingEraseItem[] {
  if (entry.kind !== 'saved') return [{ kind: 'attempt', id: entry.id, revision: entry.revision }];
  return entry.saved_outcome_id && entry.saved_revision !== null
    ? [{ kind: 'saved', id: entry.saved_outcome_id, revision: entry.saved_revision }]
    : [];
}

/** The selection of one history page, the bar that acts on it and its confirmation. */
export function useTheatreSelection(
  theatre: TheatreController,
  rows: readonly Entry[],
  lng: Language,
  onSettled: () => void
): {
  selection: ReturnType<typeof usePageSelection>;
  bar: ReactNode;
  confirmDialog: ReactNode;
} {
  const { t } = useTranslation(lng);
  const say = useTrainingWord();
  const { confirm, confirmDialog } = useConfirm();
  const selection = usePageSelection(rows.map(row => row.id));
  const busy = theatre.commands.status === 'busy';
  const erase = async () => {
    const entries = rows.filter(row => selection.isSelected(row.id));
    if (!entries.length || busy) return;
    const accepted = await confirm({
      title: t('theatre.bulk_delete_title', { count: entries.length }),
      description: t(say('theatre.bulk_delete_notice')),
      confirmLabel: t('theatre.delete_selected'),
    });
    if (!accepted) return;
    // A rehearsal whose voice is still connected is closed first, as its own delete does.
    const live = theatre.workspace.data?.unfinished_live?.attempt_id;
    if (live && entries.some(entry => entry.kind !== 'saved' && entry.id === live)) {
      if (!(await trainingDeparture.close(theatre.ownerId))) return;
    }
    await theatre.removeMany(entries.flatMap(theatreEraseItem), report => {
      if (report.deleted.length)
        toast.success(t('theatre.bulk_deleted', { count: report.deleted.length }));
      if (report.skipped.length) toast.info(skippedSentence(t, 'theatre.bulk', report.skipped));
      selection.clear();
    });
    onSettled();
  };
  const bar = selection.chosen.length ? (
    <SelectionBar
      regionLabel={t('theatre.selection_region')}
      countLabel={t('theatre.selected_count', { count: selection.chosen.length })}
      selectAllLabel={t('theatre.select_all_page')}
      clearLabel={t('theatre.clear_selection')}
      pageState={selection.pageState}
      onSelectAll={selection.selectAll}
      onClear={selection.clear}
    >
      <Button
        type="button"
        size="sm"
        variant="destructive"
        onClick={() => void erase()}
        aria-disabled={busy}
        isLoading={busy}
      >
        <Trash2 className="mr-1 size-4" aria-hidden="true" />
        {t('theatre.delete_selected')}
      </Button>
    </SelectionBar>
  ) : null;
  return { selection, bar, confirmDialog };
}
