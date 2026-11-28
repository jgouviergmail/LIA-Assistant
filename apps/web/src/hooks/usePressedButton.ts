'use client';

/**
 * usePressedButton — several buttons share one act in flight; only the pressed one says so.
 *
 * A pager's Previous and Next, a card's answers, the sources a picture can come from: one flag
 * says an act of theirs is on its way. Put on every one of them, `isLoading` would draw a spinner
 * on each, and `disabled` would blur the one the person pressed (owner rule 2026-11-26: nothing
 * ever loses the focus). The pressed button takes `isLoading`; the others refuse meanwhile,
 * focusable (`aria-disabled`, a guard in the handler).
 *
 * A press belongs to the act it started, and is forgotten with it — so an act started elsewhere
 * afterwards (a card answered from the composer, another row's switch) spins none of them:
 * - an act that returns its promise is over when the promise settles, a confirmation the person
 *   dismissed included;
 * - an act that returns `false` started nothing after all (it only opened a dialog);
 * - any other act is over when the group, busy because of it, is idle again;
 * - an act that throws started nothing.
 * A press the button refuses (`refused`) is never remembered. So return the act's promise, never
 * `void` it: an act that returns nothing and starts nothing keeps its press until the group's
 * next act ends, and a group idle then busy again within one render goes on spinning the old
 * press. Watching a promise settle handles its rejection: the act owns its errors.
 */
import { useState } from 'react';

/** What a button of the group takes: spread it on a `Button`. */
export interface PressedButtonProps {
  isLoading: boolean;
  'aria-disabled': true | undefined;
  onClick: () => void;
}

/** What a press starts: its promise, `false` for nothing, anything else when the group says. */
export type PressedAct = () => unknown;

function isThenable(value: unknown): value is PromiseLike<unknown> {
  return (
    typeof value === 'object' &&
    value !== null &&
    'then' in value &&
    typeof value.then === 'function'
  );
}

/**
 * @param busy - The group refuses a press: an act of it is on its way, or its outcome is not
 * known yet.
 * @param inFlight - An act is on its way, which the pressed button says; by default, `busy`. An
 * act whose answer was lost is busy but no longer in flight: nothing spins, all refuse.
 * @returns For a button of the group — its id, its act, and whether it cannot act now (a pager
 * at its end): the props to spread on it.
 */
export function usePressedButton<T extends string>(
  busy: boolean,
  inFlight: boolean = busy
): (id: T, act: PressedAct, refused?: boolean) => PressedButtonProps {
  // The press is a token: a promise that settles late never forgets a newer press.
  const [pressed, setPressed] = useState<{ id: T; press: object } | null>(null);
  const [wasBusy, setWasBusy] = useState(busy);
  // Adjusted during render, never in an effect: the group idle again after its act shows no
  // press of the past. Not before: a parent may say the act is on its way a render later.
  if (wasBusy !== busy) {
    setWasBusy(busy);
    if (!busy) setPressed(null);
  }
  return (id, act, refused = false) => ({
    isLoading: busy && inFlight && pressed?.id === id,
    'aria-disabled': busy || refused || undefined,
    onClick: () => {
      if (busy || refused) return;
      const press = {};
      setPressed({ id, press });
      const forget = () => setPressed(current => (current?.press === press ? null : current));
      let started: unknown;
      try {
        started = act();
      } catch (error) {
        // An act that throws started nothing: its press goes with it, its error with the caller.
        forget();
        throw error;
      }
      if (started === false) forget();
      else if (isThenable(started)) started.then(forget, forget);
    },
  });
}
