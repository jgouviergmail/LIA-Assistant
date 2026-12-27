'use client';

/**
 * What the demonstrator has on and off, folded beside its nine rules — read from the
 * demonstrator itself (relayed with its link), never from a list somebody keeps by hand. Drawn
 * only while the demo is open: a paused demonstrator has nothing to list, and « it did not
 * answer » would be untrue of one an operator switched off.
 */

import { DemoCapabilityColumns } from '@/components/showroom/DemoCapabilityLists';
import { useDemoAvailability } from '@/hooks/useDemoAvailability';
import { ListChecks } from '@/lib/icons';

export function DemoCapabilityDetails({ summary }: { summary: string }) {
  const { state, capabilities } = useDemoAvailability();
  if (state !== 'open' || capabilities === null) return null;

  return (
    <details
      data-testid="demo-capabilities-details"
      className="rounded-lg border bg-background/60 px-4 py-3"
    >
      <summary className="flex cursor-pointer items-center gap-2 text-sm font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <ListChecks className="size-4 text-primary" aria-hidden="true" />
        {summary}
      </summary>
      <DemoCapabilityColumns capabilities={capabilities} heading="h3" />
    </details>
  );
}
