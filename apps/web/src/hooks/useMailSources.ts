/**
 * Hooks for the Gmail label sources of a RAG space (ADR-262).
 *
 * - useMailSources: link, unlink and sync mutations (the sources themselves
 *   come from the space detail the parent page loads, like the Drive ones);
 * - useGmailLabels: the labels the picker offers, fetched on demand.
 *
 * Follows the useDriveSources pattern: useApiMutation + apiClient.
 */

'use client';

import { useEffectRequest } from '@/hooks/useEffectRequest';

import { useCallback, useState } from 'react';

import apiClient from '@/lib/api-client';
import type { GmailLabel, RAGMailSource } from '@/types/rag-spaces';

import { useApiMutation } from './useApiMutation';

/** Link / unlink / sync mutations for one space's mail sources. */
export function useMailSources(spaceId: string) {
  const linkMutation = useApiMutation<{ label_id: string; label_name: string }, RAGMailSource>({
    method: 'POST',
    componentName: 'MailSources',
  });

  const unlinkMutation = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: 'MailSources',
  });

  const syncMutation = useApiMutation<void, { sync_status: string }>({
    method: 'POST',
    componentName: 'MailSources',
  });

  const linkLabel = useCallback(
    async (labelId: string, labelName: string) =>
      linkMutation.mutate(`/rag-spaces/${spaceId}/mail-sources`, {
        label_id: labelId,
        label_name: labelName,
      }),
    [spaceId, linkMutation]
  );

  const unlinkLabel = useCallback(
    async (sourceId: string, deleteDocuments = false) =>
      unlinkMutation.mutate(
        `/rag-spaces/${spaceId}/mail-sources/${sourceId}?delete_documents=${deleteDocuments}`
      ),
    [spaceId, unlinkMutation]
  );

  const syncLabel = useCallback(
    async (sourceId: string) =>
      syncMutation.mutate(`/rag-spaces/${spaceId}/mail-sources/${sourceId}/sync`),
    [spaceId, syncMutation]
  );

  return {
    linkLabel,
    unlinkLabel,
    syncLabel,
    linking: linkMutation.loading,
    unlinking: unlinkMutation.loading,
    syncing: syncMutation.loading,
  };
}

/**
 * The user's own Gmail labels, fetched when the picker opens.
 *
 * `enabled` keeps the request off the page's critical path: a closed picker
 * asks Gmail nothing. The automatic read and the retry share one generation
 * (`useEffectRequest`): closing the picker, or a newer read, aborts the one in
 * flight at its transport, and a retry of a closed picker sends nothing.
 *
 * A re-read — the picker opened again, a retry — keeps the labels, or their
 * failure, on screen until its own answer lands (owner rule 2026-11-26):
 * `loading` is a first read with nothing to show, `refreshing` the re-read.
 */
export function useGmailLabels(spaceId: string, enabled: boolean) {
  const [answer, setAnswer] = useState<{ spaceId: string; labels: GmailLabel[] } | null>(null);
  const [failedFor, setFailedFor] = useState<string | null>(null);
  const [reading, setReading] = useState(false);

  const fetchLabels = useCallback(
    async (signal: AbortSignal) => {
      setReading(true);
      try {
        const data = await apiClient.get<GmailLabel[]>(`/rag-spaces/${spaceId}/mail-labels`, {
          signal,
        });
        if (signal.aborted) return;
        setAnswer({ spaceId, labels: data ?? [] });
        setFailedFor(null);
      } catch {
        if (signal.aborted) return;
        setFailedFor(spaceId);
      } finally {
        if (!signal.aborted) setReading(false);
      }
    },
    [spaceId]
  );

  const readLabels = useCallback(
    (signal: AbortSignal) => {
      if (enabled) return fetchLabels(signal);
    },
    [enabled, fetchLabels]
  );
  const rerun = useEffectRequest(readLabels);

  const refetch = useCallback(() => void rerun(), [rerun]);
  const answered = answer?.spaceId === spaceId;
  const failed = failedFor === spaceId;
  return {
    // A failed read withdraws the labels it could not vouch for.
    labels: answered && !failed ? answer.labels : [],
    loading: enabled && !answered && !failed,
    refreshing: reading && (answered || failed),
    error: failed ? 'failed' : null,
    refetch,
  };
}
