'use client';

/**
 * « Je te fais signe au bon moment » — LIA does not only speak when it is written to.
 *
 * A day, written in advance: one notice per kind of message THIS instance sends
 * (`demo/day.ts`), under the name and the glyph the application gives the kind,
 * with the verdicts the chat really offers on it — the chat's own chips, final
 * once given, answered in the chat's own words. Nothing is sent or recorded.
 *
 * The notifications of this device are real, and have one door: the
 * application's prompt, which already says every case in its own words (a
 * refusal by the browser, an iPhone that must install LIA first, notifications
 * already on). The step adds no sentence of its own about them, and says
 * « activées » only once the prompt has enrolled the device: « permission
 * granted » alone is not « enrolled ».
 */
import { useRef, useState } from 'react';

import {
  proactiveFeedbackAnswerKey,
  ProactiveFeedbackChips,
  type ProactiveFeedbackVerdict,
} from '@/components/chat/ProactiveFeedbackButtons';
import type { EyeExpression } from '@/components/eyes/expression-engine';
import { NotificationPrompt } from '@/components/notifications/NotificationPrompt';
import { Button } from '@/components/ui/button';
import { useFCMToken } from '@/hooks/useFCMToken';
import { BellRing, Check, Sun, Sunrise, Sunset, ThumbsUp, type LucideIcon } from '@/lib/icons';
import {
  noticeEventLabelKey,
  NOTIFICATION_EVENT_ICONS,
  type NotificationEvent,
} from '@/lib/notifications/events';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';

import { DAY_MOMENTS, offeredNotices, type DayMoment, type DayNotice } from '../demo/day';
import { useTour } from '../tour-context';
import { useTourText } from '../tour-text';
import { TourStepLayout } from '../TourStepLayout';
import { useDialogArrivalFocus } from '../useDialogArrivalFocus';
import { useTimeline } from '../useTimeline';

/** The first notice comes after LIA's line, the others follow at the pace they are read. */
const FIRST_NOTICE_MS = 900;
const NEXT_NOTICE_MS = 1100;

const MOMENT_ICONS: Record<DayMoment, LucideIcon> = {
  morning: Sunrise,
  noon: Sun,
  evening: Sunset,
};

/** LIA's face as the day goes by. */
const DAY_FACES: readonly EyeExpression[] = ['neutral', 'attentive', 'focused', 'joy'];

type Verdicts = Partial<Record<NotificationEvent, ProactiveFeedbackVerdict>>;

