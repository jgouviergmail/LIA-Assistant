'use client';

/**
 * « Voir LIA en action »: the way into the demo page while the demonstrator is open, a
 * greyed « Démo en pause » otherwise (owner, 2026-12-20: short, and true whatever the
 * cause). While the state is being read the link stays, so the first paint never shows a
 * pause the demonstrator does not have.
 */

import Link from 'next/link';
import type { ComponentProps } from 'react';

import { DemoPausedButton } from '@/components/demo/DemoPausedButton';
import { Button } from '@/components/ui/button';
import { useDemoAvailability } from '@/hooks/useDemoAvailability';
import { PlayCircle } from '@/lib/icons';
import { cn } from '@/lib/utils';

interface DemoCallToActionProps {
  /** The demo page, already localized. */
  href: string;
  /** The label of the way in. */
  label: string;
  /** The label of the greyed state. */
  pausedLabel: string;
  variant?: ComponentProps<typeof Button>['variant'];
  size?: ComponentProps<typeof Button>['size'];
  className?: string;
}

export function DemoCallToAction({
  href,
  label,
  pausedLabel,
  variant = 'default',
  size = 'lg',
  className,
}: DemoCallToActionProps) {
  const { state } = useDemoAvailability();

  if (state === 'paused') {
    return <DemoPausedButton label={pausedLabel} size={size} className={className} />;
  }

  return (
    <Button asChild variant={variant} size={size} className={cn('gap-2', className)}>
      <Link href={href}>
        <PlayCircle className="size-5" aria-hidden="true" />
        {label}
      </Link>
    </Button>
  );
}
