/**
 * The reminders a reader owns, and the three things they can do to them.
 *
 * Reminders had no hook: they were created by conversation and read on the
 * briefing card through the briefing payload. The owner reversed that on
 * 2026-09-06, so this is the data access for the settings screen.
 *
 * **The list is never a history.** A reminder is deleted the moment it has no
 * future left — a single occurrence after it fires, a bounded series after its
 * last instant — so what comes back is always what is still coming. There is
 * no "past reminders" endpoint to add later; there is nothing behind them.
 *
 * The shape mirrors `useScheduledActions` deliberately: one account query, one
 * mutation per verb, optimistic list updates, and an `initialLoading` that is
 * monotone so a poll never unmounts the section (the `PeerConnectionsSettings`
 * defect, `apps/web/CLAUDE.md`).
 */

import { useCallback } from 'react';

import type { RecurrenceSpec } from '@/types/recurrence';

import { useApiMutation } from './useApiMutation';
import { useApplicationAccountLifetime } from './useApplicationAccountLifetime';
import { useApplicationAccountQuery } from './useApplicationAccountQuery';
import { useApplicationResourceSync } from './useApplicationResourceSync';
import { useAuth } from './useAuth';

const ENDPOINT = '/reminders';
const DETAIL_ENDPOINT = '/reminders/detail';
const releaseReminderOverride = () => {};

/**
 * The page the screen asks for — the API maximum.
 *
 * Reminders have no per-user ceiling (routines do: 20). Asking for the default
 * 25 and rendering an exact total of 80 beside them would be a cap applied in
 * silence, which ADR-185 forbids: the screen states what it could not show.
 */
export const REMINDERS_PAGE_SIZE = 100;

/** One reminder, as the management screen reads it. */
export interface Reminder {
  id: string;
  content: string;
  /** UTC instant of the NEXT firing — never null: a reminder always has one. */
  trigger_at: string;
  user_timezone: string;
  recurrence: RecurrenceSpec;
  /** The schedule in the reader's own words, composed server-side. */
  schedule_display: string;
  /** `HH:MM`, ascending, resolved server-side — never expanded here. */
  times_of_day: string[];
  runs_per_day: number;
  next_occurrences: string[];
  created_at: string;
}

export interface ReminderListResponse {
  reminders: Reminder[];
  /** EXACT count behind the page, not the page length (ADR-185). */
  total: number;
}

/**
 * Creating a reminder: EITHER an instant or a schedule, never both.
 *
 * The API refuses both together and derives the armed instant from the
 * recurrence when one is given. Sending a `trigger_at` beside a recurrence
 * would be a second authority on when the reminder fires — the card would
 * announce one time and the notification arrive at another.
 */
export interface ReminderCreate {
  content: string;
  original_message: string;
  /**
   * A SINGLE firing: a local wall time, or its exact instant with an offset (what a night
   * the clocks go back needs: a wall time names two instants there); omit with a recurrence.
   */
  trigger_at?: string;
  recurrence?: RecurrenceSpec;
}

export interface ReminderUpdate {
  content?: string;
  trigger_at?: string;
  /** Replaced WHOLE; omit to leave the schedule alone. Never send null. */
  recurrence?: RecurrenceSpec;
}

/**
 * Creating ONE reminder, within the account's lifetime: the door of every surface that
 * creates one — the settings' list (`useReminders`, which then adds it to what it shows)
 * and a page outside it (the Media section's « Remind me »), which reads no list.
 */
export function useReminderCreation() {
  const { user } = useAuth();
  const { isCurrent } = useApplicationAccountLifetime(user?.id);
  const { mutate, loading } = useApiMutation<ReminderCreate, Reminder>({
    method: 'POST',
    componentName: 'Reminders',
  });
  const create = useCallback(
    async (payload: ReminderCreate): Promise<Reminder | undefined> => {
      if (!isCurrent()) return undefined;
      const created = await mutate(ENDPOINT, payload);
      return isCurrent() ? created : undefined;
    },
    [isCurrent, mutate]
  );
  return { create, creating: loading };
}

export function useReminders() {
  const { ownerId, isCurrent, data, loading, refreshing, error, refetch, setData } =
    useApplicationAccountQuery<ReminderListResponse>(
      `${DETAIL_ENDPOINT}?limit=${REMINDERS_PAGE_SIZE}`,
      'Reminders'
    );
  useApplicationResourceSync(ownerId, 'reminders', refetch, releaseReminderOverride);

  const reminders = data?.reminders ?? [];
  const total = data?.total ?? 0;
  // FIRST load only, and monotone: `data` is only ever set, never cleared, so
  // a refresh cannot swap the populated section for a spinner and destroy the
  // reader's place in it.
  const initialLoading = data === undefined && loading;

  const creation = useReminderCreation();
  const updateMutation = useApiMutation<ReminderUpdate, Reminder>({
    method: 'PATCH',
    componentName: 'Reminders',
  });
  const deleteMutation = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: 'Reminders',
  });

  const { create } = creation;
  const createReminder = useCallback(
    async (payload: ReminderCreate) => {
      if (!isCurrent()) return;
      const created = await create(payload);
      if (!isCurrent()) return;
      if (created) {
        setData(prev =>
          prev ? { reminders: [...prev.reminders, created], total: prev.total + 1 } : prev
        );
      }
      return created;
    },
    [create, setData, isCurrent]
  );

  const updateReminder = useCallback(
    async (reminderId: string, payload: ReminderUpdate) => {
      if (!isCurrent()) return;
      const updated = await updateMutation.mutate(`${ENDPOINT}/${reminderId}`, payload);
      if (!isCurrent()) return;
      if (updated) {
        setData(prev =>
          prev
            ? {
                ...prev,
                reminders: prev.reminders.map(r => (r.id === reminderId ? updated : r)),
              }
            : prev
        );
      }
      return updated;
    },
    [updateMutation, setData, isCurrent]
  );

  const deleteReminder = useCallback(
    async (reminderId: string) => {
      if (!isCurrent()) return;
      await deleteMutation.mutate(`${ENDPOINT}/${reminderId}`);
      if (!isCurrent()) return;
      setData(prev =>
        prev
          ? {
              reminders: prev.reminders.filter(r => r.id !== reminderId),
              total: Math.max(prev.total - 1, 0),
            }
          : prev
      );
    },
    [deleteMutation, setData, isCurrent]
  );

  return {
    reminders,
    total,
    // Any read in flight, a re-read of the shown list included (`aria-busy`).
    loading: loading || refreshing,
    initialLoading,
    error,
    refetch,
    createReminder,
    updateReminder,
    deleteReminder,
    creating: creation.creating,
    updating: updateMutation.loading,
    deleting: deleteMutation.loading,
  };
}
