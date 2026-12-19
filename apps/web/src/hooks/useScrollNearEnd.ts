'use client';

/**
 * A list drawn by slices draws the next one as its end comes near: an infinite scroll, with
 * nothing to press (owner request 2026-12-14, the feed: « plus pratique que cliquer sur
 * Afficher plus »).
 *
 * The caller places the returned ref on an empty element after its list. An
 * IntersectionObserver watches it with a bottom margin one screen high, so the next slice is
 * drawn before the reader arrives there; a keyboard or a screen reader moving through the items
 * scrolls the end into that margin the same way. The watch is re-armed whenever the drawn count
 * changes: an observer that stays intersecting calls back no more, and a screen taller than a
 * slice would otherwise stop after the first one. An engine with no observer draws on until the
 * list is whole, never stuck on its first slice.
 */
import { useEffect, useEffectEvent, useRef, type RefObject } from 'react';

/** One screen ahead: the next slice is drawn before the reader reaches the end. */
const NEAR_END_MARGIN = '0px 0px 100% 0px';

export interface ScrollNearEndOptions {
  /** Whether the list has more to draw. */
  more: boolean;
  /** How many items are drawn now: a change re-arms the watch. */
  drawn: number;
}

/**
 * @param onNear Draws the next slice.
 * @param options What is left and what is drawn.
 * @returns The ref to place on the sentinel after the list.
 */
export function useScrollNearEnd<T extends Element>(
  onNear: () => void,
  { more, drawn }: ScrollNearEndOptions
): RefObject<T | null> {
  const sentinel = useRef<T>(null);
  const near = useEffectEvent(onNear);
  useEffect(() => {
    const node = sentinel.current;
    if (!more || !node) return;
    if (typeof IntersectionObserver === 'undefined') {
      near();
      return;
    }
    const observer = new IntersectionObserver(
      entries => {
        if (entries.some(entry => entry.isIntersecting)) near();
      },
      { rootMargin: NEAR_END_MARGIN }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [more, drawn]);
  return sentinel;
}
