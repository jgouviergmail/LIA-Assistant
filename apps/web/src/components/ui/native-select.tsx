'use client';

/**
 * NativeSelect — the platform's own list, drawn as a field of the page.
 *
 * A phone's picker is the one its owner knows, so the control stays native. What it takes from
 * `Input` is everything around it: the label and its gap, the height, the ground, the corners and
 * the text, so a form reads as one column instead of two kinds of field. With neither a label nor
 * an error it is the control alone, for a line that holds it beside something else.
 */
import * as React from 'react';

import type { LucideIcon } from '@/lib/icons';
import { cn } from '@/lib/utils';

import { FieldFrame, useFieldA11y } from './field';
import { silencedWhileHeld, useHeldDisabled } from './held-disabled';

export interface NativeSelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  /** A title icon before the label's words (`FieldFrame`). */
  labelIcon?: LucideIcon;
  error?: string;
}

const NativeSelect = React.forwardRef<HTMLSelectElement, NativeSelectProps>(
  (
    {
      className,
      label,
      labelIcon,
      error,
      id,
      'aria-describedby': describedBy,
      disabled,
      onFocus,
      onBlur,
      onChange,
      ...props
    },
    ref
  ) => {
    const { fieldId, errorId, hasError, controlProps } = useFieldA11y({ id, error, describedBy });
    // Disabled while it holds the keyboard, it keeps it, refusing a choice, until the focus moves
    // on: a controlled list shows its value again once the change is ignored.
    const held = useHeldDisabled<HTMLSelectElement>(disabled, onFocus, onBlur);
    const control = (
      <select
        ref={ref}
        className={cn(
          'block h-10 w-full rounded-lg border border-input bg-[color:var(--lia-field-background,var(--color-background))] px-3 text-base shadow-sm transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:border-primary hover:border-primary/50 disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50 md:text-sm',
          hasError && 'border-destructive focus-visible:ring-destructive',
          className
        )}
        {...controlProps}
        {...props}
        {...silencedWhileHeld(held.holding)}
        disabled={held.holding ? false : disabled}
        aria-disabled={held.holding || props['aria-disabled']}
        onFocus={held.onFocus}
        onBlur={held.onBlur}
        onChange={event => {
          if (!held.holding) onChange?.(event);
        }}
      />
    );
    if (!label && !error) return control;
    return (
      <FieldFrame
        label={label}
        labelIcon={labelIcon}
        fieldId={fieldId}
        error={error}
        errorId={errorId}
      >
        {control}
      </FieldFrame>
    );
  }
);
NativeSelect.displayName = 'NativeSelect';

export { NativeSelect };
