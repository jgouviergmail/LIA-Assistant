'use client';

/**
 * The bounds a writing assist publishes, read outside the Tools (ADR-372).
 *
 * Inside the Tools, `useAssistBounds` reads them from the workbench's availability. Elsewhere — the
 * SMS answer field — they come from the offer `GET /tool-assists/selection` publishes, which the
 * selection provider reads once for the whole application: the same two settings
 * (`tool_assist_text_max_chars`, `tool_assist_instruction_max_chars`) every assist route enforces.
 * No offer means the assists are off, or not read yet: nothing is offered then.
 */
import { useContext, useMemo } from 'react';

import type { AssistBounds } from '@/components/workbench/WorkbenchShell';

import { SelectionContext } from './context';

/** @returns The published bounds; null while the assists are off, unread, or outside the provider. */
export function useWritingAssistBounds(): AssistBounds | null {
  const selection = useContext(SelectionContext);
  const offer = selection?.offer ?? null;
  const dictates = selection?.dictates ?? false;
  return useMemo(
    () =>
      offer
        ? {
            textMax: offer.text_max_chars,
            instructionMax: offer.question_max_chars,
            dictates,
          }
        : null,
    [offer, dictates]
  );
}
