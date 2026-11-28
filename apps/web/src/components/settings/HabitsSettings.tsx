'use client';

/**
 * HabitsSettings — the learned-habits control surface (ADR-214).
 *
 * The control ships BEFORE any proactive consumption: everything the
 * detectors learned is visible here (rhythm profile per day class + discrete
 * habit rows), honest about its state (learning / sparse / diffuse / none —
 * never an invented habit), and reversible end to end (pause, block =
 * never-relearn tombstone, delete one, forget everything, master toggle).
 *
 * Row actions follow ADR-208 (`RowActions`), statuses take their tone from
 * `lib/status-tone.ts` (paused/blocked are INACTIVE → grey, told apart by
 * label), bulk destruction is solid red behind an explicit confirm
 * (ADR-207). Renders nothing when the instance flag is off.
 *
 * Laid out like the other settings sections (owner, 2026-10-03): the master
 * switch row, then one `Disclosure` per block, each with its theme icon and
 * its count — the learned habits OPEN (what the reader came to correct), the
 * rhythm and the candidates under observation folded, their caption still
 * readable while closed.
 */

import {
  Activity,
  CircleSlash,
  Flame,
  ListChecks,
  Pause,
  Play,
  RefreshCw,
  Repeat,
  Telescope,
  Trash2,
} from '@/lib/icons';
import { useState } from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { EmptyState } from '@/components/ui/empty-state';
import { HabitExplanation } from '@/components/settings/HabitExplanation';
import { Label } from '@/components/ui/label';
import { RetryButton } from '@/components/ui/retry-button';
import { RowActions } from '@/components/ui/row-actions';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Switch } from '@/components/ui/switch';
import { weekdayName } from '@/lib/habit-labels';
import { lifecycleTone } from '@/lib/status-tone';
import { useAppConfig } from '@/hooks/useAppConfig';
import { capabilityAvailable, capabilityMounted } from '@/lib/capability-availability';
import { useConfirm } from '@/components/ui/use-confirm';
import {
  formatWindow,
  habitIntentOf,
  useHabits,
  type Habit,
  type HabitCandidate,
  type HabitsOverview,
  type HabitsProfileClass,
  type HabitStatus,
} from '@/hooks/useHabits';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { BaseSettingsProps } from '@/types/settings';

export function HabitsSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  // What was learned is a RECORD: the section stays under the deployment
  // flag. Recomputing is an ACT, and its route refuses once the operator
  // switched the habits off.
  const flagOn = capabilityMounted(config, 'habits');
  const learns = capabilityAvailable(config, 'habits');
  const {
    overview,
    loading,
    refreshing,
    unavailable,
    loadError,
    refetch,
    setStatus,
    remove,
    removeAll,
    setEnabled,
    recompute,
  } = useHabits(flagOn);
  const { confirm, confirmDialog } = useConfirm();
  // Pending state of the bulk destruction: `<Button isLoading>` is the
  // design-system contract for an in-flight action (never a removed one).
  const [forgetting, setForgetting] = useState(false);
  const [recomputing, setRecomputing] = useState(false);

  if (!flagOn || unavailable) return null;

  const enabled = overview?.habits_enabled ?? true;

  const handleToggle = async (value: boolean) => {
    const ok = await setEnabled(value);
    if (!ok) toast.error(t('common.error'));
  };

  const handleStatus = async (habit: Habit, status: HabitStatus) => {
    const ok = await setStatus(habit.id, status);
    if (!ok) toast.error(t('common.error'));
  };

  const handleDelete = async (habit: Habit) => {
    const ok = await remove(habit.id);
    if (!ok) toast.error(t('common.error'));
  };

  const handleRecompute = async () => {
    setRecomputing(true);
    const ok = await recompute();
    setRecomputing(false);
    if (ok) toast.success(t('settings.habits.recompute_done'));
    else toast.error(t('common.error'));
  };

  const handleForgetAll = async () => {
    const confirmed = await confirm({
      title: t('settings.habits.forget_all_title'),
      description: t('settings.habits.forget_all_description'),
      confirmLabel: t('settings.habits.forget_all_confirm'),
    });
    if (!confirmed) return;
    setForgetting(true);
    const outcome = await removeAll();
    setForgetting(false);
    if (outcome === 'complete') toast.success(t('settings.habits.forget_all_done'));
    else if (outcome === 'partial') toast.warning(t('settings.habits.forget_all_partial'));
    else toast.error(t('common.error'));
  };

  const content = (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <Label htmlFor="habits-enabled" className="text-sm font-medium">
            {t('settings.habits.enabled_label')}
          </Label>
          <p className="text-xs leading-relaxed text-muted-foreground">
            {t('settings.habits.enabled_hint')}
          </p>
        </div>
        <Switch id="habits-enabled" checked={enabled} onCheckedChange={v => void handleToggle(v)} />
      </div>

      {loadError ? (
        <div className="flex items-center gap-3">
          <p className="text-sm text-muted-foreground">{t('common.error')}</p>
          {/* Room on the right for the spinner its read shows. */}
          <RetryButton
            variant="link"
            className="h-auto p-0 pr-3"
            busy={loading || refreshing}
            onRetry={refetch}
          >
            {t('common.retry')}
          </RetryButton>
        </div>
      ) : (
        enabled &&
        overview && (
          <HabitsOverviewBody
            lng={lng}
            overview={overview}
            onStatus={(habit, status) => void handleStatus(habit, status)}
            onDelete={habit => void handleDelete(habit)}
            forgetting={forgetting}
            recomputing={recomputing}
            onRecompute={learns ? () => void handleRecompute() : undefined}
            onForgetAll={() => void handleForgetAll()}
          />
        )
      )}
      {confirmDialog}
    </div>
  );

  return (
    <SettingsSection
      value="habits"
      title={t('settings.habits.title')}
      description={t('settings.habits.description')}
      icon={Repeat}
    >
      {content}
    </SettingsSection>
  );
}

