'use client';

/**
 * The sources of the Tools' records, by the person's own hands (the « Source » badge,
 * 2026-11-25; `lib/workbench/record-sources`): kept when a form a mail opened is saved, read for
 * the badges of what a screen shows, followed back to the mail.
 *
 * Keeping a source never undoes the record it follows: the record is saved already, so a source
 * that could not be kept is SAID, never thrown at the form that saved it.
 */
import { useCallback, useMemo } from 'react';
import { toast } from 'sonner';

import { useApiQuery } from '@/hooks/useApiQuery';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import apiClient from '@/lib/api-client';
import {
  noteSourceKept,
  type MailSourceRef,
  type MailWayBack,
  type RecordRef,
  type RecordSource,
  type RecordSourceAct,
  type RecordSourceKind,
} from '@/lib/workbench/record-sources';

const PATH = '/workbench/record-sources';

/** What a screen shows at once is under the API's bound (`WORKBENCH_RECORD_SOURCES_LOOKUP_MAX`). */
export const RECORD_SOURCES_LOOKUP_MAX = 200;

/** Keeps a source; resolves whether it was kept. */
export type KeepRecordSource = (
  record: RecordRef,
  act: RecordSourceAct,
  source: MailSourceRef
) => Promise<boolean>;

export function useKeepRecordSource(lng: Language): KeepRecordSource {
  const { t } = useTranslation(lng);
  return useCallback(
    async (record, act, source) => {
      try {
        await apiClient.post<RecordSource>(PATH, {
          record,
          act,
          message_id: source.message_id,
        });
        // The page listing that mail reads its marks again (the mailbox's rows, 2026-12-02).
        noteSourceKept(source.message_id);
        return true;
      } catch {
        toast.warning(t('workbench.sources.not_kept'));
        return false;
      }
    },
    [t]
  );
}

/**
 * @param kind - The records' kind.
 * @param container - Their calendar or task list; empty for reminders.
 * @param ids - The records the screen shows (a page of reminders, one open task or event).
 * @returns Each record's sources, oldest first; a record with none is absent.
 */
export function useRecordSources(
  kind: RecordSourceKind,
  container: string,
  ids: readonly string[]
): ReadonlyMap<string, readonly RecordSource[]> {
  const asked = ids.slice(0, RECORD_SOURCES_LOOKUP_MAX);
  const key = asked.join('\n');
  const query = useApiQuery<{ items: RecordSource[] }>(PATH, {
    componentName: 'RecordSources',
    enabled: asked.length > 0,
    params: { kind, container, ids: asked },
    deps: [kind, container, key],
  });
  const items = query.data?.items;
  return useMemo(() => {
    const grouped = new Map<string, RecordSource[]>();
    for (const source of items ?? []) {
      grouped.set(source.record_id, [...(grouped.get(source.record_id) ?? []), source]);
    }
    return grouped;
  }, [items]);
}

/** Where the mail a record came from is now. */
export function useFollowRecordSource(): (sourceId: string) => Promise<MailWayBack> {
  return useCallback(
    (sourceId: string) =>
      apiClient.get<MailWayBack>(`${PATH}/${encodeURIComponent(sourceId)}/mail`),
    []
  );
}
