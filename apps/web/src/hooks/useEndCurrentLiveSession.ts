'use client';

/**
 * « End this session »: one voice session at a time (owner rule 2026-12-16).
 *
 * A start refused because the account holds a Live session — another tab, a
 * device, or a page that vanished without closing its books — offers to end
 * it. The refused page does not know that session's id: the API ends whatever
 * the account holds (`POST /live/sessions/current/end`) and tells its open page
 * to cut its provider connection. A session already gone reads as ended.
 */
import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useAppConfig } from '@/hooks/useAppConfig';
import { getApiErrorCode } from '@/lib/api-error';
import { capabilityAvailable } from '@/lib/capability-availability';

export function useEndCurrentLiveSession(): () => Promise<void> {
  const { t } = useTranslation();
  const { config } = useAppConfig();
  // The route answers only while the instance offers the live mode (ADR-280).
  const liveOpen = capabilityAvailable(config, 'live');
  const { mutate } = useApiMutation<undefined, unknown>({
    method: 'POST',
    componentName: 'useEndCurrentLiveSession',
    retainResponse: false,
  });
  return useCallback(async () => {
    if (!liveOpen) {
      toast.error(t('live.end_current.failed'));
      return;
    }
    try {
      await mutate('/live/sessions/current/end');
    } catch (error) {
      if (getApiErrorCode(error) !== 'session_not_found') {
        toast.error(t('live.end_current.failed'));
        return;
      }
    }
    toast.success(t('live.end_current.done'));
  }, [liveOpen, mutate, t]);
}
