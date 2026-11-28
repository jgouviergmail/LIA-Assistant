'use client';

/**
 * A native list that never cuts the choice it shows, in a row that gives way instead.
 *
 * A native list draws the chosen option and clips what does not fit, without an ellipsis:
 * beside the AI corner and « Filters » the cinema's selection list cut « Sorties de la
 * semaine », « Estrenos de la semana » or « Uscite della settimana » on most phones, and even
 * « Now showing » at 320 px (measured on 2026-11-28). Here the row reserves the width of the
 * CHOSEN option, measured by the browser itself on an invisible twin holding that one option
 * (the same arrow, padding and font, whatever the person's font and text size): a flex row
 * that cannot hold it beside its neighbours sends them to the next row, never the label off.
 *
 * The twin is out of the page's semantics (`aria-hidden`, `inert`, never focused) and paints
 * nothing (`invisible`); the list a person uses is the first one, whole.
 */

import type { ReactNode } from 'react';

import { NativeSelect, type NativeSelectProps } from '@/components/ui/native-select';
import { cn } from '@/lib/utils';

interface FittedSelectProps extends Omit<NativeSelectProps, 'label' | 'error' | 'children'> {
  /** The label of the option shown now, which the row must hold whole. */
  chosen: string;
  /** The list's options. */
  children: ReactNode;
  /** The list's place in its row (its growth): the row's item is the wrapper. */
  className?: string;
  /** The list's own width beyond the phone (`sm:w-64`). */
  selectClassName?: string;
}

export function FittedSelect({
  chosen,
  children,
  className,
  selectClassName,
  ...props
}: FittedSelectProps) {
  return (
    // `min-w-min`: the visible list, sized in percent, gives no minimum of its own (a form
    // control shrinks); the twin's width, the chosen option drawn whole, is the minimum.
    <div className={cn('grid min-w-min', className)}>
      <NativeSelect {...props} className={cn('col-start-1 row-start-1', selectClassName)}>
        {children}
      </NativeSelect>
      <NativeSelect
        aria-hidden="true"
        inert
        tabIndex={-1}
        className="pointer-events-none invisible col-start-1 row-start-1 w-auto"
      >
        <option>{chosen}</option>
      </NativeSelect>
    </div>
  );
}
