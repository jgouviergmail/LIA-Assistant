'use client';

/**
 * useHabits — the learned-habits control surface (ADR-214).
 *
 * Everything the rhythm/recurrence detectors learned, user-controllable end
 * to end: consult (profile + rows), pause/resume, block (never relearn),
 * delete one, forget everything, and the learning master toggle. The router
 * is mounted only when HABITS_ENABLED — a 404 marks the surface
 * `unavailable` (the section renders nothing; belt-and-braces beside the
 * /config flag gate, same doctrine as useOpenLoops).
 */

import { useCallback } from 'react';
import { z } from '@/lib/zod';

import { ApiError } from '@/lib/api-client';
import { tryReadAnswer } from '@/lib/server-answer';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import type { Habit, HabitStatus, HabitWindow, HabitsOverview } from '@/types/habits';

// The wire contract lives with the other API types, where a fixture can name it without the
// hook; its readers keep importing it from here.
export type {
  Habit,
  HabitCandidate,
  HabitKind,
  HabitStatus,
  HabitVerdict,
  HabitWindow,
  HabitsOverview,
  HabitsProfile,
  HabitsProfileClass,
  HabitsStreak,
} from '@/types/habits';

const releaseHabitOverride = () => {};

const habitForgetResponse = z.object({
  deleted_habits: z.number().int().nonnegative(),
  profile_deleted: z.boolean(),
  advisory_cleanup_confirmed: z.boolean().default(false),
});
export type HabitForgetOutcome = 'complete' | 'partial' | 'failed';

function forgettingOutcome(response: unknown, current: boolean): HabitForgetOutcome {
  if (!current) return 'failed';
  const read = tryReadAnswer(habitForgetResponse, response, {
    method: 'DELETE',
    endpoint: '/habits',
  });
  if (!read?.profile_deleted) return 'failed';
  return read.advisory_cleanup_confirmed ? 'complete' : 'partial';
}

/** The analyzer's closed `immediate_intent` vocabulary (backend
 * `IMMEDIATE_INTENTS`) — the request descriptor a recurring habit may carry
 * (`payload.usual_intent`, ADR-214 c). The only values the panel translates:
 * a payload carrying anything else (a model's stray spelling) falls back to
 * the plain wording, because a raw token is not a label. Pinned to the
 * `settings.habits.intent.*` locale keys by `useHabits.test.ts`. */
export const HABIT_INTENTS = [
  'search',
  'detail',
  'create',
  'update',
  'delete',
  'send',
  'chat',
  'list',
] as const;
export type HabitIntent = (typeof HABIT_INTENTS)[number];

/** Narrow an arbitrary payload value to a translatable intent, or null. */
export function habitIntentOf(value: unknown): HabitIntent | null {
  return typeof value === 'string' && (HABIT_INTENTS as readonly string[]).includes(value)
    ? (value as HabitIntent)
    : null;
}
/** "08:00–10:00" — the wrap-aware window label (locale-independent digits). */
export function formatWindow(window: HabitWindow): string {
  const pad = (h: number) => `${String(h).padStart(2, '0')}:00`;
  return `${pad(window.start_hour)}–${pad(window.end_hour)}`;
}

export interface UseHabitsReturn {
  overview: HabitsOverview | null;
  loading: boolean;
  /** A re-read while the overview, or its failure, stays on screen (a retry included). */
  refreshing: boolean;
  /** Surface absent on this instance (router unmounted, 404) — render nothing. */
  unavailable: boolean;
  /** Transient listing failure (network, 5xx) — offer a retry, not silence. */
  loadError: boolean;
  refetch: () => void;
  setStatus: (id: string, status: HabitStatus) => Promise<boolean>;
  remove: (id: string) => Promise<boolean>;
  removeAll: () => Promise<HabitForgetOutcome>;
  setEnabled: (enabled: boolean) => Promise<boolean>;
  /** Run the nightly unit of work NOW (retroactive over existing history). */
  recompute: () => Promise<boolean>;
}

export function useHabits(enabled = true): UseHabitsReturn {
  const { data, loading, refreshing, error, refetch, ownerId, isCurrent } =
    useApplicationAccountQuery<HabitsOverview>('/habits', 'useHabits', enabled);
  useApplicationResourceSync(ownerId, 'habits', refetch, releaseHabitOverride);
  const retry = useCallback(() => {
    void refetch().catch(() => undefined);
  }, [refetch]);

  const { mutate: postStatus } = useApiMutation<{ status: HabitStatus }, Habit>({
    method: 'POST',
    componentName: 'useHabits',
  });
  const { mutate: deleteOne } = useApiMutation<undefined, unknown>({
    method: 'DELETE',
    componentName: 'useHabits',
  });
  const { mutate: patchSettings } = useApiMutation<
    { habits_enabled: boolean },
    { habits_enabled: boolean }
  >({
    method: 'PATCH',
    componentName: 'useHabits',
  });
  const { mutate: postRecompute } = useApiMutation<undefined, { outcome: string }>({
    method: 'POST',
    componentName: 'useHabits',
  });

  const setStatus = useCallback(
    async (id: string, status: HabitStatus): Promise<boolean> => {
      if (!isCurrent()) return false;
      try {
        await postStatus(`/habits/${id}/status`, { status });
        await refetch();
        return isCurrent();
      } catch {
        return false;
      }
    },
    [postStatus, refetch, isCurrent]
  );

  const remove = useCallback(
    async (id: string): Promise<boolean> => {
      if (!isCurrent()) return false;
      try {
        await deleteOne(`/habits/${id}`, undefined);
        await refetch();
        return isCurrent();
      } catch {
        return false;
      }
    },
    [deleteOne, refetch, isCurrent]
  );

  const removeAll = useCallback(async (): Promise<HabitForgetOutcome> => {
    if (!isCurrent()) return 'failed';
    try {
      const response = await deleteOne('/habits', undefined);
      await refetch();
      return forgettingOutcome(response, isCurrent());
    } catch {
      return 'failed';
    }
  }, [deleteOne, refetch, isCurrent]);

  const recompute = useCallback(async (): Promise<boolean> => {
    if (!isCurrent()) return false;
    try {
      await postRecompute('/habits/recompute', undefined);
      await refetch();
      return isCurrent();
    } catch {
      return false;
    }
  }, [postRecompute, refetch, isCurrent]);

  const setEnabled = useCallback(
    async (value: boolean): Promise<boolean> => {
      if (!isCurrent()) return false;
      try {
        await patchSettings('/habits/settings', { habits_enabled: value });
        await refetch();
        return isCurrent();
      } catch {
        return false;
      }
    },
    [patchSettings, refetch, isCurrent]
  );

  // 404 = router not mounted (flag off) → the surface genuinely does not
  // exist. Anything else is TRANSIENT — hiding the section on a blip would
  // silently lose the feature until the next full reload.
  const notFound = error instanceof ApiError && error.status === 404;
  return {
    overview: data ?? null,
    loading,
    refreshing,
    unavailable: notFound,
    loadError: !!error && !notFound,
    refetch: retry,
    setStatus,
    remove,
    removeAll,
    setEnabled,
    recompute,
  };
}
