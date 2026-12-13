'use client';

import { useCallback } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import {
  exchangeHistorySchema,
  type ExchangeHistory,
  type ExchangeHistoryChange,
} from '@/lib/memories/exchange-history';
import { readAnswer } from '@/lib/server-answer';

const HISTORY = '/exchange-history';
const SETTINGS = `${HISTORY}/settings`;
const NAME = 'useExchangeHistory';

/**
 * The person's exchange history (ADR-416): whether what is said in their
 * discussions is kept, for how many days, and how much the history holds.
 *
 * Every answer is read through its schema where it arrives, and what the screen
 * shows after an act is that act's own answer: the switch, the count and the exact
 * total are the server's, never a figure worked out here.
 */
export function useExchangeHistory() {
  const settings = useApplicationAccountQuery<ExchangeHistory>(SETTINGS, NAME, true, undefined, {
    decode: exchangeHistorySchema,
  });
  // One flag per control: the switch and the count's Save never share a busy state.
  const { mutate: patchSwitch, loading: switching } = useApiMutation<
    ExchangeHistoryChange,
    unknown
  >({ method: 'PATCH', componentName: NAME });
  const { mutate: patchDays, loading: saving } = useApiMutation<ExchangeHistoryChange, unknown>({
    method: 'PATCH',
    componentName: NAME,
  });
  const { mutate: remove, loading: erasing } = useApiMutation<undefined, unknown>({
    method: 'DELETE',
    componentName: NAME,
  });

  const { isCurrent, acceptData, refetch } = settings;

  /** Read the settings again after a read that failed; the failure stays said meanwhile. */
  const retry = useCallback(() => {
    void refetch().catch(() => undefined);
  }, [refetch]);

  /** Switch the history on or off; the settings shown are the API's answer. */
  const setEnabled = useCallback(
    async (enabled: boolean): Promise<void> => {
      if (!isCurrent()) return;
      const answer = readAnswer(exchangeHistorySchema, await patchSwitch(SETTINGS, { enabled }), {
        method: 'PATCH',
        endpoint: SETTINGS,
      });
      if (isCurrent()) acceptData(answer);
    },
    [patchSwitch, isCurrent, acceptData]
  );

  /** Set the person's own count of days; the settings shown are the API's answer. */
  const setRetentionDays = useCallback(
    async (days: number): Promise<void> => {
      if (!isCurrent()) return;
      const answer = readAnswer(
        exchangeHistorySchema,
        await patchDays(SETTINGS, { retention_days: days }),
        { method: 'PATCH', endpoint: SETTINGS }
      );
      if (isCurrent()) acceptData(answer);
    },
    [patchDays, isCurrent, acceptData]
  );

  /** Erase everything the history holds; the total shown after is the API's. */
  const erase = useCallback(async (): Promise<void> => {
    if (!isCurrent()) return;
    const answer = readAnswer(exchangeHistorySchema, await remove(HISTORY), {
      method: 'DELETE',
      endpoint: HISTORY,
    });
    if (isCurrent()) acceptData(answer);
  }, [remove, isCurrent, acceptData]);

  return {
    history: settings.data,
    /** The settings could not be read, and nothing of them is on screen. */
    failed: settings.data === undefined && settings.error !== null,
    /** A read of the settings is on its way again. */
    retrying: settings.loading || settings.refreshing,
    retry,
    switching,
    saving,
    erasing,
    setEnabled,
    setRetentionDays,
    erase,
  };
}
