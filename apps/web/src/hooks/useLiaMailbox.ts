'use client';

import { useCallback, useRef, useState } from 'react';

import { useApiQuery } from '@/hooks/useApiQuery';
import apiClient from '@/lib/api-client';
import { logger } from '@/lib/logger';
import { navigateToAuthorizationUrl } from '@/lib/safe-navigation';
import {
  LIA_MAILBOX_CONNECTOR_TYPE,
  liaMailboxViewSchema,
  type LiaMailboxView,
} from '@/types/lia-mailbox';

const VIEW_ENDPOINT = '/lia-mailbox';
const AUTHORIZE_ENDPOINT = '/connectors/lia-mailbox/authorize';

export interface UseLiaMailboxOptions {
  /**
   * The identity and status of the mailbox's connector row, or null when none is
   * connected. Only a connected mailbox has something to say of itself, and a row that
   * changed re-reads it in place.
   */
  rowKey: string | null;
  /** The journey to Google could not start. */
  onConnectError: () => void;
}

export interface LiaMailbox {
  /** What the mailbox's connection recorded; undefined until read, or when none is connected. */
  view: LiaMailboxView | undefined;
  /** The journey to Google is starting. */
  connecting: boolean;
  /**
   * Leave for Google's consent of the account created for LIA.
   *
   * @param acknowledgeExistingMail - The person confirmed connecting a mailbox that
   *   already holds e-mails.
   */
  connect: (acknowledgeExistingMail: boolean) => Promise<void>;
}

/**
 * LIA's own mailbox, for its card in the connectors (spec 2026-12-23).
 *
 * The connector's own row says whether a mailbox is connected; this reads what only its
 * connection knows, and starts the journey that connects it. Connecting is the act the
 * operator's switch closes: the caller offers `connect` only where it is available.
 */
export function useLiaMailbox({ rowKey, onConnectError }: UseLiaMailboxOptions): LiaMailbox {
  const connected = rowKey !== null;
  const { data } = useApiQuery<LiaMailboxView>(VIEW_ENDPOINT, {
    componentName: 'LiaMailbox',
    enabled: connected,
    decode: liaMailboxViewSchema,
    refreshOn: [rowKey],
  });
  const [connecting, setConnecting] = useState(false);
  // The guard, not the button's look, is what refuses a second press.
  const inFlight = useRef(false);

  const connect = useCallback(
    async (acknowledgeExistingMail: boolean) => {
      if (inFlight.current) return;
      inFlight.current = true;
      setConnecting(true);
      try {
        const response = await apiClient.get<{ authorization_url: string }>(AUTHORIZE_ENDPOINT, {
          params: { acknowledge_existing_mail: acknowledgeExistingMail },
        });
        navigateToAuthorizationUrl(
          response.authorization_url,
          `oauth-${LIA_MAILBOX_CONNECTOR_TYPE}`
        );
      } catch (error) {
        logger.error('Failed to start connecting the mailbox of LIA', error as Error, {
          component: 'useLiaMailbox',
        });
        onConnectError();
      } finally {
        inFlight.current = false;
        setConnecting(false);
      }
    },
    [onConnectError]
  );

  return { view: connected ? data : undefined, connecting, connect };
}
