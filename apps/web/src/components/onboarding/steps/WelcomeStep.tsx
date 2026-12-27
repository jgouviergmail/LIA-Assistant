'use client';

/**
 * « Faisons connaissance » — who LIA is in one sentence, and what the tour holds.
 *
 * The companion wakes, then speaks. The programme is read from the steps this
 * instance offers this account: it names no step that will not come and counts
 * the ones that will, and the sentence that introduces LIA claims no memory
 * where there is none.
 */
import type { EyeExpression } from '@/components/eyes/expression-engine';
import { Lightbulb, Palette, Rocket, RotateCcw, type LucideIcon } from '@/lib/icons';

import { useTour } from '../tour-context';
import { stepsOfAct, TOUR_ACTS, type TourAct } from '../tour-steps';
import { useTourText } from '../tour-text';
import { TourStepLayout } from '../TourStepLayout';
import { useTimeline } from '../useTimeline';
import { firstNameOf } from './first-name';

/** The wait before each face of the waking, and the face held from then on. */
const WAKE_DELAYS = [900, 520, 380] as const;
const WAKE_FACES: readonly EyeExpression[] = ['sleep', 'sleepy', 'neutral', 'joy'];
/** The moment LIA is awake enough to speak. */
const SPEAKS_FROM = 2;

const ACT_ICONS: Record<TourAct, LucideIcon> = {
  understand: Lightbulb,
  personalise: Palette,
  start: Rocket,
};

export function WelcomeStep() {
  const { offer, steps } = useTour();
  const { t, say } = useTourText();
  const moment = useTimeline(WAKE_DELAYS);
  const name = firstNameOf(offer.user?.full_name);
  const remembers = steps.some(step => step.id === 'memory');

  return (
    <TourStepLayout
      hostSize="hero"
      speaking={moment >= SPEAKS_FROM}
      line={name ? say('onboarding.welcome.line_named', { name }) : say('onboarding.welcome.line')}
      expression={WAKE_FACES[moment]}
      title={say('onboarding.welcome.title')}
      lede={say(remembers ? 'onboarding.welcome.lede' : 'onboarding.welcome.lede_plain')}
      stageLabel={say('onboarding.welcome.stage_label')}
      stage={
        <ol className="tour-programme">
          {TOUR_ACTS.map(act => {
            // What follows: the welcome does not announce itself.
            const ahead = stepsOfAct(steps, act).filter(step => step.id !== 'welcome');
            if (ahead.length === 0) return null;
            const Icon = ACT_ICONS[act];
            return (
              <li key={act} className="tour-programme-act">
                <span className="tour-tile-icon" aria-hidden="true">
                  <Icon />
                </span>
                <div className="min-w-0">
                  <strong className="block text-px-15 font-semibold">
                    {say(`onboarding.acts.${act}`)}
                  </strong>
                  <p className="mt-0.5 text-px-13 text-muted-foreground">
                    {ahead.map(step => say(`onboarding.${step.id}.programme`)).join(' · ')}
                  </p>
                </div>
                <span className="whitespace-nowrap text-xs font-medium tabular-nums text-muted-foreground">
                  {say('onboarding.welcome.steps', { count: ahead.length })}
                </span>
              </li>
            );
          })}
        </ol>
      }
    >
      <p className="tour-fineprint">
        <RotateCcw aria-hidden="true" />
        {/* The help page under the name the application gives it: a renamed page renames itself. */}
        {say('onboarding.welcome.replay_hint', { help: t('navigation.faq') })}
      </p>
    </TourStepLayout>
  );
}
