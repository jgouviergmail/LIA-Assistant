'use client';

import { useCallback } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { useApplicationAccountState } from '@/hooks/useApplicationAccountState';
import { ApiError } from '@/lib/api-client';
import { commandStatus } from '@/lib/answer-origins';
import { tryReadAnswer } from '@/lib/server-answer';
import { z } from '@/lib/zod';
import {
  applicationCommandStatusSchema,
  type ApplicationCommandStatus,
} from '@/types/application-commands';

/** Account and command lifetimes fence refreshes and every accepted response. */
export function useApplicationCommandStatus(commandId: string | null | undefined) {
  const { user } = useAuth();
  const valid = z.string().uuid().safeParse(commandId).success;
  const scopeKey = user?.id && valid ? `${user.id}:${commandId}` : undefined;
  const { isCurrent } = useApplicationAccountLifetime(scopeKey);
  const [status, setStatus] = useApplicationAccountState<ApplicationCommandStatus | null>(
    scopeKey,
    null
  );
  const onSuccess = useCallback(
    (response: unknown) => {
      if (!isCurrent()) return;
      // A status the page cannot read is said at the door, never logged with its content.
      const read = tryReadAnswer(
        applicationCommandStatusSchema,
        response,
        commandStatus(commandId ?? '')
      );
      if (!read || read.command_id !== commandId) {
        throw new Error('Invalid application command response');
      }
      setStatus(read);
    },
    [commandId, isCurrent, setStatus]
  );
  const onError = useCallback(
    (failure: Error) => {
      if (!isCurrent()) return;
      if (failure instanceof ApiError && [401, 403, 404].includes(failure.status)) setStatus(null);
    },
    [isCurrent, setStatus]
  );
  const query = useApiQuery<unknown>(
    `/application-commands/${encodeURIComponent(commandId ?? '')}`,
    {
      componentName: 'useApplicationCommandStatus',
      enabled: !!scopeKey,
      deps: [scopeKey],
      onSuccess,
      onError,
    }
  );
  const { refetchVerified } = query;
  const refresh = useCallback(async () => {
    if (isCurrent()) return await refetchVerified();
    return false;
  }, [isCurrent, refetchVerified]);
  return { status, loading: query.loading, error: query.error, refresh, observe: onSuccess };
}
