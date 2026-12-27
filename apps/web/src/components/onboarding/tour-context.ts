'use client';

/**
 * What the dialogue of the guided tour hands its steps.
 *
 * A step never reads the instance or the account for itself to decide what the
 * tour holds: it reads `offer` and `steps`, the same ones the frame counts with.
 */
import { createContext, useContext } from 'react';

import type { PressedAct, PressedButtonProps } from '@/hooks/usePressedButton';
import type { Language } from '@/i18n/settings';
import type { ChatStarterId } from '@/lib/chat-starters';

import type { TourOffer, TourStepDefinition } from './tour-steps';

export interface TourContextValue {
  lng: Language;
  offer: TourOffer;
  /** The offered steps: whatever counts or names the steps starts here. */
  steps: readonly TourStepDefinition[];
  /** The frame is narrow: read on the frame itself, never on the window. */
  narrow: boolean;
  /** A way out is on its way: every other one refuses meanwhile. */
  busy: boolean;
  /**
   * A button of the tour's one busy group (`usePressedButton`): the one pressed
   * says it is busy and keeps the keyboard, the others refuse.
   */
  press: (id: string, act: PressedAct, refused?: boolean) => PressedButtonProps;
  /**
   * Persists the end of the tour, THEN navigates; stays in the tour when the
   * persistence fails. `href` is already localized (`chatDraftHref`,
   * `guideHomeHref`, `helpHref`).
   */
  leave: (href: string) => Promise<boolean>;
  /** The first request the person chose, written in the chat by the last button. */
  starter: ChatStarterId;
  setStarter: (id: ChatStarterId) => void;
}

export const TourContext = createContext<TourContextValue | null>(null);

/** The tour a step is drawn in. Throws outside of it: a step has no meaning alone. */
export function useTour(): TourContextValue {
  const tour = useContext(TourContext);
  if (!tour) throw new Error('useTour: a step is drawn outside the guided tour');
  return tour;
}
