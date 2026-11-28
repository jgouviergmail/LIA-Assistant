'use client';

/**
 * The person's own sends (spec 2026-11-18, § 5.4): one submission claimed whole, one e-mail per
 * recipient, and the retry of a hand-off that certainly never left.
 *
 * A submission carries its own key (`generateUUID`): a double click or a replay sends nothing
 * twice. Every act publishes the `sms` resource, so the conversation re-reads in place and
 * each sent SMS shows where its hand-off stands. A refusal is thrown as it came (the caller
 * tells it through `smsSendRefusal`).
 */
import { useCallback, useRef, useState } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useApiMutation } from '@/hooks/useApiMutation';
import { publishApplicationResources } from '@/lib/application-resources';
import type { SmsRecipientOutcome, SmsSendRequest, SmsSendResult } from '@/types/sms';

export function useSmsSend() {
  const { user } = useAuth();
  const owner = user?.id;
  // A ref, not state: a second click in the same tick must see the first one's claim.
  const inFlight = useRef(false);
  const [sending, setSending] = useState(false);
  const { mutate: postSend } = useApiMutation<SmsSendRequest, SmsSendResult>({
    method: 'POST',
    componentName: 'useSmsSend',
    retainResponse: false,
  });
  const { mutate: postRetry } = useApiMutation<undefined, SmsRecipientOutcome>({
    method: 'POST',
    componentName: 'useSmsSend',
    retainResponse: false,
  });

  const guarded = useCallback(
    async <T>(work: () => Promise<T | undefined>): Promise<T | undefined> => {
      if (inFlight.current) return undefined;
      inFlight.current = true;
      setSending(true);
      try {
        return await work();
      } finally {
        inFlight.current = false;
        setSending(false);
        if (owner) publishApplicationResources(owner, new Set(['sms']));
      }
    },
    [owner]
  );

  const send = useCallback(
    (request: SmsSendRequest) => guarded(() => postSend('/sms/send', request)),
    [guarded, postSend]
  );

  const retry = useCallback(
    (messageId: string) => guarded(() => postRetry(`/sms/${encodeURIComponent(messageId)}/retry`)),
    [guarded, postRetry]
  );

  return { send, retry, sending };
}
