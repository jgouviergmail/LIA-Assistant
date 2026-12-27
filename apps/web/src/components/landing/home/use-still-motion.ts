'use client';

/**
 * Whether the home page's moving parts must hold still: the visitor's system asks for less
 * motion, or the site's own pause is on (WCAG 2.2.2, `lib/landing/motion-pause.ts`). The
 * rotating title and the replayed days then show their complete content, unmoving.
 */

import { useSyncExternalStore } from 'react';

import { useMediaQuery } from '@/hooks/useMediaQuery';
import { isMotionPaused, subscribeMotion } from '@/lib/landing/motion-pause';

/**
 * Read both stillness sources.
 *
 * @returns True when nothing on the home page may move on its own.
 */
export function useStillMotion(): boolean {
  const reduced = useMediaQuery('(prefers-reduced-motion: reduce)');
  const paused = useSyncExternalStore(subscribeMotion, isMotionPaused, () => false);
  return reduced || paused;
}
