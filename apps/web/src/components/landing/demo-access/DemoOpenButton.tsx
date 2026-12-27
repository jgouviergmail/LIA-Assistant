'use client';

/**
 * « Ouvrir la démo »: the demonstrator's address, in a new tab, while it is open; the greyed
 * « Démo en pause » and a sentence saying what to do instead otherwise. While the state is being
 * read the button keeps its place and its size, inert: the address arrives with the read.
 *
 * The click is counted credential-less (`demo_live_clicked`, the funnel's upstream rung):
 * without it, « 0 signups » on the demonstrator cannot be told apart from « nobody clicked ».
 */

import { DemoPausedButton } from '@/components/demo/DemoPausedButton';
import { Button } from '@/components/ui/button';
import { useDemoAvailability } from '@/hooks/useDemoAvailability';
import { ArrowUpRight } from '@/lib/icons';
import { trackShowroomEvent } from '@/lib/product-telemetry';
import { cn } from '@/lib/utils';

interface DemoOpenButtonProps {
  label: string;
  pausedLabel: string;
  /** Said after the label to a screen reader: the link leaves the page. */
  newTabLabel: string;
  /** What to do while the demo is paused; drawn under the greyed button. */
  pausedNote?: string;
  className?: string;
}

export function DemoOpenButton({
  label,
  pausedLabel,
  newTabLabel,
  pausedNote,
  className,
}: DemoOpenButtonProps) {
  const { state, url } = useDemoAvailability();

  if (state === 'paused') {
    return (
      <div className="flex flex-col items-start gap-3">
        <DemoPausedButton label={pausedLabel} className={className} />
        {pausedNote && (
          <p className="text-sm leading-6 whitespace-pre-line text-pretty text-muted-foreground">
            {pausedNote}
          </p>
        )}
      </div>
    );
  }

  if (state === 'checking' || !url) {
    return (
      <Button
        type="button"
        size="lg"
        aria-disabled="true"
        onClick={event => event.preventDefault()}
        className={cn('gap-2', className)}
      >
        {label}
        <ArrowUpRight className="size-5" aria-hidden="true" />
      </Button>
    );
  }

  return (
    <Button asChild size="lg" className={cn('gap-2', className)}>
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        onClick={() => trackShowroomEvent('demo_live_clicked')}
      >
        {label}
        <span className="sr-only"> {newTabLabel}</span>
        <ArrowUpRight className="size-5" aria-hidden="true" />
      </a>
    </Button>
  );
}
