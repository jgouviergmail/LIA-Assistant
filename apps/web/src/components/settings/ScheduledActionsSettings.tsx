'use client';

import { useState, useMemo, useCallback, useRef } from 'react';
import type { TFunction } from 'i18next';
import {
  CalendarClock,
  CalendarRange,
  Clock,
  Copy,
  Info,
  Pencil,
  PencilLine,
  Play,
  Plus,
  Radar,
  Trash2,
  Zap,
} from '@/lib/icons';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { ListSkeleton } from '@/components/ui/skeleton';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { ExecutionModeField } from '@/components/workboard/ExecutionModeField';
import { RoutineDeliveryFields } from '@/components/settings/RoutineDeliveryFields';
import { RoutineDiscussionField } from '@/components/settings/RoutineDiscussionField';
import { RoutineDiscussionLine } from '@/components/settings/RoutineDiscussionLine';
import { useDiscussionChoices } from '@/hooks/useDiscussionChoices';
import {
  MAIN_DISCUSSION,
  discussionChoiceOf,
  discussionChoiceProblem,
  discussionCreateFields,
  discussionUpdateFields,
  type DiscussionChoice,
} from '@/lib/routine-discussion';
import { RoutineMcpPreapprovalField } from '@/components/settings/RoutineMcpPreapprovalField';
import { RoutineTemplatePicker } from '@/components/settings/RoutineTemplatePicker';
import { RoutineWebhookFields } from '@/components/settings/RoutineWebhookFields';
import { RoutineWebhookSecretDialog } from '@/components/settings/RoutineWebhookSecretDialog';
import { useConfirm } from '@/components/ui/use-confirm';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useRoutineWebhookSecret } from '@/hooks/useRoutineWebhookSecret';
import { capabilityAvailable } from '@/lib/capability-availability';
import { drawnSecretOf } from '@/lib/routine-webhook';
import { BLANK_CONDITION_LEVEL, blankRoutineFields } from '@/lib/routine-templates';
import { useRoutinePreapprovableServers } from '@/hooks/useRoutinePreapprovableServers';
import { getApiErrorCode } from '@/lib/api-error';
import type { ExecutionMode } from '@/types/workboard';
import { Textarea } from '@/components/ui/textarea';
import { EmptyState } from '@/components/ui/empty-state';
import { RowActions } from '@/components/ui/row-actions';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { useTranslation } from '@/i18n/client';
import { type Language, getIntlLocale } from '@/i18n/settings';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Disclosure } from '@/components/ui/disclosure';
import { FormSection, FormSectionBands } from '@/components/ui/form-section';
import { RoutineNumberChip } from '@/components/settings/RoutineNumberChip';
import { ScheduledActionsTimeline } from '@/components/settings/ScheduledActionsTimeline';
import {
  useScheduledActions,
  type ConditionConfig,
  type ConditionType,
  type HealthDirection,
  type ScheduledAction,
  type ScheduledActionCreate,
  type ScheduledActionUpdate,
  type RecurrenceSpec,
  type RoutineRecurrenceLimits,
  type RoutineWebhookSecret,
  type TriggerKind,
  type WeatherConditionRule,
} from '@/hooks/useScheduledActions';
import {
  RecurrenceEditor,
  type RecurrenceEditorProps,
} from '@/components/recurrence/RecurrenceEditor';
import { formatLocalDateInput } from '@/lib/date-format';
import { renderOccurrences } from '@/lib/occurrences';
import { emptyRecurrence, recurrenceIsComplete } from '@/lib/recurrence';
import {
  birthdayDaysProblem,
  cadenceHours,
  duplicateTitle,
  hasNoFutureLeft,
  healthLevelProblem,
  isConditionRoutine,
  isWebhookRoutine,
  numberByTriggerTime,
  offeredConditionTypes,
  PAGE_URL_MAX_CHARS,
  pageUrlProblem,
  QUERY_CONDITION_TYPES,
  QUERY_REQUIRED_CONDITION_TYPES,
  routineCardId,
  sameCondition,
  weatherRuleSentence,
} from '@/lib/scheduled-actions';
import {
  BirthdayDaysField,
  ConditionSourceHint,
  HealthLevelFields,
} from '@/components/settings/RoutineRecordConditionFields';
import { lifecycleTone, type BadgeTone } from '@/lib/status-tone';
import { toast } from 'sonner';
import type { TextTranslator } from '@/i18n/types';

interface ScheduledActionsSettingsProps {
  lng: Language;
}

type Translate = TextTranslator;

type RoutineScheduleEditorProps = Omit<RecurrenceEditorProps, 'limits'> & {
  /** The caps the server published, or undefined while it has not. */
  limits: RoutineRecurrenceLimits | undefined;
  t: Translate;
};

/**
 * A routine's schedule, under the caps the SERVER publishes.
 *
 * They are the operator's settings (ADR-268 amendment 2026-10-30), enforced by
 * the API and published by the list, so the form refuses exactly what a save
 * would — before the request. They were a copy typed here, which is how the
 * form kept saying « 15 minutes minimum » to an operator who had chosen five.
 * Until the list has published them no schedule is offered: stating a cap
 * nobody published is the trap ADR-184 names.
 */
function RoutineScheduleEditor({ limits, t, ...editor }: RoutineScheduleEditorProps) {
  const editorLimits = useMemo(
    () =>
      limits && {
        maxTimesPerDay: limits.max_times_per_day,
        minStepMinutes: limits.min_step_minutes,
        maxSeriesCount: limits.max_series_count,
      },
    [limits]
  );
  if (!editorLimits) {
    return <ListSkeleton rows={3} label={t('common.loading')} />;
  }
  return <RecurrenceEditor {...editor} limits={editorLimits} />;
}

/** The reader's own zone, for a routine that does not exist yet. */
function browserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  } catch {
    return 'UTC';
  }
}

/**
 * The reader's today, as `YYYY-MM-DD` in THEIR calendar — a new recurrence
 * starts there, and a watch cannot end before it. Never `toISOString()`, which
 * reads the UTC day and names yesterday for half the night in Paris.
 */
function todayIso(): string {
  return formatLocalDateInput(new Date());
}

