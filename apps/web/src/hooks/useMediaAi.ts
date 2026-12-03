'use client';

/** The four native Media aids share durable gestures; reopening only reads their receipts. */
import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useBoundedPolling } from '@/hooks/useStreamRead';
import apiClient from '@/lib/api-client';
import { canonicalInput, searchScope } from '@/lib/media/ai-session';
import { MediaAiRequest, MediaAiRequestError, type RequestSnapshot } from '@/lib/media/ai-request';
import type { MediaSearchTab, MediaWorkRef } from '@/types/media';
import type { MediaAIMetadata, MediaAIReceipt, MediaOperation } from '@/types/media-ai';

export const MEDIA_AI_PATHS = {
  tonight: '/media/ai/tonight',
  search: '/media/ai/search',
  why: '/media/ai/why',
  translate: '/media/ai/translate',
} as const;
const EMPTY: RequestSnapshot<MediaOperation> = { receipt: null, busy: false, error: null };
const noSubscribe = () => () => undefined;
const nothing = () => undefined;
const registries: { [K in MediaOperation]: Map<string, MediaAiRequest<K>> } = {
  tonight: new Map(),
  search: new Map(),
  why: new Map(),
  translate: new Map(),
};
const MAX_CONTROLLERS = 64;

function requestFailure(
  snapshot: RequestSnapshot<MediaOperation>,
  exhausted: boolean
): Error | null {
  const { receipt, error } = snapshot;
  if (!receipt) return error;
  switch (receipt.state) {
    case 'unknown':
      return new MediaAiRequestError('unknown');
    case 'failed':
      return new MediaAiRequestError('failed', receipt.error_code);
    case 'succeeded':
      return receipt.result_available ? error : new MediaAiRequestError('lost');
    case 'admitted':
      return exhausted || snapshot.pollBudget === undefined
        ? new MediaAiRequestError('pending')
        : error;
  }
}

function useReceiptPolling<K extends MediaOperation>(
  controller: MediaAiRequest<K> | null | undefined,
  snapshot: RequestSnapshot<MediaOperation>,
  visible: boolean
) {
  const refresh = useCallback(async () => {
    await controller?.refresh();
  }, [controller]);
  const exhausted = useBoundedPolling({
    identity: snapshot.receipt?.request_id ?? '',
    enabled: Boolean(controller),
    visible,
    retained: controller?.polling,
    timing: {
      freshUntil: null,
      waiting: snapshot.receipt?.state === 'admitted' && !snapshot.error,
      maximum: snapshot.pollBudget,
      retry: 1,
    },
    busy: snapshot.busy,
    revalidate: refresh,
    invalidate: nothing,
  });
  const error = requestFailure(snapshot, exhausted);
  const pending = snapshot.receipt?.state === 'admitted';
  return { refresh, error, loading: snapshot.busy || (pending && !exhausted && !error) };
}

function controllerFor<K extends MediaOperation>(
  account: string,
  operation: K,
  body: object
): MediaAiRequest<K> | null {
  const key = canonicalInput([account, body]);
  const registry = registries[operation];
  const existing = registry.get(key);
  if (existing) return existing;
  if (registry.size >= MAX_CONTROLLERS) {
    const spare = [...registry].find(([, controller]) => controller.disposable);
    if (spare) registry.delete(spare[0]);
    else return null;
  }
  const controller = new MediaAiRequest(account, operation, body, {
    metadata: () => apiClient.get<MediaAIMetadata>('/media/ai/metadata'),
    read: id => apiClient.get<MediaAIReceipt<K>>(`/media/ai/requests/${id}`),
  });
  registry.set(key, controller);
  return controller;
}

interface ActiveRequest<K extends MediaOperation> {
  account: string;
  scope: string;
  controller: MediaAiRequest<K> | null;
}
function requestedController<K extends MediaOperation>(
  account: string | undefined,
  operation: K,
  active: ActiveRequest<K> | null,
  body: object | undefined,
  resume: object | undefined
): { controller: MediaAiRequest<K> | null; denied: boolean } {
  if (!account) return { controller: null, denied: false };
  let controller: MediaAiRequest<K> | null = null;
  if (body) controller = controllerFor(account, operation, body);
  else if (active?.account === account && active.scope === canonicalInput(resume))
    controller = active.controller;
  else if (resume) controller = controllerFor(account, operation, resume);
  return { controller, denied: Boolean((body || resume) && !controller) };
}

function useMediaRequest<K extends MediaOperation>(
  operation: K,
  body?: object,
  visible = true,
  resume?: object
) {
  const { user } = useAuth();
  const account = user?.id;
  const [active, setActive] = useState<ActiveRequest<K> | null>(null);
  const { controller, denied } = requestedController(account, operation, active, body, resume);
  const snapshot = useSyncExternalStore(
    controller?.subscribe ?? noSubscribe,
    controller?.snapshot ?? (() => EMPTY),
    () => EMPTY
  );
  const mutation = useApiMutation<Record<string, unknown>, MediaAIReceipt<K>>({
    method: 'POST',
    componentName: 'MediaAI',
    retainResponse: false,
  });
  useEffect(() => {
    if (controller) void controller.restore();
  }, [controller]);
  const progress = useReceiptPolling(controller, snapshot, visible);
  const mutate = async (_endpoint: string, input: object = {}) => {
    if (!account) return undefined;
    const chosen = controllerFor(account, operation, input);
    setActive({ account, scope: canonicalInput(resume), controller: chosen });
    if (!chosen) return undefined;
    if (operation === 'search') {
      registries[operation].set(canonicalInput([account, searchScope(input)]), chosen);
    }
    return chosen.run((request_id, timeout) =>
      mutation.mutate(MEDIA_AI_PATHS[operation], { ...chosen.body, request_id }, { timeout })
    );
  };
  return {
    mutate,
    data: controller?.result() ?? null,
    ...progress,
    error: progress.error ?? (denied ? new MediaAiRequestError('storage') : null),
    reset: nothing,
    receipt: snapshot.receipt,
  };
}

export function useTonightForMe() {
  return useMediaRequest('tonight', {});
}
export function useMediaSearch(tab: MediaSearchTab, country?: string, visible = true) {
  return useMediaRequest('search', undefined, visible, { tab, ...(country ? { country } : {}) });
}
export function useWhyWatch(work: MediaWorkRef) {
  return useMediaRequest('why', work);
}
export function useTranslateWork(work: MediaWorkRef) {
  return useMediaRequest('translate', work);
}
export type MediaSearchInput = { text: string; tab: MediaSearchTab; country?: string };
