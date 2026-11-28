'use client';

import type { ReactNode } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { Clock, Play, UserPlus, Users } from '@/lib/icons';
import { useAppConfig } from '@/hooks/useAppConfig';
import { peersAvailable } from '@/lib/peers/image-share';
import type { FocusController } from '@/hooks/useFocus';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { FocusInterval, FocusRhythm } from '@/types/focus';
import { FocusInviteList } from './FocusInviteList';
import { FocusParticipants, sessionHost } from './FocusParticipants';
import { ConsentAct, StepHint, TogetherStep, TogetherSteps } from './FocusTogetherSteps';

/** What the shared panel reads and asks of the controller, and nothing else. */
export type FocusSharing = Pick<
  FocusController,
  'data' | 'shared' | 'status' | 'now' | 'createRhythm' | 'rhythmCommand' | 'lastRefusal'
>;

/** What every view of one shared session is given. */
interface SessionView {
  rhythm: FocusRhythm;
  /** The reader's own prepared session, when one exists: every start needs it. */
  prepared: FocusInterval | undefined;
  focus: FocusSharing;
  ownerId: string;
  timezone: string;
  lng: Language;
}

/**
 * Focusing with others, as a guide rather than a box of buttons.
 *
 * Three acts make a shared session (open it, invite, start), spread over the
 * host and each guest. Every view below is the same numbered guide read from
 * one seat: what is done, what asks for the person now, what waits on someone
 * else. An invitation comes first: it is the one thing here with a deadline.
 */
