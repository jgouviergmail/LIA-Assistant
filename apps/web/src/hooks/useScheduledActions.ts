import type { RecurrenceSpec } from '@/types/recurrence';
import { useCallback, useEffect, useMemo } from 'react';

import type { ExecutionMode } from '@/types/workboard';
import { useApplicationAccountQuery } from './useApplicationAccountQuery';
import { useApplicationResourceSync } from './useApplicationResourceSync';
import { useApiMutation } from './useApiMutation';

/** Polling interval when no action is executing (ms). */
export const AUTO_REFRESH_INTERVAL_MS = 30_000;
/** Faster polling interval when an action is executing (ms). */
export const EXECUTING_REFRESH_INTERVAL_MS = 10_000;

/**
 * Scheduled action status types.
 *
 * `completed` is a routine whose series has nothing left — end date reached,
 * `after_count` exhausted, single occurrence consumed (ADR-281). It is closed
 * by the executor (`is_enabled = false`), which is why it must be read BEFORE
 * the disabled flag: otherwise a finished routine reads as paused, and "it
 * finished" and "you stopped it" are different things to tell someone.
 */
export type ScheduledActionStatus = 'active' | 'executing' | 'error' | 'completed';

/**
 * Which clock a routine runs on (N-07, ADR-322, ADR-386) — one, never two: its
 * own schedule, the system's checks of a condition, or another system's signed
 * call to its address.
 */
export type TriggerKind = 'time' | 'condition' | 'webhook';

/** Why a condition routine's last check read nothing (the source, or the usage limit). */
export type ConditionCheckError = 'not_configured' | 'unavailable' | 'quota_blocked';

/** N-07 condition types — mirror of the backend CONDITION_TYPES. */
export type ConditionType =
  | 'task_overdue'
  | 'weather_change'
  | 'mail_match'
  | 'document_added'
  | 'calendar_event'
  | 'page_change'
  | 'news_match'
  | 'sms_received'
  | 'health_threshold'
  | 'ticket_needs_me'
  | 'birthday_upcoming';

/** The way a health measure is watched: at or above a level, or at or below it. */
export type HealthDirection = 'above' | 'below';

/** N-07 condition of a CONDITION-kind routine. */
export interface ConditionConfig {
  type: ConditionType;
  /** weather_change only (omitted = all kinds). */
  kinds?: string[];
  /** Text filter: mail_match and news_match (required), calendar_event and sms_received (optional). */
  query?: string;
  /** calendar_event only: look-ahead window in hours. */
  within_hours?: number;
  /** page_change only (required): the public page the system reads (ADR-387). */
  url?: string;
  /** page_change only: watch only the page's lines containing this text. */
  contains?: string;
  /** health_threshold only (required): the measure watched. */
  metric?: string;
  /** health_threshold only (required): the way the level is watched. */
  direction?: HealthDirection;
  /** health_threshold only (required): the level, in the measure's own unit. */
  value?: number;
  /** birthday_upcoming only: days ahead a birthday is announced (absent = the day itself). */
  within_days?: number;
  /** The last local day watched, `YYYY-MM-DD`, included; absent = no end. */
  until?: string;
}

// The recurrence vocabulary now lives in `types/recurrence`, beside no
// consumer. Re-exported here because `ScheduledAction` below is written in it
// and thirty modules already import the pair from this hook.
export type {
  DailyTimes,
  RecurrenceFreq,
  RecurrenceSpec,
  SeriesEnd,
  TimeOfDay,
} from '@/types/recurrence';

/**
 * Scheduled action from the API.
 */
