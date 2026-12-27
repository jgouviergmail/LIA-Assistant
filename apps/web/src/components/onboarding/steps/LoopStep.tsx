'use client';

/**
 * « Tu demandes, je prépare, tu décides » — a chat turn, handled by the person.
 *
 * A scene written in advance (`demo/loop.ts`): the request is written, LIA
 * reads its sources one after the other, and what it prepared waits for one of
 * the three answers the chat really offers. Two other requests only read, and
 * ask for no approval. What nobody handles is drawn by the guide's own
 * miniatures; the draft and its answers are real controls.
 *
 * The cost of the turn is drawn only for an account that displays costs
 * (`users.tokens_display_enabled`, off for a new account): the scene mirrors
 * what THIS account's chat shows.
 */
import { useRef, useState } from 'react';

import type { EyeExpression } from '@/components/eyes/expression-engine';
import { Button } from '@/components/ui/button';
import { FilterChip } from '@/components/ui/filter-chip';
import { SceneBeatView } from '@/components/user-guide/scene-beats';
import { formatEuro, formatNumber } from '@/lib/format';
import { Check, Eye, Info, Loader2, Mail, MessageSquare, Send, Sparkles, X } from '@/lib/icons';
import type { SceneBeat } from '@/lib/user-guide/visuals';

import {
  answerDraft,
  LOOP_SCENARIO_IDS,
  LOOP_SCENARIOS,
  loopMoments,
  type DraftAnswer,
  type DraftState,
  type LoopMoments,
  type LoopScenario,
  type LoopScenarioId,
} from '../demo/loop';
import { useTour } from '../tour-context';
import { useTourText } from '../tour-text';
import { TourStepLayout } from '../TourStepLayout';
import { useDialogArrivalFocus } from '../useDialogArrivalFocus';
import { useTimeline } from '../useTimeline';

/** The guide's miniatures, with the tour's own words. */
const ASK: SceneBeat = { kind: 'ask', words: 'ask' };
const ANSWER: SceneBeat = { kind: 'answer', words: 'answer' };
const DONE: SceneBeat = { kind: 'done', words: 'done' };

const GESTURES = ['ask', 'prepare', 'decide'] as const;
type Gesture = (typeof GESTURES)[number];

const isOpen = (draft: DraftState) => draft === 'waiting' || draft === 'edited';

/** Where a turn stands: the scene being played, the moment reached, what became of its draft. */
interface Turn {
  scenario: LoopScenario;
  moments: LoopMoments;
  moment: number;
  draft: DraftState;
}

/** The gesture being played, or null once the turn is over. */
function gestureNow({ moment, moments, scenario, draft }: Turn): Gesture | null {
  if (moment < moments.work) return 'ask';
  if (moment < moments.result) return 'prepare';
  if (scenario.draft) return isOpen(draft) ? 'decide' : null;
  return moment < moments.end ? 'decide' : null;
}

const DRAFT_HOSTS: Record<DraftState, { line: string; expression: EyeExpression }> = {
  waiting: { line: 'lines.waiting', expression: 'question' },
  edited: { line: 'lines.edited', expression: 'question' },
  sent: { line: 'lines.sent', expression: 'joy' },
  cancelled: { line: 'lines.cancelled', expression: 'neutral' },
};

/** What LIA says, and its face, at this moment of the turn. */
function hostNow(
  { moment, moments, scenario, draft }: Turn,
  showsCost: boolean
): { line: string; expression: EyeExpression } {
  if (moment < moments.work) return { line: 'line', expression: 'attentive' };
  if (moment < moments.result) return { line: 'line', expression: 'searching' };
  if (!scenario.draft) return { line: 'lines.read', expression: 'joy' };
  if (draft === 'sent' && showsCost) return { line: 'lines.sent_cost', expression: 'joy' };
  return DRAFT_HOSTS[draft];
}