interface FormState {
  title: string;
  action_prompt: string;
  /**
   * The schedule of the time mode. KEPT while the condition mode is chosen, so
   * switching back restores it — but only the chosen mode's fields are ever
   * sent (ADR-322).
   */
  recurrence: RecurrenceSpec;
  // N-07 (flattened for the form; assembled into ConditionConfig on save).
  trigger_kind: TriggerKind;
  condition_type: ConditionType;
  /** The text filter: a mail's or an event's `query`, a watched page's `contains`. */
  condition_query: string;
  /** A watched page's address (ADR-387); '' for every other condition. */
  condition_url: string;
  /** A health routine's measure, the way it is watched and its level as typed. */
  condition_metric: string;
  condition_direction: HealthDirection;
  condition_level: string;
  /** A birthday routine's days ahead, as typed; '' reads as the day itself. */
  condition_days: string;
  /** The last watched day, `YYYY-MM-DD`, or '' for no end. */
  condition_until: string;
  requires_approval: boolean;
  /** Notify only when a run found something new; never with `requires_approval`. */
  notify_only_when_new: boolean;
  execution_mode: ExecutionMode;
  /** The MCP servers its runs confirm for themselves (spec D9). */
  mcp_preapproved_servers: string[];
  /** Where it runs (ADR-378 amendment 2026-12-18): Main unless the person chose. */
  discussion: DiscussionChoice;
}

const EMPTY_FORM: FormState = {
  // The same blank a template is cleared to (lib/routine-templates).
  ...blankRoutineFields(todayIso()),
  execution_mode: 'react',
  mcp_preapproved_servers: [],
  discussion: MAIN_DISCUSSION,
};

/** The parameters the chosen condition reads, as the form holds them. */
function conditionParameters(form: FormState): Partial<ConditionConfig> {
  const query = form.condition_query.trim();
  switch (form.condition_type) {
    case 'page_change':
      // A page is watched at its address; its filter is `contains`, where one
      // character is a filter (« € ») (ADR-387).
      return { url: form.condition_url.trim(), ...(query && { contains: query }) };
    case 'health_threshold':
      return {
        metric: form.condition_metric,
        direction: form.condition_direction,
        value: Number(form.condition_level),
      };
    case 'birthday_upcoming':
      return { within_days: Number(form.condition_days || 0) };
    default:
      return query && QUERY_CONDITION_TYPES.includes(form.condition_type) ? { query } : {};
  }
}

/**
 * Assemble the API ConditionConfig from the flattened form (null for time).
 *
 * Parameters the studio does not edit (`kinds`, `within_hours`, set through
 * the API) are carried over from the edited routine while its type stays the
 * same: an unrelated edit must not erase what the person set elsewhere.
 */
function buildConditionConfig(
  form: FormState,
  editing: ConditionConfig | null = null
): ConditionConfig | null {
  if (form.trigger_kind !== 'condition') return null;
  const kept = editing?.type === form.condition_type ? editing : null;
  return {
    type: form.condition_type,
    ...(kept?.kinds && { kinds: kept.kinds }),
    ...(kept?.within_hours && { within_hours: kept.within_hours }),
    ...conditionParameters(form),
    ...(form.condition_until && { until: form.condition_until }),
  };
}

type LevelFormFields = Pick<
  FormState,
  'condition_metric' | 'condition_direction' | 'condition_level' | 'condition_days'
>;

/** A health level and a birthday window read from a stored condition, or their blank. */
function levelFormFields(config: ConditionConfig | null | undefined): LevelFormFields {
  return {
    condition_metric: config?.metric ?? BLANK_CONDITION_LEVEL.condition_metric,
    condition_direction: config?.direction ?? BLANK_CONDITION_LEVEL.condition_direction,
    condition_level: config?.value === undefined ? '' : String(config.value),
    condition_days: String(config?.within_days ?? 0),
  };
}

/**
 * The condition half of the form, read from a stored condition — the form's
 * blank when there is none. One text field serves every filter: a mail's or an
 * event's `query`, a watched page's `contains` (ADR-387).
 */
function conditionFormFields(
  config: ConditionConfig | null | undefined
): LevelFormFields &
  Pick<FormState, 'condition_type' | 'condition_query' | 'condition_url' | 'condition_until'> {
  return {
    condition_type: config?.type ?? 'task_overdue',
    condition_query: config?.query ?? config?.contains ?? '',
    condition_url: config?.url ?? '',
    condition_until: config?.until ?? '',
    ...levelFormFields(config),
  };
}

/**
 * Read an action into the flattened form state (pure).
 *
 * Shared by "edit" and "duplicate" so the two can never drift: a field added
 * to the form has one place to be copied, and a duplicate that silently
 * dropped the condition would produce a routine the backend refuses.
 */
function formStateFromAction(action: ScheduledAction): FormState {
  return {
    title: action.title,
    action_prompt: action.action_prompt,
    // A condition routine has no schedule: the time mode starts from a blank
    // one if the person switches to it.
    recurrence: action.recurrence ?? emptyRecurrence(todayIso()),
    trigger_kind: action.trigger_kind ?? 'time',
    ...conditionFormFields(action.condition_config),
    requires_approval: action.requires_approval ?? false,
    notify_only_when_new: action.notify_only_when_new ?? false,
    execution_mode: (action.execution_mode ?? 'react') as ExecutionMode,
    mcp_preapproved_servers: action.mcp_preapproved_servers ?? [],
    discussion: discussionChoiceOf(action.target_discussion),
  };
}

/**
 * The pre-approval half of an edit (spec D9): sent only when the ticks changed,
 * an empty selection as null — « no pre-approval », the API's own word for it.
 */
function preapprovalUpdate(form: FormState, editing: ScheduledAction): ScheduledActionUpdate {
  const before = [...(editing.mcp_preapproved_servers ?? [])].sort();
  const after = [...form.mcp_preapproved_servers].sort();
  if (JSON.stringify(before) === JSON.stringify(after)) return {};
  return { mcp_preapproved_servers: after.length ? form.mcp_preapproved_servers : null };
}

/** The refusals a save names itself, by the code the server sends. */
const SAVE_REFUSALS: ReadonlyMap<string, string> = new Map([
  ['routine_mcp_server_not_callable', 'scheduled_actions.mcp_preapproval.error_not_callable'],
  ['routine_discussion_unavailable', 'scheduled_actions.discussion.error_unavailable'],
  ['routine_discussion_ambiguous', 'scheduled_actions.discussion.error_ambiguous'],
]);

/** What a failed save says: a refusal with a code names itself, anything else stays generic. */
function saveErrorMessage(error: unknown, editing: boolean, t: TFunction): string {
  const refusal = SAVE_REFUSALS.get(getApiErrorCode(error) ?? '');
  if (refusal) return t(refusal);
  return editing ? t('scheduled_actions.error_update') : t('scheduled_actions.error_create');
}

/**
 * The clock half of an edit (ADR-322): the chosen mode's clock, and the mode
 * itself when it changed. Switching mode sends the new mode's WHOLE clock; the
 * server drops the other one.
 */
