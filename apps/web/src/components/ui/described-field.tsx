'use client';

import { useId, type ReactNode } from 'react';
import { Label } from '@/components/ui/label';
import type { LucideIcon } from '@/lib/icons';

/**
 * Explain a field before its control and keep that explanation programmatically attached.
 * An `icon` stands before the label in the theme colour, decorative: the name is the label.
 */
export function DescribedField({
  label,
  description,
  icon: Icon,
  children,
}: {
  label: string;
  description: string;
  icon?: LucideIcon;
  children: (descriptionId: string) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="min-w-0 space-y-3">
      <div className="space-y-1.5">
        <Label htmlFor={`${id}-control`} className={Icon ? 'flex items-center gap-2' : undefined}>
          {Icon && <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />}
          {label}
        </Label>
        <p id={id} className="text-sm leading-relaxed text-muted-foreground">
          {description}
        </p>
      </div>
      {children(id)}
    </div>
  );
}
