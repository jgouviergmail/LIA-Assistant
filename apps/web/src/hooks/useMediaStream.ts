'use client';

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useStreamRead } from '@/hooks/useStreamRead';
import { generateUUID } from '@/lib/utils';
import {
  workKey,
  type StreamDetail,
  type StreamFilters,
  type StreamGenres,
  type StreamPagination,
  type StreamPlatforms,
  type StreamRead,
  type StreamRefresh,
  type StreamSearch,
  type WorkKind,
  type WorkRef,
  type StreamWork,
} from '@/types/media-stream';

/**
 * @param filters - What the reader selects.
 * @param page - Where in the selection the page starts, and the generation it was read in.
 * @param limit - How many works a page holds; left out, the server's own page.
 */
export function streamParams(filters: StreamFilters, page: StreamPagination, limit?: number) {
  return {
    country: filters.country,
    view: filters.view ?? undefined,
    kind: filters.kind ?? undefined,
    platform: filters.platform ?? undefined,
    genres: filters.genres.length ? [...new Set(filters.genres.map(workKey))].sort() : undefined,
    origin: filters.origin ?? undefined,
    generation: page.generation ?? undefined,
    origin_revision: page.origin_revision ?? undefined,
    offset: page.offset,
    limit,
  };
}

export function useMediaStream(
  filters: StreamFilters,
  page: StreamPagination,
  visible = true,
  limit?: number
) {
  const { i18n } = useTranslation();
  const scope = JSON.stringify([filters.country, i18n.language]);
  const [attempt, setAttempt] = useState<{
    id: symbol;
    scope: string;
    loading: boolean;
    data: StreamRefresh | null;
    error: Error | null;
  } | null>(null);
  const read = useStreamRead<StreamRead>('/media/stream', {
    componentName: 'MediaStream',
    params: streamParams(filters, page, limit),
    language: i18n.language,
    enabled: Boolean(filters.country),
    visible,
    timing: value => ({
      freshUntil: value.page?.fresh_until ?? null,
      waiting: value.status === 'preparing',
      maximum: value.poll_max_seconds,
      retry: value.retry_after_seconds,
    }),
  });
  const refresh = useApiMutation<
    { country: string; generation?: string; window?: string },
    StreamRefresh
  >({
    method: 'POST',
    componentName: 'MediaStreamRefresh',
    retainResponse: false,
  });
  const verify = async (origins = false) => {
    const id = Symbol();
    setAttempt({ id, scope, loading: true, data: null, error: null });
    read.beginGesture();
    const generation =
      read.data?.origin_generation ?? read.data?.page?.generation ?? page.generation;
    // A platform's catalogue page is read again as itself, never through the generation.
    const platformWindow = read.data?.platform_window;
    try {
      const data = await refresh.mutate('/media/stream/refresh', {
        country: filters.country,
        ...(platformWindow
          ? { window: platformWindow }
          : origins && generation
            ? { generation }
            : {}),
      });
      setAttempt(current =>
        current?.id === id ? { ...current, loading: false, data: data ?? null } : current
      );
      await read.refetch();
    } catch (error) {
      setAttempt(current =>
        current?.id === id
          ? {
              ...current,
              loading: false,
              error: error instanceof Error ? error : new Error('Refresh failed'),
            }
          : current
      );
      throw error;
    }
  };
  const current = attempt?.scope === scope ? attempt : null;
  return {
    ...read,
    verify,
    verifying: Boolean(current?.loading),
    refreshError: current?.error ?? null,
    refreshState: current?.data ?? null,
  };
}

export function useStreamWorkDetail(ref: WorkRef | null, country: string, visible = true) {
  const { i18n } = useTranslation();
  return useStreamRead<StreamDetail>(
    `/media/stream/works/${ref?.kind ?? 'movie'}/${ref?.tmdb_id ?? 0}`,
    {
      componentName: 'MediaStreamDetail',
      params: { country },
      language: i18n.language,
      enabled: ref !== null && Boolean(country),
      visible,
      timing: value => ({
        freshUntil: value.work.availability?.expires_at ?? null,
        waiting: false,
        retry: null,
      }),
    }
  );
}

export function useStreamGenres(enabled = true) {
  const { i18n } = useTranslation();
  return useApiQuery<StreamGenres>('/media/stream/genres', {
    componentName: 'MediaStreamGenres',
    enabled,
    deps: [i18n.language],
  });
}

export function useStreamPlatforms(country: string, enabled = true) {
  const { i18n } = useTranslation();
  return useApiQuery<StreamPlatforms>('/media/stream/platforms', {
    componentName: 'MediaStreamPlatforms',
    enabled: enabled && Boolean(country),
    params: { country },
    deps: [i18n.language],
  });
}

interface TitleGesture {
  request_id: string;
  q: string;
  country: string;
  kind: WorkKind | null;
  language: string;
}

/** A search result ages with its earliest observed offer, independently of polling. */
function offerDeadline(works: readonly StreamWork[] | undefined): string | null {
  const deadlines =
    works?.flatMap(work => (work.availability ? [Date.parse(work.availability.expires_at)] : [])) ??
    [];
  return deadlines.length ? new Date(Math.min(...deadlines)).toISOString() : null;
}

export function useStreamTitleSearch(
  visible = true,
  initial?: { text: string; country: string; kind: WorkKind | null; request_id?: string }
) {
  const { i18n } = useTranslation();
  const [gesture, setGesture] = useState<TitleGesture | null>(() =>
    initial
      ? {
          request_id: initial.request_id ?? generateUUID(),
          q: initial.text,
          country: initial.country,
          kind: initial.kind,
          language: i18n.language,
        }
      : null
  );
  const read = useStreamRead<StreamSearch>('/media/stream/search', {
    componentName: 'MediaStreamSearch',
    language: i18n.language,
    visible,
    enabled: gesture !== null && gesture.language === i18n.language,
    params: gesture
      ? {
          request_id: gesture.request_id,
          q: gesture.q,
          country: gesture.country,
          kind: gesture.kind ?? undefined,
        }
      : undefined,
    timing: value => ({
      freshUntil: offerDeadline(value.result?.works),
      waiting: value.state?.status === 'queued' || value.state?.status === 'running',
      maximum: value.poll_max_seconds,
      retry: value.retry_after_seconds,
    }),
  });
  const search = (text: string, country: string, kind: WorkKind | null, requestId?: string) => {
    if (!text.trim()) return;
    setGesture({
      request_id: requestId ?? generateUUID(),
      q: text.trim(),
      country,
      kind,
      language: i18n.language,
    });
  };
  return {
    ...read,
    search,
    clear: () => setGesture(null),
    requested: gesture !== null && gesture.language === i18n.language,
  };
}