function clockUpdate(
  form: FormState,
  editing: ScheduledAction,
  conditionConfig: ConditionConfig | null
): ScheduledActionUpdate {
  const kindChanged = form.trigger_kind !== (editing.trigger_kind ?? 'time');
  const mode: ScheduledActionUpdate = kindChanged ? { trigger_kind: form.trigger_kind } : {};
  if (form.trigger_kind === 'condition') {
    const changed = kindChanged || !sameCondition(conditionConfig, editing.condition_config);
    return changed ? { ...mode, condition_config: conditionConfig } : {};
  }
  // A routine started by calls has no clock field: its mode alone (ADR-386).
  if (form.trigger_kind === 'webhook') return mode;
  const changed =
    kindChanged || JSON.stringify(form.recurrence) !== JSON.stringify(editing.recurrence);
  return changed ? { ...mode, recurrence: form.recurrence } : {};
}

/**
 * Diff the form against the edited action into a minimal update payload
 * (pure — keeps handleSave under the CC cap).
 */
function buildUpdatePayload(
  form: FormState,
  editing: ScheduledAction,
  conditionConfig: ConditionConfig | null
): ScheduledActionUpdate {
  const update: ScheduledActionUpdate = {
    ...clockUpdate(form, editing, conditionConfig),
    ...preapprovalUpdate(form, editing),
    ...discussionUpdateFields(form.discussion, editing.target_discussion),
  };
  if (form.title !== editing.title) update.title = form.title;
  if (form.action_prompt !== editing.action_prompt) update.action_prompt = form.action_prompt;
  if (form.requires_approval !== (editing.requires_approval ?? false))
    update.requires_approval = form.requires_approval;
  if (form.notify_only_when_new !== (editing.notify_only_when_new ?? false))
    update.notify_only_when_new = form.notify_only_when_new;
  if (form.execution_mode !== (editing.execution_mode ?? 'react'))
    update.execution_mode = form.execution_mode;
  return update;
}

/** The create payload: the chosen mode's clock only, never two (ADR-322, ADR-386). */
function buildCreatePayload(
  form: FormState,
  conditionConfig: ConditionConfig | null
): ScheduledActionCreate {
  const base = {
    title: form.title.trim(),
    action_prompt: form.action_prompt.trim(),
    trigger_kind: form.trigger_kind,
    requires_approval: form.requires_approval,
    // Sent only when asked for: an unchanged routine keeps its historical payload.
    ...(form.notify_only_when_new ? { notify_only_when_new: true } : {}),
    execution_mode: form.execution_mode,
    ...(form.mcp_preapproved_servers.length
      ? { mcp_preapproved_servers: form.mcp_preapproved_servers }
      : {}),
    // Nothing for Main: a routine naming no discussion keeps its historical payload.
    ...discussionCreateFields(form.discussion),
  };
  // A routine started by calls carries no clock: the server draws its address.
  if (form.trigger_kind === 'webhook') return base;
  return form.trigger_kind === 'condition'
    ? { ...base, condition_config: conditionConfig }
    : { ...base, recurrence: form.recurrence };
}

type ConditionProblem =
  | 'query_required'
  | 'url_required'
  | 'url_invalid'
  | 'value_required'
  | 'days_invalid'
  | 'until_past';

/** What the chosen condition's own fields still lack, or null when they say enough. */
function conditionTypeProblem(
  form: FormState,
  birthdayMaxDays: number | undefined
): ConditionProblem | null {
  switch (form.condition_type) {
    case 'page_change':
      return pageUrlProblem(form.condition_url);
    case 'health_threshold':
      return healthLevelProblem(form.condition_level);
    case 'birthday_upcoming':
      return birthdayDaysProblem(form.condition_days, birthdayMaxDays);
    default:
      return QUERY_REQUIRED_CONDITION_TYPES.includes(form.condition_type) &&
        !form.condition_query.trim()
        ? 'query_required'
        : null;
  }
}

/** Why the condition fields cannot be saved yet, or null when they can. */
function conditionProblem(
  form: FormState,
  birthdayMaxDays: number | undefined
): ConditionProblem | null {
  if (form.trigger_kind !== 'condition') return null;
  const problem = conditionTypeProblem(form, birthdayMaxDays);
  if (problem) return problem;
  if (form.condition_until && form.condition_until < todayIso()) return 'until_past';
  return null;
}

/** Whether the form holds a complete routine of its chosen mode. */
function formIsComplete(form: FormState, birthdayMaxDays: number | undefined): boolean {
  if (!form.title.trim() || !form.action_prompt.trim()) return false;
  if (form.trigger_kind === 'condition') return conditionProblem(form, birthdayMaxDays) === null;
  if (form.trigger_kind === 'webhook') return true;
  return recurrenceIsComplete(form.recurrence);
}

/** One rendered occurrence line (time + zone + clock-change flag). */
function OccurrenceLine({
  run,
  clockChangeLabel,
}: {
  run: ReturnType<typeof renderOccurrences>[number];
  clockChangeLabel: string;
}) {
  return (
    <span className="tabular-nums">
      <time dateTime={run.iso}>{run.label}</time>
      {/* No `opacity-70`: axe measured 2.9:1 against the card (4.5 required).
          The zone name is the one thing on this line that says WHICH clock the
          hour is read against — dimming it below legibility defeats it. */}
      {run.zone && <span className="ml-1">{run.zone}</span>}
      {run.clockChange && <span className="ml-1 text-warning">{clockChangeLabel}</span>}
    </span>
  );
}

/**
 * The last check of a condition routine (ADR-322): when the system last looked,
 * or why it could not. Its next check is minutes away and says nothing, so it
 * is never shown — a watch runs when the awaited fact happens.
 */
function LastCheckLine({
  action,
  t,
  formatDateTime,
}: {
  action: ScheduledAction;
  t: Translate;
  formatDateTime: (iso: string | null) => string;
}) {
  if (action.last_check_error) {
    return (
      <p className="text-warning">
        {t('scheduled_actions.last_check_failed', {
          when: formatDateTime(action.last_checked_at ?? null),
          reason: t(`scheduled_actions.last_check_error.${action.last_check_error}`),
        })}
      </p>
    );
  }
  return (
    <p>
      {action.last_checked_at
        ? t('scheduled_actions.last_check', { when: formatDateTime(action.last_checked_at) })
        : t('scheduled_actions.last_check_never')}
    </p>
  );
}

/**
 * The card's execution block: ONE visible line — the next run of a scheduled
 * routine, the last check of a condition routine — with the later
 * occurrences, the last execution and the counter folded behind a
 * disclosure. The card drops from ~8 always-visible lines to 3 (owner
 * arbitration 2026-08-05).
 */