function HabitsOverviewBody({
  lng,
  overview,
  forgetting,
  recomputing,
  onStatus,
  onDelete,
  onRecompute,
  onForgetAll,
}: {
  lng: Language;
  overview: HabitsOverview;
  forgetting: boolean;
  recomputing: boolean;
  onStatus: (habit: Habit, status: HabitStatus) => void;
  onDelete: (habit: Habit) => void;
  /** Absent where the instance no longer learns: the act is not offered. */
  onRecompute?: () => void;
  onForgetAll: () => void;
}) {
  const { t, i18n } = useTranslation(lng);
  return (
    <>
      {/* Streak block (Lot 1-A4): rendered only when a run is CURRENT —
          a broken streak is not a fact worth a permanent banner. */}
      {overview.streak.current > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-background px-4 py-3">
          <Flame className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          <span className="text-sm font-semibold text-foreground">
            {t('settings.habits.streak_current', { count: overview.streak.current })}
          </span>
          {overview.streak.milestone_reached !== null && (
            <Badge variant="default">
              {t('settings.habits.streak_badge', { days: overview.streak.milestone_reached })}
            </Badge>
          )}
          <span className="text-xs text-muted-foreground">
            {overview.streak.next_milestone !== null
              ? t('settings.habits.streak_meta', {
                  longest: overview.streak.longest,
                  next: overview.streak.next_milestone,
                })
              : t('settings.habits.streak_meta_final', { longest: overview.streak.longest })}
          </span>
        </div>
      )}
      <Disclosure
        surface="nested"
        icon={ListChecks}
        title={t('settings.habits.rows_title')}
        badge={overview.habits.length}
        badgeClassName={countTone(overview.habits.length)}
        defaultOpen
      >
        {overview.habits.length > 0 ? (
          <ul className="space-y-1" role="list">
            {overview.habits.map(habit => (
              <HabitRow
                key={habit.id}
                lng={lng}
                habit={habit}
                onStatus={status => onStatus(habit, status)}
                onDelete={() => onDelete(habit)}
              />
            ))}
          </ul>
        ) : (
          <EmptyState icon={Repeat} description={t('settings.habits.rows_empty')} />
        )}
        {/* The chat suggestion depends on an instance flag the learning does
            not (ADR-184): say so rather than let the person wait for an
            offer that cannot come. */}
        {overview.chat_suggestions_enabled === false && (
          <p className="mt-2 text-px-11 text-muted-foreground">
            {t('settings.habits.chat_suggestions_off')}
          </p>
        )}
      </Disclosure>

      {/* Folded: the caption under the title (when it was computed, how many
          days were active) is what the reader scans while it is closed. */}
      <Disclosure
        surface="nested"
        icon={Activity}
        title={t('settings.habits.rhythm_title')}
        description={rhythmCaption(t, i18n.language, overview)}
      >
        <div className="space-y-2">
          <ClassRhythmLine
            lng={lng}
            labelKey="settings.habits.weekday_label"
            rhythm={overview.profile.weekday}
          />
          <ClassRhythmLine
            lng={lng}
            labelKey="settings.habits.weekend_label"
            rhythm={overview.profile.weekend}
          />
        </div>
      </Disclosure>

      {(overview.candidates.length > 0 || overview.candidates_more > 0) && (
        <Disclosure
          surface="nested"
          icon={Telescope}
          title={t('settings.habits.observing_title')}
          // The exact total: the rows shown plus the ones the cap folded.
          badge={overview.candidates.length + overview.candidates_more}
          badgeClassName={countTone(overview.candidates.length + overview.candidates_more)}
        >
          <ul className="space-y-1" role="list">
            {overview.candidates.map(candidate => (
              <CandidateRow key={candidate.key} lng={lng} candidate={candidate} />
            ))}
          </ul>
          {overview.candidates_more > 0 && (
            <p className="mt-1 text-px-11 text-muted-foreground">
              {t('settings.habits.candidates_more', { count: overview.candidates_more })}
            </p>
          )}
        </Disclosure>
      )}

      {/* Section actions on one row, same geometry (ADR-207): the themed CTA
          left of the solid-red bulk destruction — owner arbitration 2026-08-05.
          The extra top padding separates actions from data (owner screenshot
          feedback: the row sat too close to the last heatmap). */}
      <div className="flex flex-wrap items-center gap-2 pt-2">
        {onRecompute && (
          <Button
            type="button"
            variant="default"
            size="sm"
            isLoading={recomputing}
            onClick={onRecompute}
          >
            <RefreshCw className="mr-1.5 h-4 w-4" aria-hidden="true" />
            {t('settings.habits.recompute_label')}
          </Button>
        )}
        <Button
          type="button"
          variant="destructive"
          size="sm"
          isLoading={forgetting}
          onClick={onForgetAll}
        >
          <Trash2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
          {t('settings.habits.forget_all_label')}
        </Button>
      </div>
    </>
  );
}

