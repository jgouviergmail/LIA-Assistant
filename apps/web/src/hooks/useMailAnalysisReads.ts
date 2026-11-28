'use client';

/**
 * What a gesture of the inbox analysis reads before it opens its form: the mail an answer is
 * written to, and the postal address of a person an appointment is at (the owner's case,
 * 2026-11-24: « look in my contacts for the address of the person who invites us »).
 *
 * Nothing is written here: each gesture opens a form of the Tools that the person completes
 * (ADR-369). The address is the ONE contact a name finds: none, or several, and no place is
 * guessed — the form opens without one.
 */
import { useCallback } from 'react';

import type { WorkbenchPage } from '@/hooks/useWorkbenchPage';
import apiClient from '@/lib/api-client';
import { placeOfAddresses } from '@/lib/workbench/mail-analysis-gestures';
import type { MailMessage, WorkbenchContact, WorkbenchContactSummary } from '@/lib/workbench/types';
import type { MailAnalysisMarks } from '@/types/mail-analysis';

export interface MailAnalysisReads {
  /** The whole mail an answer is written to. */
  readMessage: (messageId: string) => Promise<MailMessage>;
  /** The address of the one contact a name finds; null when it finds none, or several. */
  addressOf: (person: string) => Promise<string | null>;
  /** What the analysis says of the mails a list shows (no model is asked). */
  marksOf: (messageIds: readonly string[]) => Promise<MailAnalysisMarks>;
}

export function useMailAnalysisReads(): MailAnalysisReads {
  const readMessage = useCallback(
    (messageId: string) =>
      apiClient.get<MailMessage>('/workbench/mail/message', { params: { id: messageId } }),
    []
  );
  const addressOf = useCallback(async (person: string) => {
    const found = await apiClient.get<WorkbenchPage<WorkbenchContactSummary>>(
      '/workbench/contacts',
      { params: { q: person } }
    );
    const only = found.items.length === 1 ? found.items[0] : undefined;
    if (!only) return null;
    const contact = await apiClient.get<WorkbenchContact>('/workbench/contacts/contact', {
      params: { id: only.id },
    });
    return placeOfAddresses(contact.addresses);
  }, []);
  const marksOf = useCallback(
    (messageIds: readonly string[]) =>
      apiClient.get<MailAnalysisMarks>('/mail-analysis/marks', {
        params: { ids: [...messageIds] },
      }),
    []
  );
  return { readMessage, addressOf, marksOf };
}
