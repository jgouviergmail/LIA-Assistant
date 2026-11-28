'use client';

/**
 * Several Focus history entries deleted at once (owner rule 2026-11-18).
 *
 * A session is kept until its owner deletes it, so the history grows; the
 * person selects entries on a page and deletes them in one confirmed act. The
 * server answers every entry (ADR-259): what it deleted is said, and so is every
 * reason it left one alone — never a partial success said as a success.
 */

import type { ReactNode } from 'react';
import { toast } from 'sonner';
import { Trash2 } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { SelectionBar } from '@/components/ui/selection-bar';
import { useConfirm } from '@/components/ui/use-confirm';
import { usePageSelection } from '@/hooks/usePageSelection';
import type { FocusController } from '@/hooks/useFocus';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { skippedSentence } from '@/lib/batch-report';
import { eraseItem, type FocusHistoryEntry } from '@/lib/focus/history';

/** The selection of one history page, the bar that acts on it and its confirmation. */
export function useFocusSelection(
  focus: FocusController,
  rows: readonly FocusHistoryEntry[],
  lng: Language,
  onSettled: () => void
): {
  selection: ReturnType<typeof usePageSelection>;
  bar: ReactNode;
  confirmDialog: ReactNode;
} {
  const { t } = useTranslation(lng);
  const { confirm, confirmDialog } = useConfirm();
  const selection = usePageSelection(rows.map(row => row.id));
  const busy = ['busy', 'uncertain'].includes(focus.status);
  const erase = async () => {
    const entries = rows.filter(row => selection.isSelected(row.id));
    if (!entries.length || busy) return;
    const accepted = await confirm({
      title: t('focus.bulk_delete_title', { count: entries.length }),
      description: t('focus.bulk_delete_notice'),
      confirmLabel: t('focus.delete_selected'),
    });
    if (!accepted) return;
    const report = await focus.eraseEntries(entries.flatMap(eraseItem));
    if (report) {
      if (report.deleted.length)
        toast.success(t('focus.bulk_deleted', { count: report.deleted.length }));
      if (report.skipped.length) toast.info(skippedSentence(t, 'focus.bulk', report.skipped));
      selection.clear();
    }
    onSettled();
  };
  const bar = selection.chosen.length ? (
    <SelectionBar
      regionLabel={t('focus.selection_region')}
      countLabel={t('focus.selected_count', { count: selection.chosen.length })}
      selectAllLabel={t('focus.select_all_page')}
      clearLabel={t('focus.clear_selection')}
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
        {t('focus.delete_selected')}
      </Button>
    </SelectionBar>
  ) : null;
  return { selection, bar, confirmDialog };
}
