'use client';

import { useCallback } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { readAnswer } from '@/lib/server-answer';
import {
  forgottenMemoriesSchema,
  memoryLifetimesSchema,
  type ForgottenMemories,
  type MemoryLifetimes,
} from '@/lib/memories/lifetimes';

const SETTINGS = '/memories/settings';
const FORGOTTEN = '/memories/forgotten';
const NAME = 'useMemoryLifetimes';

/**
 * The lifetimes of the person's memories (ADR-415): their own count of days for
 * passing facts, how their directives are read, and the facts that faded and can
 * still be restored.
 *
 * Every answer is read through its schema where it arrives. A count the API accepted
 * is shown from its own answer; a restore re-reads the trail, whose total is the
 * server's.
 *
 * @param directivesKey - A value that changes when the person's directives may have
 *   changed (the list was edited): the settings are then read again, in place.
 */
export function useMemoryLifetimes(directivesKey: string) {
  const settings = useApplicationAccountQuery<MemoryLifetimes>(SETTINGS, NAME, true, undefined, {
    decode: memoryLifetimesSchema,
    refreshOn: [directivesKey],
  });
  const forgotten = useApplicationAccountQuery<ForgottenMemories>(
    FORGOTTEN,
    NAME,
    true,
    undefined,
    { decode: forgottenMemoriesSchema }
  );
  const { mutate: patch, loading: saving } = useApiMutation<
    { passing_retention_days: number },
    unknown
  >({ method: 'PATCH', componentName: NAME });
  const { mutate: post, loading: restoring } = useApiMutation<undefined, unknown>({
    method: 'POST',
    componentName: NAME,
  });

  const { isCurrent, acceptData, refetch: refetchSettings } = settings;
  const { refetch: refetchForgotten } = forgotten;

  /** Read the settings again after a read that failed; the failure stays said meanwhile. */
  const retry = useCallback(() => {
    void refetchSettings().catch(() => undefined);
  }, [refetchSettings]);

  /** Set the person's own count of days; the settings shown are the API's answer. */
  const setRetentionDays = useCallback(
    async (days: number): Promise<void> => {
      if (!isCurrent()) return;
      const answer = readAnswer(
        memoryLifetimesSchema,
        await patch(SETTINGS, { passing_retention_days: days }),
        { method: 'PATCH', endpoint: SETTINGS }
      );
      if (isCurrent()) acceptData(answer);
    },
    [patch, isCurrent, acceptData]
  );

  /**
   * Read the trail again after an act that changed it (a restore, every memory
   * deleted). A re-read that fails leaves the trail as it was.
   */
  const rereadForgotten = useCallback(async (): Promise<void> => {
    await refetchForgotten().catch(() => undefined);
  }, [refetchForgotten]);

  /**
   * Restore a faded fact, then read the trail again. A re-read that fails leaves
   * the trail as it was: the restore itself is done, and said by the caller.
   */
  const restore = useCallback(
    async (memoryId: string): Promise<void> => {
      if (!isCurrent()) return;
      await post(`/memories/${memoryId}/restore`);
      if (isCurrent()) await rereadForgotten();
    },
    [post, isCurrent, rereadForgotten]
  );

  return {
    lifetimes: settings.data,
    /** The settings could not be read, and nothing of them is on screen. */
    failed: settings.data === undefined && settings.error !== null,
    /** A read of the settings is on its way again. */
    retrying: settings.loading || settings.refreshing,
    retry,
    forgotten: forgotten.data?.items ?? [],
    forgottenTotal: forgotten.data?.total ?? 0,
    saving,
    restoring,
    setRetentionDays,
    restore,
    rereadForgotten,
  };
}
