'use client';

import type { ReactNode } from 'react';
import { BookOpenText, Copy, Languages, MessageSquare, NotebookPen, ScrollText } from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Disclosure } from '@/components/ui/disclosure';
import { ExpandableDescription } from '@/components/ui/expandable-description';
import { JourneySteps } from '@/components/ui/journey-steps';
import { SectionHeader } from '@/components/ui/section-header';
import { TheatreControls } from '@/components/theatre/TheatreControls';
import { TheatreDelete } from '@/components/theatre/TheatreDelete';
import { TheatreReviewNotes } from '@/components/theatre/TheatreReview';
import { TheatreUsage } from '@/components/theatre/TheatreUsage';
import { TheatreVoice } from '@/components/theatre/TheatreVoice';
import { TrainingWords } from '@/components/theatre/TrainingWords';
import { useVoiceOnStart } from '@/components/theatre/useVoiceOnStart';
import { useLanguageVoice } from '@/hooks/useLanguageVoice';
import type { TheatreController } from '@/hooks/useTheatre';
import { useTrainingVoice } from '@/hooks/useTrainingVoice';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { castName } from '@/lib/language-quarter/cast';
import { sessionProfile, sessionStep, type SessionStep } from '@/lib/language-quarter/session';
import { trainingRunBusy } from '@/lib/training-run';
import type { DrillSet, ImmersionProfile, QuarterView } from '@/types/language';
import type { TheatrePreparationSeed, TrainingAttempt } from '@/types/training';
import { LanguageDebriefPanel } from './LanguageDebriefPanel';
import { LanguageDialogue } from './LanguageDialogue';
import { DrillAnswering, DrillResults, DrillSummary } from './LanguageDrill';
import { LanguageHelpPanel } from './LanguageHelpPanel';
import { SituationCard } from './SituationCard';
import { DRILL_WORDS } from './languageWords';

const JOURNEY: Record<SessionStep, 0 | 1 | 2> = {
  prepare: 0,
  ready: 0,
  practise: 1,
  debrief: 2,
  closed: 2,
};

/** How a session's steps are named: a conversation is practised, an exercise set answered. */
const JOURNEY_STEPS = {
  conversation: [
    'languageQuarter.journey.prepare',
    'languageQuarter.journey.practise',
    'languageQuarter.journey.debrief',
  ],
  drill: [
    'languageQuarter.journey.prepare',
    'languageQuarter.journey.answer',
    'languageQuarter.journey.results',
  ],
} as const;

/** What the coach's first paid request writes: a situation card, or an exercise set. */
const REQUEST_WORDS = {
  conversation: {
    first: 'languageQuarter.prepare.card',
    again: 'languageQuarter.prepare.cardAgain',
    hint: 'languageQuarter.prepare.cardHint',
  },
  drill: {
    first: 'languageQuarter.prepare.drillCard',
    again: 'languageQuarter.prepare.drillCardAgain',
    hint: 'languageQuarter.prepare.drillCardHint',
  },
} as const;

/** Whether a session is an exercise set rather than a conversation. */
function exercises(profile: ImmersionProfile | null): boolean {
  return profile?.activity === 'drill';
}

/** Everything the parts of a session read. */
interface SessionContext {
  api: TheatreController;
  attempt: TrainingAttempt;
  profile: ImmersionProfile;
  lng: Language;
  speak: ((text: string) => void) | null;
}

type SessionVoice = ReturnType<typeof useSessionVoice>;

function finishedStep(step: SessionStep): boolean {
  return step === 'debrief' || step === 'closed';
}

/** Who the learner speaks with: the card's partner, or the quarter's character. */
function partnerName(attempt: TrainingAttempt, profile: ImmersionProfile, quarter?: QuarterView) {
  if (attempt.card) return attempt.card.partner_name;
  return castName(quarter, profile.npc);
}

/** The device's voice for the practised language, when it has one. */
function useSessionSpeech(profile: ImmersionProfile | null) {
  const reading = useLanguageVoice(profile?.language ?? null, profile?.variant ?? null);
  return reading.available ? reading.speak : null;
}

/** The spoken connection of a Live session, and what its controls do with it. */
function useSessionVoice(api: TheatreController, attempt: TrainingAttempt, canCreate: boolean) {
  const connection = api.workspace.data?.unfinished_live;
  const live = attempt.modality === 'live' && attempt.phase === 'practising';
  const voice = useTrainingVoice(
    api.ownerId,
    canCreate && live && !connection?.revoked,
    api.refresh
  );
  const act = useVoiceOnStart(api, attempt, voice);
  const nativeHeld = voice.held || connection?.attempt_id === attempt.id;
  return { voice, act, nativeHeld };
}

