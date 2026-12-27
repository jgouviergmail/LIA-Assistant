'use client';

/**
 * One choice among a few, drawn as a picture above its name: a companion, or a
 * tone where a frame is too narrow for the settings' cards.
 *
 * It says the choice as the application's option card does (`ui/option-card.tsx`):
 * the card's own edge and ground (`choiceGround`), and the same check, in its corner
 * as on the tiles of the display mode, so that the choice is never said by a colour
 * alone. What a chosen tile IS for assistive technology is the caller's, as for the
 * card: a toggle among toggles is `aria-pressed`, one value among values `aria-current`.
 *
 * The name has the tile's whole width under the picture: beside a picture, in two
 * columns of a phone, a name was cut in the middle of a word (seen at 390 px).
 */
import type { ButtonHTMLAttributes, ReactNode } from 'react';

import { ChoiceMark, choiceGround } from '@/components/ui/option-card';
import { cn } from '@/lib/utils';

export interface ChoiceTileProps extends Omit<
  ButtonHTMLAttributes<HTMLButtonElement>,
  'children' | 'aria-pressed' | 'aria-current'
> {
  selected: boolean;
  /** How the choice is announced: a toggle (`pressed`) or the current value (`current`). */
  announce?: 'pressed' | 'current';
  /** A decorative picture; the label names the tile. */
  picture: ReactNode;
  label: string;
}

export function ChoiceTile({
  selected,
  announce = 'pressed',
  picture,
  label,
  className,
  type = 'button',
  ...rest
}: ChoiceTileProps) {
  return (
    <button
      type={type}
      {...rest}
      aria-label={label}
      aria-pressed={announce === 'pressed' ? selected : undefined}
      aria-current={announce === 'current' && selected ? 'true' : undefined}
      className={cn(
        'tour-tile relative flex min-w-0 flex-col items-center rounded-lg border transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        'aria-disabled:cursor-wait motion-reduce:transition-none',
        // A tile is drawn on the tour's own ground, which is the page's.
        choiceGround(selected, 'primary'),
        className
      )}
    >
      {selected ? (
        <span data-choice-mark className="absolute right-1 top-1">
          <ChoiceMark className="mt-0 size-4" />
        </span>
      ) : null}
      <span className="tour-tile-picture" aria-hidden="true">
        {picture}
      </span>
      <span className="tour-tile-name">{label}</span>
    </button>
  );
}
