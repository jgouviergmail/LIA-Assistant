'use client';

/**
 * External access (Audio Direct) in the settings (spec 2026-12-15 § 5.1): read the view, make,
 * rotate and revoke the keys of the Live door.
 *
 * `GET /external-access/audio` is the account's (`useApplicationAccountQuery`). Every act goes
 * through the device-key machinery (`useDeviceKeyActs`): one at a time, followed by a re-read in
 * place, answering how it went and never rejecting. Making and rotating ask for a recent
 * re-authentication; a just-made secret lives in that hook's state alone, never in storage.
 */
import { useCallback } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useDeviceKeyActs } from '@/hooks/useDeviceKeyActs';
import type { ExternalAccessAct } from '@/types/external-access';
import type {
  ExternalAudioAccessView,
  IssuedExternalAudioAccessKey,
} from '@/types/external-audio-access';

const VIEW = '/external-access/audio';
const COMPONENT = 'ExternalAudioAccessSettings';

function keyPath(keyId: string, suffix = ''): string {
  return `${VIEW}/keys/${encodeURIComponent(keyId)}${suffix}`;
}

export interface ExternalAudioAccessState {
  view: ExternalAudioAccessView | undefined;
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
  createKey: (label: string) => Promise<ExternalAccessAct>;
  rotateKey: (keyId: string) => Promise<ExternalAccessAct>;
  revokeKey: (keyId: string) => Promise<ExternalAccessAct>;
  /** Reads the view again after a failed read. */
  retry: () => Promise<boolean>;
  /** The re-authentication dialog the step-up guard opens. */
  stepUp: { open: boolean; onVerified: () => void; onCancel: () => void };
}

export function useExternalAudioAccess(mounted = true): ExternalAudioAccessState {
  const query = useApplicationAccountQuery<ExternalAudioAccessView>(VIEW, COMPONENT, mounted);
  const { data: view, refetch } = query;
  const keys = useDeviceKeyActs(refetch);
  const { act, issue } = keys;
  const { mutate: post } = useApiMutation<unknown, IssuedExternalAudioAccessKey>({
    method: 'POST',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: remove } = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: COMPONENT,
    retainResponse: false,
  });

  const createKey = useCallback(
    (label: string) => act(() => issue(() => post(`${VIEW}/keys`, { label }))),
    [act, issue, post]
  );
  const rotateKey = useCallback(
    (keyId: string) => act(() => issue(() => post(keyPath(keyId, '/rotate')))),
    [act, issue, post]
  );
  const revokeKey = useCallback(
    (keyId: string) => act(() => remove(keyPath(keyId))),
    [act, remove]
  );

  return {
    view,
    loading: query.loading,
    refreshing: view !== undefined && query.refreshing,
    error: query.error,
    acting: keys.acting,
    secret: keys.secret,
    clearSecret: keys.clearSecret,
    createKey,
    rotateKey,
    revokeKey,
    retry: query.refetchVerified,
    stepUp: keys.stepUp,
  };
}