export interface ScheduledAction {
  id: string;
  user_id: string;
  title: string;
  action_prompt: string;
  /** The schedule of a TIME routine; **null** for a condition routine (ADR-322). */
  recurrence: RecurrenceSpec | null;
  user_timezone: string;
  trigger_kind: TriggerKind;
  condition_config: ConditionConfig | null;
  requires_approval: boolean;
  /** A run that found nothing new is answered in the chat and not notified. */
  notify_only_when_new?: boolean;
  /** `pipeline` | `react` — how LIA runs it when it fires (ADR-276). */
  execution_mode: string;
  /**
   * UTC instant of the next run — of the next CHECK for a condition routine,
   * which is why no surface shows it as a run; **null** when nothing follows.
   */
  next_trigger_at: string | null;
  is_enabled: boolean;
  status: ScheduledActionStatus;
  last_executed_at: string | null;
  execution_count: number;
  consecutive_failures: number;
  last_error: string | null;
  schedule_display: string;
  /**
   * Upcoming runs as UTC instants, from the backend scheduler.
   *
   * Optional because a cached payload predating the field must still parse.
   * Never recomputed in the browser: a second reading of the cron would be a
   * second authority, and the two would disagree at the daylight-saving edges.
   */
  next_occurrences?: string[];
  /**
   * The moments a served day fires at, `HH:MM`, MATERIALISED by the server.
   *
   * Optional because a cached payload predating the field must still parse.
   */
  times_of_day?: string[];
  /**
   * Most times a served day fires — an UPPER BOUND, never an exact count: a
   * clock change makes the real number differ on one day a year.
   */
  runs_per_day?: number;
  /**
   * Every instant of the CURRENT week, in the routine's own zone.
   *
   * The grid draws its chips from these, so it never comes up empty when the
   * `/week` request fails — that request carries the run OUTCOMES, and losing
   * it costs a colour, never a chip.
   */
  week_slots?: ScheduledActionWeekSlot[];
  /** Condition routines: how often the system checks, in minutes (the applied value). */
  check_interval_minutes?: number | null;
  /** Condition routines: when the condition was last checked (UTC). */
  last_checked_at?: string | null;
  /** Condition routines: why that check read nothing. */
  last_check_error?: ConditionCheckError | null;
  /**
   * The MCP servers this routine's runs confirm for themselves (spec D9) — a
   * personal server's id, an administrator server's key. Optional because a
   * cached payload predating the field must still parse.
   */
  mcp_preapproved_servers?: string[];
  /** A routine started by calls: the address another system calls (ADR-386). */
  webhook_url?: string | null;
  /**
   * The secret just drawn — ONLY in the answer of the request that drew it (a
   * creation on calls, a switch onto calls). Never kept in the list.
   */
  new_webhook_secret?: string | null;
  /**
   * Where it runs (ADR-378 amendment 2026-12-18), as the discussion is NOW.
   * Optional because a cached payload predating the field must still parse:
   * absent reads as Main.
   */
  target_discussion?: RoutineDiscussion;
  created_at: string;
  updated_at: string;
}

/**
 * The discussion a routine runs in: Main, a side discussion that exists (under
 * its current name), or one created — or recreated once deleted — under `title`
 * at the routine's next run.
 */
export interface RoutineDiscussion {
  state: 'main' | 'live' | 'to_create' | 'to_recreate';
  id: string | null;
  title: string | null;
}

/** A routine's address and its newly drawn secret, shown this once (ADR-386). */
export interface RoutineWebhookSecret {
  webhook_url: string;
  webhook_secret: string;
}

/** The row the list keeps: a secret shown once never stays in memory with it. */
function listed(action: ScheduledAction): ScheduledAction {
  return action.new_webhook_secret ? { ...action, new_webhook_secret: null } : action;
}

/**
 * Create payload: a `recurrence` for a time routine, a `condition_config`
 * for a condition routine — never both (ADR-322).
 */
export interface ScheduledActionCreate {
  title: string;
  action_prompt: string;
  recurrence?: RecurrenceSpec;
  trigger_kind?: TriggerKind;
  condition_config?: ConditionConfig | null;
  requires_approval?: boolean;
  notify_only_when_new?: boolean;
  execution_mode?: ExecutionMode;
  /** The MCP servers its runs confirm for themselves (spec D9); omitted = none. */
  mcp_preapproved_servers?: string[];
  /** A side discussion to run in, by id; both target fields omitted = Main. */
  target_conversation_id?: string;
  /** A name: the side discussion bearing it, else one created at the first run. */
  target_conversation_title?: string;
}

/**
 * Update payload (partial).
 */
