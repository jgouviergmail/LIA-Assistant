import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

/**
 * A handful of named figures of the JEV screen: tiles side by side from `sm` up, one
 * row each on a phone, where three tiles left an amount no room for its unit (measured
 * at 320 px: « 0,0004 » on one line, « € » on the next).
 */
export function JevFigures({ children }: { children: ReactNode }) {
  return <dl className="grid grid-cols-1 gap-2 sm:grid-cols-3">{children}</dl>;
}

/** One figure; `ground` is the ground it stands ON, so the tile takes the other one. */
export function JevFigure({
  label,
  ground,
  children,
}: {
  label: string;
  ground: 'card' | 'background';
  children: ReactNode;
}) {
  return (
    <div
      className={cn(
        'flex items-baseline justify-between gap-3 rounded-lg border border-border px-3 py-2',
        'sm:block sm:p-2 sm:text-center',
        ground === 'card' ? 'bg-background' : 'bg-card'
      )}
    >
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium tabular-nums">{children}</dd>
    </div>
  );
}
