import { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import apiClient, { ApiError, RequestConfig } from '@/lib/api-client';
import type { QueryParamValue } from '@/lib/api-client';
import { logger } from '@/lib/logger';
import { AnswerRefused, readAnswer } from '@/lib/server-answer';
import type { z } from '@/lib/zod';

/** A value naming a request, compared by its JSON form. */
export type RequestIdentityPart = string | number | boolean | null | undefined;

/** Cancellation/supersession is not a failed read; callers must preserve that distinction. */
export type QueryReadOutcome = 'accepted' | 'cancelled' | 'skipped' | 'failed';

export interface UseApiQueryOptions<T> {
  /** Component name for logging */
  componentName: string;
  /** Initial data value */
  initialData?: T;
  /** Whether the request is read at all (default: true): disabled, nothing reads it. */
  enabled?: boolean;
  /** Keep manual reads available without an automatic effect read. */
  autoFetch?: boolean;
  /** Request parameters */
  params?: Record<string, QueryParamValue>;
  /** Passive search whose private inputs must travel in a body. Never use for an act. */
  read?: { method: 'POST'; body: object };
  /**
   * What the page accepts as an answer. The answer is read through it where it
   * arrives: `data` is what the schema shaped, and an answer it refuses is a
   * failed read (`error` is an `AnswerRefused`, the answer on screen stays)
   * that the server is told of, since it only saw a successful request.
   * Its identity names nothing: a new object on each render reads nothing again.
   */
  decode?: z.ZodType<T>;
  /** Additional request config */
  config?: RequestConfig;
  /** Callback on success */
  onSuccess?: (data: T) => void;
  /** Callback on error */
  onError?: (error: Error) => void;
  /**
   * Values that make a NEW request (an account, an id): the answer on hand no
   * longer answers it, so its read is a first load (`loading`).
   */
  deps?: readonly RequestIdentityPart[];
  /**
   * Values whose change re-reads the SAME request in place (a revision, a
   * stamp): the answer on screen stays while the read runs (`refreshing`).
   * Never something naming another resource — that belongs in the endpoint,
   * the params or `deps`.
   */
  refreshOn?: readonly RequestIdentityPart[];
}

export interface UseApiQueryResult<T> {
  /** The fetched data */
  data: T | undefined;
  /**
   * The current request has nothing to show yet — no answer, no stated failure
   * — and its read is on its way (from the very render that changed the
   * request): a first load, or the read of a new endpoint, new params or new
   * `deps`. A re-read of a request that has something to show is `refreshing`,
   * never `loading`.
   */
  loading: boolean;
  /**
   * A re-read is on its way while the current request's answer — or its stated
   * failure — stays on screen: a refresh, a poll, a retry.
   */
  refreshing: boolean;
  /**
   * The current request's last failure, kept until one of its reads lands or
   * fails again; never another request's.
   */
  error: Error | null;
  /** Function to manually refetch */
  refetch: () => Promise<void>;
  /** Whether an authenticated reread applied a current response. */
  refetchVerified: () => Promise<boolean>;
  /** Explicit outcome for a consumer that reports failures rather than checking publication. */
  refetchOutcome: () => Promise<QueryReadOutcome>;
  /** Accept a successful external server response, superseding reads and errors. */
  acceptData: (data: T | undefined) => boolean;
  /** Apply a server-confirmed partial update, superseding older reads and errors. */
  acceptUpdate: (update: (current: T | undefined) => T | undefined) => boolean;
  /** Function to update data directly */
  setData: React.Dispatch<React.SetStateAction<T | undefined>>;
}

/** The answer as the caller's schema shapes it; untouched when no schema was given. */
function readThrough<T>(
  schema: z.ZodType<T> | undefined,
  received: T,
  endpoint: string,
  posted: boolean
): T {
  if (!schema) return received;
  return readAnswer(schema, received, { method: posted ? 'POST' : 'GET', endpoint });
}

/** Normalize and report a current request's failure at the API boundary. */
function reportQueryFailure(
  error: Error,
  component: string,
  params: Record<string, QueryParamValue> | undefined
): Error {
  // A refused answer keeps its type like an API error: the caller can tell a
  // request that failed from one that succeeded and could not be read.
  const failure =
    error instanceof ApiError || error instanceof AnswerRefused
      ? error
      : new Error(error.message || 'Failed to fetch data');
  logger.error('api_query_failed', undefined, {
    component,
    parameter_count: Object.keys(params ?? {}).length,
    status: error instanceof ApiError ? error.status : undefined,
    refused: error instanceof AnswerRefused ? error.code : undefined,
  });
  return failure;
}

/** What the reads of the current request left: the door's three flags are derived from it. */
interface ReadsLeft {
  enabled: boolean;
  autoFetch: boolean;
  /** A read is on its way. */
  reading: boolean;
  requestKey: string;
  /** The request the data on hand answers. */
  answered: string | null;
  /** The request whose read last left. */
  sent: string | null;
  failure: { request: string; error: Error } | null;
}

/**
 * What the current request shows: its answer, or its stated failure — and whether a read of it
 * loads (nothing to show yet) or refreshes (something stays on screen).
 */
function presented(
  left: ReadsLeft
): Pick<UseApiQueryResult<unknown>, 'loading' | 'refreshing' | 'error'> {
  const error = left.failure?.request === left.requestKey ? left.failure.error : null;
  const shown = left.answered === left.requestKey || error !== null;
  // Its read is on its way, or about to leave: on the render where the request changes, its
  // effect has not started the read yet, while `data` still holds another request's answer.
  // A read that left and was canceled loads nothing.
  const aboutToLeave = left.autoFetch && left.sent !== left.requestKey;
  return {
    loading: left.enabled && !shown && (left.reading || aboutToLeave),
    refreshing: left.enabled && left.reading && shown,
    error,
  };
}

/**
 * A `refreshOn` value that changed re-reads the same request in place. A read effect the same
 * commit installed — a new request, a query just enabled — reads it itself: no second read.
 *
 * @param refreshOn - What re-reads the request when it changes.
 * @param readEffect - The read effect installed by the latest commit.
 * @param autoFetch - Whether an installed read effect reads at once.
 * @param reread - Reads the current request again.
 */
function useRefreshOn(
  refreshOn: readonly RequestIdentityPart[] | undefined,
  readEffect: { readonly current: object | null },
  autoFetch: boolean,
  reread: () => Promise<boolean>
): void {
  const refreshKey = JSON.stringify(refreshOn ?? []);
  const refreshed = useRef<{ refreshKey: string; effect: object | null }>({
    refreshKey,
    effect: null,
  });
  useEffect(() => {
    const last = refreshed.current;
    refreshed.current = { refreshKey, effect: readEffect.current };
    if (last.refreshKey === refreshKey) return;
    if (autoFetch && last.effect !== readEffect.current) return;
    void reread();
  }, [refreshKey, readEffect, autoFetch, reread]);
}

/**
 * Generic hook for fetching data from an API endpoint with loading and error states.
 *
 * Features:
 * - Automatic fetch on mount
 * - A first load (`loading`) told apart from a re-read of an answer already on
 *   screen (`refreshing`): a screen gating its content on `loading` never swaps
 *   that answer for a placeholder (owner rules 2026-10-21 and 2026-11-26)
 * - A refetch whose identity changes only with the request
 * - Callbacks (onSuccess, onError) don't trigger refetches
 * - params and config are deep-compared to prevent infinite loops
 *
 * @template T - The type of data returned by the API
 * @param endpoint - The API endpoint to fetch from
 * @param options - Configuration options
 * @returns Object containing data, loading state, error, and refetch function
 *
 * @example
 * ```tsx
 * const { data, loading, error, refetch } = useApiQuery<User[]>('/users', {
 *   componentName: 'UserList',
 *   initialData: [],
 * });
 * ```
 */
export function useApiQuery<T = unknown>(
  endpoint: string,
  options: UseApiQueryOptions<T>
): UseApiQueryResult<T> {
  // Defensive check for runtime issues (incorrect usage, bad builds)
  if (!options) {
    throw new Error(
      `useApiQuery: options is required. Got endpoint="${endpoint}". ` +
        'Make sure to call useApiQuery(endpoint, options) with two arguments.'
    );
  }

  const {
    componentName,
    initialData,
    enabled = true,
    autoFetch = true,
    params,
    read,
    decode,
    config,
    onSuccess,
    onError,
    deps = [],
    refreshOn,
  } = options;

  const [data, setData] = useState<T | undefined>(initialData);
  const [reading, setReading] = useState<boolean>(enabled && autoFetch);
  // The request the data on hand answers, by its identity key: written when a
  // read of it lands or the server's answer to it is accepted, never by a local
  // setData (which claims no answer).
  const [answered, setAnswered] = useState<string | null>(null);
  // A failure belongs to its request and stays said until a read of it lands
  // (cleared) or fails again (replaced): never cleared when a read STARTS, or a
  // retry or a poll would unmount the alert holding the focused retry.
  const [failure, setFailure] = useState<{ request: string; error: Error } | null>(null);
  // The request whose read last left: until then an automatic read is about to
  // leave; once it has, only a read on its way loads (a canceled one does not).
  const [sent, setSent] = useState<string | null>(null);
  const activeRequest = useRef<AbortController | null>(null);

  // Use refs for callbacks - synced after every commit (render-phase ref
  // writes are forbidden). The refs are only read on the async fetch path,
  // which always resolves post-commit, so they are current without
  // triggering refetches.
  const onSuccessRef = useRef(onSuccess);
  const onErrorRef = useRef(onError);
  const decodeRef = useRef(decode);
  useEffect(() => {
    onSuccessRef.current = onSuccess;
    onErrorRef.current = onError;
    decodeRef.current = decode;
  });

  // Memoize params and config by their JSON representation to prevent
  // infinite loops when callers pass inline objects
  const paramsKey = JSON.stringify(params);
  const configKey = JSON.stringify(config);
  const readKey = JSON.stringify(read);
  const callerSignal = config?.signal;
  // eslint-disable-next-line react-hooks/exhaustive-deps -- paramsKey is the JSON identity of params
  const stableParams = useMemo(() => params, [paramsKey]);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- signal has identity; the other options have JSON identity
  const stableConfig = useMemo(() => config, [configKey, callerSignal]);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- readKey is the whole passive request identity
  const stableRead = useMemo(() => read, [readKey]);
  // What the current request reads — never how it is cancelled (a signal) nor
  // when it is re-read (`refreshOn`).
  const requestKey = JSON.stringify([
    endpoint,
    paramsKey ?? null,
    configKey ?? null,
    readKey ?? null,
    deps,
  ]);

  const fetchData = useCallback(
    async (lifetime: AbortSignal): Promise<QueryReadOutcome> => {
      if (!enabled || lifetime.aborted) return 'skipped';

      activeRequest.current?.abort();
      const request = new AbortController();
      activeRequest.current = request;
      const signals = [request.signal, lifetime];
      if (stableConfig?.signal) signals.push(stableConfig.signal);
      const signal = AbortSignal.any(signals);

      setReading(true);
      setSent(requestKey);

      try {
        const requestConfig = {
          params: stableParams,
          ...stableConfig,
          signal,
        };
        const received = stableRead
          ? await apiClient.post<T>(endpoint, stableRead.body, requestConfig)
          : await apiClient.get<T>(endpoint, requestConfig);

        if (signal.aborted) return 'cancelled';
        // Read where it arrives, once: a refused answer joins the failures below.
        const response = readThrough(decodeRef.current, received, endpoint, !!stableRead);
        setData(response);
        setAnswered(requestKey);
        setFailure(null);
        onSuccessRef.current?.(response);
        return 'accepted';
      } catch (err) {
        const error = err as Error;

        // Don't set error for aborted requests
        if (signal.aborted || error.name === 'AbortError') {
          return 'cancelled';
        }

        const errorObj = reportQueryFailure(error, componentName, stableParams);
        setFailure({ request: requestKey, error: errorObj });
        onErrorRef.current?.(errorObj);
        return 'failed';
      } finally {
        // An old request's completion must not hide a newer request's spinner.
        if (activeRequest.current === request) {
          activeRequest.current = null;
          setReading(false);
        }
      }
    },
    [endpoint, componentName, enabled, stableParams, stableConfig, stableRead, requestKey]
  );

  const activeEffect = useRef<{
    controller: AbortController;
    read: typeof fetchData;
  } | null>(null);

  // Fetch on mount and when dependencies change
  useEffect(() => {
    const abortController = new AbortController();
    activeEffect.current = { controller: abortController, read: fetchData };
    // Finish synchronous effect setup/cleanup before doing external IO. The
    // Strict Mode probe (or an immediate unmount) then cancels an unsent read,
    // rather than aborting a request the server may already be handling.
    queueMicrotask(() => {
      if (autoFetch) void fetchData(abortController.signal);
      else if (!abortController.signal.aborted && !activeRequest.current) setReading(false);
    });

    return () => {
      abortController.abort();
      activeRequest.current?.abort();
      activeRequest.current = null;
      activeEffect.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- deps spread is intentional for dynamic dependencies
  }, [fetchData, autoFetch, ...deps]);

  // A mutation may retain this callback across a navigation or an unmount.
  // It must not restart the old query or cancel the new screen's read.
  const refetchOutcome = useCallback((): Promise<QueryReadOutcome> => {
    const effect = activeEffect.current;
    return effect?.read === fetchData
      ? fetchData(effect.controller.signal)
      : Promise.resolve('skipped');
  }, [fetchData]);
  const refetchVerified = useCallback(
    async () => (await refetchOutcome()) === 'accepted',
    [refetchOutcome]
  );
  const refetch = useCallback(async () => {
    await refetchVerified();
  }, [refetchVerified]);

  useRefreshOn(refreshOn, activeEffect, autoFetch, refetchVerified);

  // External server success (for example a POST returning the full resource)
  // owns the same lifecycle as a GET. Local setData deliberately keeps its
  // existing semantics: it does not claim recovery or cancel a pending read.
  const acceptUpdate = useCallback(
    (update: (current: T | undefined) => T | undefined): boolean => {
      const effect = activeEffect.current;
      if (!enabled || effect?.read !== fetchData || effect.controller.signal.aborted) return false;
      activeRequest.current?.abort();
      activeRequest.current = null;
      setData(update);
      setAnswered(requestKey);
      setFailure(null);
      setReading(false);
      return true;
    },
    [enabled, fetchData, requestKey]
  );
  const acceptData = useCallback(
    (response: T | undefined): boolean => {
      if (!acceptUpdate(() => response)) return false;
      if (response !== undefined) onSuccessRef.current?.(response);
      return true;
    },
    [acceptUpdate]
  );
  return {
    data,
    ...presented({ enabled, autoFetch, reading, requestKey, answered, sent, failure }),
    refetch,
    refetchVerified,
    refetchOutcome,
    acceptData,
    acceptUpdate,
    setData,
  };
}