export function FocusSharedPanel({
  interval,
  focus,
  ownerId,
  timezone,
  lng,
}: {
  interval?: FocusInterval;
  focus: FocusSharing;
  ownerId: string;
  timezone: string;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const rhythms =
    focus.shared?.rhythms.filter(row => Date.parse(row.valid_until) > focus.now) ?? [];
  const joined = rhythms.some(row => row.membership === 'joined');
  const prepared = interval?.phase === 'prepared' ? interval : undefined;
  const mayOpen = !!prepared && !joined && peersAvailable(config) && !!focus.data?.can_create;
  if (!rhythms.length && !mayOpen) return null;
  return (
    <Disclosure
      key={rhythms.map(row => row.id).join(':')}
      icon={Users}
      title={t('focus.shared')}
      description={t('focus.shared_notice')}
      titleClassName="whitespace-normal"
      defaultOpen={rhythms.length > 0}
    >
      <div className="@container space-y-4">
        {rhythms.map(rhythm => {
          const view = { rhythm, prepared, focus, ownerId, timezone, lng };
          return rhythm.membership === 'invited' ? (
            <SharedInvitation key={rhythm.id} {...view} mayJoin={!joined} />
          ) : (
            <SharedSession key={rhythm.id} {...view} />
          );
        })}
        {prepared && mayOpen && (
          <OwnSession invited={rhythms.length > 0} lng={lng}>
            <SharedOffer interval={prepared} focus={focus} lng={lng} />
          </OwnSession>
        )}
      </div>
    </Disclosure>
  );
}

/**
 * Opening one's own session: the panel's subject when nothing else is there, a
 * closed fold under an invitation, which has a deadline and comes first.
 */
function OwnSession({
  invited,
  lng,
  children,
}: {
  invited: boolean;
  lng: Language;
  children: ReactNode;
}) {
  const { t } = useTranslation(lng);
  if (!invited) return <Frame>{children}</Frame>;
  return (
    <Disclosure
      icon={Users}
      title={t('focus.together.open_own')}
      surface="nested"
      titleClassName="whitespace-normal"
    >
      <div className="pt-3">{children}</div>
    </Disclosure>
  );
}

/** One situation of the panel, on the ground a fold's content stands on. */
function Frame({ children }: { children: ReactNode }) {
  return <div className="space-y-5 rounded-lg border bg-background p-4">{children}</div>;
}

function isBusy(focus: FocusSharing): boolean {
  return focus.status === 'busy' || focus.status === 'uncertain';
}

/** Nothing is shared yet: the host's guide, its first step waiting for them. */
function SharedOffer({
  interval,
  focus,
  lng,
}: {
  interval: FocusInterval;
  focus: FocusSharing;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const done = t('focus.together.step_done');
  return (
    <TogetherSteps label={t('focus.together.steps_label')}>
      <TogetherStep
        number={1}
        state="current"
        title={t('focus.together.step_open')}
        doneLabel={done}
      >
        <StepHint>{t('focus.together.open_hint')}</StepHint>
        <ConsentAct
          consent={t('focus.shared_consent')}
          nudge={t('focus.together.consent_nudge')}
          busy={isBusy(focus)}
          onConfirm={() => void focus.createRhythm(interval, true)}
          action={
            <>
              <Users className="size-4" aria-hidden="true" />
              {t('focus.create_rhythm')}
            </>
          }
        />
      </TogetherStep>
      <TogetherStep
        number={2}
        state="upcoming"
        title={t('focus.together.step_invite')}
        doneLabel={done}
      >
        <StepHint>{t('focus.together.invite_pending_hint')}</StepHint>
      </TogetherStep>
      <TogetherStep
        number={3}
        state="upcoming"
        title={t('focus.together.step_start')}
        doneLabel={done}
      >
        <StepHint>{t('focus.together.start_pending_hint')}</StepHint>
      </TogetherStep>
    </TogetherSteps>
  );
}

/** A session the reader is in: its guide while something is left to do, then its state. */
function SharedSession(view: SessionView) {
  const { rhythm, prepared, focus, ownerId, lng } = view;
  const { t } = useTranslation(lng);
  const hosting = rhythm.participants.some(person => person.id === ownerId && person.organizer);
  const lobby = rhythm.state === 'lobby';
  return (
    <Frame>
      {lobby && hosting && <HostGuide {...view} />}
      {!(lobby && hosting) && (lobby || prepared) && <GuestGuide {...view} />}
      {!lobby && !prepared && <RunningSession {...view} hosting={hosting} />}
      <FocusParticipants participants={rhythm.participants} ownerId={ownerId} lng={lng} />
      <div className="border-t pt-4">
        <Button
          variant="outline"
          className="h-auto min-h-11 whitespace-normal"
          aria-disabled={isBusy(focus)}
          onClick={() => {
            if (!isBusy(focus)) void focus.rhythmCommand(rhythm, { action: 'leave' });
          }}
        >
          {t('focus.leave')}
        </Button>
      </div>
    </Frame>
  );
}

/** The host in the lobby: the session is open, people are invited, then everyone starts. */
function HostGuide({ rhythm, prepared, focus, lng }: SessionView) {
  const { t } = useTranslation(lng);
  const done = t('focus.together.step_done');
  return (
    <TogetherSteps label={t('focus.together.steps_label')}>
      <TogetherStep
        number={1}
        state="done"
        title={t('focus.together.step_open')}
        doneLabel={done}
      />
      <TogetherStep
        number={2}
        state="current"
        title={t('focus.together.step_invite')}
        doneLabel={done}
      >
        <InviteBlock rhythm={rhythm} focus={focus} lng={lng} />
      </TogetherStep>
      <TogetherStep
        number={3}
        state="current"
        title={t('focus.together.step_start')}
        doneLabel={done}
      >
        <StepHint>{t('focus.together.start_hint')}</StepHint>
        {prepared && (
          <StartTimer rhythm={rhythm} prepared={prepared} focus={focus}>
            {t('focus.start_rhythm')}
          </StartTimer>
        )}
      </TogetherStep>
    </TogetherSteps>
  );
}

/** A guest who has joined: two steps behind them, their own timer ahead. */
function GuestGuide({ rhythm, prepared, focus, timezone, lng }: SessionView) {
  const { t } = useTranslation(lng);
  const done = t('focus.together.step_done');
  const lobby = rhythm.state === 'lobby';
  const host = sessionHost(rhythm.participants);
  return (
    <TogetherSteps label={t('focus.together.steps_label')}>
      <TogetherStep
        number={1}
        state="done"
        title={t('focus.together.step_prepare')}
        doneLabel={done}
      />
      <TogetherStep
        number={2}
        state="done"
        title={t('focus.together.step_join')}
        doneLabel={done}
      />
      <TogetherStep
        number={3}
        state="current"
        title={t('focus.together.step_timer')}
        doneLabel={done}
      >
        {lobby ? (
          // Only the host starts a lobby. Once they have left it never will:
          // saying « not yet » would keep the guest waiting for nothing.
          <StepHint>
            {host
              ? t('focus.together.waiting_host', { name: host.name })
              : t('focus.together.host_left')}
          </StepHint>
        ) : (
          <>
            <StepHint>{t('focus.together.timer_hint')}</StepHint>
            <CommonEnd rhythm={rhythm} timezone={timezone} lng={lng} />
            {prepared && (
              <StartTimer rhythm={rhythm} prepared={prepared} focus={focus}>
                {t('focus.participate')}
              </StartTimer>
            )}
          </>
        )}
      </TogetherStep>
    </TogetherSteps>
  );
}

/** The session runs and the reader's own clock with it: its end, and who may still come. */
function RunningSession({
  rhythm,
  focus,
  timezone,
  lng,
  hosting,
}: SessionView & { hosting: boolean }) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-4">
      <p className="flex items-center gap-2 text-sm font-semibold">
        <Users className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {t('focus.together.running')}
      </p>
      <CommonEnd rhythm={rhythm} timezone={timezone} lng={lng} />
      {hosting && !rhythm.admission_closed && (
        <div className="space-y-3 border-t pt-4">
          <p className="flex items-center gap-2 text-sm font-semibold">
            <UserPlus className="size-4 shrink-0 text-primary" aria-hidden="true" />
            {t('focus.together.invite_more')}
          </p>
          <InviteBlock rhythm={rhythm} focus={focus} lng={lng} />
        </div>
      )}
    </div>
  );
}

