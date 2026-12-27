'use client';

/**
 * One account a model lives in, as an administrator follows it (spec 2026-12-22): where it
 * stands and why, when its next session starts, how the last one ended, what its cycle cost
 * and its own model's share of it — and the acts that hold or resume its rhythm.
 *
 * An instant is announced only where a session will start at it: a pause, a switch off or a
 * reached limit leaves the account's row with a wake that nothing will honour, and one the
 * page's own clock may already have passed is said to start shortly.
 */

import type { ReactNode } from 'react';

import {
  CLOCK_STEP_MS,
  Instant,
  instantText,
  RESIDENTS_KEYS,
  residentName,
  type ResidentReading,
} from '@/components/settings/residents/reading';
import { ResidentJournal } from '@/components/settings/residents/ResidentJournal';
import { Badge } from '@/components/ui/badge';
import { Disclosure } from '@/components/ui/disclosure';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import type { UseAdminResidentsReturn } from '@/hooks/useAdminResidents';
import { formatEuro } from '@/lib/format';
import { AlarmClock, Pause, Play, ScrollText } from '@/lib/icons';
import { nextRunRelative } from '@/lib/scheduler-agenda';
import { residentStateTone, sessionEndTone } from '@/lib/status-tone';
import { cn } from '@/lib/utils';
import type { ResidentAdminRow } from '@/types/residents';

const KEYS = RESIDENTS_KEYS;

export interface ResidentCardProps {
  resident: ResidentAdminRow;
  reading: ResidentReading;
  /** The operator lets sessions start. */
  offered: boolean;
  now: Date;
  acting: UseAdminResidentsReturn['acting'];
  /** Opens the question asked before a pause. */
  onPause: (resident: ResidentAdminRow) => void;
  onResume: (resident: ResidentAdminRow) => void;
  onWake: (resident: ResidentAdminRow) => void;
}

/** Why nothing starts, or why the session under way stops, for whoever can change it. */
function Reasons({ resident, reading, offered }: ResidentCardProps) {
  const { t } = reading;
  const { enabled, state, paused_at: pausedAt, pause_note: note } = resident;
  const stopping = state === 'in_session' && (pausedAt !== null || !enabled || !offered);
  const said = [
    stopping && 'stopping',
    !enabled && 'taken_back',
    enabled && state === 'off' && 'unfit',
    state === 'blocked' && 'blocked',
  ].filter(reason => reason !== false);
  if (pausedAt === null && said.length === 0) return null;
  return (
    <div className="space-y-1.5 text-sm">
      {pausedAt !== null && (
        <p>{t(`${KEYS}.why.paused`, { date: instantText(pausedAt, reading) })}</p>
      )}
      {pausedAt !== null && note !== null && (
        <p className="whitespace-pre-line border-l-2 pl-3 text-muted-foreground [overflow-wrap:anywhere]">
          {note}
        </p>
      )}
      {said.map(reason => (
        <p key={reason}>{t(`${KEYS}.why.${reason}`)}</p>
      ))}
    </div>
  );
}

/** What the next session waits for; `at`, the one case where an instant is a promise. */
function nextSession({ resident, offered, now }: ResidentCardProps) {
  const { enabled, state, paused_at: pausedAt, next_wake_at: wakeAt } = resident;
  if (!offered || !enabled || pausedAt !== null || state === 'off') return 'none';
  if (state === 'in_session') return 'after';
  if (wakeAt === null) return 'none';
  if (state === 'blocked') return 'allowed';
  return Date.parse(wakeAt) - now.getTime() >= CLOCK_STEP_MS ? 'at' : 'due';
}

function NextSession(props: ResidentCardProps) {
  const { resident, reading, now } = props;
  const { t, lng } = reading;
  const { next_wake_at: wakeAt, wake_trigger: trigger } = resident;
  const next = nextSession(props);
  return (
    <>
      {next === 'at' && wakeAt !== null ? (
        <p>
          <Instant at={wakeAt} reading={reading} />
          <span className="text-muted-foreground"> · {nextRunRelative(wakeAt, now, lng)}</span>
        </p>
      ) : (
        <p>{t(`${KEYS}.next.${next}`)}</p>
      )}
      {/* Its own hour needs no word; what brought the session forward does. */}
      {trigger !== null && next !== 'none' && next !== 'after' && (
        <p className="text-xs text-muted-foreground">{t(`${KEYS}.trigger.${trigger}`)}</p>
      )}
    </>
  );
}