export interface ScheduledActionUpdate {
  title?: string;
  action_prompt?: string;
  recurrence?: RecurrenceSpec;
  trigger_kind?: TriggerKind;
  condition_config?: ConditionConfig | null;
  requires_approval?: boolean;
  notify_only_when_new?: boolean;
  execution_mode?: ExecutionMode;
  /** Omitted = unchanged; null clears the pre-approval (spec D9). */
  mcp_preapproved_servers?: string[] | null;
  /**
   * The discussion PAIR: sending either replaces both (the other reads as null),
   * both null = Main again, both omitted = unchanged.
   */
  target_conversation_id?: string | null;
  target_conversation_title?: string | null;
}

/** One instant of the current week, carried by the routine itself. */
export interface ScheduledActionWeekSlot {
  /** ISO weekday, 1 = Monday … 7 = Sunday, in the routine's zone. */
  day: number;
  /** The local calendar date, `YYYY-MM-DD`. */
  date: string;
  /** The instant it fires at (UTC). */
  slot_at: string;
  /** Local hour — the grid row. */
  hour: number;
  /** Local minute. */
  minute: number;
}

/** How one tick of a routine ended (mirror of the backend ScheduledRunOutcome). */
export type ScheduledRunOutcome =
  | 'success'
  | 'failure'
  | 'skipped_condition'
  | 'proposed'
  | 'skipped_hitl'
  | 'skipped_busy'
  | 'skipped_quota'
  | 'skipped_late';

/** One configured day of the current week for one routine (ADR-265). */
export interface ScheduledActionWeekCell {
  /** ISO weekday, 1 = Monday … 7 = Sunday, in the routine's zone. */
  day: number;
  /** The local calendar date, `YYYY-MM-DD`. */
  date: string;
  /** The instant the routine fires at (UTC). */
  slot_at: string;
  /** Local hour of that instant — the grid row, so the client never re-reads a schedule. */
  hour: number;
  /** Local minute of that instant. */
  minute: number;
  /** How the LAST run serving this slot ended; null = no run served it. */
  outcome: ScheduledRunOutcome | null;
  run_at: string | null;
  error: string | null;
  manual: boolean | null;
}

/** The current week of one routine, cell by cell. */
export interface ScheduledActionWeek {
  id: string;
  timezone: string;
  /** The local Monday, `YYYY-MM-DD`. */
  week_start: string;
  /** ISO weekday of now in that zone — the column to highlight. */
  today: number;
  cells: ScheduledActionWeekCell[];
}

/**
 * Every routine's current week — computed server-side from the scheduler's
 * own cron engine, so the browser never re-reads a schedule; it only paints.
 */
export interface ScheduledActionWeekResponse {
  actions: ScheduledActionWeek[];
  generated_at: string;
}

/**
 * API list response shape.
 */
export interface ScheduledActionListResponse {
  scheduled_actions: ScheduledAction[];
  total: number;
  /**
   * How often the system checks each condition type, in minutes — published
   * so the studio states it before a routine exists (ADR-322). Optional: a
   * cached payload predating the field must still parse.
   */
  condition_check_minutes?: Partial<Record<ConditionType, number>>;
  /** Most runs one condition routine may start in one local day. */
  condition_max_fires_per_day?: number;
  /** When a weather-change routine fires, as the server applies it. */
  weather_condition_rule?: WeatherConditionRule;
  /** The health measures a routine may watch, and the ways each may be watched. */
  health_condition_metrics?: Record<string, HealthDirection[]>;
  /** Most days ahead a birthday routine may announce a birthday. */
  birthday_condition_max_days?: number;
  /** What a time routine's schedule may ask, as every routine door enforces it. */
  recurrence_limits?: RoutineRecurrenceLimits;
}

/**
 * What a time routine's schedule may ask — the operator's settings, published
 * by the list (ADR-268 amendment 2026-10-30) so the form refuses exactly what
 * the API refuses. Never a copy typed into the browser: a copy is how the form
 * once said « 15 minutes minimum » while the operator had chosen otherwise.
 */
export interface RoutineRecurrenceLimits {
  max_times_per_day: number;
  min_step_minutes: number;
  max_series_count: number;
}