/** The three gestures of every request: a list beside the stage, a bar above it on a phone. */
function Gestures({ now }: { now: Gesture | null }) {
  const { narrow } = useTour();
  const { say } = useTourText();
  const reached = now === null ? GESTURES.length : GESTURES.indexOf(now);
  return (
    <ol className={narrow ? 'tour-gesture-bar' : 'tour-gestures'}>
      {GESTURES.map((gesture, rank) => {
        const state = rank === reached ? 'now' : rank < reached ? 'done' : 'todo';
        const short = narrow && gesture === 'prepare';
        return (
          <li
            key={gesture}
            className="tour-gesture"
            data-state={state}
            aria-current={state === 'now' ? 'step' : undefined}
          >
            <span className="tour-gesture-mark" aria-hidden="true">
              {state === 'done' ? <Check /> : rank + 1}
            </span>
            <span className="min-w-0">
              <strong className="block font-semibold">
                {say(`onboarding.loop.gestures.${short ? 'prepare_short' : gesture}`)}
              </strong>
              {narrow ? null : (
                <span className="block text-px-13 text-muted-foreground">
                  {say(`onboarding.loop.gestures.${gesture}_text`)}
                </span>
              )}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** The sources LIA reads, ticked one after the other. */
function WorkList({ turn, words }: { turn: Turn; words: (key: string) => string }) {
  const { scenario, moments, moment } = turn;
  return (
    <ul className="tour-moment tour-work">
      {scenario.work.map((source, rank) => {
        const read = moment > moments.work + rank;
        const Mark = read ? Check : Loader2;
        return (
          <li key={source.key} data-state={read ? 'done' : 'now'}>
            <source.icon className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
            <span className="min-w-0">{words(source.key)}</span>
            <Mark
              className={
                read
                  ? 'ml-auto h-3.5 w-3.5 shrink-0 text-success'
                  : 'ml-auto h-3.5 w-3.5 shrink-0 animate-spin text-muted-foreground'
              }
              aria-hidden="true"
            />
          </li>
        );
      })}
    </ul>
  );
}

/** The draft's three answers, under the labels the chat really gives them. */
function DraftAnswers({ onAnswer }: { onAnswer: (answer: DraftAnswer) => void }) {
  const { t } = useTourText();
  return (
    <div className="tour-draft-answers">
      <Button size="sm" onClick={() => onAnswer('confirm')}>
        {t('chat.hitl.actions.confirm')}
      </Button>
      <Button size="sm" variant="outline" onClick={() => onAnswer('edit')}>
        {t('chat.hitl.actions.edit')}
      </Button>
      <Button size="sm" variant="outline" onClick={() => onAnswer('cancel')}>
        {t('chat.hitl.actions.cancel')}
      </Button>
    </div>
  );
}

/** What LIA prepared: a draft that waits for an answer, or the answer of a read. */
function Result({
  turn,
  words,
  onAnswer,
}: {
  turn: Turn;
  words: (key: string) => string;
  onAnswer: (answer: DraftAnswer) => void;
}) {
  const { t } = useTourText();
  if (!turn.scenario.draft) {
    return (
      <div className="tour-moment flex justify-end">
        <SceneBeatView beat={ANSWER} words={[words('answer')]} t={t} />
      </div>
    );
  }
  return (
    <div className="tour-moment tour-draft">
      <p className="m-0 flex items-center gap-2 text-sm font-semibold">
        <Mail className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {words('draft_title')}
      </p>
      <p className="m-0 mt-2 text-xs text-muted-foreground">{words('draft_hello')}</p>
      <p className="m-0 mt-1 text-sm">
        {words(turn.draft === 'edited' ? 'draft_short' : 'draft_body')}
      </p>
      {isOpen(turn.draft) ? <DraftAnswers onAnswer={onAnswer} /> : null}
    </div>
  );
}

/** How the turn ended, and what it cost for an account that displays costs. */
function Outcome({ turn, words }: { turn: Turn; words: (key: string) => string }) {
  const { lng, offer } = useTour();
  const { t, say } = useTourText();
  const { scenario, draft } = turn;
  const sent = scenario.draft && draft === 'sent';
  const cancelled = scenario.draft && draft === 'cancelled';
  const Neutral = cancelled ? X : Eye;
  // The answers of a draft leave with the press that settled it: how it ended takes the keyboard.
  const ending = useRef<HTMLDivElement>(null);
  useDialogArrivalFocus(ending);
  return (
    <div
      ref={ending}
      tabIndex={-1}
      className="flex flex-col items-end gap-1.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {sent ? (
        <div className="tour-moment">
          <SceneBeatView beat={DONE} words={[say('onboarding.loop.sent')]} t={t} />
        </div>
      ) : (
        <p className="tour-moment tour-outcome">
          <Neutral className="h-4 w-4 shrink-0" aria-hidden="true" />
          {cancelled ? say('onboarding.loop.cancelled') : words('closing')}
        </p>
      )}
      {offer.user?.tokens_display_enabled === true && !cancelled ? (
        <p className="tour-moment m-0 text-px-11 tabular-nums text-muted-foreground">
          {say('onboarding.loop.cost', {
            tokens: formatNumber(scenario.tokens, lng),
            cost: formatEuro(scenario.euros, 3, lng),
          })}
        </p>
      ) : null}
    </div>
  );
}

/** The chat in miniature: its thread, moment after moment, and a composer nobody types in. */
function ChatWindow({ turn, onAnswer }: { turn: Turn; onAnswer: (answer: DraftAnswer) => void }) {
  const { t, say } = useTourText();
  const { scenario, moments, moment, draft } = turn;
  const words = (key: string) => say(`onboarding.loop.scenarios.${scenario.id}.${key}`);
  const settled = moment >= moments.end && !(scenario.draft && isOpen(draft));
  return (
    <div className="tour-chat-window">
      <p className="tour-chat-head">
        <MessageSquare className="h-4 w-4 text-primary" aria-hidden="true" />
        <span className="font-semibold">{t('navigation.chat')}</span>
        <span className="tour-tag">{say('onboarding.demo')}</span>
      </p>
      <div className="tour-thread" aria-live="polite">
        {moment >= moments.ask ? (
          <div className="tour-moment flex justify-start">
            <SceneBeatView beat={ASK} words={[words('ask')]} t={t} />
          </div>
        ) : null}
        {moment >= moments.work ? <WorkList turn={turn} words={words} /> : null}
        {moment >= moments.result ? <Result turn={turn} words={words} onAnswer={onAnswer} /> : null}
        {settled ? <Outcome turn={turn} words={words} /> : null}
      </div>
      <p className="tour-composer" aria-hidden="true">
        <span className="min-w-0 flex-1 truncate text-muted-foreground">
          {say('onboarding.loop.composer')}
        </span>
        <span className="tour-composer-send">
          <Send className="h-4 w-4" />
        </span>
      </p>
    </div>
  );
}

export function LoopStep() {
  const { narrow, offer } = useTour();
  const { say } = useTourText();
  const [scenarioId, setScenarioId] = useState<LoopScenarioId>('mail');
  const [run, setRun] = useState(0);
  const [draft, setDraft] = useState<DraftState>('waiting');
  const scenario = LOOP_SCENARIOS[scenarioId];
  const moments = loopMoments(scenario);
  const moment = useTimeline(moments.delays, `${scenarioId}:${run}`);
  const turn: Turn = { scenario, moments, moment, draft };

  const play = (id: LoopScenarioId) => {
    setScenarioId(id);
    setDraft('waiting');
    setRun(count => count + 1);
  };
  const host = hostNow(turn, offer.user?.tokens_display_enabled === true);
  const gestures = <Gestures now={gestureNow(turn)} />;

  return (
    <TourStepLayout
      line={say(`onboarding.loop.${host.line}`)}
      expression={host.expression}
      title={say('onboarding.loop.title')}
      lede={say('onboarding.loop.lede')}
      stageLabel={say('onboarding.loop.stage_label')}
      follow={`${scenarioId}:${run}:${moment}:${draft}`}
      onReplay={() => play(scenarioId)}
      stage={
        <div className="tour-chat">
          {narrow ? gestures : null}
          <ChatWindow turn={turn} onAnswer={answer => setDraft(answerDraft(draft, answer))} />
          <p className="tour-stage-note">
            <Info
              className="mr-1 inline h-3.5 w-3.5 align-[-2px] text-primary"
              aria-hidden="true"
            />
            {say('onboarding.loop.note')}
          </p>
        </div>
      }
    >
      {narrow ? null : gestures}
      <div className="grid gap-2">
        <p className="m-0 flex items-center gap-2 text-sm font-semibold">
          <Sparkles className="h-4 w-4 text-primary" aria-hidden="true" />
          {say('onboarding.loop.try')}
        </p>
        <div className="flex flex-wrap gap-2">
          {LOOP_SCENARIO_IDS.map(id => (
            <FilterChip
              key={id}
              active={id === scenarioId}
              icon={LOOP_SCENARIOS[id].icon}
              label={say(`onboarding.loop.scenarios.${id}.chip`)}
              onClick={() => play(id)}
            />
          ))}
        </div>
      </div>
    </TourStepLayout>
  );
}
