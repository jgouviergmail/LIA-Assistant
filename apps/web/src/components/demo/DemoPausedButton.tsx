'use client';

/**
 * The greyed « Démo en pause » (owner, 2026-12-20: short, and true whatever the cause — the
 * demonstrator switched off, silent or out of its day's capacity). Every way into the demo shows
 * it in place of its link, at the same size.
 */

import type { ComponentProps } from 'react';

import { Button } from '@/components/ui/button';
import { PlayCircle } from '@/lib/icons';
import { cn } from '@/lib/utils';

interface DemoPausedButtonProps {
  label: string;
  size?: ComponentProps<typeof Button>['size'];
  className?: string;
}

export function DemoPausedButton({ label, size = 'lg', className }: DemoPausedButtonProps) {
  return (
    <Button
      type="button"
      variant="outline"
      size={size}
      aria-disabled="true"
      // Kept focusable (aria-disabled, not disabled) so a keyboard or screen-reader visitor
      // meets the pause too; the click itself does nothing.
      onClick={event => event.preventDefault()}
      className={cn('cursor-not-allowed gap-2 opacity-60', className)}
    >
      <PlayCircle className="size-5" aria-hidden="true" />
      {label}
    </Button>
  );
}
