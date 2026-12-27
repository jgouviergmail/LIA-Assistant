'use client';

/**
 * « Choisis ma façon de te parler » — the same answer, said in the tone the
 * person picks.
 *
 * The choice is real. It goes through the application's own door for the
 * personality (`usePersonality`), on the cards the settings draw
 * (`settings/personality-style.tsx`), and what is shown as chosen is what the
 * server says is in force: an account that chose nothing still has the
 * instance's default. Only the answer of the stage is the tour's own, written in
 * advance for five tones (`tone-cards.ts`); a personality the tour has no answer
 * for shows the description its author gave it.
 */
import { useState } from 'react';
import { toast } from 'sonner';

import { selectedStyle, StyleChoice } from '@/components/settings/personality-style';
import { AnimatedEmoji } from '@/components/ui/animated-emoji';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { Skeleton } from '@/components/ui/skeleton';
import { Bubble } from '@/components/user-guide/scene-beats';
import { usePersonality } from '@/hooks/usePersonality';
import { BadgeCheck, Settings } from '@/lib/icons';
import type { PersonalityListItem } from '@/types/personality';

import { ChoiceTile } from '../ChoiceTile';
import { useTour } from '../tour-context';
import { polish, useTourText } from '../tour-text';
import { TourStepLayout } from '../TourStepLayout';
import { TypedLine } from '../TypedLine';
import {
  isTourToneCode,
  sampleLine,
  toneCards,
  toneFace,
  toneLedeKeys,
  type SampleLine,
} from './tone-cards';

/**
 * LIA's answer in a tone, written as the chat writes one: the answer the tour has for that
 * tone, its facts marked, or the description the personality's author gave it.
 */
function ToneAnswer({ tone }: { tone: PersonalityListItem }) {
  const { lng } = useTour();
  const { say } = useTourText();
  const line: SampleLine = isTourToneCode(tone.code)
    ? sampleLine(say(`onboarding.tone.samples.${tone.code}`))
    : { text: polish(lng, tone.description), marks: [] };
  return (
    <span className="tour-typed">
      <TypedLine text={line.text} marks={line.marks} />
    </span>
  );
}

/** The question, and the answer in the tone in force, signed with it. */
function ToneScene({ tone }: { tone: PersonalityListItem }) {
  const { say } = useTourText();
  return (
    <div className="tour-tone">
      <div className="grid gap-2.5">
        <div className="flex justify-start">
          <Bubble from="person">{say('onboarding.tone.question')}</Bubble>
        </div>
        {/* The answer stays in place and is written anew for each tone: the line itself tells a
            screen reader its new words (`TypedLine`). */}
        <div className="grid justify-items-end gap-1.5">
          <span className="tour-tag tour-tone-tag">
            <span aria-hidden="true">{tone.emoji}</span>
            {tone.title}
          </span>
          <Bubble from="lia">
            <ToneAnswer tone={tone} />
          </Bubble>
        </div>
      </div>
      {isTourToneCode(tone.code) ? (
        <p className="tour-stage-note">
          <BadgeCheck
            className="mr-1 inline h-3.5 w-3.5 align-[-2px] text-primary"
            aria-hidden="true"
          />
          {say('onboarding.tone.legend')}
        </p>
      ) : null}
    </div>
  );
}

interface ToneChoiceProps {
  tone: PersonalityListItem;
  selected: boolean;
  /** Another choice is being saved: the card refuses, and keeps the keyboard. */
  blocked: boolean;
  /** This choice is the one being saved. */
  pending: boolean;
  onChoose: () => void;
}

/**
 * A tone to choose: the settings' own card where there is room for its description, and a
 * tile where there is not (two columns of a phone cut a name in the middle of a word).
 */
function ToneChoice({ tone, selected, blocked, pending, onChoose }: ToneChoiceProps) {
  const { narrow } = useTour();
  if (!narrow) {
    return (
      <StyleChoice
        personality={tone}
        selected={selected}
        blocked={blocked}
        pending={pending}
        steady
        // The tour draws its cards on its own ground, which is the page's.
        surface="primary"
        onSelect={onChoose}
      />
    );
  }
  return (
    <ChoiceTile
      label={tone.title}
      selected={selected}
      aria-disabled={blocked}
      aria-busy={pending || undefined}
      onClick={() => {
        if (!blocked) onChoose();
      }}
      picture={
        pending ? (
          <LoadingSpinner />
        ) : (
          <AnimatedEmoji
            glyph={tone.emoji}
            animate={selected}
            imgClassName="size-8 object-contain"
            spanClassName="text-2xl leading-8"
          />
        )
      }
    />
  );
}

export function ToneStep() {
  const { say } = useTourText();
  const {
    personalities,
    currentPersonality,
    currentPersonalityId,
    loading,
    updating,
    error,
    updatePersonality,
  } = usePersonality();
  const [pendingId, setPendingId] = useState<string | null>(null);
  // The tone chosen HERE: until then LIA introduces the one in force, afterwards it answers it.
  const [chosen, setChosen] = useState<string | null>(null);
  const inForce = selectedStyle(personalities, currentPersonality, currentPersonalityId);
  const cards = toneCards(personalities, inForce ?? null);
  const answering = chosen !== null && inForce?.code === chosen;

  const choose = async (tone: PersonalityListItem) => {
    // A card refuses by itself while a choice is being saved (`blocked`), and the door refuses a
    // second save; what is left to refuse here is the tone already in force: nothing to write.
    if (inForce?.id === tone.id) return;
    setPendingId(tone.id);
    try {
      await updatePersonality(tone.id);
      setChosen(tone.code);
    } catch {
      // The door has logged it; the application's own words say it, and the tone stays.
      toast.error(say('personality.update_error'));
    } finally {
      setPendingId(null);
    }
  };

  const line = answering
    ? `onboarding.tone.lines.${isTourToneCode(chosen) ? chosen : 'other'}`
    : 'onboarding.tone.line';

  return (
    <TourStepLayout
      line={say(line)}
      expression={toneFace(inForce?.code ?? '')}
      title={say('onboarding.tone.title')}
      lede={toneLedeKeys(loading ? 0 : cards.length, personalities.length)
        .map(key => say(`onboarding.tone.${key}`, { count: personalities.length }))
        .join(' ')}
      stageLabel={say('onboarding.tone.stage_label')}
      stage={inForce ? <ToneScene tone={inForce} /> : null}
    >
      {loading ? (
        <Skeleton label={say('common.loading')} className="h-40 w-full rounded-lg" />
      ) : cards.length > 0 ? (
        <div className="tour-tones">
          {cards.map(tone => (
            <ToneChoice
              key={tone.id}
              tone={tone}
              selected={inForce?.id === tone.id}
              blocked={updating || pendingId !== null}
              pending={pendingId === tone.id}
              onChoose={() => void choose(tone)}
            />
          ))}
        </div>
      ) : error ? (
        <p
          role="alert"
          className="m-0 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm leading-relaxed"
        >
          {say('personality.load_error')}
        </p>
      ) : null}
      <p className="tour-fineprint">
        <Settings aria-hidden="true" />
        {say('onboarding.tone.settings_hint')}
      </p>
    </TourStepLayout>
  );
}