/** What the session practises, stated under the form's own labels. */
function SessionFacts({
  profile,
  attempt,
  lng,
}: {
  profile: ImmersionProfile;
  attempt: TrainingAttempt;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  return (
    <ul className="flex flex-wrap gap-2" aria-label={t('languageQuarter.session.facts')}>
      <li>
        <Badge variant="default">
          {/* A variant names its language: « Italian (Italy) », « British English ». */}
          {t(`languageQuarter.variants.${profile.variant}`)}
        </Badge>
      </li>
      <li>
        <Badge variant="default">
          {profile.level} · {t(`languageQuarter.levels.${profile.level}.name`)}
        </Badge>
      </li>
      <li>
        <Badge variant="outline">{t(`languageQuarter.activities.${profile.activity}`)}</Badge>
      </li>
      {!exercises(profile) && (
        <>
          <li>
            <Badge variant="outline">
              {t(
                profile.corrections === 'inline'
                  ? 'languageQuarter.prepare.inline'
                  : 'languageQuarter.prepare.after'
              )}
            </Badge>
          </li>
          <li>
            <Badge variant="outline">
              {t(
                attempt.modality === 'live'
                  ? 'languageQuarter.prepare.live'
                  : 'languageQuarter.prepare.written'
              )}
            </Badge>
          </li>
        </>
      )}
    </ul>
  );
}

/** A prepared session's first paid gesture: the coach writes the card, or the exercise set. */
function CardRequest({
  api,
  attempt,
  lng,
  again,
}: {
  api: TheatreController;
  attempt: TrainingAttempt;
  lng: Language;
  again?: boolean;
}) {
  const { t } = useTranslation(lng);
  const data = api.workspace.data!;
  const busy = trainingRunBusy(api);
  const offered = data.feedback.available && api.canWrite && data.can_create;
  const words = REQUEST_WORDS[exercises(sessionProfile(attempt)) ? 'drill' : 'conversation'];
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button
        variant={again ? 'outline' : 'default'}
        className="min-h-11"
        isLoading={busy}
        disabled={!offered}
        onClick={() => {
          if (!busy) void api.run.ask(attempt, 'prepare', data.feedback);
        }}
      >
        <ScrollText className="size-4" aria-hidden="true" />
        {t(again ? words.again : words.first)}
      </Button>
      {!again && (
        <p className="min-w-0 flex-1 basis-56 text-sm text-muted-foreground">{t(words.hint)}</p>
      )}
    </div>
  );
}

/** Before the conversation: the card to ask for, then the card itself or who will be met. */
function SessionOpening({
  session,
  step,
  partner,
}: {
  session: SessionContext;
  step: SessionStep;
  partner: string;
}) {
  const { api, attempt, profile, lng, speak } = session;
  const { t } = useTranslation(lng);
  if (step === 'prepare') return <CardRequest api={api} attempt={attempt} lng={lng} />;
  if (step !== 'ready') return null;
  if (attempt.drill) return <DrillSummary drill={attempt.drill} lng={lng} />;
  return attempt.card ? (
    <SituationCard card={attempt.card} profile={profile} lng={lng} speak={speak} level={3} />
  ) : (
    profile.activity === 'encounter' && (
      <p className="text-sm text-muted-foreground">
        {t('languageQuarter.session.encounterReady', { name: partner })}
      </p>
    )
  );
}

/** Starting, pausing and stopping; before the start, the preparation again and the card again. */
function SessionControls({
  session,
  step,
  voice,
  canCreate,
  onEdit,
}: {
  session: SessionContext;
  step: SessionStep;
  voice: SessionVoice;
  canCreate: boolean;
  onEdit?: () => void;
}) {
  const { api, attempt, lng } = session;
  const spoken = attempt.modality === 'live';
  const reachable = !spoken || api.workspace.data!.live.available;
  return (
    <div className="flex flex-wrap items-center gap-2 border-t pt-4 empty:hidden [&>button]:min-h-11">
      <TheatreControls
        phase={attempt.phase}
        busy={api.commands.status === 'busy'}
        runBusy={trainingRunBusy(api)}
        canStart={canCreate && step !== 'prepare' && reachable}
        nativeHeld={voice.nativeHeld}
        lng={lng}
        onAction={voice.act}
        onEdit={canCreate ? onEdit : undefined}
      />
      {step === 'ready' && (attempt.card || attempt.drill) && (
        <CardRequest api={api} attempt={attempt} lng={lng} again />
      )}
    </div>
  );
}

