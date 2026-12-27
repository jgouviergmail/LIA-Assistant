'use client';

/**
 * What every step of the tour is made of, in the order it is read: LIA's words
 * (its companion and its line, a title, a paragraph), the stage that plays what
 * is said, then what the person can choose.
 *
 * The order is the DOM's: it is the one a narrow frame draws from top to bottom
 * and the one a screen reader follows. A wide frame stands the stage beside the
 * words; that is the sheet's doing (`styles/onboarding.css`), never the DOM's.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react';

import type { EyeExpression } from '@/components/eyes/expression-engine';
import { Button } from '@/components/ui/button';
import { RotateCcw } from '@/lib/icons';
import { prefersReducedMotion } from '@/lib/utils/motion';

import { TourHost, type TourHostSize } from './TourHost';
import { useTourText } from './tour-text';

export interface TourStepLayoutProps {
  /** What LIA says at this moment. */
  line: string;
  expression: EyeExpression;
  hostSize?: TourHostSize;
  /** False while LIA has not said its line yet. */
  speaking?: boolean;
  title: string;
  lede: string;
  /**
   * LIA's interface in miniature; null where the step has nothing to play (what it shows did
   * not come), and the stage is then not drawn at all rather than drawn empty.
   */
  stage: ReactNode;
  /** The stage's name for a screen reader: what is being demonstrated. */
  stageLabel: string;
  /** Plays the stage again, where it holds a scene. */
  onReplay?: () => void;
  /**
   * Where the stage's scene stands (its moment, its state): when it changes, the newest moment
   * of the stage is brought into sight. A scene's point is often its last moment, and on a
   * narrow frame that moment is drawn under the fold.
   */
  follow?: string | number;
  /** What the person can choose. */
  children?: ReactNode;
}

export function TourStepLayout({
  line,
  expression,
  hostSize,
  speaking,
  title,
  lede,
  stage,
  stageLabel,
  onReplay,
  follow,
  children,
}: TourStepLayoutProps) {
  const { t } = useTourText();
  const stageRef = useRef<HTMLElement>(null);
  const [reduced] = useState(prefersReducedMotion);
  const followed = useRef(follow);
  useEffect(() => {
    // Not at arrival: a step opens on its top. And never for a reader who asked for less
    // motion: their scene is whole from the start, and nothing moves by itself.
    if (followed.current === follow) return;
    followed.current = follow;
    if (reduced) return;
    const moments = stageRef.current?.querySelectorAll('.tour-moment');
    // The tour's own body scrolls, by no more than what shows the moment; the page is locked.
    moments?.[moments.length - 1]?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [follow, reduced]);
  return (
    <>
      <div className="tour-intro">
        <TourHost line={line} expression={expression} size={hostSize} speaking={speaking} />
        {/* The dialogue hands the focus to this title when the step is reached. */}
        <h2 tabIndex={-1} className="tour-title">
          {title}
        </h2>
        <p className="tour-lede">{lede}</p>
      </div>
      {stage === null || stage === undefined ? null : (
        <section ref={stageRef} className="tour-stage" aria-label={stageLabel}>
          {onReplay ? (
            <Button variant="ghost" size="sm" className="tour-replay" onClick={onReplay}>
              <RotateCcw aria-hidden="true" />
              {t('onboarding.replay')}
            </Button>
          ) : null}
          {stage}
        </section>
      )}
      {children ? <div className="tour-extra">{children}</div> : null}
    </>
  );
}