/**
 * When a weather-change routine fires (ADR-322 amendment 2026-09-29): a
 * watched kind forecast by Google Weather within the horizon, with a
 * precipitation probability STRICTLY above the floor.
 */
export interface WeatherConditionRule {
  horizon_hours: number;
  min_precipitation_percent: number;
  /** The one forecast source read, whatever provider the person chose. */
  source: string;
}

const ENDPOINT = '/scheduled-actions';
export const WEEK_ENDPOINT = `${ENDPOINT}/week`;
const releaseRoutineOverride = () => {};

/**
 * Whether a payload is the week contract.
 *
 * A hermetic browser mock answering `**\/scheduled-actions**` with the LIST
 * payload also answers `/week` with it; a shape that is not the week must
 * read as "unavailable", never crash the grid or paint from the wrong data.
 */
export function isWeekResponse(payload: unknown): payload is ScheduledActionWeekResponse {
  return (
    typeof payload === 'object' &&
    payload !== null &&
    Array.isArray((payload as { actions?: unknown }).actions)
  );
}

/**
 * Hook for scheduled actions CRUD operations.
 */
export function useScheduledActions() {
  // Query: list all
  const {
    ownerId,
    isCurrent,
    data: listData,
    loading,
    refreshing,
    error,
    refetch,
    setData,
  } = useApplicationAccountQuery<ScheduledActionListResponse>(ENDPOINT, 'ScheduledActions');

  // The week states (ADR-265), polled on the same cadence as the list and
  // refetched after every mutation, since a change moves the slots.
  const { data: weekData, refetch: refetchWeek } =
    useApplicationAccountQuery<ScheduledActionWeekResponse>(WEEK_ENDPOINT, 'ScheduledActions');
  const refreshRoutineState = useCallback(async () => {
    await Promise.all([refetch(), refetchWeek()]);
  }, [refetch, refetchWeek]);
  useApplicationResourceSync(ownerId, 'routines', refreshRoutineState, releaseRoutineOverride);

  const actions = listData?.scheduled_actions ?? [];
  const total = listData?.total ?? 0;
  const conditionCheckMinutes = listData?.condition_check_minutes;
  const conditionMaxFiresPerDay = listData?.condition_max_fires_per_day;
  const weatherConditionRule = listData?.weather_condition_rule;
  const healthConditionMetrics = listData?.health_condition_metrics;
  const birthdayConditionMaxDays = listData?.birthday_condition_max_days;
  const recurrenceLimits = listData?.recurrence_limits;
  const week = isWeekResponse(weekData) ? weekData : null;
  // The FIRST load only: swapping the section for a spinner on a re-read (a
  // poll, a mutation's refetch) would unmount every card — the open
  // disclosures, the keyboard focus and the timeline fold with them.
  // Monotone by construction: `data` is only ever SET, never cleared.
  const initialLoading = listData === undefined && loading;

  // Mutations
  const createMutation = useApiMutation<ScheduledActionCreate, ScheduledAction>({
    method: 'POST',
    componentName: 'ScheduledActions',
  });

  const updateMutation = useApiMutation<ScheduledActionUpdate, ScheduledAction>({
    method: 'PATCH',
    componentName: 'ScheduledActions',
  });

  const deleteMutation = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: 'ScheduledActions',
  });

  const toggleMutation = useApiMutation<void, ScheduledAction>({
    method: 'PATCH',
    componentName: 'ScheduledActions',
  });

  const executeMutation = useApiMutation<void, { status: string }>({
    method: 'POST',
    componentName: 'ScheduledActions',
  });

  // Handlers
  const createAction = useCallback(
    async (data: ScheduledActionCreate) => {
      if (!isCurrent()) return;
      const result = await createMutation.mutate(ENDPOINT, data);
      if (!isCurrent()) return;
      if (result) {
        // Optimistic: add to list — the rest of the payload (the published
        // clock of condition routines) is kept, not dropped until the next poll.
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            scheduled_actions: [...prev.scheduled_actions, listed(result)],
            total: prev.total + 1,
          };
        });
        void refetchWeek();
      }
      return result;
    },
    [createMutation, setData, refetchWeek, isCurrent]
  );

  const updateAction = useCallback(
    async (actionId: string, data: ScheduledActionUpdate) => {
      if (!isCurrent()) return;
      const result = await updateMutation.mutate(`${ENDPOINT}/${actionId}`, data);
      if (!isCurrent()) return;
      if (result) {
        // Optimistic: update in list
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            scheduled_actions: prev.scheduled_actions.map(a =>
              a.id === actionId ? listed(result) : a
            ),
          };
        });
        void refetchWeek();
      }
      return result;
    },
    [updateMutation, setData, refetchWeek, isCurrent]
  );

  const deleteAction = useCallback(
    async (actionId: string) => {
      if (!isCurrent()) return;
      await deleteMutation.mutate(`${ENDPOINT}/${actionId}`);
      if (!isCurrent()) return;
      // Optimistic: remove from list
      setData(prev => {
        if (!prev) return prev;
        return {
          ...prev,
          scheduled_actions: prev.scheduled_actions.filter(a => a.id !== actionId),
          total: prev.total - 1,
        };
      });
      void refetchWeek();
    },
    [deleteMutation, setData, refetchWeek, isCurrent]
  );

  const toggleAction = useCallback(
    async (actionId: string) => {
      if (!isCurrent()) return;
      const result = await toggleMutation.mutate(`${ENDPOINT}/${actionId}/toggle`);
      if (!isCurrent()) return;
      if (result) {
        // Optimistic: update in list
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            scheduled_actions: prev.scheduled_actions.map(a => (a.id === actionId ? result : a)),
          };
        });
        void refetchWeek();
      }
      return result;
    },
    [toggleMutation, setData, refetchWeek, isCurrent]
  );

  const executeAction = useCallback(
    async (actionId: string) => {
      if (!isCurrent()) return;
      const result = await executeMutation.mutate(`${ENDPOINT}/${actionId}/execute`);
      if (!isCurrent()) return;
      if (result) {
        // Optimistic: mark as executing so faster polling kicks in immediately
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            scheduled_actions: prev.scheduled_actions.map(a =>
              a.id === actionId ? { ...a, status: 'executing' as ScheduledActionStatus } : a
            ),
          };
        });
      }
      return result;
    },
    [executeMutation, setData, isCurrent]
  );

  // Auto-refresh: faster when actions are executing, slower otherwise
  const hasExecuting = useMemo(
    () => (listData?.scheduled_actions ?? []).some(a => a.status === 'executing'),
    [listData]
  );
  const intervalMs = hasExecuting ? EXECUTING_REFRESH_INTERVAL_MS : AUTO_REFRESH_INTERVAL_MS;

  useEffect(() => {
    const interval = setInterval(() => {
      refetch();
      refetchWeek();
    }, intervalMs);

    return () => clearInterval(interval);
  }, [refetch, refetchWeek, intervalMs]);

  return {
    // Data
    actions,
    total,
    /** Check interval per condition type, in minutes, as the server applies it. */
    conditionCheckMinutes,
    /** Most runs one condition routine may start in a day. */
    conditionMaxFiresPerDay,
    /** When a weather-change routine fires, as the server applies it. */
    weatherConditionRule,
    /** The health measures a routine may watch and how; undefined until the server said. */
    healthConditionMetrics,
    /** Most days ahead a birthday routine may announce; undefined until the server said. */
    birthdayConditionMaxDays,
    /** What a time routine's schedule may ask; undefined until the server said. */
    recurrenceLimits,
    // Any read in flight, a re-read of the shown routines included (`aria-busy`).
    loading: loading || refreshing,
    initialLoading,
    error,
    refetch,
    /** The current week's states, or null while unknown / unavailable. */
    week,
    refetchWeek,

    // Mutations
    createAction,
    updateAction,
    deleteAction,
    toggleAction,
    executeAction,

    // Mutation states
    creating: createMutation.loading,
    updating: updateMutation.loading,
    deleting: deleteMutation.loading,
    toggling: toggleMutation.loading,
    executing: executeMutation.loading,
  };
}
