'use client';

import { useId, useRef, useState, type ReactNode } from 'react';
import { Check } from '@/lib/icons';
import { MonochromeIcons } from '@/lib/icon-style-context';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';

/** Where one step stands for the person reading the guide. */
export type TogetherStepState = 'done' | 'current' | 'upcoming';

/**
 * The guide of a shared session: what to do, in order, and where one stands.
 *
 * Sharing a session takes three acts spread over two people, and the screen
 * showed them as a box of buttons in no order. A numbered list says the order;
 * the marker says what is done, what asks for the person now, and what waits.
 * Same marker as the session's own journey (`JourneySteps`).
 */
export function TogetherSteps({ label, children }: { label: string; children: ReactNode }) {
  return (
    <ol aria-label={label} className="space-y-5">
      {children}
    </ol>
  );
}

export function TogetherStep({
  number,
  state,
  title,
  doneLabel,
  children,
}: {
  number: number;
  state: TogetherStepState;
  title: string;
  /** Said after the title of a finished step, for a reader who cannot see the check. */
  doneLabel: string;
  children?: ReactNode;
}) {
  return (
    <li
      aria-current={state === 'current' ? 'step' : undefined}
      className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3"
    >
      <span
        aria-hidden="true"
        className={cn(
          'flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold tabular-nums',
          state === 'current' ? 'bg-primary text-primary-foreground' : 'bg-muted',
          state === 'upcoming' && 'text-muted-foreground'
        )}
      >
        <MonochromeIcons>
          {state === 'done' ? <Check className="size-3.5" /> : number}
        </MonochromeIcons>
      </span>
      <div className="min-w-0 space-y-3">
        <p
          className={cn(
            'text-sm font-semibold leading-6',
            state === 'upcoming' && 'text-muted-foreground'
          )}
        >
          {title}
          {state === 'done' && <span className="sr-only"> ({doneLabel})</span>}
        </p>
        {children}
      </div>
    </li>
  );
}

/** A line of explanation under a step's title. */
export function StepHint({ children }: { children: ReactNode }) {
  return <p className="max-w-reading text-sm leading-relaxed text-muted-foreground">{children}</p>;
}

/**
 * An act that needs an explicit consent: the box and the button that follows it.
 *
 * The box belongs to ONE act and sits right above it. Before, a single box near
 * « open a session » also gated « accept the invitation » in another frame, and
 * a click on the act did nothing and said nothing. Here the act is never marked
 * unavailable for a missing consent: asked for too early, it says what is missing
 * (`nudge`, announced to a screen reader) and hands the focus to the box.
 */
export function ConsentAct({
  consent,
  action,
  nudge,
  busy,
  onConfirm,
  secondary,
}: {
  /** What the person agrees to, already translated. */
  consent: string;
  /** The act's label. */
  action: ReactNode;
  /** What to say when the act is asked for before the box is ticked. */
  nudge: string;
  busy: boolean;
  onConfirm: () => void;
  /** A way out standing beside the act (decline an invitation). */
  secondary?: ReactNode;
}) {
  const id = useId();
  const box = useRef<HTMLInputElement>(null);
  const [agreed, setAgreed] = useState(false);
  const [nudged, setNudged] = useState(false);
  return (
    <div className="space-y-3">
      <label htmlFor={id} className="flex items-start gap-2.5 text-sm leading-relaxed">
        <Checkbox
          ref={box}
          id={id}
          className="mt-1"
          checked={agreed}
          onChange={event => {
            setAgreed(event.target.checked);
            setNudged(false);
          }}
        />
        <span className="min-w-0">{consent}</span>
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          className="h-auto min-h-11 whitespace-normal"
          aria-disabled={busy}
          aria-describedby={nudged ? `${id}-nudge` : undefined}
          onClick={() => {
            if (busy) return;
            if (agreed) return onConfirm();
            setNudged(true);
            box.current?.focus();
          }}
        >
          {action}
        </Button>
        {secondary}
      </div>
      {nudged && (
        <p id={`${id}-nudge`} role="status" className="text-sm text-muted-foreground">
          {nudge}
        </p>
      )}
    </div>
  );
}