/** The host's connections and what an invitation is for the person receiving it. */
function InviteBlock({
  rhythm,
  focus,
  lng,
}: {
  rhythm: FocusRhythm;
  focus: FocusSharing;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  if (rhythm.admission_closed) return null;
  return (
    <>
      <FocusInviteList rhythm={rhythm} focus={focus} lng={lng} />
      <StepHint>{t('focus.together.invite_hint', { screen: t('focus.title') })}</StepHint>
    </>
  );
}

/** Starting one's own timer inside the session: the host's start also sets the common end. */
function StartTimer({
  rhythm,
  prepared,
  focus,
  children,
}: {
  rhythm: FocusRhythm;
  prepared: FocusInterval;
  focus: FocusSharing;
  children: ReactNode;
}) {
  return (
    <Button
      className="h-auto min-h-11 whitespace-normal"
      aria-disabled={isBusy(focus)}
      onClick={() => {
        if (!isBusy(focus))
          void focus.rhythmCommand(rhythm, {
            action: 'participate',
            interval_id: prepared.id,
            interval_revision: prepared.revision,
          });
      }}
    >
      <Play className="size-4" aria-hidden="true" />
      {children}
    </Button>
  );
}

/** The common end, in the account's own time zone; nothing while it is not set. */
function CommonEnd({
  rhythm,
  timezone,
  lng,
}: {
  rhythm: FocusRhythm;
  timezone: string;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  if (!rhythm.deadline_at) return null;
  return (
    <p className="flex items-start gap-2 text-sm text-muted-foreground">
      <Clock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      {t('focus.common_end', {
        date: new Date(rhythm.deadline_at).toLocaleTimeString(lng, {
          timeZone: timezone,
          timeStyle: 'short',
        }),
      })}
    </p>
  );
}

/**
 * An invitation: who asks, who is already there, and the two steps that lead in.
 *
 * It can be declined at any moment, a prepared session or not. Accepting takes
 * a prepared session and the person's own consent, asked right above the act.
 */
function SharedInvitation({
  rhythm,
  prepared,
  focus,
  lng,
  mayJoin,
}: SessionView & {
  /** False while the reader is already in another shared session. */
  mayJoin: boolean;
}) {
  const { t } = useTranslation(lng);
  const done = t('focus.together.step_done');
  const host = sessionHost(rhythm.participants);
  const others = rhythm.participants.filter(person => person !== host).map(person => person.name);
  const decline = (
    <Button
      variant="outline"
      className="min-h-11"
      aria-disabled={isBusy(focus)}
      onClick={() => {
        if (!isBusy(focus)) void focus.rhythmCommand(rhythm, { action: 'leave' });
      }}
    >
      {t('focus.decline')}
    </Button>
  );
  const joinable = mayJoin ? prepared : undefined;
  return (
    <Frame>
      <div className="space-y-2">
        <Badge variant="warning">{t('focus.invitation')}</Badge>
        <p className="break-words text-base font-semibold leading-snug">
          {host
            ? t('focus.together.invited_by', { name: host.name })
            : t('focus.together.invited_anonymous')}
        </p>
        {others.length > 0 && (
          <p className="break-words text-sm text-muted-foreground">
            {t('focus.together.with_others', {
              names: new Intl.ListFormat(lng, { style: 'long', type: 'conjunction' }).format(
                others
              ),
            })}
          </p>
        )}
      </div>
      <TogetherSteps label={t('focus.together.steps_label')}>
        <TogetherStep
          number={1}
          state={prepared ? 'done' : 'current'}
          title={t('focus.together.step_prepare')}
          doneLabel={done}
        >
          {!prepared && <StepHint>{t('focus.together.prepare_hint')}</StepHint>}
        </TogetherStep>
        <TogetherStep
          number={2}
          state={joinable ? 'current' : 'upcoming'}
          title={t('focus.together.step_join')}
          doneLabel={done}
        >
          {joinable ? (
            <ConsentAct
              consent={t('focus.shared_consent')}
              nudge={t('focus.together.consent_nudge')}
              busy={isBusy(focus)}
              action={t('focus.accept')}
              secondary={decline}
              onConfirm={() =>
                void focus.rhythmCommand(rhythm, {
                  action: 'admit',
                  interval_id: joinable.id,
                  interval_revision: joinable.revision,
                  future_admissions: true,
                })
              }
            />
          ) : (
            decline
          )}
        </TogetherStep>
        <TogetherStep
          number={3}
          state="upcoming"
          title={t('focus.together.step_timer')}
          doneLabel={done}
        />
      </TogetherSteps>
    </Frame>
  );
}
