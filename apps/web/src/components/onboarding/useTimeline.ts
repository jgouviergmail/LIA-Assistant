'use client';

/**
 * The one clock of the tour's demonstrations.
 *
 * A demonstration is a list of moments reached one after the other, written in
 * advance: nothing is fetched, nothing is asked of a model. A scene gives the
 * delay before each of its moments and draws what the moment reached shows.
 *
 * A reader who asked for less motion finds every scene at its END from the
 * first paint, and nothing plays by itself.
 */
import { useEffect, useState } from 'react';

import { prefersReducedMotion } from '@/lib/utils/motion';

type Run = string | number | undefined;

/**
 * @param delays - The wait before each moment, in milliseconds: moment `n` is reached
 * `delays[n - 1]` after moment `n - 1`.
 * @param run - What is being played; the scene starts again from its first moment when it changes.
 * @returns The moment reached, from 0 (nothing yet) to `delays.length` (the end).
 */
export function useTimeline(delays: readonly number[], run?: Run): number {
  // Read once: a preference that flips in the middle of a scene does not replay it.
  const [reduced] = useState(prefersReducedMotion);
  const end = delays.length;
  const [state, setState] = useState<{ run: Run; moment: number }>({
    run,
    moment: reduced ? end : 0,
  });
  // A new run starts over, decided while rendering: no paint shows the old scene's end.
  const playing = state.run === run ? state : { run, moment: reduced ? end : 0 };
  if (playing !== state) setState(playing);

  // The waits themselves, not the list: a scene that hands a new list at every render still
  // plays, and is not started again by it.
  const waits = delays.join(',');
  useEffect(() => {
    if (reduced || waits === '') return;
    // Every moment is given its hour when the scene starts: a slow render delays none of them.
    let hour = 0;
    const timers = waits.split(',').map((wait, index) => {
      hour += Number(wait);
      return setTimeout(
        () => setState(current => (current.run === run ? { run, moment: index + 1 } : current)),
        hour
      );
    });
    return () => timers.forEach(clearTimeout);
  }, [reduced, run, waits]);

  return Math.min(playing.moment, end);
}
