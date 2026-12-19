'use client';

/**
 * What every settings section that hands out a device key shares — external access by API and
 * by Audio Direct: one act at a time, a re-read in place after each, a re-authentication before a
 * key is made or widened (`useStepUpGuard`), and the secret of a key just made held in this
 * hook's state alone, never in storage, until the person closes it.
 *
 * An act answers how it went and never rejects; a second act while one is on its way changes
 * nothing. A re-read that fails keeps what is shown: the section's query says the failure.
 */
import { useCallback, useRef, useState } from 'react';

import { useStepUpGuard } from '@/hooks/useStepUpGuard';
import type { ExternalAccessAct } from '@/types/external-access';

const DONE: ExternalAccessAct = { done: true };

export interface DeviceKeyActs {
  /** An act is on its way. */
  acting: boolean;
  /** The secret of the key just made or rotated, until the person closes it. */
  secret: string | null;
  clearSecret: () => void;
  /** Runs one act, then reads the view again. */
  act: (send: () => Promise<unknown>) => Promise<ExternalAccessAct>;
  /** Makes or rotates a key behind the re-authentication, keeping the secret it answers. */
  issue: (send: () => Promise<{ secret?: string } | undefined>) => Promise<void>;
  /** Runs a change behind the re-authentication. */
  guard: <T>(action: () => Promise<T>) => Promise<T>;
  /** The re-authentication dialog the guard opens. */
  stepUp: { open: boolean; onVerified: () => void; onCancel: () => void };
}

/**
 * @param refetch - Reads the section's view again after an act.
 * @returns The section's acts and their state.
 */
export function useDeviceKeyActs(refetch: () => Promise<unknown>): DeviceKeyActs {
  const [acting, setActing] = useState(false);
  // What a second click reads: state would still say « free » until the next render.
  const actingNow = useRef(false);
  const [secret, setSecret] = useState<string | null>(null);
  const { guard, stepUpOpen, onVerified, onCancel } = useStepUpGuard();

  const act = useCallback(
    async (send: () => Promise<unknown>): Promise<ExternalAccessAct> => {
      if (actingNow.current) return DONE;
      actingNow.current = true;
      setActing(true);
      try {
        await send();
      } catch (error) {
        return { done: false, error };
      } finally {
        actingNow.current = false;
        setActing(false);
      }
      // A re-read that fails keeps what is shown; the query says the failure (`error`).
      await refetch().catch(() => undefined);
      return DONE;
    },
    [refetch]
  );

  const issue = useCallback(
    async (send: () => Promise<{ secret?: string } | undefined>) => {
      const issued = await guard(send);
      if (issued?.secret) setSecret(issued.secret);
    },
    [guard]
  );

  const clearSecret = useCallback(() => setSecret(null), []);

  return {
    acting,
    secret,
    clearSecret,
    act,
    issue,
    guard,
    stepUp: { open: stepUpOpen, onVerified, onCancel },
  };
}
