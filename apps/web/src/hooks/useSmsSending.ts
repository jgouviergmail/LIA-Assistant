'use client';

/**
 * The sending fold of Settings › SMS (spec 2026-11-18, § 5.2, § 5.7): read live, and the
 * person's acts on it — activate, turn off, confirm the route the Shortcut follows, choose and
 * prove the address the iPhone receives, reveal and regenerate the code, send a test.
 *
 * The code is read only when the person asks to see it, kept in this hook's state while shown
 * and never in a shared cache; every act publishes the `sms` resource, so the page and the
 * other folds re-read in place.
 */
import { useCallback, useRef, useState } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import { apiClient } from '@/lib/api-client';
import { publishApplicationResources } from '@/lib/application-resources';
import { generateUUID } from '@/lib/utils';
import type { SmsSendResult, SmsSendingStatus } from '@/types/sms';

type Act = 'activate' | 'deactivate' | 'destination/confirm';
interface SendingCode {
  code: string;
}
interface TestRequest {
  recipient: string;
  idempotency_key: string;
}
interface DestinationRequest {
  address: string;
}
interface DestinationProof {
  code: string;
}

export function useSmsSending(enabled = true) {
  const { user } = useAuth();
  const owner = user?.id;
  const status = useApplicationAccountQuery<SmsSendingStatus>(
    '/sms/sending',
    'useSmsSending',
    enabled
  );
  const { refetch, acceptData, isCurrent } = status;
  const refresh = useCallback(async () => {
    await refetch();
  }, [refetch]);
  useApplicationResourceSync(enabled ? owner : undefined, 'sms', refresh);
  const [code, setCode] = useState<string | null>(null);
  // The guard is a ref: a second click in the same tick still reads the first one's claim.
  const inFlight = useRef(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);
  const { mutate: postAct } = useApiMutation<undefined, SmsSendingStatus>({
    method: 'POST',
    componentName: 'useSmsSending',
    retainResponse: false,
  });
  const { mutate: postCode } = useApiMutation<undefined, SendingCode>({
    method: 'POST',
    componentName: 'useSmsSending',
    retainResponse: false,
  });
  const { mutate: postTest } = useApiMutation<TestRequest, SmsSendResult>({
    method: 'POST',
    componentName: 'useSmsSending',
    retainResponse: false,
  });
  const { mutate: postDestination } = useApiMutation<DestinationRequest, SmsSendingStatus>({
    method: 'POST',
    componentName: 'useSmsSending',
    retainResponse: false,
  });
  const { mutate: postProof } = useApiMutation<DestinationProof, SmsSendingStatus>({
    method: 'POST',
    componentName: 'useSmsSending',
    retainResponse: false,
  });
  const { mutate: deleteDestination } = useApiMutation<undefined, SmsSendingStatus>({
    method: 'DELETE',
    componentName: 'useSmsSending',
    retainResponse: false,
  });

  const run = useCallback(
    async <T>(work: () => Promise<T>): Promise<T | undefined> => {
      if (inFlight.current) return undefined;
      inFlight.current = true;
      setBusy(true);
      setFailure(null);
      try {
        return await work();
      } catch (error) {
        if (isCurrent()) setFailure(error);
        return undefined;
      } finally {
        inFlight.current = false;
        setBusy(false);
        if (owner) publishApplicationResources(owner, new Set(['sms']));
      }
    },
    [isCurrent, owner]
  );

  // Every act answers the fold as it now reads: shown at once, before the re-read lands.
  const settle = useCallback(
    (work: () => Promise<SmsSendingStatus | undefined>) =>
      run(async () => {
        const next = await work();
        if (next && isCurrent()) acceptData(next);
        return next;
      }),
    [run, isCurrent, acceptData]
  );

  const act = useCallback(
    (name: Act) => settle(() => postAct(`/sms/sending/${name}`)),
    [settle, postAct]
  );

  const requestDestination = useCallback(
    (address: string) => settle(() => postDestination('/sms/sending/destination', { address })),
    [settle, postDestination]
  );

  const verifyDestination = useCallback(
    (code: string) => settle(() => postProof('/sms/sending/destination/verify', { code })),
    [settle, postProof]
  );

  const cancelDestinationChange = useCallback(
    () => settle(() => deleteDestination('/sms/sending/destination/pending')),
    [settle, deleteDestination]
  );

  const resetDestination = useCallback(
    () => settle(() => deleteDestination('/sms/sending/destination')),
    [settle, deleteDestination]
  );

  const revealCode = useCallback(
    () =>
      run(async () => {
        const shown = await apiClient.get<SendingCode>('/sms/sending/code');
        if (isCurrent()) setCode(shown.code);
        return shown.code;
      }),
    [run, isCurrent]
  );

  const regenerateCode = useCallback(
    () =>
      run(async () => {
        const shown = await postCode('/sms/sending/code/regenerate');
        if (shown && isCurrent()) setCode(shown.code);
        return shown?.code;
      }),
    [run, postCode, isCurrent]
  );

  const sendTest = useCallback(
    (recipient: string) =>
      run(() => postTest('/sms/sending/test', { recipient, idempotency_key: generateUUID() })),
    [run, postTest]
  );

  return {
    status,
    code,
    hideCode: () => setCode(null),
    busy,
    failure,
    activate: () => act('activate'),
    deactivate: () => act('deactivate'),
    confirmDestination: () => act('destination/confirm'),
    requestDestination,
    verifyDestination,
    cancelDestinationChange,
    resetDestination,
    revealCode,
    regenerateCode,
    sendTest,
  };
}

/** The sending fold, as the folds of Settings › SMS read and act on it. */
export type SmsSending = ReturnType<typeof useSmsSending>;
