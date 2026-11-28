'use client';

/**
 * RowSelect — the checkbox that puts one list row in a selection (ADR-259).
 *
 * A 44 px target around the native 16 px box: the label is part of the target
 * (WCAG 2.5.8, see `checkbox.tsx` for why no pseudo-element), and its visually
 * hidden text is the checkbox's name. The name comes translated from the caller
 * and states WHICH row it selects; this primitive resolves no string (ADR-206).
 * The negative margins centre the box on a row's first text line without
 * pushing the row's content.
 */

import { Checkbox } from '@/components/ui/checkbox';
import { cn } from '@/lib/utils';

export interface RowSelectProps {
  checked: boolean;
  onToggle: () => void;
  /** The checkbox's accessible name, naming the row (already translated). */
  label: string;
  className?: string;
}

export function RowSelect({ checked, onToggle, label, className }: RowSelectProps) {
  return (
    <label
      className={cn(
        '-my-2.5 -ml-2.5 flex size-11 shrink-0 cursor-pointer items-center justify-center',
        className
      )}
    >
      <Checkbox checked={checked} onChange={onToggle} />
      <span className="sr-only">{label}</span>
    </label>
  );
}
