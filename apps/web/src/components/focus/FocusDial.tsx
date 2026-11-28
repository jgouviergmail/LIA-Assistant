/**
 * FocusDial — the time of one interval on its ring.
 *
 * The lit arc is the share of the planned time still ahead: whole before the
 * start, empty at the end. It is a picture of the figure printed in its middle,
 * so it is hidden from the ear, and the timer keeps its own role and name.
 */
import type { ReactNode } from 'react';

import { cn } from '@/lib/utils';

const CENTRE = 60;
const RADIUS = 52;
const STROKE = 8;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

/**
 * What a clock reads as on the ring; the heading beside it says the same in words.
 * A held clock is quiet, not alarming: a pause is the person's own choice, and the
 * warning ink on a ring this size read as a failure.
 */
const DIAL_INK = {
  running: 'text-primary',
  held: 'text-muted-foreground',
} as const;

export type FocusDialTone = keyof typeof DIAL_INK;

/**
 * The share of the planned time still ahead, held within the ring.
 *
 * Args:
 *   remainingSeconds: What the clock still owes.
 *   plannedSeconds: The duration the interval was prepared for.
 *
 * Returns:
 *   A value from 0 (nothing left) to 1 (the whole plan); 0 when no plan is known.
 */
export function dialShare(remainingSeconds: number, plannedSeconds: number): number {
  if (!(plannedSeconds > 0) || !Number.isFinite(remainingSeconds)) return 0;
  return Math.min(1, Math.max(0, remainingSeconds / plannedSeconds));
}

export interface FocusDialProps {
  /** The lit share of the ring, from 0 to 1. */
  share: number;
  tone?: FocusDialTone;
  /** What stands in its middle: the timer and its caption. */
  children: ReactNode;
}

export function FocusDial({ share, tone = 'running', children }: FocusDialProps) {
  const lit = Math.min(1, Math.max(0, share));
  return (
    <div className="relative mx-auto aspect-square w-full max-w-56 shrink-0">
      <svg
        viewBox="0 0 120 120"
        className={cn('block size-full -rotate-90', DIAL_INK[tone])}
        aria-hidden="true"
        focusable="false"
        data-testid="focus-dial"
        data-share={lit.toFixed(3)}
      >
        <circle
          cx={CENTRE}
          cy={CENTRE}
          r={RADIUS}
          fill="none"
          stroke="currentColor"
          strokeWidth={STROKE}
          className="opacity-20"
        />
        {lit > 0 && (
          <circle
            cx={CENTRE}
            cy={CENTRE}
            r={RADIUS}
            fill="none"
            stroke="currentColor"
            strokeWidth={STROKE}
            strokeLinecap="round"
            // The spent share opens from twelve o'clock, clockwise, as a hand
            // would cross it. The offset stays positive: one turn of the
            // pattern further is the same picture, and an engine that ignores a
            // negative offset would draw a full ring.
            strokeDasharray={`${CIRCUMFERENCE} ${CIRCUMFERENCE}`}
            strokeDashoffset={CIRCUMFERENCE * (1 + lit)}
            data-testid="focus-dial-lit"
            className="transition-[stroke-dashoffset] duration-1000 ease-linear motion-reduce:transition-none"
          />
        )}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 px-7 text-center">
        {children}
      </div>
    </div>
  );
}
