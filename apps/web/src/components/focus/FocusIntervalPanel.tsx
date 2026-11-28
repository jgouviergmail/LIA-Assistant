'use client';

import { useState, type ReactNode } from 'react';
import { Play, Pause, Check, Timer, Target, Pencil, type LucideIcon } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Disclosure } from '@/components/ui/disclosure';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { SectionHeader } from '@/components/ui/section-header';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { FocusController } from '@/hooks/useFocus';
import { usePressedButton } from '@/hooks/usePressedButton';
import type { FocusInterval, FocusPhase, FocusPreparationSeed } from '@/types/focus';
import { FocusCoach, focusCoachOffered } from './FocusCoach';
import { FocusDial, dialShare } from './FocusDial';
import { FocusRecap } from './FocusRecap';
import { FocusSound } from './FocusSound';
import { FocusStage } from './FocusStage';
import { intervalRemainingSeconds, formatFocusTime } from '@/lib/focus/clock';

interface SessionProps {
  interval: FocusInterval;
  focus: FocusController;
  ownerId: string;
  lng: Language;
}
const PHASE_VIEW: Record<
  FocusPhase,
  { step: 0 | 1 | 2; label: string; icon: LucideIcon; terminal: boolean }
> = {
  prepared: { step: 0, label: 'ready', icon: Target, terminal: false },
  active: { step: 1, label: 'working', icon: Timer, terminal: false },
  paused: { step: 1, label: 'paused', icon: Pause, terminal: false },
  ended: { step: 2, label: 'reflect', icon: Check, terminal: true },
  stopped: { step: 2, label: 'reflect', icon: Check, terminal: true },
  discarded: { step: 2, label: 'reflect', icon: Check, terminal: true },
};

export function FocusIntervalPanel({
  interval,
  focus,
  ownerId,
  lng,
  onCancel,
  onResume,
}: SessionProps & {
  onCancel: () => void;
  onResume: (seed: FocusPreparationSeed) => void;
}) {
  const { t } = useTranslation(lng);
  const view = PHASE_VIEW[interval.phase];
  // Refused while a write is on its way or its answer was lost; only a press of its own spins.
  const discard = usePressedButton<'discard'>(
    focus.status === 'busy' || focus.status === 'uncertain',
    focus.status === 'busy'
  );
  if (view.terminal)
    return <FocusRecap interval={interval} focus={focus} lng={lng} onResume={onResume} />;
  const prepared = interval.phase === 'prepared';
  return (
    <FocusStage
      step={view.step}
      lng={lng}
      aside={
        focusCoachOffered(focus, interval) && (
          <FocusCoach interval={interval} focus={focus} lng={lng} />
        )
      }
    >
      <Card>
        <CardContent className="@container space-y-5 p-4 sm:p-6">
          <SectionHeader
            level={2}
            icon={view.icon}
            title={t(`focus.${view.label}_title`)}
            description={t(`focus.${view.label}_hint`)}
            className="border-b pb-4"
          />
          <FocusTimer
            interval={interval}
            focus={focus}
            ownerId={ownerId}
            lng={lng}
            cancel={
              prepared && (
                <Button
                  variant="ghost"
                  className="min-h-11"
                  {...discard('discard', () =>
                    focus.command(interval, 'discard').then(ok => {
                      if (ok) onCancel();
                    })
                  )}
                >
                  {t('focus.cancel_preparation')}
                </Button>
              )
            }
          />
          {prepared && (
            <Disclosure
              icon={Pencil}
              title={t('focus.edit_goal')}
              surface="nested"
              titleClassName="whitespace-normal"
            >
              <FocusEditor interval={interval} focus={focus} lng={lng} />
            </Disclosure>
          )}
        </CardContent>
      </Card>
    </FocusStage>
  );
}

/**
 * The running clock offers only work controls, never a recap editor.
 *
 * The task, its clock and what can be done about it read as one object: the
 * ring beside the words from the card's own width up, above them before.
 */
function FocusTimer({
  interval,
  focus,
  ownerId,
  lng,
  cancel,
}: SessionProps & { cancel: ReactNode }) {
  const { t } = useTranslation(lng);
  const seconds = intervalRemainingSeconds(interval, focus.now);
  const active = interval.phase === 'active' && seconds > 0;
  const prepared = interval.phase === 'prepared';
  return (
    <div className="grid items-center gap-6 @xl:grid-cols-[14rem_minmax(0,1fr)] @xl:gap-8">
      <FocusDial
        share={dialShare(seconds, interval.duration_seconds)}
        tone={interval.phase === 'paused' ? 'held' : 'running'}
      >
        <span
          role="timer"
          aria-label={t('focus.remaining')}
          className="text-5xl font-semibold leading-none tracking-tight tabular-nums"
        >
          {formatFocusTime(seconds)}
        </span>
        <span className="text-xs text-muted-foreground">
          {t(prepared ? 'focus.time_planned' : 'focus.remaining')}
        </span>
      </FocusDial>
      <div className="min-w-0 space-y-4 text-center @xl:text-left">
        <div className="space-y-1.5">
          <p className="break-words text-xl font-semibold leading-snug">
            {interval.content?.intention || t('focus.untitled')}
          </p>
          {interval.session.id !== interval.id && (
            <p className="break-words text-sm text-muted-foreground">
              {t('focus.part_of_session', { title: interval.session.title })}
            </p>
          )}
          {prepared && <p className="text-sm text-muted-foreground">{t('focus.clock_ready')}</p>}
        </div>
        <div className="flex flex-wrap items-center justify-center gap-3 @xl:justify-start">
          <FocusTimerActions interval={interval} focus={focus} lng={lng} active={active} />
          {cancel}
        </div>
        {active && (
          <div className="flex justify-center @xl:justify-start">
            <FocusSound lng={lng} active={active} ownerId={ownerId} />
          </div>
        )}
      </div>
    </div>
  );
}