/** What the session cost, and until when it stays readable. */
function SessionFooter({
  attempt,
  lng,
  timezone,
}: {
  attempt: TrainingAttempt;
  lng: Language;
  timezone: string;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 border-t pt-4">
      <TheatreUsage usage={attempt.usage} lng={lng} showPersonal={attempt.modality !== 'live'} />
      {attempt.expires_at !== null && (
        <p className="text-xs text-muted-foreground">
          {t('languageQuarter.expires')}{' '}
          {formatDate(attempt.expires_at, lng, {
            dateStyle: 'short',
            timeStyle: 'short',
            timeZone: timezone,
          })}
        </p>
      )}
    </div>
  );
}

/** The session's own card: what it practises, its controls, its voice and its cost. */
function SessionOverview({
  session,
  step,
  partner,
  voice,
  canCreate,
  timezone,
  onEdit,
  onDuplicate,
  onRemoved,
}: {
  session: SessionContext;
  step: SessionStep;
  partner: string;
  voice: SessionVoice;
  canCreate: boolean;
  timezone: string;
  onEdit?: () => void;
  onDuplicate: (attempt: TrainingAttempt) => void;
  onRemoved: () => void;
}) {
  const { api, attempt, profile, lng } = session;
  const { t } = useTranslation(lng);
  const finished = finishedStep(step);
  return (
    <Card>
      <CardContent className="space-y-5 p-4 sm:p-6">
        {/* A situation of one's own may be a long pasted text: three lines, the rest on demand. */}
        <div className="space-y-2 border-b pb-4">
          <SectionHeader
            level={2}
            icon={Languages}
            title={attempt.preparation.title}
            accessory={
              <TheatreDelete
                theatre={api}
                attempt={attempt}
                title={attempt.preparation.title}
                lng={lng}
                onRemoved={onRemoved}
              />
            }
          />
          {attempt.preparation.goal && <ExpandableDescription text={attempt.preparation.goal} />}
        </div>
        <SessionFacts profile={profile} attempt={attempt} lng={lng} />
        <SessionOpening session={session} step={step} partner={partner} />
        {!finished && (
          <SessionControls
            session={session}
            step={step}
            voice={voice}
            canCreate={canCreate}
            onEdit={onEdit}
          />
        )}
        {attempt.modality === 'live' && attempt.phase !== 'preparing' && (
          <TheatreVoice theatre={api} voice={voice.voice} attempt={attempt} lng={lng} />
        )}
        {finished && canCreate && (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" className="min-h-11" onClick={() => onDuplicate(attempt)}>
              <Copy className="size-4" aria-hidden="true" />
              {t('languageQuarter.session.again')}
            </Button>
          </div>
        )}
        <SessionFooter attempt={attempt} lng={lng} timezone={timezone} />
      </CardContent>
    </Card>
  );
}

/**
 * While the session runs: the conversation reads on the left; the card's objectives and words
 * and the coach's help stand beside it in a wide panel, after it in a narrow one.
 */
