'use client';

/**
 * The guided tour a new account opens LIA on, and anyone replays from the help
 * page: a dialogue presented by the person's companion, whose steps are ONE
 * table (`tour-steps.ts`).
 *
 * This file is the frame: what is counted, how the steps are walked, and how
 * the tour ends. A step draws its own words, stage and choices.
 *
 * The end is the contract of the dialogue this one replaces, each line of which
 * was a defect once: every way out of a first tour persists `onboarding_completed`
 * (the layout mounts the tour on every navigation while the flag is false), a way
 * out that navigates does so only once the persistence succeeded, and the button
 * pressed stays busy and keeps the keyboard. A tour replayed by an account that
 * finished it records nothing, so that none of its ways out waits for the server.
 *
 * No close cross, no Escape, no click outside: the ways out are named buttons.
 */

import Image from 'next/image';
import { useRouter } from 'next/navigation';
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ComponentType,
  type CSSProperties,
  type KeyboardEvent,
} from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { useElementWidth } from '@/hooks/useElementWidth';
import { usePressedButton } from '@/hooks/usePressedButton';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import apiClient from '@/lib/api-client';
import { LIA_MARK_SRC } from '@/lib/brand';
import { chatDraftHref } from '@/lib/chat-href';
import { CHAT_STARTER_IDS, starterTextKey, type ChatStarterId } from '@/lib/chat-starters';
import { ChevronLeft, ChevronRight, MessageSquare } from '@/lib/icons';
import { logger } from '@/lib/logger';
import { loadPageSentences } from '@/lib/user-guide/page-sentences';

import { OnboardingDialogContent } from './OnboardingDialogContent';
import { LookStep } from './steps/LookStep';
import { LoopStep } from './steps/LoopStep';
import { MemoryStep } from './steps/MemoryStep';
import { PlanStep } from './steps/PlanStep';
import { SignalStep } from './steps/SignalStep';
import { StartStep } from './steps/StartStep';
import { ToneStep } from './steps/ToneStep';
import { WelcomeStep } from './steps/WelcomeStep';
import { TourContext, type TourContextValue } from './tour-context';
import {
  nearestOffered,
  offeredSteps,
  stepsOfAct,
  TOUR_ACTS,
  type TourOffer,
  type TourStepId,
} from './tour-steps';

import '@/styles/onboarding.css';

export interface OnboardingTourProps {
  lng: Language;
  open: boolean;
  /** The tour is over (its completion persisted, for a first tour): the owner closes it. */
  onComplete: () => void;
}

/** A step without a view does not compile. */
const STEP_VIEWS: Record<TourStepId, ComponentType> = {
  welcome: WelcomeStep,
  loop: LoopStep,
  memory: MemoryStep,
  signal: SignalStep,
  tone: ToneStep,
  look: LookStep,
  plan: PlanStep,
  start: StartStep,
};

/** Under this width the frame is one column (`styles/onboarding.css` holds the same figure). */
const NARROW_FRAME_BELOW_PX = 860;

const EDITABLE = 'input, textarea, select, [contenteditable]:not([contenteditable="false"])';

/**
 * Whether an arrow key turns the page.
 *
 * Not from a field, where an arrow moves the caret. And not from anything the
 * frame does not contain itself: React hands a portal's key presses to its
 * parent, so a dialogue opened over the tour (the notifications prompt) would
 * otherwise turn its pages.
 *
 * @param target - What the key was pressed on.
 * @param frame - The tour's own element.
 * @returns True when the press belongs to the tour.
 */
export function arrowTurnsPage(target: EventTarget | null, frame: Element): boolean {
  if (!(target instanceof Element) || !frame.contains(target)) return false;
  return target.closest(EDITABLE) === null;
}

type Progress = 'done' | 'now' | 'todo';

function progressOf(rank: number, current: number): Progress {
  if (rank < current) return 'done';
  return rank === current ? 'now' : 'todo';
}

