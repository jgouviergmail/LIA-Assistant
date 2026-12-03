'use client';

import { useRef, useState } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import { useNewsPolling } from '@/hooks/useNewsPolling';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import { API_TIMEOUT_LONG } from '@/lib/constants';
import { newsCommand } from '@/lib/news/commands';
import type { Language } from '@/i18n/settings';
import type {
  NewsAssistCommand,
  NewsAssistHistory,
  NewsAssistView,
  NewsContentRef,
  NewsFeedAssist,
} from '@/types/news';

export type NewsAssistIntent = Omit<NewsAssistCommand, 'command_id'>;

/** Hash private questions before storing retry identity; only the request body carries their words. */
export function useNewsAssist(lng: Language) {
  const { user } = useAuth();
  const { lifetime, isCurrent } = useApplicationAccountLifetime(user?.id);
  const mutation = useNewsMutation<NewsAssistCommand, NewsAssistView>('POST', false);
  const inFlight = useRef(false);
  const [hashing, setHashing] = useState(false);
  const [storageFailed, setStorageFailed] = useState(false);
  const issue = async (intent: NewsAssistIntent) => {
    if (!lifetime.ownerId || !isCurrent() || inFlight.current) return undefined;
    inFlight.current = true;
    setHashing(true);
    setStorageFailed(false);
    try {
      const digest = await crypto.subtle.digest(
        'SHA-256',
        new TextEncoder().encode(JSON.stringify({ lng, ...intent }))
      );
      if (!isCurrent()) return undefined;
      const identity = Array.from(new Uint8Array(digest), byte =>
        byte.toString(16).padStart(2, '0')
      ).join('');
      const command_id = newsCommand(lifetime.ownerId, identity);
      setHashing(false);
      // A fact-check's verdicts are asked once its research ran, inside this very request:
      // several searches and pages, which the usual wait would cut short.
      const result = await mutation.run(
        '/news/assists',
        { ...intent, command_id },
        intent.action === 'fact_check' ? { timeout: API_TIMEOUT_LONG } : undefined
      );
      return isCurrent() ? result?.value : undefined;
    } catch {
      if (isCurrent()) setStorageFailed(true);
      return undefined;
    } finally {
      inFlight.current = false;
      if (isCurrent()) setHashing(false);
    }
  };
  return { issue, loading: hashing || mutation.loading, error: mutation.error, storageFailed };
}

/** What was asked, kept beside its act so that it can be asked again in the same words. */
export interface NewsAskedAct {
  id: string;
  intent: NewsAssistIntent;
}

/**
 * One act asked from a screen, and the one shown: asking, showing an earlier act again
 * (reading it costs nothing), and asking anew after an act that ended without an answer —
 * as the same act when its cost is settled, as an acknowledged second one when its outcome
 * is unknown.
 */
export function useNewsAssistAct(lng: Language) {
  const writer = useNewsAssist(lng);
  const [asked, setAsked] = useState<NewsAskedAct | null>(null);
  const ask = async (intent: NewsAssistIntent) => {
    const result = await writer.issue(intent);
    if (result) setAsked({ id: result.job.job_id, intent });
    return result;
  };
  const again = async (acknowledgeExtraCost: boolean) => {
    if (!asked) return undefined;
    const { retry_job_id: _retried, replacement: _replaced, ...words } = asked.intent;
    return ask({
      ...words,
      ...(acknowledgeExtraCost
        ? { replacement: { job_id: asked.id, acknowledge_extra_cost: true as const } }
        : { retry_job_id: asked.id }),
    });
  };
  return {
    asked,
    ask,
    again,
    /** Show an act already asked (its history): a reading, never a new act. */
    show: setAsked,
    clear: () => setAsked(null),
    loading: writer.loading,
    error: writer.error,
    storageFailed: writer.storageFailed,
  };
}

export type NewsAssistAct = ReturnType<typeof useNewsAssistAct>;

export function useNewsAssistHistory(refs: NewsContentRef[], lng: Language, enabled: boolean) {
  return useApplicationAccountQuery<NewsAssistHistory>(
    '/news/assists/history',
    'NewsAssistHistory',
    enabled,
    undefined,
    {
      read: { method: 'POST', body: { refs } },
      deps: [lng],
    }
  );
}

export function useNewsAssistResult(id: string, lng: Language, enabled: boolean) {
  const query = useApplicationAccountQuery<NewsAssistView>(
    `/news/assists/${encodeURIComponent(id)}`,
    'NewsAssistResult',
    enabled,
    undefined,
    { deps: [lng] }
  );
  const state = query.data?.job.state;
  const observation = useNewsPolling(
    `${query.ownerId}:${id}:${lng}`,
    enabled && (state === 'queued' || state === 'running'),
    query.data,
    query.error,
    query.refetch
  );
  return { ...query, ...observation };
}

export function useNewsFeedAssists(lng: Language, enabled: boolean) {
  const query = useApplicationAccountQuery<NewsFeedAssist[]>(
    '/news/assists/feed',
    'NewsFeedAssists',
    enabled,
    undefined,
    { deps: [lng] }
  );
  useApplicationResourceSync(enabled ? query.ownerId : undefined, 'news', query.refetch);
  const active =
    query.data?.some(item => ['queued', 'running'].includes(item.current.job.state)) ?? false;
  const observation = useNewsPolling(
    `${query.ownerId}:${lng}`,
    enabled && active,
    query.data,
    query.error,
    query.refetch
  );
  return { ...query, ...observation };
}