/** One message of the day, as the application names it, and the verdict the chat takes on it. */
function Notice({
  notice,
  verdict,
  onVerdict,
}: {
  notice: DayNotice;
  verdict: ProactiveFeedbackVerdict | undefined;
  onVerdict: (verdict: ProactiveFeedbackVerdict) => void;
}) {
  const { say } = useTourText();
  const Icon = NOTIFICATION_EVENT_ICONS[notice.event];
  return (
    <li className="tour-moment tour-notice">
      <span className="tour-notice-icon" aria-hidden="true">
        <Icon />
      </span>
      <strong className="min-w-0 self-center text-px-13 font-semibold">
        {say(noticeEventLabelKey(notice.event))}
      </strong>
      <time className="self-center whitespace-nowrap text-px-11 tabular-nums text-muted-foreground">
        {say(`onboarding.signal.${notice.event}_time`)}
      </time>
      <p className="tour-notice-text">{say(`onboarding.signal.${notice.event}_text`)}</p>
      {notice.feedback ? (
        <div className="tour-notice-verdicts">
          {/* Given here, so it keeps the keyboard: the chips refuse, they do not leave. The
              words that acknowledge it are said by the list, which is the live region. */}
          <ProactiveFeedbackChips
            kind={notice.feedback}
            submittedVerdict={verdict}
            busy={verdict !== undefined}
            onChoose={onVerdict}
          />
          {verdict ? (
            <span className="tour-moment text-px-12 text-primary">
              {say(proactiveFeedbackAnswerKey(notice.feedback, verdict))}
            </span>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

/** « Activées sur cet appareil », where the button stood: it takes the keyboard the prompt gives back. */
function Enrolled({ settled }: { settled: boolean }) {
  const { say } = useTourText();
  const state = useRef<HTMLParagraphElement>(null);
  useDialogArrivalFocus(state, settled);
  return (
    <p
      ref={state}
      tabIndex={-1}
      className="m-0 flex w-fit items-center gap-2 rounded-lg text-sm font-medium text-success focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Check className="h-4 w-4 shrink-0" aria-hidden="true" />
      {say('onboarding.signal.allowed')}
    </p>
  );
}

/** The notifications of this device: the application's own door, and its own words. */
function NotificationsCard({
  enrolled,
  onEnrolled,
  initiatives,
}: {
  enrolled: boolean;
  onEnrolled: () => void;
  initiatives: boolean;
}) {
  const { lng } = useTour();
  const { t, say } = useTourText();
  const { isSupported, isConfigured } = useFCMToken();
  const [asking, setAsking] = useState(false);
  // What the device cannot do is known before any press: the application's sentence says it.
  const unable = !isSupported
    ? 'notifications.unsupported'
    : !isConfigured
      ? 'notifications.not_configured'
      : null;
  return (
    <div className="tour-ask-card">
      <BellRing className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
      <div className="grid min-w-0 gap-2">
        <div>
          <strong className="block text-sm font-semibold">
            {say('onboarding.signal.allow_title')}
          </strong>
          <p className="tour-ask-text">{say('onboarding.signal.allow_text')}</p>
        </div>
        {unable ? (
          <p className="m-0 text-px-13 text-muted-foreground">{say(unable)}</p>
        ) : enrolled ? (
          <Enrolled settled={!asking} />
        ) : (
          <Button className="tour-ask-button" onClick={() => setAsking(true)}>
            {say('notifications.enable_button')}
          </Button>
        )}
        {initiatives ? (
          <small className="tour-ask-hint">
            {say('onboarding.signal.settings_hint', {
              section: t(SETTINGS_SEARCH_META.heartbeat.titleKey),
            })}
          </small>
        ) : null}
      </div>
      {/* Mounted when asked for: closed, it would only be a second reader of this device. */}
      {asking ? (
        <NotificationPrompt
          lng={lng}
          open
          onOpenChange={open => {
            if (!open) setAsking(false);
          }}
          onSuccess={onEnrolled}
        />
      ) : null}
    </div>
  );
}

export function SignalStep() {
  const { offer } = useTour();
  const { say } = useTourText();
  const notices = offeredNotices(offer.config, offer.user?.is_superuser === true);
  const [run, setRun] = useState(0);
  const [verdicts, setVerdicts] = useState<Verdicts>({});
  const [enrolled, setEnrolled] = useState(false);
  const moment = useTimeline(
    notices.map((_, rank) => (rank === 0 ? FIRST_NOTICE_MS : NEXT_NOTICE_MS)),
    run
  );
  const shown = notices.slice(0, moment);
  const now = (shown[shown.length - 1] ?? notices[0]).moment;
  // A verdict is taken on what LIA sends on its own; a reminder was asked for.
  const proactive = notices.some(notice => notice.feedback !== null);
  const initiatives = notices.some(notice => notice.event === 'heartbeat');
  const interests = notices.some(notice => notice.event === 'interest');
  // What LIA says it does is the sum of what this instance sends: one sentence per kind, so
  // that no instance reads a promise it does not keep.
  const lede = [
    'onboarding.signal.lede_reminders',
    ...(initiatives ? ['onboarding.signal.lede_initiatives'] : []),
    ...(interests ? ['onboarding.signal.lede_interests'] : []),
  ]
    .map(key => say(key))
    .join(' ');

  return (
    <TourStepLayout
      line={say(enrolled ? 'onboarding.signal.lines.allowed' : 'onboarding.signal.line')}
      expression={enrolled ? 'joy' : DAY_FACES[Math.min(moment, DAY_FACES.length - 1)]}
      title={say('onboarding.signal.title')}
      lede={lede}
      stageLabel={say('onboarding.signal.stage_label')}
      follow={`${run}:${moment}`}
      onReplay={() => {
        setVerdicts({});
        setRun(count => count + 1);
      }}
      stage={
        <div className="tour-day">
          <ol className="tour-day-rail" aria-hidden="true">
            {DAY_MOMENTS.map(part => {
              const Icon = MOMENT_ICONS[part];
              return (
                <li key={part} data-state={part === now ? 'now' : undefined}>
                  <Icon />
                  {say(`onboarding.signal.${part}`)}
                </li>
              );
            })}
          </ol>
          <ul className="tour-notices" aria-live="polite">
            {shown.map(notice => (
              <Notice
                key={notice.event}
                notice={notice}
                verdict={verdicts[notice.event]}
                onVerdict={verdict => setVerdicts(given => ({ ...given, [notice.event]: verdict }))}
              />
            ))}
          </ul>
          {proactive ? (
            <p className="tour-stage-note">
              <ThumbsUp
                className="mr-1 inline h-3.5 w-3.5 align-[-2px] text-primary"
                aria-hidden="true"
              />
              {say('onboarding.signal.hint')}
            </p>
          ) : null}
        </div>
      }
    >
      <NotificationsCard
        enrolled={enrolled}
        onEnrolled={() => setEnrolled(true)}
        initiatives={initiatives}
      />
    </TourStepLayout>
  );
}