/** A count that holds something reads tinted; an empty one stays neutral. */
function countTone(count: number): string | undefined {
  return count > 0 ? 'bg-primary/15 text-primary' : undefined;
}

/** The rhythm block's caption: when the profile was computed and how many
 * days were active, or the honest "still learning" before the first compute. */
function rhythmCaption(
  t: ReturnType<typeof useTranslation>['t'],
  locale: string,
  overview: HabitsOverview
): string {
  const { computed_at: computedAt, active_days_fraction: activeDays } = overview.profile;
  if (!computedAt) return t('settings.habits.verdict.insufficient');
  const computed = t('settings.habits.computed_at', {
    date: new Intl.DateTimeFormat(locale, {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(computedAt)),
  });
  if (activeDays <= 0) return computed;
  const active = t('settings.habits.active_days_caption', {
    percent: Math.round(activeDays * 100),
  });
  return `${computed} · ${active}`;
}

/** A recurrence signature is one or more domain keys joined by "+"; the
 * person reads them in their language through the register's own domain
 * vocabulary (`treatments.domains.*`, ADR-263), never as raw keys. A key the
 * vocabulary does not carry falls back to itself rather than to nothing. */
function domainsLabel(t: ReturnType<typeof useTranslation>['t'], key: string): string {
  return key
    .split('+')
    .map(domain => t(`treatments.domains.${domain}`, { defaultValue: domain }))
    .join(' + ');
}

/** One recurrence signature under observation: the domains, then either the
 * quantified progress toward the ENFORCED existence gate (published by the
 * backend — ADR-184) or, once volume is there, the consistency-forming state
 * (the remaining bars — days over two weeks, a recent ask, ADR-375 — are not a
 * linear progress; pretending otherwise would be a lie). */
function CandidateRow({ lng, candidate }: { lng: Language; candidate: HabitCandidate }) {
  const { t } = useTranslation(lng);
  const volumeReached = candidate.observed_days >= candidate.required_days;
  return (
    <li className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-card px-3 py-2">
      <span className="min-w-0 flex-1 truncate text-sm font-medium">
        {domainsLabel(t, candidate.key)}
        {candidate.origin === 'seed' && (
          <span className="ml-2 text-px-11 font-normal text-muted-foreground">
            {t('settings.habits.candidate_origin_seed')}
          </span>
        )}
      </span>
      {volumeReached ? (
        <span className="text-xs text-muted-foreground">
          {t('settings.habits.candidate_forming')}
        </span>
      ) : (
        <ObservationProgress
          observed={candidate.observed_days}
          required={candidate.required_days}
          caption={t('settings.habits.candidate_caption', {
            observed: candidate.observed_days,
            required: candidate.required_days,
          })}
          ariaLabel={t('settings.habits.candidate_aria')}
        />
      )}
    </li>
  );
}

function ClassRhythmLine({
  lng,
  labelKey,
  rhythm,
}: {
  lng: Language;
  labelKey: string;
  rhythm: HabitsProfileClass;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-1 rounded-lg border border-border bg-card p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{t(labelKey)}</span>
        {rhythm.verdict === 'windows' ? (
          rhythm.windows.map(window => (
            <Badge key={`${window.start_hour}-${window.end_hour}`} variant="default">
              {formatWindow(window)}
            </Badge>
          ))
        ) : rhythm.verdict === 'insufficient' ? (
          <UnlockProgress lng={lng} rhythm={rhythm} />
        ) : (
          <span className="text-sm text-muted-foreground">
            {t(`settings.habits.verdict.${rhythm.verdict}`)}
          </span>
        )}
      </div>
      {/* C-02 (ADR-184): the enforced bar is published, not just applied —
          shown on the `none` verdict, where it answers "why nothing?". The
          Wilson floor makes it class-dependent (weekends need more). */}
      {rhythm.verdict === 'none' && rhythm.effective_presence_min < 1 && (
        <p className="text-xs text-muted-foreground tabular-nums">
          {t('settings.habits.effective_bar', {
            pct: Math.round(rhythm.effective_presence_min * 100),
          })}
        </p>
      )}
      <RhythmHeatmap lng={lng} bins={rhythm.bin_presence} />
    </div>
  );
}

/** 24-slot activity heatmap — the distribution-level truth that stays
 * visible even when no window is claimable (a `none` verdict says "no fixed
 * hours", the heatmap shows WHERE presence spreads anyway). Intensity is
 * normalized to the strongest slot: a description, never a threshold claim.
 * The hour axis below is exact by construction: five equidistant labels over
 * 24 slots land on 0/6/12/18/24. Renders nothing when there is no presence. */
function RhythmHeatmap({ lng, bins }: { lng: Language; bins: number[] }) {
  const { t } = useTranslation(lng);
  const max = Math.max(0, ...bins);
  if (max <= 0) return null;
  return (
    <div className="max-w-xs space-y-0.5">
      <div
        role="img"
        aria-label={t('settings.habits.heatmap_aria')}
        className="flex h-2 items-stretch gap-px"
      >
        {bins.slice(0, 24).map((value, hour) => (
          <span
            key={hour}
            title={`${String(hour).padStart(2, '0')}:00`}
            className="min-w-0 flex-1 rounded-[1px] bg-primary"
            style={{ opacity: value > 0 ? 0.15 + 0.85 * (value / max) : 0.04 }}
          />
        ))}
      </div>
      <div
        aria-hidden="true"
        className="flex justify-between text-px-9 leading-none tracking-tight text-muted-foreground tabular-nums"
      >
        <span>00</span>
        <span>06</span>
        <span>12</span>
        <span>18</span>
        <span>24</span>
      </div>
    </div>
  );
}

/** Counter + thin bar for a published observation threshold (StarterChecklist
 * progressbar pattern) — the required value always comes from the backend
 * (ADR-184), never re-declared here. Shared by the rhythm unlock and the
 * recurrence candidates. */
function ObservationProgress({
  observed,
  required,
  caption,
  ariaLabel,
}: {
  observed: number;
  required: number;
  caption: string;
  ariaLabel: string;
}) {
  const safeRequired = Math.max(1, Math.round(required));
  const safeObserved = Math.min(Math.round(observed), safeRequired);
  const pct = Math.min(100, Math.round((safeObserved / safeRequired) * 100));
  return (
    <span
      role="progressbar"
      aria-valuenow={safeObserved}
      aria-valuemin={0}
      aria-valuemax={safeRequired}
      aria-label={ariaLabel}
      className="inline-flex items-center gap-2"
    >
      <span className="h-1.5 w-24 overflow-hidden rounded-full bg-muted" aria-hidden="true">
        <span className="block h-full rounded-full bg-primary" style={{ width: `${pct}%` }} />
      </span>
      <span className="text-xs text-muted-foreground tabular-nums">{caption}</span>
    </span>
  );
}

/** Quantified unlock state for the rhythm's 'still learning' verdict. */
function UnlockProgress({ lng, rhythm }: { lng: Language; rhythm: HabitsProfileClass }) {
  const { t } = useTranslation(lng);
  const observed = Math.min(Math.round(rhythm.n_eff), Math.round(rhythm.required_n_eff));
  const required = Math.max(1, Math.round(rhythm.required_n_eff));
  return (
    <ObservationProgress
      observed={observed}
      required={required}
      caption={t('settings.habits.progress_caption', { observed, required })}
      ariaLabel={t('settings.habits.progress_aria')}
    />
  );
}

/** Human label of one habit row, from its kind + key + payload. */
function habitLabel(
  t: ReturnType<typeof useTranslation>['t'],
  locale: string,
  habit: Habit
): string {
  if (habit.kind === 'active_window') {
    const [dayClass, part] = habit.key.split(':');
    const windows = Array.isArray(habit.payload.windows)
      ? (habit.payload.windows as { start_hour: number; end_hour: number }[])
          .map(w => formatWindow({ ...w, presence: 0 }))
          .join(', ')
      : '';
    return t('settings.habits.row.active_window', {
      dayClass: t(`settings.habits.class.${dayClass ?? 'weekday'}`),
      part: t(`settings.habits.part.${part ?? 'morning'}`),
      windows,
    });
  }
  const usualIntent = habitIntentOf(habit.payload.usual_intent);
  const values = { domains: domainsLabel(t, habit.key), cadence: needCadence(t, locale, habit) };
  // Q4: the ledger's dominant request opens the row when it learned one
  // (« Search · Emails — Monday to Friday »).
  return (
    usualIntent
      ? t('settings.habits.row.recurring_need_with_intent', {
          ...values,
          intent: t(`settings.habits.intent.${usualIntent}`),
        })
      : t('settings.habits.row.recurring_need', values)
  ).trim();
}

/** When a recurring need is asked (ADR-375): any day, working days, or one weekday. */
function needCadence(
  t: ReturnType<typeof useTranslation>['t'],
  locale: string,
  habit: Habit
): string {
  const weekday = typeof habit.payload.weekday === 'number' ? habit.payload.weekday : null;
  if (habit.payload.cadence === 'weekly' && weekday !== null) {
    return t('settings.habits.cadence.weekly', { day: weekdayName(locale, weekday) });
  }
  return t(
    `settings.habits.cadence.${habit.payload.cadence === 'weekdays' ? 'weekdays' : 'daily'}`
  );
}

const NEED_PARTS = new Set(['morning', 'afternoon', 'evening', 'night']);

/** What a recurring need rests on: its days among the days of use, and when it is asked. */
function needCaption(t: ReturnType<typeof useTranslation>['t'], habit: Habit): string | null {
  if (habit.kind !== 'recurring_request') return null;
  const { distinct_days: days, active_days: active, part_of_day: part } = habit.payload;
  const facts: string[] = [];
  if (typeof days === 'number' && typeof active === 'number') {
    facts.push(t('settings.habits.need_caption', { days, active }));
  }
  if (typeof part === 'string' && NEED_PARTS.has(part)) {
    facts.push(t(`settings.habits.usually.${part}`));
  }
  return facts.length > 0 ? facts.join(' · ') : null;
}

function HabitRow({
  lng,
  habit,
  onStatus,
  onDelete,
}: {
  lng: Language;
  habit: Habit;
  onStatus: (status: HabitStatus) => void;
  onDelete: () => void;
}) {
  const { t, i18n } = useTranslation(lng);
  const label = habitLabel(t, i18n.language, habit);
  const caption = needCaption(t, habit);
  return (
    <li className="rounded-lg border border-border bg-card px-3 py-2">
      <div className="flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium" title={label}>
            {label}
          </p>
          {caption && <p className="text-px-11 text-muted-foreground">{caption}</p>}
          <p className="text-px-11 text-muted-foreground">
            {t('settings.habits.signals_caption', {
              positive: habit.positive_signals,
              negative: habit.negative_signals,
            })}
          </p>
        </div>
        <Badge variant={lifecycleTone(habit.status)}>
          {t(`settings.habits.status.${habit.status}`)}
        </Badge>
        <RowActions
          menuLabel={t('common.actions_for', { name: label })}
          actions={[
            habit.status === 'paused' || habit.status === 'blocked'
              ? {
                  key: 'resume',
                  label: t('settings.habits.resume_label'),
                  icon: Play,
                  onSelect: () => onStatus('active'),
                }
              : {
                  key: 'pause',
                  label: t('settings.habits.pause_label'),
                  icon: Pause,
                  onSelect: () => onStatus('paused'),
                },
            ...(habit.status !== 'blocked'
              ? [
                  {
                    key: 'block',
                    label: t('settings.habits.block_label'),
                    icon: CircleSlash,
                    onSelect: () => onStatus('blocked'),
                  },
                ]
              : []),
            {
              key: 'delete',
              label: t('settings.habits.delete_label'),
              icon: Trash2,
              tone: 'destructive',
              onSelect: onDelete,
            },
          ]}
        />
      </div>
      <HabitExplanation lng={lng} habitId={habit.id} />
    </li>
  );
}