function FocusTimerActions({
  interval,
  focus,
  lng,
  active,
}: Omit<SessionProps, 'ownerId'> & { active: boolean }) {
  const { t } = useTranslation(lng);
  const busy = ['busy', 'uncertain'].includes(focus.status);
  // The command pressed says it is on its way, only while it is; the others refuse meanwhile.
  // A resume the account cannot start is said, never disabled: a poll may say so under the focus.
  // Each act returns its promise: a press the controller refused at once is forgotten at once.
  const command = usePressedButton<'resume' | 'finish' | 'pause'>(busy, focus.status === 'busy');
  const paused = interval.phase === 'paused';
  if (interval.phase === 'prepared')
    return <FocusStart interval={interval} focus={focus} lng={lng} />;
  if (!paused && !active)
    return (
      <p role="status" className="text-sm text-muted-foreground">
        {t('focus.awaiting_refresh')}
      </p>
    );
  return (
    <>
      {paused && (
        <Button
          className="min-h-11"
          {...command('resume', () => focus.command(interval, 'resume'), !focus.data?.can_create)}
        >
          <Play className="size-4" aria-hidden="true" />
          {t('focus.resume_timer')}
        </Button>
      )}
      <Button
        className="min-h-11"
        variant={paused ? 'outline' : 'default'}
        {...command('finish', () => focus.command(interval, 'finish'))}
      >
        <Check className="size-4" aria-hidden="true" />
        {t('focus.finish')}
      </Button>
      {active && (
        <Button
          variant="outline"
          className="min-h-11"
          {...command('pause', () => focus.command(interval, 'pause'))}
        >
          <Pause className="size-4" aria-hidden="true" />
          {t('focus.stop')}
        </Button>
      )}
    </>
  );
}

function FocusStart({ interval, focus, lng }: Omit<SessionProps, 'ownerId'>) {
  const { t } = useTranslation(lng);
  // Spins only for its own start on its way; refused while another write holds the panel.
  const start = usePressedButton<'start'>(
    ['busy', 'uncertain'].includes(focus.status),
    focus.status === 'busy'
  );
  const joined = focus.shared?.rhythms.some(
    row => row.membership === 'joined' && Date.parse(row.valid_until) > focus.now
  );
  if (joined)
    return <p className="text-sm text-muted-foreground">{t('focus.start_together_hint')}</p>;
  const unavailable = !focus.data?.can_create;
  return (
    <Button
      className="min-h-12 w-full sm:w-auto"
      // Said, never disabled: a poll may say the account can no longer start under the focus.
      {...start('start', () => focus.command(interval, 'start'), unavailable)}
    >
      <Play className="size-4" aria-hidden="true" />
      {t('focus.start')}
    </Button>
  );
}

/** A preparation can change its words and duration; an active deadline cannot move. */
function FocusEditor({ interval, focus, lng }: Omit<SessionProps, 'ownerId'>) {
  const { t } = useTranslation(lng);
  const [draft, setDraft] = useState(interval.content!);
  const [minutes, setMinutes] = useState(interval.duration_seconds / 60);
  const [baseRevision, setBaseRevision] = useState(interval.revision);
  const stale = baseRevision !== interval.revision;
  const shared = focus.shared?.rhythms.some(
    row => row.membership === 'joined' && Date.parse(row.valid_until) > focus.now
  );
  // One path for a click and for Enter: the words spin only for their own write on its way.
  const words = usePressedButton<'words'>(
    ['busy', 'uncertain'].includes(focus.status),
    focus.status === 'busy'
  );
  const save = words(
    'words',
    () =>
      focus
        .command({ ...interval, revision: baseRevision }, 'edit', draft, undefined, {
          duration_seconds: minutes * 60 !== interval.duration_seconds ? minutes * 60 : undefined,
        })
        .then(ok => {
          if (ok) setBaseRevision(baseRevision + 1);
        }),
    stale
  );
  return (
    <form
      className="space-y-4 pt-3"
      onSubmit={event => {
        event.preventDefault();
        save.onClick();
      }}
    >
      <div className="grid items-start gap-4 @xl:grid-cols-[minmax(0,1fr)_14rem]">
        <Textarea
          label={t(interval.session.id === interval.id ? 'focus.intention' : 'focus.step_title')}
          aria-label={t(
            interval.session.id === interval.id ? 'focus.intention' : 'focus.step_title'
          )}
          rows={2}
          value={draft.intention}
          maxLength={focus.data!.bounds.intention_chars}
          onChange={event => setDraft({ ...draft, intention: event.target.value })}
        />
        <Input
          label={t('focus.minutes')}
          aria-label={t('focus.minutes')}
          type="number"
          required
          step={1}
          min={focus.data!.bounds.duration_min / 60}
          max={focus.data!.bounds.duration_max / 60}
          value={minutes}
          disabled={shared}
          onChange={event => setMinutes(event.target.valueAsNumber)}
        />
      </div>
      {stale && (
        <div role="status" className="space-y-2 text-sm">
          <p>{t('focus.stale')}</p>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setDraft(interval.content!);
              setMinutes(interval.duration_seconds / 60);
              setBaseRevision(interval.revision);
            }}
          >
            {t('focus.reload_words')}
          </Button>
        </div>
      )}
      {/* Stale is said, never `disabled`: a poll may say so under the focus; the form refuses it. */}
      <Button
        type="submit"
        aria-disabled={save['aria-disabled']}
        isLoading={save.isLoading}
        className="min-h-11"
      >
        {t('focus.update_words')}
      </Button>
    </form>
  );
}