function PractiseLayout({ session, dialogue }: { session: SessionContext; dialogue: ReactNode }) {
  const { api, attempt, profile, lng, speak } = session;
  const { t } = useTranslation(lng);
  return (
    <div className="grid items-start gap-5 @6xl:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
      <Card className="min-w-0">
        <CardContent className="p-4 sm:p-6">{dialogue}</CardContent>
      </Card>
      <div className="min-w-0 space-y-5">
        {attempt.card && (
          <Card>
            <CardContent className="space-y-4 p-4 sm:p-6">
              <SectionHeader
                level={3}
                icon={BookOpenText}
                title={t('languageQuarter.card.title')}
              />
              <SituationCard
                card={attempt.card}
                profile={profile}
                lng={lng}
                speak={speak}
                level={4}
                compact
              />
            </CardContent>
          </Card>
        )}
        <Card>
          <CardContent className="p-4 sm:p-6">
            <LanguageHelpPanel
              api={api}
              attempt={attempt}
              profile={profile}
              lng={lng}
              speak={speak}
            />
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

/** Once stopped: the debrief first, the session's notes and card beside it, the dialogue folded. */
function FinishedLayout({
  session,
  dialogue,
  timezone,
}: {
  session: SessionContext;
  dialogue: ReactNode;
  timezone: string;
}) {
  const { api, attempt, profile, lng, speak } = session;
  const { t } = useTranslation(lng);
  return (
    <div className="grid items-start gap-5 @6xl:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] @6xl:grid-rows-[auto_1fr]">
      <div className="min-w-0">
        <LanguageDebriefPanel {...session} timezone={timezone} />
      </div>
      <div className="min-w-0 space-y-5 @6xl:row-span-2">
        <TheatreReviewNotes theatre={api} attempt={attempt} lng={lng} />
        {attempt.card && (
          <Disclosure
            icon={NotebookPen}
            title={t('languageQuarter.card.title')}
            titleClassName="whitespace-normal"
          >
            <div className="border-t pt-4">
              <SituationCard
                card={attempt.card}
                profile={profile}
                lng={lng}
                speak={speak}
                level={3}
              />
            </div>
          </Disclosure>
        )}
      </div>
      <Disclosure
        icon={MessageSquare}
        title={t('languageQuarter.session.readDialogue')}
        titleClassName="whitespace-normal"
        className="min-w-0"
      >
        <div className="border-t pt-4">{dialogue}</div>
      </Disclosure>
    </div>
  );
}

/** While an exercise set runs: its items, answered in one go. */
function DrillPractise({ session, drill }: { session: SessionContext; drill: DrillSet }) {
  const { api, attempt, profile, lng } = session;
  return (
    <Card>
      <CardContent className="p-4 sm:p-6">
        <DrillAnswering
          key={attempt.id}
          api={api}
          attempt={attempt}
          drill={drill}
          profile={profile}
          lng={lng}
        />
      </CardContent>
    </Card>
  );
}

/** Once an exercise set ends: its results first, the session's notes beside them. */
function DrillFinished({ session, drill }: { session: SessionContext; drill: DrillSet }) {
  const { api, attempt, profile, lng } = session;
  return (
    <div className="grid items-start gap-5 @6xl:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
      <div className="min-w-0">
        <DrillResults api={api} attempt={attempt} drill={drill} profile={profile} lng={lng} />
      </div>
      <div className="min-w-0">
        <TheatreReviewNotes theatre={api} attempt={attempt} lng={lng} />
      </div>
    </div>
  );
}

/** What stands under the session's card: the exchange or the set while it runs, then its end. */
function SessionStage({
  session,
  step,
  dialogue,
  timezone,
}: {
  session: SessionContext;
  step: SessionStep;
  dialogue: ReactNode;
  timezone: string;
}) {
  const drill = exercises(session.profile) ? session.attempt.drill : null;
  if (step === 'practise')
    return drill ? (
      <DrillPractise session={session} drill={drill} />
    ) : (
      <PractiseLayout session={session} dialogue={dialogue} />
    );
  if (!finishedStep(step)) return null;
  return drill ? (
    <DrillFinished session={session} drill={drill} />
  ) : (
    <FinishedLayout session={session} dialogue={dialogue} timezone={timezone} />
  );
}

/**
 * One language session from its preparation to its debrief: the card to write, then the
 * conversation with the coach's help beside it, then the debrief and the session's notes.
 */
export function LanguageSessionPanel({
  api,
  attempt,
  quarter,
  lng,
  timezone,
  onRetry,
  onEdit,
  onDuplicate,
  onRemoved,
}: {
  api: TheatreController;
  attempt: TrainingAttempt;
  quarter?: QuarterView;
  lng: Language;
  timezone: string;
  onRetry: (seed: TheatrePreparationSeed) => void;
  /** Back to the preparation, before the start; absent when the form cannot open again. */
  onEdit?: () => void;
  /** A new session with this one's settings, opened in its preparation form. */
  onDuplicate: (attempt: TrainingAttempt) => void;
  onRemoved: () => void;
}) {
  const { t } = useTranslation(lng);
  const profile = sessionProfile(attempt);
  const step = sessionStep(attempt);
  const canCreate = api.workspace.data!.can_create && api.canWrite;
  const speak = useSessionSpeech(profile);
  const voice = useSessionVoice(api, attempt, canCreate);
  if (!profile) return null;
  const partner = partnerName(attempt, profile, quarter) ?? t('languageQuarter.session.partner');
  const session: SessionContext = { api, attempt, profile, lng, speak };
  const dialogue = <LanguageDialogue {...session} partner={partner} onRetry={onRetry} />;
  const drill = exercises(profile);
  const [prepare, practise, finish] = JOURNEY_STEPS[drill ? 'drill' : 'conversation'];
  const panel = (
    <div className="@container space-y-5">
      <JourneySteps
        label={t('languageQuarter.journey.label')}
        current={JOURNEY[step]}
        steps={[t(prepare), t(practise), t(finish)]}
      />
      <SessionOverview
        session={session}
        step={step}
        partner={partner}
        voice={voice}
        canCreate={canCreate}
        timezone={timezone}
        onEdit={onEdit}
        onDuplicate={onDuplicate}
        onRemoved={onRemoved}
      />
      <SessionStage session={session} step={step} dialogue={dialogue} timezone={timezone} />
    </div>
  );
  // An exercise set starts and ends as exercises; every other word stays the quarter's.
  return drill ? <TrainingWords words={DRILL_WORDS}>{panel}</TrainingWords> : panel;
}