function ActionScheduleBlock({
  action,
  intlLocale,
  t,
  formatDateTime,
}: {
  action: ScheduledAction;
  intlLocale: string;
  t: Translate;
  formatDateTime: (iso: string | null) => string;
}) {
  // NO fallback on `next_trigger_at`: it is nullable since the recurrence
  // rework (NULL = the series is over), and `new Date(null)` is the EPOCH,
  // which `renderOccurrences` does not filter — a finished routine announced
  // "01/01/1970" as its next run. An absent list renders nothing at all.
  const occurrences = renderOccurrences(
    action.next_occurrences ?? [],
    action.user_timezone,
    intlLocale
  );
  const [next, ...later] = occurrences;
  const clockChangeLabel = t('scheduled_actions.clock_change');

  return (
    <div className="space-y-1.5 text-xs text-muted-foreground">
      {isConditionRoutine(action) ? (
        <LastCheckLine action={action} t={t} formatDateTime={formatDateTime} />
      ) : (
        next && (
          <p>
            {t('scheduled_actions.next_run')}
            {': '}
            <OccurrenceLine run={next} clockChangeLabel={clockChangeLabel} />
          </p>
        )
      )}
      <Disclosure icon={Info} title={t('common.details')}>
        <div className="space-y-1.5 text-xs text-muted-foreground">
          {later.length > 0 && (
            <div>
              <span>{t('scheduled_actions.next_executions')}</span>
              <ul className="mt-0.5 space-y-0.5" role="list">
                {later.map(run => (
                  <li key={run.iso}>
                    <OccurrenceLine run={run} clockChangeLabel={clockChangeLabel} />
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p>
            {t('scheduled_actions.last_execution')}: {formatDateTime(action.last_executed_at)}
          </p>
          {action.execution_count > 0 && (
            <p>
              {t('scheduled_actions.execution_count')}: {action.execution_count}
            </p>
          )}
        </div>
      </Disclosure>
    </div>
  );
}

/**
 * Tone of an action's status pill.
 *
 * Disabled outranks the status: an action that is switched off is inert. The
 * rest comes from the shared lifecycle table — `executing` used to be an
 * `outline`, which read as a neutral chip rather than "running right now".
 */
function getStatusBadgeVariant(action: ScheduledAction): BadgeTone {
  if (!action.is_enabled) return 'secondary';
  // Grey is reserved for INACTIVE elements — and a series with nothing left is
  // exactly that, however "active" its status column still reads.
  if (hasNoFutureLeft(action) && action.status === 'active') return 'secondary';
  return lifecycleTone(action.status);
}

/** What each clock means, said under the question that chose it. */
const MODE_HINT: Record<TriggerKind, string> = {
  time: 'scheduled_actions.studio.time_hint_time',
  condition: 'scheduled_actions.studio.mode_hint_condition',
  webhook: 'scheduled_actions.studio.mode_hint_webhook',
};

/**
 * The first question the form asks (ADR-322): which clock the routine runs on.
 * Everything below it follows the answer — a schedule, a condition the system
 * checks, or another system's signed call (ADR-386) — so two are never asked
 * together. The third clock is offered where the instance offers it, and kept
 * on a routine that already runs on it.
 */
function TriggerModeFields({
  form,
  setForm,
  webhookOffered,
  t,
}: {
  form: FormState;
  setForm: React.Dispatch<React.SetStateAction<FormState>>;
  webhookOffered: boolean;
  t: Translate;
}) {
  return (
    <FormSection icon={Zap} title={t('scheduled_actions.section_trigger')}>
      <div className="space-y-3">
        <Label htmlFor="sa-trigger-kind">{t('scheduled_actions.studio.trigger_kind')}</Label>
        <Select
          value={form.trigger_kind}
          onValueChange={v =>
            setForm(f => ({
              ...f,
              trigger_kind: v as TriggerKind,
              // A routine started by calls never proposes first (ADR-386).
              requires_approval: v === 'webhook' ? false : f.requires_approval,
            }))
          }
        >
          <SelectTrigger id="sa-trigger-kind">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="time">{t('scheduled_actions.studio.kind_time')}</SelectItem>
            <SelectItem value="condition">
              {t('scheduled_actions.studio.kind_condition')}
            </SelectItem>
            {(webhookOffered || form.trigger_kind === 'webhook') && (
              <SelectItem value="webhook">{t('scheduled_actions.studio.kind_webhook')}</SelectItem>
            )}
          </SelectContent>
        </Select>
      </div>
      <p className="text-xs text-muted-foreground">{t(MODE_HINT[form.trigger_kind])}</p>
    </FormSection>
  );
}

/** What the server publishes about the conditions it checks: never a copy typed here. */
interface PublishedConditions {
  /** The check interval of every condition type the server knows, in minutes. */
  checkMinutes: Partial<Record<ConditionType, number>> | undefined;
  /** The health measures a routine may watch, and the ways each may be watched. */
  healthMetrics: Record<string, HealthDirection[]> | undefined;
  /** Most days ahead a birthday routine may announce. */
  birthdayMaxDays: number | undefined;
}

/** The system's clock, as the server applies it: in hours when it checks every few hours. */
function CadenceLine({ minutes, max, t }: { minutes: number; max: number; t: Translate }) {
  const hours = cadenceHours(minutes);
  return (
    <p className="text-xs text-muted-foreground">
      {hours === null
        ? t('scheduled_actions.studio.condition_cadence', { minutes, max })
        : t('scheduled_actions.studio.condition_cadence_hours', { hours, max })}
    </p>
  );
}

/**
 * When a weather routine fires, stated before it is saved (ADR-322 amendment
 * 2026-09-29): nothing for another condition, nor before the server published
 * its rule.
 */
function WeatherRuleHint({
  type,
  rule,
  editing,
  intlLocale,
  t,
}: {
  type: ConditionType;
  rule: WeatherConditionRule | undefined;
  editing: ConditionConfig | null;
  intlLocale: string;
  t: Translate;
}) {
  const sentence =
    type === 'weather_change' && rule ? weatherRuleSentence(rule, editing, intlLocale, t) : null;
  if (!sentence) return null;
  return (
    <p className="text-xs text-muted-foreground" data-testid="weather-rule-hint">
      {sentence}
    </p>
  );
}

/**
 * A watched page's address (ADR-387): typed by the person, read by the system
 * with no model — the hint says what the read can and cannot see.
 */
function PageUrlField({
  form,
  setForm,
  t,
}: {
  form: FormState;
  setForm: React.Dispatch<React.SetStateAction<FormState>>;
  t: Translate;
}) {
  return (
    <div className="space-y-3">
      <Label htmlFor="sa-condition-url">{t('scheduled_actions.studio.page_url')}</Label>
      <Input
        id="sa-condition-url"
        type="url"
        inputMode="url"
        autoComplete="url"
        value={form.condition_url}
        maxLength={PAGE_URL_MAX_CHARS}
        onChange={e => setForm(f => ({ ...f, condition_url: e.target.value }))}
        placeholder={t('scheduled_actions.studio.page_url_ph')}
        aria-describedby="sa-condition-url-hint"
      />
      <p id="sa-condition-url-hint" className="text-xs text-muted-foreground">
        {t('scheduled_actions.studio.page_url_hint')}
      </p>
    </div>
  );
}

/**
 * What a condition routine waits for (ADR-322): the condition, its filter,
 * the last day it watches, and the system's clock stated as the server
 * applies it — before anything is saved.
 */
function ConditionFields({
  form,
  setForm,
  published,
  maxFiresPerDay,
  weatherRule,
  editing,
  intlLocale,
  t,
}: {
  form: FormState;
  setForm: React.Dispatch<React.SetStateAction<FormState>>;
  published: PublishedConditions;
  maxFiresPerDay: number | undefined;
  weatherRule: WeatherConditionRule | undefined;
  editing: ConditionConfig | null;
  intlLocale: string;
  t: Translate;
}) {
  const problem = conditionProblem(form, published.birthdayMaxDays);
  const checkMinutes = published.checkMinutes?.[form.condition_type];
  return (
    <FormSection icon={Radar} title={t('scheduled_actions.section_condition')}>
      <div className="space-y-3">
        <Label htmlFor="sa-condition-type">{t('scheduled_actions.studio.condition_type')}</Label>
        <Select
          value={form.condition_type}
          onValueChange={v => setForm(f => ({ ...f, condition_type: v as ConditionType }))}
        >
          <SelectTrigger id="sa-condition-type">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {offeredConditionTypes(published.checkMinutes).map(type => (
              <SelectItem key={type} value={type}>
                {t(`scheduled_actions.studio.condition.${type}`)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <WeatherRuleHint
          type={form.condition_type}
          rule={weatherRule}
          editing={editing}
          intlLocale={intlLocale}
          t={t}
        />
        <ConditionSourceHint type={form.condition_type} t={t} />
      </div>
      {form.condition_type === 'page_change' && (
        <PageUrlField form={form} setForm={setForm} t={t} />
      )}
      {form.condition_type === 'health_threshold' && (
        <HealthLevelFields
          value={{
            metric: form.condition_metric,
            direction: form.condition_direction,
            level: form.condition_level,
          }}
          onChange={next =>
            setForm(f => ({
              ...f,
              condition_metric: next.metric,
              condition_direction: next.direction,
              condition_level: next.level,
            }))
          }
          metrics={published.healthMetrics}
          t={t}
        />
      )}
      {form.condition_type === 'birthday_upcoming' && (
        <BirthdayDaysField
          value={form.condition_days}
          onChange={days => setForm(f => ({ ...f, condition_days: days }))}
          max={published.birthdayMaxDays}
          t={t}
        />
      )}
      {QUERY_CONDITION_TYPES.includes(form.condition_type) && (
        <div className="space-y-3">
          <Label htmlFor="sa-condition-query">
            {t(`scheduled_actions.studio.query_label.${form.condition_type}`)}
          </Label>
          <Input
            id="sa-condition-query"
            value={form.condition_query}
            maxLength={120}
            onChange={e => setForm(f => ({ ...f, condition_query: e.target.value }))}
            placeholder={t(`scheduled_actions.studio.query_ph.${form.condition_type}`)}
          />
        </div>
      )}
      <div className="space-y-3">
        <Label htmlFor="sa-condition-until">{t('scheduled_actions.studio.watch_until')}</Label>
        <Input
          id="sa-condition-until"
          type="date"
          value={form.condition_until}
          min={todayIso()}
          onChange={e => setForm(f => ({ ...f, condition_until: e.target.value }))}
          aria-describedby="sa-condition-until-hint"
        />
        <p id="sa-condition-until-hint" className="text-xs text-muted-foreground">
          {t('scheduled_actions.studio.watch_until_hint')}
        </p>
      </div>
      {problem && (
        <p className="text-xs text-destructive" role="alert">
          {t(`scheduled_actions.studio.${problem}`, { max: published.birthdayMaxDays })}
        </p>
      )}
      {checkMinutes !== undefined && maxFiresPerDay !== undefined && (
        <CadenceLine minutes={checkMinutes} max={maxFiresPerDay} t={t} />
      )}
    </FormSection>
  );
}

/**
 * What the schedule editor shows of the STORED schedule: its sentence, its
 * runs and whether it is over — none when the routine being edited runs on
 * another clock; its zone, or the browser's for a new routine.
 */
function storedScheduleView(editing: ScheduledAction | null) {
  const stored = editing?.recurrence ? editing : null;
  return {
    timezone: editing?.user_timezone ?? browserTimezone(),
    sentence: stored?.schedule_display,
    occurrences: stored?.next_occurrences,
    finished: stored !== null && stored.next_trigger_at === null,
  };
}

/**
 * The chosen clock's own fields, under the question that chose it: a schedule,
 * a condition the system checks, or the address a call reaches (ADR-322,
 * ADR-386).
 */
function RoutineClockFields({
  form,
  setForm,
  editing,
  published,
  maxFiresPerDay,
  weatherRule,
  limits,
  intlLocale,
  onDrawSecret,
  drawingSecret,
  t,
}: {
  form: FormState;
  setForm: React.Dispatch<React.SetStateAction<FormState>>;
  editing: ScheduledAction | null;
  published: PublishedConditions;
  maxFiresPerDay: number | undefined;
  weatherRule: WeatherConditionRule | undefined;
  limits: RoutineRecurrenceLimits | undefined;
  intlLocale: string;
  onDrawSecret: () => void;
  drawingSecret: boolean;
  t: Translate;
}) {
  if (form.trigger_kind === 'condition') {
    return (
      <ConditionFields
        form={form}
        setForm={setForm}
        published={published}
        maxFiresPerDay={maxFiresPerDay}
        weatherRule={weatherRule}
        editing={editing?.condition_config ?? null}
        intlLocale={intlLocale}
        t={t}
      />
    );
  }
  if (form.trigger_kind === 'webhook') {
    return (
      <RoutineWebhookFields
        webhookUrl={editing?.webhook_url ?? null}
        onDrawSecret={onDrawSecret}
        drawing={drawingSecret}
      />
    );
  }
  // When it runs — the generic editor, mounted with the ROUTINE's caps as the
  // server publishes them. A reminder mounts the same component with its own,
  // which is what makes it generic rather than a routines widget.
  const stored = storedScheduleView(editing);
  return (
    <RoutineScheduleEditor
      limits={limits}
      t={t}
      value={form.recurrence}
      onChange={recurrence => setForm(f => ({ ...f, recurrence }))}
      timezone={stored.timezone}
      idPrefix="sa"
      sentence={stored.sentence}
      occurrences={stored.occurrences}
      finished={stored.finished}
    />
  );
}

/** One routine's card: rank, title, state, actions, schedule and last error. */
function RoutineCard({
  action,
  number,
  intlLocale,
  executing,
  t,
  formatDateTime,
  onExecute,
  onEdit,
  onDuplicate,
  onDelete,
  onToggle,
}: {
  action: ScheduledAction;
  number: number;
  intlLocale: string;
  executing: boolean;
  t: Translate;
  formatDateTime: (iso: string | null) => string;
  onExecute: () => void;
  onEdit: () => void;
  onDuplicate: () => void;
  onDelete: () => void;
  onToggle: () => void;
}) {
  return (
    <div
      id={routineCardId(action.id)}
      tabIndex={-1}
      data-routine-card={action.id}
      className="rounded-lg border bg-background p-4 space-y-1.5 focus:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
    >
      {/* Row 1: Rank + Title + Status + Actions + Toggle */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0 flex-1">
          <RoutineNumberChip
            number={number}
            tone={action.is_enabled ? 'idle' : 'paused'}
            kind={action.trigger_kind ?? 'time'}
            className="shrink-0"
          />
          <span className="sr-only">{t('scheduled_actions.number_aria', { n: number })}</span>
          <span className="font-medium truncate">{action.title}</span>
          <Badge variant={getStatusBadgeVariant(action)} className="shrink-0">
            {statusLabel(action, t)}
          </Badge>
        </div>
        <RowActions
          menuLabel={t('common.actions_for', { name: action.title })}
          actions={[
            // A routine started by calls has nothing to run without a call (ADR-386).
            ...(isWebhookRoutine(action)
              ? []
              : [
                  {
                    key: 'execute',
                    // A condition routine's « test » is a CHECK: it runs only if
                    // something new is there (ADR-322).
                    label: t(
                      isConditionRoutine(action)
                        ? 'scheduled_actions.check_now'
                        : 'scheduled_actions.test_now'
                    ),
                    icon: Play,
                    disabled: executing,
                    onSelect: onExecute,
                  },
                ]),
            { key: 'edit', label: t('common.edit'), icon: Pencil, onSelect: onEdit },
            {
              key: 'duplicate',
              label: t('scheduled_actions.duplicate'),
              icon: Copy,
              onSelect: onDuplicate,
            },
            {
              key: 'delete',
              label: t('common.delete'),
              icon: Trash2,
              tone: 'destructive',
              onSelect: onDelete,
            },
          ]}
        />
        {/* Named, and named with the ROUTINE: a Radix `Switch` is a
          `<button role="switch">`, which jsx-a11y cannot see is anonymous —
          axe reported it `critical`. On a list of several, "switch, on" says
          nothing about what is about to be turned off. */}
        <Switch
          checked={action.is_enabled}
          onCheckedChange={onToggle}
          aria-label={t('scheduled_actions.toggle_aria', { title: action.title })}
        />
      </div>

      {/* Prompt (truncated) */}
      <p className="text-sm text-muted-foreground line-clamp-1">{action.action_prompt}</p>

      {/* The server's sentence: a schedule, or the system's check cadence. */}
      <p className="text-xs text-muted-foreground flex items-center gap-1">
        <Clock className="h-3 w-3" aria-hidden="true" />
        {action.schedule_display}
      </p>

      {/* Where it runs, when it is not Main (ADR-378 amendment 2026-12-18). */}
      <RoutineDiscussionLine discussion={action.target_discussion} />

      <ActionScheduleBlock
        action={action}
        intlLocale={intlLocale}
        t={t}
        formatDateTime={formatDateTime}
      />

      {/* Error message — a signal, never folded */}
      {action.last_error && (
        <p className="text-xs text-destructive line-clamp-1">{action.last_error}</p>
      )}
    </div>
  );
}

/** A routine's status, in words. */
function statusLabel(action: ScheduledAction, t: Translate): string {
  // BEFORE the disabled flag: the executor closes a finished routine
  // (ADR-281), so reading `is_enabled` first would report every ended series
  // as paused — and "it finished" is not "you stopped it".
  if (action.status === 'completed') return t('scheduled_actions.status.finished');
  if (!action.is_enabled) return t('scheduled_actions.status.paused');
  if (action.status === 'error') return t('scheduled_actions.status.error');
  if (action.status === 'executing') return t('scheduled_actions.status.executing');
  // A null trigger means the series is over: saying "active" would be a
  // claim the routine cannot honour. Still needed between the last run and
  // the executor tick that closes the row. A routine started by calls sleeps
  // with a null trigger: it is waiting, not finished (ADR-386).
  if (hasNoFutureLeft(action)) return t('scheduled_actions.status.finished');
  return t('scheduled_actions.status.active');
}

export function ScheduledActionsSettings({ lng }: ScheduledActionsSettingsProps) {
  const { t } = useTranslation(lng);
  const preapprovable = useRoutinePreapprovableServers();
  const intlLocale = getIntlLocale(lng);

  const {
    actions,
    total,
    conditionCheckMinutes,
    conditionMaxFiresPerDay,
    weatherConditionRule,
    healthConditionMetrics,
    birthdayConditionMaxDays,
    recurrenceLimits,
    loading,
    initialLoading,
    week,
    createAction,
    updateAction,
    deleteAction,
    toggleAction,
    executeAction,
    creating,
    updating,
    executing,
  } = useScheduledActions();
  const { drawWebhookSecret, drawingSecret } = useRoutineWebhookSecret();
  const { config: appConfig } = useAppConfig();
  const webhookOffered = capabilityAvailable(appConfig, 'routine_webhooks');
  const { confirm, confirmDialog } = useConfirm();
  // A secret the server just drew, shown this once (ADR-386).
  const [drawnSecret, setDrawnSecret] = useState<RoutineWebhookSecret | null>(null);

  // Dialog states
  const regionRef = useRef<HTMLDivElement>(null);
  const [showCreateDialog, setShowCreateDialog] = useState(false);
  const [editingAction, setEditingAction] = useState<ScheduledAction | null>(null);
  const [deletingActionId, setDeletingActionId] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  // A template starts a NEW routine: offered by « create », never by « duplicate ».
  const [offerTemplates, setOfferTemplates] = useState(false);
  // Where it runs (ADR-378 amendment 2026-12-18): the side discussions, read
  // when a form opens; a save the server would refuse is refused here first.
  const conversationRules = appConfig?.conversations;
  const discussionChoices = useDiscussionChoices(
    conversationRules,
    showCreateDialog || editingAction !== null
  );
  const discussionProblem = discussionChoiceProblem(
    form.discussion,
    conversationRules,
    discussionChoices.discussions
  );
  const saveable = formIsComplete(form, birthdayConditionMaxDays) && discussionProblem === null;

  // Chronological order and rank (ADR-265): computed at the display, from
  // whatever order the API returned — the hub, the briefing and the
  // automation tool read that order and must keep it.
  const numbered = useMemo(() => numberByTriggerTime(actions, intlLocale), [actions, intlLocale]);

  // A chip on the grid takes the reader to the card: scrolled into view and
  // FOCUSED, so the keyboard lands on the routine rather than staying on
  // the grid the reader just left. `scrollIntoView` is absent in jsdom.
  const handleSelectFromTimeline = useCallback((actionId: string) => {
    const card = document.getElementById(routineCardId(actionId));
    if (!card) return;
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
    card.scrollIntoView?.({ block: 'center', behavior: reduced ? 'auto' : 'smooth' });
    card.focus({ preventScroll: true });
  }, []);

  // Format datetime for display
  const formatDateTime = (isoString: string | null) => {
    if (!isoString) return t('scheduled_actions.never_executed');
    try {
      return new Intl.DateTimeFormat(intlLocale, {
        dateStyle: 'short',
        timeStyle: 'short',
      }).format(new Date(isoString));
    } catch {
      return isoString;
    }
  };

  // Open create dialog
  const handleOpenCreate = () => {
    setForm(EMPTY_FORM);
    setOfferTemplates(true);
    setShowCreateDialog(true);
  };

  // Open edit dialog
  const handleOpenEdit = (action: ScheduledAction) => {
    setForm(formStateFromAction(action));
    setEditingAction(action);
  };

  /**
   * Open the CREATION dialog prefilled from an existing routine.
   *
   * Nothing is written yet: the reader lands on a form they can adjust before
   * saving — the point being to decline a routine (week/weekend,
   * personal/professional), which almost always means changing a day or an
   * hour first. Execution state (counters, last error, status) is deliberately
   * not carried: the creation payload has no place for it, and a copy has run
   * zero times.
   */
  const handleOpenDuplicate = (action: ScheduledAction) => {
    const source = formStateFromAction(action);
    setForm({
      ...source,
      title: duplicateTitle(source.title, t('scheduled_actions.duplicate_suffix')),
    });
    setOfferTemplates(false);
    setShowCreateDialog(true);
  };

  /**
   * One word for a saved routine: the secret's dialog when the save drew one
   * (it IS the confirmation — a toast would sit over its title), else a toast.
   */
  const confirmSaved = (drawn: RoutineWebhookSecret | null, savedKey: string) => {
    if (drawn) setDrawnSecret(drawn);
    else toast.success(t(savedKey));
  };

  // Save (create or update)
  const handleSave = async () => {
    if (!saveable) return;
    const conditionConfig = buildConditionConfig(form, editingAction?.condition_config ?? null);

    try {
      if (editingAction) {
        const update = buildUpdatePayload(form, editingAction, conditionConfig);
        if (Object.keys(update).length > 0) {
          const updated = await updateAction(editingAction.id, update);
          // A routine moved onto calls is answered with its secret, once.
          confirmSaved(drawnSecretOf(updated), 'scheduled_actions.edit_success');
        }
        setEditingAction(null);
      } else {
        const created = await createAction(buildCreatePayload(form, conditionConfig));
        setShowCreateDialog(false);
        confirmSaved(drawnSecretOf(created), 'scheduled_actions.create_success');
      }
    } catch (error) {
      toast.error(saveErrorMessage(error, Boolean(editingAction), t));
    }
  };

  /**
   * Draw a new secret for the routine being edited, once confirmed: the old
   * one stops working at once, so the sender must be given the new one.
   */
  const handleDrawSecret = async () => {
    if (!editingAction) return;
    const confirmed = await confirm({
      title: t('scheduled_actions.webhook.draw_confirm_title'),
      description: t('scheduled_actions.webhook.draw_confirm_description'),
      confirmLabel: t('scheduled_actions.webhook.draw_confirm'),
    });
    if (!confirmed) return;
    try {
      setDrawnSecret((await drawWebhookSecret(editingAction.id)) ?? null);
    } catch {
      toast.error(t('scheduled_actions.webhook.draw_failed'));
    }
  };

  // Delete
  const handleDelete = async () => {
    if (!deletingActionId) return;
    try {
      await deleteAction(deletingActionId);
      toast.success(t('scheduled_actions.delete_success'));
      // Take focus back into the panel: Radix restores it to the trigger the
      // dialog was opened from, and that trigger is inside the row this
      // deletion just removed — leaving the keyboard user on <body>.
      regionRef.current?.focus();
    } catch {
      toast.error(t('scheduled_actions.error_delete'));
    }
    setDeletingActionId(null);
  };

  // Toggle
  const handleToggle = async (action: ScheduledAction) => {
    try {
      const result = await toggleAction(action.id);
      if (result) {
        toast.success(
          result.is_enabled
            ? t('scheduled_actions.toggle_enabled')
            : t('scheduled_actions.toggle_disabled')
        );
      }
    } catch {
      toast.error(t('scheduled_actions.error_update'));
    }
  };

  // Execute now — or, for a condition routine, check now
  const handleExecute = async (action: ScheduledAction) => {
    try {
      await executeAction(action.id);
      toast.success(
        t(
          isConditionRoutine(action)
            ? 'scheduled_actions.check_now_launched'
            : 'scheduled_actions.test_now_launched'
        )
      );
    } catch {
      toast.error(t('scheduled_actions.error_execute'));
    }
  };

  // Form dialog content (shared between create and edit); the ready-made
  // routines are offered by the creation of a new one alone (lot 13).
  const formDialog = (
    isOpen: boolean,
    onClose: () => void,
    titleKey: string,
    templatesOffered: boolean
  ) => (
    <Dialog open={isOpen} onOpenChange={open => !open && onClose()}>
      {/* The recurrence editor made this form tall: two questions, a weekday
          row, an end rule and a summary. `DialogContent` does not scroll on its
          own — every rich dialog here constrains its height (`dvh`, so the
          mobile browser bars are accounted for) and scrolls inside. */}
      <DialogContent className="sm:max-w-[480px] max-h-[85dvh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t(titleKey)}</DialogTitle>
          <DialogDescription>{t('scheduled_actions.settings.description')}</DialogDescription>
        </DialogHeader>

        {/* Named groups rather than one column of inputs: what to do, which
            clock it runs on (ADR-322: asked FIRST, since everything below
            follows the answer), that clock's fields, and how it runs. Each
            title on its band, the generic schedule editor's included (owner
            request 2026-12-18): the groups of a long form must read apart. */}
        <FormSectionBands>
          <div className="space-y-6 py-4">
            <FormSection icon={PencilLine} title={t('scheduled_actions.section_what')}>
              <RoutineTemplatePicker
                offered={templatesOffered}
                form={form}
                setForm={setForm}
                today={todayIso()}
                t={t}
              />
              <div className="space-y-3">
                <Label htmlFor="sa-title">{t('scheduled_actions.field_title')}</Label>
                <Input
                  id="sa-title"
                  value={form.title}
                  onChange={e => setForm(f => ({ ...f, title: e.target.value }))}
                  maxLength={200}
                  placeholder={t('scheduled_actions.field_title_placeholder')}
                />
              </div>

              <div className="space-y-3">
                <Label htmlFor="sa-prompt">{t('scheduled_actions.field_prompt')}</Label>
                <Textarea
                  id="sa-prompt"
                  value={form.action_prompt}
                  onChange={e => setForm(f => ({ ...f, action_prompt: e.target.value }))}
                  maxLength={2000}
                  rows={3}
                  placeholder={t('scheduled_actions.prompt_placeholder')}
                />
              </div>
            </FormSection>

            <TriggerModeFields
              form={form}
              setForm={setForm}
              webhookOffered={webhookOffered}
              t={t}
            />

            <RoutineClockFields
              form={form}
              setForm={setForm}
              editing={editingAction}
              published={{
                checkMinutes: conditionCheckMinutes,
                healthMetrics: healthConditionMetrics,
                birthdayMaxDays: birthdayConditionMaxDays,
              }}
              maxFiresPerDay={conditionMaxFiresPerDay}
              weatherRule={weatherConditionRule}
              limits={recurrenceLimits}
              intlLocale={intlLocale}
              onDrawSecret={() => void handleDrawSecret()}
              drawingSecret={drawingSecret}
              t={t}
            />

            {/* Where it runs: asked after the whole « when » — its question
                and that clock's own fields — never between the two. */}
            <RoutineDiscussionField
              idPrefix="sa"
              value={form.discussion}
              onChange={discussion => setForm(f => ({ ...f, discussion }))}
              discussions={discussionChoices.discussions}
              loading={discussionChoices.loading}
              unavailable={discussionChoices.unavailable}
              truncated={discussionChoices.truncated}
              rules={conversationRules}
              problem={discussionProblem}
            />

            <FormSection icon={Play} title={t('scheduled_actions.section_execution')}>
              {/* How the routine reaches its owner: it asks first (N-07), or it
                runs and only notifies of something new — never both. */}
              <RoutineDeliveryFields
                idPrefix="sa"
                approvalUnavailable={form.trigger_kind === 'webhook'}
                requiresApproval={form.requires_approval}
                notifyOnlyWhenNew={form.notify_only_when_new}
                onChange={delivery => setForm(f => ({ ...f, ...delivery }))}
              />
              {/* Same choice as a ticket's, same words: nobody is there to steer
                a plan when a routine fires, so the loop is the default. */}
              <ExecutionModeField
                id="sa-mode"
                value={form.execution_mode}
                onChange={mode => setForm(f => ({ ...f, execution_mode: mode }))}
              />
              <RoutineMcpPreapprovalField
                id="sa-mcp"
                value={form.mcp_preapproved_servers}
                servers={preapprovable}
                onChange={next => setForm(f => ({ ...f, mcp_preapproved_servers: next }))}
              />
            </FormSection>
          </div>
        </FormSectionBands>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={handleSave} isLoading={creating || updating} disabled={!saveable}>
            {t('common.save')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );

  return (
    <SettingsSection
      value="scheduled-actions"
      title={t('scheduled_actions.settings.title')}
      description={t('scheduled_actions.settings.description')}
      icon={CalendarClock}
    >
      {/* A stable focus anchor for a panel whose rows DISAPPEAR under the
          reader. Radix returns focus to the trigger the delete dialog opened
          from; that trigger lived inside the removed row, so focus falls to
          <body> and the keyboard user restarts at the top of the settings
          page. `-1` adds no tab stop — it only makes this container a legal
          destination for a deliberate `.focus()`, and it outlives every row,
          the empty state included. */}
      <div
        ref={regionRef}
        tabIndex={-1}
        data-routines-region
        aria-busy={loading}
        className="focus:outline-none"
      >
        {/* Header with count and add button */}
        <div className="flex items-center justify-between mb-4">
          <p className="text-sm text-muted-foreground">
            {total > 0 ? `${total} ${t('scheduled_actions.settings.count', { count: total })}` : ''}
          </p>
          <Button size="sm" onClick={handleOpenCreate}>
            <Plus className="h-4 w-4 mr-1" />
            {t('scheduled_actions.create')}
          </Button>
        </div>

        {/* The FIRST load only. A poll raises `loading` again every 30 s, and
            swapping the cards for a spinner then would unmount them — the open
            disclosures, the grid fold and the keyboard focus with them. */}
        {initialLoading && (
          <div className="flex justify-center py-8">
            <LoadingSpinner className="h-6 w-6" />
          </div>
        )}

        {/* Empty state */}
        {!initialLoading && actions.length === 0 && (
          <EmptyState
            icon={CalendarClock}
            title={t('scheduled_actions.empty')}
            description={t('scheduled_actions.empty_hint')}
          />
        )}

        {/* The week stays folded until requested, keeping the action list in view. */}
        {!initialLoading && numbered.length > 0 && (
          <Disclosure
            surface="nested"
            icon={CalendarRange}
            title={t('scheduled_actions.timeline.title')}
            description={t('scheduled_actions.timeline.description')}
            badge={total}
            className="mb-4"
          >
            <ScheduledActionsTimeline
              lng={lng}
              numbered={numbered}
              week={week}
              onSelect={handleSelectFromTimeline}
            />
          </Disclosure>
        )}

        {/* Action cards, in trigger-time order, each carrying its rank */}
        {!initialLoading && numbered.length > 0 && (
          <div className="space-y-3">
            {numbered.map(({ action, number }) => (
              <RoutineCard
                key={action.id}
                action={action}
                number={number}
                intlLocale={intlLocale}
                executing={executing}
                t={t}
                formatDateTime={formatDateTime}
                onExecute={() => void handleExecute(action)}
                onEdit={() => handleOpenEdit(action)}
                onDuplicate={() => handleOpenDuplicate(action)}
                onDelete={() => setDeletingActionId(action.id)}
                onToggle={() => void handleToggle(action)}
              />
            ))}
          </div>
        )}
      </div>

      {/* Create dialog */}
      {formDialog(
        showCreateDialog,
        () => setShowCreateDialog(false),
        'scheduled_actions.create',
        offerTemplates
      )}

      {/* Edit dialog */}
      {formDialog(
        editingAction !== null,
        () => setEditingAction(null),
        'scheduled_actions.edit_title',
        false
      )}

      {/* Delete confirmation */}
      <AlertDialog
        open={deletingActionId !== null}
        onOpenChange={open => !open && setDeletingActionId(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('scheduled_actions.confirm_delete_title')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('scheduled_actions.confirm_delete_description')}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={handleDelete} variant="destructive">
              {t('common.delete')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      {confirmDialog}
      <RoutineWebhookSecretDialog drawn={drawnSecret} onClose={() => setDrawnSecret(null)} />
    </SettingsSection>
  );
}
