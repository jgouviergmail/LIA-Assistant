'use client';

import * as React from 'react';
import * as LabelPrimitive from '@radix-ui/react-label';
import type { LucideIcon } from '@/lib/icons';
import { cn } from '@/lib/utils';

/**
 * The icon a title leads with: before its words, in the theme colour, never read.
 *
 * A title always carries an icon and a title icon is never grey (owner rule
 * 2026-08-05); every filter's title wears one too (owner request 2026-12-18). It
 * decorates: the title's name stays its words alone.
 */
export function TitleIcon({ icon: Icon }: { icon: LucideIcon }) {
  return <Icon className="size-3.5 shrink-0 text-primary" aria-hidden="true" />;
}

export interface LabelProps extends React.ComponentPropsWithoutRef<typeof LabelPrimitive.Root> {
  /** A title icon before the words (`TitleIcon`): the label then lays its row out. */
  icon?: LucideIcon;
}

const Label = React.forwardRef<React.ElementRef<typeof LabelPrimitive.Root>, LabelProps>(
  ({ className, icon, children, ...props }, ref) => (
    <LabelPrimitive.Root
      ref={ref}
      className={cn(
        // `block`, never inline: vertical margins are ignored on inline elements,
        // so every `space-y-*` label->control gap silently rendered ~3px whatever
        // its value (measured in-browser 2026-08-05). Flex/grid rows are safe:
        // their items are blockified by the container, and tailwind-merge lets a
        // caller's `flex` win over this base.
        'block text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70',
        icon && 'flex items-center gap-1.5',
        className
      )}
      {...props}
    >
      {icon && <TitleIcon icon={icon} />}
      {children}
    </LabelPrimitive.Root>
  )
);
Label.displayName = LabelPrimitive.Root.displayName;

export { Label };
