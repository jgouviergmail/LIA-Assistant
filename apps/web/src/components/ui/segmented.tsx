'use client';

/**
 * A few choices side by side, each label on ONE line whatever the person's font, text size
 * or language, the pressed one stated.
 *
 * A page's modes (the TV guide's four, the cinema's three, an evening's two parts, the News
 * views) are few and exclusive: every one stays in reach of a thumb, none hides behind a
 * scroll. Each cell is the application's chip (`FilterChip`), so it presses, focuses and reads
 * as every other choice does. Born in the Media section, shared since 2026-12-05 (the News
 * views wear it too, owner request): a generic primitive lives with the primitives.
 *
 * A cell is never narrower than its label, and the cells share what the row has left
 * equally. When the row cannot hold them all, it is the LAYOUT that gives way, never a
 * label: the cells go in pairs, and the second pair takes the next row (four modes on two
 * rows of two, three on two then one); a pair that cannot hold its two labels side by side
 * stacks them. Nothing is calibrated: the browser decides from the labels as they are drawn,
 * in the font and the size the person chose (measured on 2026-11-28: equal cells broke
 * « En direct » at 320 px; a serif font or the largest text still broke two-word labels in
 * Spanish and Italian; the largest text cut Italian's fourth mode at the screen's edge).
 * The geometry is proven in the browser (`dashboard-media.spec.ts`).
 */

import { FilterChip } from '@/components/ui/filter-chip';
import { cn } from '@/lib/utils';

export interface Segment<T extends string> {
  value: T;
  label: string;
}

interface SegmentedProps<T extends string> {
  /** The group's name, already translated. */
  label: string;
  segments: readonly Segment<T>[];
  /** The pressed choice; `null` while it is not known yet (the person's default view). */
  value: T | null;
  onChange: (value: T) => void;
  /** `regular` is a touch target; `compact` sits beside another control. */
  size?: 'regular' | 'compact';
  /** The row's place in its parent: its width, how it grows. */
  className?: string;
}

/** The cells two by two, in their order: the unit that moves to the next row. */
function pairsOf<T>(items: readonly T[]): T[][] {
  const pairs: T[][] = [];
  for (let index = 0; index < items.length; index += 2) {
    pairs.push(items.slice(index, index + 2));
  }
  return pairs;
}

export function Segmented<T extends string>({
  label,
  segments,
  value,
  onChange,
  size = 'regular',
  className,
}: SegmentedProps<T>) {
  return (
    <div
      role="group"
      aria-label={label}
      data-cells={segments.length}
      className={cn('flex flex-wrap gap-1.5', className)}
    >
      {pairsOf(segments).map(pair => (
        // A pair grows with its number of cells, so that every cell gets the same share; it
        // is never narrower than its two labels side by side, unless the row itself is.
        <div
          key={pair[0].value}
          className={cn(
            'flex min-w-fit basis-0 flex-wrap gap-1.5',
            pair.length === 2 ? 'grow-[2]' : 'grow'
          )}
        >
          {pair.map(segment => (
            <FilterChip
              key={segment.value}
              size={size}
              active={segment.value === value}
              label={segment.label}
              onToggle={() => onChange(segment.value)}
              // Never narrower than its label: a label never wraps, the row gives way. A
              // regular cell may come down to a narrow padding, the row's leftover shared on
              // top of it; a compact one keeps the chip's own, beside the control it sits by.
              className={cn(
                'min-w-max flex-1 basis-0 text-center leading-tight',
                size === 'regular' ? 'px-1.5' : 'h-auto min-h-8 py-1 sm:min-h-9'
              )}
            />
          ))}
        </div>
      ))}
    </div>
  );
}
