'use client';

/**
 * The inbox analysis' own switches, read for the settings (L10c, 2026-11-25).
 *
 * The same switches as the panel's dialog above the Tools' mailbox — one form behind two
 * doors (`AnalysisSettingsForm`) —, read without opening the mailbox
 * (`GET /mail-analysis/settings`) and changed by the same act (`PATCH /mail-analysis/settings`),
 * then read again in place: what is shown stays until the answer lands. The reading is the
 * account's (`useApplicationAccountQuery`). An act answers how it went and never rejects; a
 * second change while one is on its way changes nothing.
 */
import { useCallback, useRef, useState } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import type {
  MailAnalysisAct,
  MailAnalysisSettings,
  MailAnalysisSettingsUpdate,
} from '@/types/mail-analysis';

const SETTINGS = '/mail-analysis/settings';
const COMPONENT = 'MailAnalysisSettings';
const DONE: MailAnalysisAct = { done: true };

export interface MailAnalysisSettingsState {
  settings: MailAnalysisSettings | undefined;
  /** A re-read of switches already shown is on its way: what is shown stays. */
  refreshing: boolean;
  /** A read of the switches is on its way, whatever is shown meanwhile (a retry included). */
  reading: boolean;
  error: Error | null;
  /** A change of the person's switches is on its way. */
  switching: boolean;
  /** Turns the analysis on, or off — always possible, whatever the operator's switch says. */
  setEnabled: (enabled: boolean) => Promise<MailAnalysisAct>;
  /** Whether the beginning of a mail's first document is read with it. */
  setAttachmentText: (read: boolean) => Promise<MailAnalysisAct>;
  /** Reads the switches again after a failed read. */
  retry: () => Promise<boolean>;
}

export function useMailAnalysisSettings(mounted = true): MailAnalysisSettingsState {
  const [switching, setSwitching] = useState(false);
  // What a second click reads: state would still say « free » until the next render.
  const switchingNow = useRef(false);
  const query = useApplicationAccountQuery<MailAnalysisSettings>(SETTINGS, COMPONENT, mounted);
  const { data: settings, refetch } = query;
  const { mutate: patch } = useApiMutation<MailAnalysisSettingsUpdate, void>({
    method: 'PATCH',
    componentName: COMPONENT,
    retainResponse: false,
  });

  const save = useCallback(
    async (change: MailAnalysisSettingsUpdate): Promise<MailAnalysisAct> => {
      if (switchingNow.current) return DONE;
      switchingNow.current = true;
      setSwitching(true);
      try {
        await patch(SETTINGS, change);
      } catch (error) {
        return { done: false, error };
      } finally {
        switchingNow.current = false;
        setSwitching(false);
      }
      // A re-read that fails keeps what is shown; the query says the failure (`error`).
      await refetch().catch(() => undefined);
      return DONE;
    },
    [patch, refetch]
  );
  const setEnabled = useCallback((enabled: boolean) => save({ enabled }), [save]);
  const setAttachmentText = useCallback(
    (read: boolean) => save({ attachment_text_enabled: read }),
    [save]
  );

  return {
    settings,
    refreshing: settings !== undefined && (query.loading || query.refreshing),
    reading: query.loading || query.refreshing,
    error: query.error,
    switching,
    setEnabled,
    setAttachmentText,
    retry: query.refetchVerified,
  };
}