function LastSession({ resident, reading }: ResidentCardProps) {
  const { t } = reading;
  const { last_ending: ending, last_ended_at: endedAt } = resident;
  if (ending === null || endedAt === null) return <p>{t(`${KEYS}.never`)}</p>;
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
      <Badge variant={sessionEndTone(ending)}>{t(`${KEYS}.ending.${ending}`)}</Badge>
      <Instant at={endedAt} reading={reading} />
    </p>
  );
}

function Fact({ label, wide, children }: { label: string; wide?: boolean; children: ReactNode }) {
  return (
    <div className={cn('min-w-0 space-y-1', wide && 'col-span-2 sm:col-span-1')}>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="space-y-0.5 text-sm tabular-nums">{children}</dd>
    </div>
  );
}

/** What can be asked of the account as it stands. */
function actionsOf(props: ResidentCardProps): RowAction[] {
  const { resident, reading, offered, acting, onPause, onResume, onWake } = props;
  const { t } = reading;
  const name = residentName(resident);
  const own = acting?.userId === resident.user_id ? acting.act : null;
  const held = resident.paused_at !== null;
  const press = (act: (resident: ResidentAdminRow) => void) => () => {
    if (acting === null) act(resident);
  };
  const actions: RowAction[] = [];
  if (held || resident.state !== 'off') {
    actions.push({
      // One control whichever way it goes: the one pressed keeps the keyboard.
      key: 'pause',
      label: t(`${KEYS}.actions.${held ? 'resume_of' : 'pause_of'}`, { name }),
      menuText: t(`${KEYS}.actions.${held ? 'resume' : 'pause'}`),
      icon: held ? Play : Pause,
      onSelect: press(held ? onResume : onPause),
      loading: own === 'pause' || own === 'resume',
      blocked: acting !== null,
    });
  }
  if (offered && resident.state === 'asleep') {
    actions.push({
      key: 'wake',
      label: t(`${KEYS}.actions.wake_of`, { name }),
      menuText: t(`${KEYS}.actions.wake`),
      icon: AlarmClock,
      onSelect: press(onWake),
      loading: own === 'wake',
      blocked: acting !== null,
    });
  }
  return actions;
}

export function ResidentCard(props: ResidentCardProps) {
  const { resident, reading } = props;
  const { t, lng } = reading;
  const name = residentName(resident);
  const euros = (amount: string) => formatEuro(Number(amount), 2, lng);
  return (
    <li className="space-y-3 rounded-lg border p-3 sm:p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 space-y-1.5">
          <div>
            <p className="text-sm font-medium [overflow-wrap:anywhere]">{name}</p>
            {name !== resident.email && (
              <p className="text-xs text-muted-foreground [overflow-wrap:anywhere]">
                {resident.email}
              </p>
            )}
          </div>
          <Badge variant={residentStateTone(resident.state)}>
            {t(`${KEYS}.state.${resident.state}`)}
          </Badge>
        </div>
        <RowActions actions={actionsOf(props)} menuLabel={t(`${KEYS}.actions.menu`, { name })} />
      </div>
      <Reasons {...props} />
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        <Fact label={t(`${KEYS}.facts.next`)} wide>
          <NextSession {...props} />
        </Fact>
        <Fact label={t(`${KEYS}.facts.last`)} wide>
          <LastSession {...props} />
        </Fact>
        <Fact label={t(`${KEYS}.facts.today`)}>
          <p>{resident.sessions_today}</p>
        </Fact>
        <Fact label={t(`${KEYS}.facts.cost`)}>
          <p>{euros(resident.cycle_cost_eur)}</p>
          <p className="text-xs text-muted-foreground">
            {t(`${KEYS}.own_model`, { cost: euros(resident.own_model_cost_eur) })}
          </p>
        </Fact>
      </dl>
      <Disclosure
        icon={ScrollText}
        title={t(`${KEYS}.journal.title`)}
        titleClassName="whitespace-normal"
        surface="nested"
      >
        <ResidentJournal resident={resident} reading={reading} />
      </Disclosure>
    </li>
  );
}
