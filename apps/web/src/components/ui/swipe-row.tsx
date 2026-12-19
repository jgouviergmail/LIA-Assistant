'use client';

/**
 * SwipeRow — a list row a finger slides aside to run its delete (owner request 2026-12-05: on a
 * phone, a mail is deleted « sur un swipe gauche et swipe droit », in the mailbox and in the
 * inbox analysis alike).
 *
 * The slide is a shortcut, never the only way: the same act stays in the row's « ⋮ », reached by
 * the keyboard and named for a screen reader (WCAG 2.5.1, ADR-208), so what the slide reveals is
 * decorative. Only a finger slides a row: a mouse keeps its clicks, its text selection and its
 * drags. A vertical travel stays the page's scroll and a pinch its zoom (`touch-action: pan-y
 * pinch-zoom`); the row is claimed by a travel clearly sideways.
 *
 * Either way, past a third of the row (`ARM_MAX_PX` at most) the act is armed and its mark grows;
 * released there, the row leaves the way it went and the act runs. A row still on the page once
 * the act settled — refused, asked and declined — comes back. The click a slide ends on is not a
 * press: it opens nothing. Without motion the row moves at once.
 *
 * The row clips what slides only while something slides: at rest a focus ring drawn past its
 * edge (a link the row's width) is the keyboard's, and nothing may cut it.
 *
 * What the slide reveals says what the act is: a delete by default (red, a bin), any other act
 * in the neutral look with its own mark (the feed's « remove from the feed », owner 2026-12-14:
 * one row, its final act changed).
 */

