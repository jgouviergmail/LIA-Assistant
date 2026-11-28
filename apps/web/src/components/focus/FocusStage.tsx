'use client';

import type { ReactNode } from 'react';

import { cn } from '@/lib/utils';
import type { Language } from '@/i18n/settings';
import { FocusJourney } from './FocusJourney';

/**
 * One frame for the three moments of a session: its journey, the moment's own
 * card, and what stands beside it once the frame has the room.
 *
 * The room is the frame's own, never the window's: the same workspace opens in
 * the dashboard's rail and in a panel of the World, where a wide window says
 * nothing of the width left to it.
 */
export function FocusStage({
  step,
  lng,
  aside,
  children,
}: {
  step: 0 | 1 | 2;
  lng: Language;
  /** Optional help shown beside the moment in a wide frame, below it otherwise. */
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="@container space-y-5">
      <FocusJourney step={step} lng={lng} />
      <div
        className={cn(
          'grid items-start gap-5',
          aside && '@6xl:grid-cols-[minmax(0,1fr)_minmax(0,24rem)]'
        )}
      >
        <div className="min-w-0 space-y-5">{children}</div>
        {aside && <div className="min-w-0 space-y-5">{aside}</div>}
      </div>
    </div>
  );
}
