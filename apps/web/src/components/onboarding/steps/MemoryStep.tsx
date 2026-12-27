'use client';

/**
 * « Je retiens ce qui compte pour toi » — what LIA remembers changes what it
 * answers, and it is the person's to erase.
 *
 * A scene written in advance: a fact said once, kept, then used « three weeks
 * later ». The person erases the memory and sees the answer change, restores it
 * and sees it come back. The memory shown is the step's own: nothing is read
 * from, or written to, what LIA really remembers of the person.
 *
 * The step is offered only where the memory is (`tour-steps.ts`).
 */
import { useRef, useState } from 'react';

import type { EyeExpression } from '@/components/eyes/expression-engine';
import { Button } from '@/components/ui/button';
import { SceneBeatView } from '@/components/user-guide/scene-beats';
import { Brain, Eye, Lock, Pencil, Pin, Sparkles, Trash2, Undo2 } from '@/lib/icons';
import type { SceneBeat } from '@/lib/user-guide/visuals';

import { useTourText } from '../tour-text';
import { TourStepLayout } from '../TourStepLayout';
import { useDialogArrivalFocus } from '../useDialogArrivalFocus';
import { useTimeline } from '../useTimeline';

const ASK: SceneBeat = { kind: 'ask', words: 'ask' };
const ANSWER: SceneBeat = { kind: 'answer', words: 'answer' };

/** The fact is said, kept, three weeks pass, a question is asked, LIA answers. */
const DELAYS = [600, 800, 700, 600, 800] as const;
const SAID = 1;
const KEPT = 2;
const LATER = 3;
const ASKED = 4;
const ANSWERED = 5;

/** LIA's face while the scene plays; what the person does afterwards has its own. */
const SCENE_FACES: readonly EyeExpression[] = [
  'attentive',
  'attentive',
  'joy',
  'joy',
  'thinking',
  'joy',
];

const GUARANTEES = [
  { key: 'reads', icon: Eye },
  { key: 'corrects', icon: Pencil },
  { key: 'erases', icon: Trash2 },
] as const;

/** The way back, drawn where the erasing stood: it takes the keyboard the press left. */
function Restore({ onRestore }: { onRestore: () => void }) {
  const { say } = useTourText();
  const button = useRef<HTMLButtonElement>(null);
  useDialogArrivalFocus(button);
  return (
    <div className="tour-fact" data-state="erased">
      <span className="min-w-0 flex-1 text-sm text-muted-foreground">
        {say('onboarding.memory.erased')}
      </span>
      {/* The size of what erases: the row keeps its height, and nothing under it moves. */}
      <Button ref={button} variant="outline" onClick={onRestore}>
        <Undo2 aria-hidden="true" />
        {say('onboarding.memory.restore')}
      </Button>
    </div>
  );
}

/** The fact LIA keeps, and what erases it. */
function Fact({ onErase }: { onErase: () => void }) {
  const { say } = useTourText();
  const button = useRef<HTMLButtonElement>(null);
  useDialogArrivalFocus(button);
  return (
    <div className="tour-fact">
      <Pin className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
      <span className="min-w-0 flex-1">
        <strong className="block text-sm font-semibold">{say('onboarding.memory.fact')}</strong>
        <span className="block text-px-11 text-muted-foreground">
          {say('onboarding.memory.fact_meta')}
        </span>
      </span>
      {/* Red at rest: a colour the pointer must reveal is not a code (ADR-207). */}
      <Button
        ref={button}
        size="icon"
        variant="ghost"
        className="text-destructive"
        aria-label={say('onboarding.memory.erase')}
        onClick={onErase}
      >
        <Trash2 aria-hidden="true" />
      </Button>
    </div>
  );
}

const ANSWER_STATES = ['kept', 'erased'] as const;

/**
 * LIA's answer, with or without the memory.
 *
 * The two answers never take the same room (one line, or two, by the language and the size
 * of the text). Both stand in the same cell, hidden from a reader, and the one given is drawn
 * over them: erasing the memory changes the words and moves nothing else of the scene.
 */
function Answer({ remembers }: { remembers: boolean }) {
  const { t, say } = useTourText();
  const given = remembers ? 'kept' : 'erased';
  return (
    <div className="tour-answer-slot">
      {ANSWER_STATES.map(state => (
        <div key={state} className="tour-answer-room" aria-hidden="true">
          <SceneBeatView beat={ANSWER} words={[say(`onboarding.memory.answer_${state}`)]} t={t} />
        </div>
      ))}
      <div key={given} className="tour-moment">
        <SceneBeatView beat={ANSWER} words={[say(`onboarding.memory.answer_${given}`)]} t={t} />
      </div>
    </div>
  );
}

export function MemoryStep() {
  const { t, say } = useTourText();
  const [run, setRun] = useState(0);
  // null until the person touches the memory: the scene's own faces and line hold till then.
  const [kept, setKept] = useState<boolean | null>(null);
  const moment = useTimeline(DELAYS, run);
  const remembers = kept !== false;

  const host =
    kept === null
      ? { line: 'onboarding.memory.line', expression: SCENE_FACES[moment] }
      : kept
        ? { line: 'onboarding.memory.lines.restored', expression: 'joy' as const }
        : { line: 'onboarding.memory.lines.erased', expression: 'question' as const };

  return (
    <TourStepLayout
      line={say(host.line)}
      expression={host.expression}
      title={say('onboarding.memory.title')}
      lede={say('onboarding.memory.lede')}
      stageLabel={say('onboarding.memory.stage_label')}
      follow={`${run}:${moment}:${String(kept)}`}
      onReplay={() => {
        setKept(null);
        setRun(count => count + 1);
      }}
      stage={
        <div className="tour-memory" aria-live="polite">
          {moment >= SAID ? (
            <div className="tour-moment flex justify-start">
              <SceneBeatView beat={ASK} words={[say('onboarding.memory.say')]} t={t} />
            </div>
          ) : null}
          {moment >= KEPT ? (
            <div className="tour-moment tour-memory-panel">
              <p className="m-0 flex items-center gap-2 text-sm font-semibold">
                <Brain className="h-4 w-4 text-primary" aria-hidden="true" />
                {say('onboarding.memory.panel')}
              </p>
              {remembers ? (
                <Fact onErase={() => setKept(false)} />
              ) : (
                <Restore onRestore={() => setKept(true)} />
              )}
            </div>
          ) : null}
          {moment >= LATER ? (
            <p className="tour-moment tour-later">{say('onboarding.memory.later')}</p>
          ) : null}
          {moment >= ASKED ? (
            <div className="tour-moment flex justify-start">
              <SceneBeatView beat={ASK} words={[say('onboarding.memory.ask')]} t={t} />
            </div>
          ) : null}
          {moment >= ANSWERED ? <Answer remembers={remembers} /> : null}
          {moment >= ANSWERED ? (
            <p className="tour-stage-note">
              <Sparkles
                className="mr-1 inline h-3.5 w-3.5 align-[-2px] text-primary"
                aria-hidden="true"
              />
              {say(`onboarding.memory.hint_${remembers ? 'erase' : 'restore'}`)}
            </p>
          ) : null}
        </div>
      }
    >
      <ul className="tour-trio">
        {GUARANTEES.map(({ key, icon: Icon }) => (
          <li key={key}>
            <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            {say(`onboarding.memory.${key}`)}
          </li>
        ))}
      </ul>
      <p className="tour-fineprint">
        <Lock aria-hidden="true" />
        {say('onboarding.memory.secret')}
      </p>
    </TourStepLayout>
  );
}