export function OnboardingTour({ lng, open, onComplete }: OnboardingTourProps) {
  const { t } = useTranslation(lng);
  const { user, refreshUser } = useAuth();
  const { config, error: configError } = useAppConfig();
  const router = useRouter();

  const offer = useMemo<TourOffer>(() => ({ config, user: user ?? null }), [config, user]);
  const steps = useMemo(() => offeredSteps(offer), [offer]);
  const [askedId, setAskedId] = useState<TourStepId>(steps[0].id);
  const [direction, setDirection] = useState<'forward' | 'back'>('forward');
  const [starter, setStarter] = useState<ChatStarterId>(CHAT_STARTER_IDS[0]);
  const [saving, setSaving] = useState(false);
  const bodyRef = useRef<HTMLDivElement>(null);
  const [setFrame, frameWidth] = useElementWidth<HTMLDivElement>();
  const narrow = frameWidth !== null && frameWidth < NARROW_FRAME_BELOW_PX;

  // A step that stops being offered while it is read gives way to the one before it.
  const current = nearestOffered(steps, askedId);
  const rank = steps.indexOf(current);
  const isFirst = rank === 0;
  const isLast = rank === steps.length - 1;
  // What is not known is not offered, so the steps would change in number under the reader's
  // eyes: the tour waits for the instance's answer, or for its failure to answer.
  const ready = config !== null || Boolean(configError);

  const focusTitle = useCallback(() => {
    const body = bodyRef.current;
    if (!body) return;
    body.scrollTop = 0;
    // The title is where a screen reader starts a step; it is no control.
    body.querySelector<HTMLElement>('h2')?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    if (ready && open) focusTitle();
  }, [current.id, ready, open, focusTitle]);

  // The plan reads what each page is for in the guide's file of this language (some fifty
  // kilobytes): asked for as the tour opens, it is there when the plan is reached.
  useEffect(() => {
    if (!open) return;
    loadPageSentences(lng).catch(() => {
      // The plan asks again when it is drawn, and is the one that says a file never came.
    });
  }, [open, lng]);

  const go = useCallback(
    (delta: 1 | -1) => {
      const next = steps[rank + delta];
      // No page is turned while a way out is being persisted.
      if (!next || saving) return;
      setDirection(delta === 1 ? 'forward' : 'back');
      setAskedId(next.id);
    },
    [steps, rank, saving]
  );

  // Replayed from the help page: the account finished the tour, and nothing is left to record.
  const finished = user?.onboarding_completed === true;

  const complete = useCallback(async (): Promise<boolean> => {
    // A click is flushed before the next one is handled: the state is enough to refuse a second.
    if (saving) return false;
    // Recording it again would only add a way to fail, and the tour has no other way out: a
    // server that does not answer would hold the reader in a dialogue they opened to look at.
    if (finished) {
      onComplete();
      return true;
    }
    setSaving(true);
    try {
      await apiClient.patch('/auth/me/onboarding-preference', { onboarding_completed: true });
      onComplete();
      // The profile follows in the background: the tour is already closed.
      void refreshUser().catch((error: unknown) => {
        logger.error('onboarding_user_refresh_failed', error as Error, {
          component: 'OnboardingTour',
        });
      });
      return true;
    } catch (error) {
      logger.error('onboarding_preference_update_failed', error as Error, {
        component: 'OnboardingTour',
      });
      // Why the button did nothing, and what to do: the same button tries again.
      toast.error(t('onboarding.save_error'));
      return false;
    } finally {
      setSaving(false);
    }
  }, [finished, onComplete, refreshUser, saving, t]);

  const leave = useCallback(
    async (href: string): Promise<boolean> => {
      const persisted = await complete();
      if (persisted) router.push(href);
      return persisted;
    },
    [complete, router]
  );

  const press = usePressedButton<string>(saving);

  const tour = useMemo<TourContextValue>(
    () => ({ lng, offer, steps, narrow, busy: saving, press, leave, starter, setStarter }),
    [lng, offer, steps, narrow, saving, press, leave, starter]
  );

  if (!ready) return null;

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    // With a modifier the arrows are the browser's (history) or the reader's (selection).
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (!arrowTurnsPage(event.target, event.currentTarget)) return;
    event.preventDefault();
    go(event.key === 'ArrowRight' ? 1 : -1);
  };

  const StepView = STEP_VIEWS[current.id];
  const openChat = () => leave(chatDraftHref(lng, t(starterTextKey(starter))));
  const advance = () => {
    go(1);
    // Nothing is in flight after a page turn: the press is forgotten at once.
    return false;
  };

  return (
    <Dialog open={open} onOpenChange={() => {}}>
      <OnboardingDialogContent
        ref={setFrame}
        lng={lng}
        className="tour-frame"
        onEscapeKeyDown={event => event.preventDefault()}
        onInteractOutside={event => event.preventDefault()}
        onOpenAutoFocus={event => {
          // Not the first button of the frame: the step's title.
          event.preventDefault();
          focusTitle();
        }}
        onKeyDown={onKeyDown}
      >
        <TourContext.Provider value={tour}>
          <header className="tour-top">
            <div className="tour-brand">
              <Image src={LIA_MARK_SRC} alt="" width={28} height={28} className="tour-mark" />
              {/* The list of acts beside it already says the act to a screen reader. */}
              <span className="tour-brand-name" aria-hidden={narrow || undefined}>
                {narrow ? t(`onboarding.acts.${current.act}`) : t('onboarding.brand')}
              </span>
            </div>
            <ol className="tour-acts" aria-label={t('onboarding.progress_label')}>
              {TOUR_ACTS.map(act => {
                const own = stepsOfAct(steps, act);
                if (own.length === 0) return null;
                const first = steps.indexOf(own[0]);
                const state: Progress =
                  rank < first ? 'todo' : rank >= first + own.length ? 'done' : 'now';
                return (
                  <li
                    key={act}
                    className="tour-act"
                    data-state={state}
                    aria-current={state === 'now' ? 'step' : undefined}
                    style={{ '--tour-act-steps': own.length } as CSSProperties}
                  >
                    <span className={narrow ? 'sr-only' : 'tour-act-name'}>
                      {t(`onboarding.acts.${act}`)}
                    </span>
                    <span className="tour-act-bars" aria-hidden="true">
                      {own.map(step => (
                        <span
                          key={step.id}
                          className="tour-step-bar"
                          data-testid="tour-step-bar"
                          data-state={progressOf(steps.indexOf(step), rank)}
                        />
                      ))}
                    </span>
                  </li>
                );
              })}
            </ol>
            <Button
              variant="ghost"
              size="sm"
              className="tour-skip text-muted-foreground"
              aria-label={t('onboarding.skip')}
              {...press('skip', complete)}
            >
              {narrow ? t('onboarding.skip_short') : t('onboarding.skip')}
            </Button>
          </header>

          <div ref={bodyRef} className="tour-body" data-direction={direction}>
            <div key={current.id} className="tour-step" data-step={current.id}>
              <StepView />
            </div>
          </div>

          <footer className="tour-nav">
            {isFirst ? (
              <span />
            ) : (
              <Button
                variant="outline"
                className="tour-nav-button"
                aria-label={t('common.previous')}
                {...press('previous', () => {
                  go(-1);
                  return false;
                })}
              >
                <ChevronLeft aria-hidden="true" />
                {narrow ? null : t('common.previous')}
              </Button>
            )}
            <p className={narrow ? 'sr-only' : 'tour-count'} aria-live="polite">
              {t('onboarding.step_count', { current: rank + 1, total: steps.length })}
            </p>
            <Button
              className="tour-nav-button tour-nav-primary"
              {...press('primary', isLast ? openChat : advance)}
            >
              {t(
                isLast
                  ? 'onboarding.nav.open_chat'
                  : isFirst
                    ? 'onboarding.nav.begin'
                    : 'onboarding.nav.continue'
              )}
              {isLast ? <MessageSquare aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
            </Button>
          </footer>
        </TourContext.Provider>
      </OnboardingDialogContent>
    </Dialog>
  );
}
