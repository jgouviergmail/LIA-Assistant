'use client';

/**
 * External access in the settings (spec 2026-11-29, Part 1): read the view, turn the person's
 * switch, create, rotate, change and revoke keys.
 *
 * `GET /external-access` is the account's (`useApplicationAccountQuery`). Every act is
 * followed by a re-read in place: what is shown stays until the answer lands. An act answers
 * how it went and never rejects; a second act while one is on its way changes nothing.
 * Creating, rotating and changing a key's level ask for a recent re-authentication
 * (`useStepUpGuard`); a just-made secret lives in this hook's state alone, never in storage.
 */
import { useCallback, useRef, useState } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useStepUpGuard } from '@/hooks/useStepUpGuard';
import type {
  ExternalAccessAct,
  ExternalAccessKey,
  ExternalAccessKeyCreate,
  ExternalAccessLevel,
  ExternalAccessView,
  IssuedExternalAccessKey,
} from '@/types/external-access';

const VIEW = '/external-access';
const COMPONENT = 'ExternalAccessSettings';
const DONE: ExternalAccessAct = { done: true };

function keyPath(keyId: string, suffix = ''): string {
  return `${VIEW}/keys/${encodeURIComponent(keyId)}${suffix}`;
}

export interface ExternalAccessState {
  view: ExternalAccessView | undefined;
  /** A first read with nothing to show is on its way. */
  loading: boolean;
  /** A re-read of what is shown is on its way: what is shown stays. */
  refreshing: boolean;
  error: Error | null;
  /** An act is on its way. */
  acting: boolean;
  /** The secret of the key just made or rotated, until the person closes it. */
  secret: string | null;
  clearSecret: () => void;
  setEnabled: (enabled: boolean) => Promise<ExternalAccessAct>;
  createKey: (input: ExternalAccessKeyCreate) => Promise<ExternalAccessAct>;
  rotateKey: (keyId: string) => Promise<ExternalAccessAct>;
  changeLevel: (keyId: string, level: ExternalAccessLevel) => Promise<ExternalAccessAct>;
  setConcise: (keyId: string, concise: boolean) => Promise<ExternalAccessAct>;
  revokeKey: (keyId: string) => Promise<ExternalAccessAct>;
  /** Reads the view again after a failed read. */
  retry: () => Promise<boolean>;
  /** The re-authentication dialog the step-up guard opens. */
  stepUp: { open: boolean; onVerified: () => void; onCancel: () => void };
}

export function useExternalAccess(mounted = true): ExternalAccessState {
  const [acting, setActing] = useState(false);
  // What a second click reads: state would still say « free » until the next render.
  const actingNow = useRef(false);
  const [secret, setSecret] = useState<string | null>(null);
  const query = useApplicationAccountQuery<ExternalAccessView>(VIEW, COMPONENT, mounted);
  const { data: view, refetch } = query;
  const { guard, stepUpOpen, onVerified, onCancel } = useStepUpGuard();
  const { mutate: post } = useApiMutation<unknown, IssuedExternalAccessKey>({
    method: 'POST',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: patch } = useApiMutation<unknown, ExternalAccessKey | ExternalAccessView>({
    method: 'PATCH',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: remove } = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: COMPONENT,
    retainResponse: false,
  });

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
    async (send: () => Promise<IssuedExternalAccessKey | undefined>) => {
      const issued = await guard(send);
      if (issued?.secret) setSecret(issued.secret);
    },
    [guard]
  );

  const setEnabled = useCallback(
    (enabled: boolean) => act(() => patch(`${VIEW}/preferences`, { enabled })),
    [act, patch]
  );
  const createKey = useCallback(
    (input: ExternalAccessKeyCreate) => act(() => issue(() => post(`${VIEW}/keys`, input))),
    [act, issue, post]
  );
  const rotateKey = useCallback(
    (keyId: string) => act(() => issue(() => post(keyPath(keyId, '/rotate')))),
    [act, issue, post]
  );
  const changeLevel = useCallback(
    (keyId: string, level: ExternalAccessLevel) =>
      act(() => guard(() => patch(keyPath(keyId, '/level'), { level }))),
    [act, guard, patch]
  );
  const setConcise = useCallback(
    (keyId: string, concise: boolean) =>
      act(() => patch(keyPath(keyId), { concise_answers: concise })),
    [act, patch]
  );
  const revokeKey = useCallback(
    (keyId: string) => act(() => remove(keyPath(keyId))),
    [act, remove]
  );
  const clearSecret = useCallback(() => setSecret(null), []);

  return {
    view,
    loading: query.loading,
    refreshing: view !== undefined && query.refreshing,
    error: query.error,
    acting,
    secret,
    clearSecret,
    setEnabled,
    createKey,
    rotateKey,
    changeLevel,
    setConcise,
    revokeKey,
    retry: query.refetchVerified,
    stepUp: { open: stepUpOpen, onVerified, onCancel },
  };
}