import {
  useEffect,
  useRef,
  useState,
  type HTMLAttributes,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';

import { MonochromeIcons } from '@/lib/icon-style-context';
import { Trash2, type LucideIcon } from '@/lib/icons';
import { cn } from '@/lib/utils';

/** A travel below this is not yet a slide: a tap, or the start of a scroll. */
const SLOP_PX = 10;
/** The share of the row's width a slide must reach to arm the act… */
const ARM_RATIO = 1 / 3;
/** …never more than this on a wide row (and this where the width cannot be read). */
const ARM_MAX_PX = 128;
/** The way back takes 200 ms (`duration-200`): the row clips until it is home. */
const HOME_MS = 250;

/** Where a slide arms its act, on a row this wide. */
export function armDistance(width: number): number {
  return width > 0 ? Math.min(width * ARM_RATIO, ARM_MAX_PX) : ARM_MAX_PX;
}

interface Held {
  pointerId: number;
  x: number;
  y: number;
  width: number;
  sliding: boolean;
}

export interface SwipeRowProps extends HTMLAttributes<HTMLElement> {
  /**
   * The act a slide runs, the one the row's « ⋮ » holds; what it returns settles when the act
   * did, or did not. None: the row does not slide.
   */
  onSwipe: (() => unknown) | null;
  /** The row's own surface, OPAQUE: what slides over the act's colour. */
  surfaceClassName: string;
  /**
   * The list item itself (default), or a block inside one, where the item holds more than the
   * row (a letter heading the rows under it stays put while its row slides).
   */
  as?: 'li' | 'div';
  /** What the act is: a delete (default: red, a bin), or another act on a neutral ground. */
  look?: 'delete' | 'neutral';
  /** The mark the slide reveals for a neutral act (a delete keeps its bin). */
  markIcon?: LucideIcon;
}

/** The ground and ink each look of the act wears behind the row. */
const ACT_GROUND: Record<NonNullable<SwipeRowProps['look']>, string> = {
  delete: 'bg-destructive text-destructive-foreground',
  neutral: 'bg-muted text-foreground',
};

export function SwipeRow({
  onSwipe,
  surfaceClassName,
  as: Element = 'li',
  look = 'delete',
  markIcon,
  className,
  children,
  ...rest
}: SwipeRowProps) {
  const [offset, setOffset] = useState(0);
  const [armAt, setArmAt] = useState(ARM_MAX_PX);
  const [settling, setSettling] = useState(false);
  // The side the act's mark stands on: kept while the row comes back, so the mark stays put.
  const [side, setSide] = useState<'start' | 'end'>('end');
  const held = useRef<Held | null>(null);
  const slid = useRef(false);
  const acting = useRef(false);
  const mounted = useRef(false);
  const home = useRef<number | undefined>(undefined);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      window.clearTimeout(home.current);
    };
  }, []);

  /** Moves the row on its own, then — back home — stops clipping once the way back is drawn. */
  const settle = (to: number) => {
    window.clearTimeout(home.current);
    setSettling(true);
    setOffset(to);
    if (to !== 0) return;
    home.current = window.setTimeout(() => {
      if (mounted.current) setSettling(false);
    }, HOME_MS);
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    slid.current = false;
    if (!onSwipe || acting.current || event.pointerType !== 'touch' || !event.isPrimary) return;
    held.current = {
      pointerId: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      width: event.currentTarget.getBoundingClientRect().width,
      sliding: false,
    };
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const gesture = held.current;
    if (!gesture || event.pointerId !== gesture.pointerId) return;
    const dx = event.clientX - gesture.x;
    const dy = event.clientY - gesture.y;
    if (!gesture.sliding) {
      // Down first is the page's scroll: the row lets it go for this touch.
      if (Math.abs(dy) > SLOP_PX && Math.abs(dy) >= Math.abs(dx)) {
        held.current = null;
        return;
      }
      if (Math.abs(dx) <= SLOP_PX) return;
      gesture.sliding = true;
      event.currentTarget.setPointerCapture(event.pointerId);
      setArmAt(armDistance(gesture.width));
      window.clearTimeout(home.current);
      setSettling(false);
    }
    setOffset(dx);
    if (dx !== 0) setSide(dx > 0 ? 'start' : 'end');
  };

  const release = (event: ReactPointerEvent<HTMLDivElement>, cancelled: boolean) => {
    const gesture = held.current;
    if (!gesture || event.pointerId !== gesture.pointerId) return;
    held.current = null;
    if (!gesture.sliding) return;
    slid.current = true;
    const dx = event.clientX - gesture.x;
    if (cancelled || !onSwipe || Math.abs(dx) < armDistance(gesture.width)) {
      settle(0);
      return;
    }
    // The row leaves the way it went, and stays out while its act is on its way.
    settle(Math.sign(dx) * (gesture.width > 0 ? gesture.width : window.innerWidth));
    acting.current = true;
    void Promise.resolve()
      .then(onSwipe)
      // The act tells its own refusal; the row only comes back.
      .catch(() => undefined)
      .finally(() => {
        acting.current = false;
        if (mounted.current) settle(0);
      });
  };

  const onClickCapture = (event: ReactMouseEvent<HTMLDivElement>) => {
    // Only the click a pointer's gesture ends on counts presses (`detail`): a keyboard's, or a
    // program's, is never the slide's, even when no click followed the slide.
    if (!slid.current || event.detail === 0) return;
    slid.current = false;
    event.preventDefault();
    event.stopPropagation();
  };

  const armed = offset !== 0 && Math.abs(offset) >= armAt;
  const moving = offset !== 0 || settling;
  const Mark = look === 'neutral' && markIcon ? markIcon : Trash2;
  return (
    <Element className={cn('relative', moving && 'overflow-hidden', className)} {...rest}>
      {moving ? (
        <div
          aria-hidden="true"
          data-swipe-act={look}
          className={cn(
            'absolute inset-0 flex items-center px-6',
            ACT_GROUND[look],
            side === 'start' ? 'justify-start' : 'justify-end'
          )}
        >
          {/* On the act's solid colour a glyph wears the label's colour, whatever icon style
              the person chose: a coloured family's fixed hues clash with red. */}
          <MonochromeIcons>
            <Mark className={cn('size-5 motion-safe:transition-transform', armed && 'scale-125')} />
          </MonochromeIcons>
        </div>
      ) : null}
      <div
        className={cn(
          'relative',
          onSwipe && 'touch-pan-y touch-pinch-zoom',
          offset !== 0 && 'select-none',
          settling &&
            'motion-safe:transition-transform motion-safe:duration-200 motion-safe:ease-out',
          surfaceClassName
        )}
        style={offset !== 0 ? { transform: `translateX(${offset}px)` } : undefined}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={event => release(event, false)}
        onPointerCancel={event => release(event, true)}
        onClickCapture={onClickCapture}
        data-swipe-surface=""
      >
        {children}
      </div>
    </Element>
  );
}
