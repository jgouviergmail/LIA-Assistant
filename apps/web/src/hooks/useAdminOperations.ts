'use client';

/**
 * useAdminOperations — the Operations screen's readings and acts (ADR-408).
 *
 * Four readings, each of ONE request: what is declared and set (no host is
 * asked), one host's own account of itself, a page of the runs' journal, one
 * run opened. A deployment where operations are switched off has no such
 * routes: its 404 is said as « off », never as a failed read.
 *
 * Five acts. None is optimistic — the server decides, a host answers — and none
 * throws at the screen: each hands back a result it can word. An act on a host
 * is waited for as long as the API says it may take (`host_act_wait_seconds`),
 * so a self-test still under way is never cut into a failure by the page; one
 * that brought no answer of the host's says whether anything came back at all.
 */

import { useCallback, useMemo } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery, type UseApiQueryResult } from '@/hooks/useApiQuery';
import { ApiError } from '@/lib/api-client';
import { getApiErrorStatus } from '@/lib/api-error';
import {
  OPERATIONS_PATH,
  hostActTimeoutMs,
  hostPath,
  runPath,
  type CliUpdateResult,
  type CredentialKind,
  type CredentialState,
  type HostStatus,
  type OperationsOverview,
  type RunClose,
  type RunDetail,
  type RunPage,
  type SelfTestResult,
} from '@/lib/operations';

const COMPONENT = 'useAdminOperations';

export interface UseOperationsOverviewReturn {
  overview: OperationsOverview | undefined;
  /** Operations are switched off on this deployment: its routes do not exist. */
  off: boolean;
  /** The read failed for another reason — what is on screen, if anything, stays. */
  failed: boolean;
  /** True only while the first read has nothing to show. */
  loading: boolean;
  refreshing: boolean;
  refetch: () => Promise<void>;
}

export function useOperationsOverview(): UseOperationsOverviewReturn {
  const query = useApiQuery<OperationsOverview>(OPERATIONS_PATH, { componentName: COMPONENT });
  const off = query.error instanceof ApiError && query.error.status === 404;
  return {
    overview: query.data,
    off,
    failed: query.error !== null && !off,
    loading: query.loading,
    refreshing: query.refreshing,
    refetch: query.refetch,
  };
}

export function useOperationsHost(name: string): UseApiQueryResult<HostStatus> {
  return useApiQuery<HostStatus>(hostPath(name), { componentName: COMPONENT });
}

export interface RunsRequest {
  page: number;
  pageSize: number;
  openOnly: boolean;
  /** Bumped when an act may have added or closed a run: the page is read again in place. */
  revision: number;
}

export function useOperationsRuns({
  page,
  pageSize,
  openOnly,
  revision,
}: RunsRequest): UseApiQueryResult<RunPage> {
  const params = useMemo(
    () => ({ page, page_size: pageSize, open_only: openOnly }),
    [page, pageSize, openOnly]
  );
  return useApiQuery<RunPage>(`${OPERATIONS_PATH}/runs`, {
    componentName: COMPONENT,
    params,
    refreshOn: [revision],
  });
}

/** One run's words, read once it is opened (`null`: nothing is read). */
export function useOperationsRun(id: string | null): UseApiQueryResult<RunDetail> {
  return useApiQuery<RunDetail>(runPath(id ?? ''), {
    componentName: COMPONENT,
    enabled: id !== null,
  });
}

/** What setting the credential answered. */
export type SetCredentialResult = 'saved' | 'refused' | 'failed';

/**
 * An act on a host that brought back no answer of the host's, as it may be said —
 * never guessed (measured 2026-12-08: a refusal of the server's own was said
 * « check your connection »):
 * - `no_answer`: nothing readable came back (the network, or the page's own wait
 *   ran out), so whether the act left is not known;
 * - `error`: the server answered with an error of its own.
 */
export interface HostActMiss {
  miss: 'no_answer' | 'error';
}

/** What an act whose request failed came to: an answer with a status is the server's. */
function missOf(error: unknown): HostActMiss {
  return { miss: getApiErrorStatus(error) === undefined ? 'no_answer' : 'error' };
}

const NO_ANSWER: HostActMiss = { miss: 'no_answer' };

export interface UseOperationsActsReturn {
  setCredential: (kind: CredentialKind, value: string) => Promise<SetCredentialResult>;
  clearCredential: () => Promise<boolean>;
  runSelfTest: (name: string, apiWaitSeconds: number) => Promise<SelfTestResult | HostActMiss>;
  updateCli: (
    name: string,
    version: string | null,
    apiWaitSeconds: number
  ) => Promise<CliUpdateResult | HostActMiss>;
  closeRun: (id: string) => Promise<RunClose | null>;
}

export function useOperationsActs(): UseOperationsActsReturn {
  const { mutate: put } = useApiMutation<{ kind: CredentialKind; value: string }, CredentialState>({
    method: 'PUT',
    componentName: COMPONENT,
    // The answer holds no secret; nothing of this exchange is kept in state anyway.
    retainResponse: false,
  });
  const { mutate: remove } = useApiMutation<undefined, CredentialState>({
    method: 'DELETE',
    componentName: COMPONENT,
  });
  const { mutate: postSelfTest } = useApiMutation<undefined, SelfTestResult>({
    method: 'POST',
    componentName: COMPONENT,
  });
  const { mutate: postUpdate } = useApiMutation<{ version: string | null }, CliUpdateResult>({
    method: 'POST',
    componentName: COMPONENT,
  });
  const { mutate: postClose } = useApiMutation<undefined, RunClose>({
    method: 'POST',
    componentName: COMPONENT,
  });

  const setCredential = useCallback(
    async (kind: CredentialKind, value: string): Promise<SetCredentialResult> => {
      try {
        await put(`${OPERATIONS_PATH}/credential`, { kind, value: value.trim() });
      } catch (error) {
        return error instanceof ApiError && error.status === 422 ? 'refused' : 'failed';
      }
      return 'saved';
    },
    [put]
  );

  const clearCredential = useCallback(async (): Promise<boolean> => {
    try {
      await remove(`${OPERATIONS_PATH}/credential`);
    } catch {
      return false;
    }
    return true;
  }, [remove]);

  const runSelfTest = useCallback(
    async (name: string, apiWaitSeconds: number): Promise<SelfTestResult | HostActMiss> => {
      try {
        const answer = await postSelfTest(`${hostPath(name)}/selftest`, undefined, {
          timeout: hostActTimeoutMs(apiWaitSeconds),
        });
        return answer ?? NO_ANSWER;
      } catch (error) {
        return missOf(error);
      }
    },
    [postSelfTest]
  );

  const updateCli = useCallback(
    async (
      name: string,
      version: string | null,
      apiWaitSeconds: number
    ): Promise<CliUpdateResult | HostActMiss> => {
      try {
        const answer = await postUpdate(
          `${hostPath(name)}/cli-update`,
          { version },
          { timeout: hostActTimeoutMs(apiWaitSeconds) }
        );
        return answer ?? NO_ANSWER;
      } catch (error) {
        return missOf(error);
      }
    },
    [postUpdate]
  );

  const closeRun = useCallback(
    async (id: string): Promise<RunClose | null> => {
      try {
        const answer = await postClose(`${runPath(id)}/close`);
        return answer ?? null;
      } catch {
        return null;
      }
    },
    [postClose]
  );

  return { setCredential, clearCredential, runSelfTest, updateCli, closeRun };
}
