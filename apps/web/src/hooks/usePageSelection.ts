'use client';

import { useState } from 'react';
import { pageSelectionState, toggleId, type PageSelectionState } from '@/lib/selection';

/**
 * The rows selected on one page of a list (ADR-259).
 *
 * The selection is DERIVED against the ids the page shows now: a row that left
 * the page (deleted, paged away, expired) is no longer selected, without an
 * effect to keep two states in step.
 */
export function usePageSelection(ids: readonly string[]) {
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set());
  const chosen = ids.filter(id => selected.has(id));
  const pageState: PageSelectionState = pageSelectionState(ids, selected);
  return {
    /** The selected ids still on the page, in page order. */
    chosen,
    pageState,
    isSelected: (id: string) => selected.has(id),
    toggle: (id: string) => setSelected(current => toggleId(current, id)),
    selectAll: () => setSelected(new Set(ids)),
    clear: () => setSelected(new Set()),
  };
}
