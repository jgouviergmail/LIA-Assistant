'use client';

import * as React from 'react';
import type { LucideIcon } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { FieldFrame, useFieldA11y } from './field';
import { silencedWhileHeld, useHeldDisabled } from './held-disabled';

/** The input types `readonly` applies to (HTML): the others keep changing under it. */
const READ_ONLY_TYPES: ReadonlySet<string> = new Set([
  'date',
  'datetime-local',
  'email',
  'month',
  'number',
  'password',
  'search',
  'tel',
  'text',
  'time',
  'url',
  'week',
]);

function readOnlyHolds(type: string | undefined): boolean {
  return type === undefined || READ_ONLY_TYPES.has(type);
}

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  /** A title icon before the label's words (`FieldFrame`). */
  labelIcon?: LucideIcon;
  /** What acts on the field, at the end of the label's line. */
  labelEnd?: React.ReactNode;
  error?: string;
}

const Input = React.forwardRef<HTMLInputElement, InputProps>(
  (
    {
      className,
      type,
      label,
      labelIcon,
      labelEnd,
      error,
      id,
      'aria-describedby': describedBy,
      disabled,
      readOnly,
      onFocus,
      onBlur,
      ...props
    },
    ref
  ) => {
    const { fieldId, errorId, hasError, controlProps } = useFieldA11y({ id, error, describedBy });
    // Disabled while it holds the keyboard, it keeps it, read-only, until the focus moves on —
    // where read-only holds at all: a file, a range or a colour would still change.
    const held = useHeldDisabled<HTMLInputElement>(
      readOnlyHolds(type) ? disabled : undefined,
      onFocus,
      onBlur
    );

    return (
      <FieldFrame
        label={label}
        labelIcon={labelIcon}
        labelEnd={labelEnd}
        fieldId={fieldId}
        error={error}
        errorId={errorId}
      >
        <input
          type={type}
          className={cn(
            'block h-10 w-full rounded-lg border border-input bg-[color:var(--lia-field-background,var(--color-background))] px-3 py-2 text-base shadow-sm transition-all duration-200 file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:border-primary hover:border-primary/50 disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50 md:text-sm',
            hasError &&
              'border-destructive focus-visible:ring-destructive hover:border-destructive/50',
            className
          )}
          ref={ref}
          {...controlProps}
          {...props}
          {...silencedWhileHeld(held.holding)}
          disabled={held.holding ? false : disabled}
          readOnly={held.holding || readOnly}
          aria-disabled={held.holding || props['aria-disabled']}
          onFocus={held.onFocus}
          onBlur={held.onBlur}
        />
      </FieldFrame>
    );
  }
);
Input.displayName = 'Input';

export { Input };
