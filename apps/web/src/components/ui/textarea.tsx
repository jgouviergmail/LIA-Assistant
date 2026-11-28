'use client';

import * as React from 'react';
import { useTranslation } from 'react-i18next';
import { languageOf } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';
import { FieldFrame, useFieldA11y } from './field';
import { silencedWhileHeld, useHeldDisabled } from './held-disabled';

export interface TextareaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  /** What acts on the field, at the end of the label's line. */
  labelEnd?: React.ReactNode;
  error?: string;
}

const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  (
    {
      className,
      label,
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
    // Disabled while it holds the keyboard, it keeps it, read-only, until the focus moves on.
    const held = useHeldDisabled<HTMLTextAreaElement>(disabled, onFocus, onBlur);

    return (
      <FieldFrame
        label={label}
        labelEnd={labelEnd}
        fieldId={fieldId}
        error={error}
        errorId={errorId}
      >
        <textarea
          className={cn(
            'flex min-h-[80px] w-full rounded-lg border border-input bg-[color:var(--lia-field-background,var(--color-background))] px-3 py-2 text-base shadow-sm transition-all duration-200 placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:border-primary hover:border-primary/50 disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50 md:text-sm resize-y',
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
Textarea.displayName = 'Textarea';

/** From this share of its bound, a long field says how much of it the text uses. */
const NEAR_LIMIT = 0.8;

/**
 * Under a long field: how much of its bound the text uses once near it, and that a paste was cut.
 * The line stays mounted, empty, so its announcement is heard when it fills.
 */
function TextLimit({
  id,
  length,
  max,
  cut,
}: {
  id: string;
  length: number;
  max: number;
  cut: boolean;
}) {
  const { t, i18n } = useTranslation();
  const lng = languageOf(i18n.language);
  const near = length >= max * NEAR_LIMIT;
  return (
    <p
      id={id}
      aria-live="polite"
      className={cn(
        'text-xs',
        cut ? 'text-warning' : 'text-muted-foreground',
        !cut && !near && 'sr-only'
      )}
    >
      {cut
        ? t('common.textLimit.cut', { max: formatNumber(max, lng) })
        : near
          ? t('common.textLimit.count', {
              length: formatNumber(length, lng),
              max: formatNumber(max, lng),
            })
          : null}
    </p>
  );
}

export interface LimitedTextareaProps extends TextareaProps {
  /** The bound the server enforces, as the workspace publishes it. */
  maxLength: number;
  value: string;
}

/**
 * A text area for a text a person may paste at length (owner rule 2026-11-24: a vocabulary list,
 * a written text setting a scene). A browser cuts a paste past `maxLength` in silence, so the end of
 * a pasted text would be lost unseen: this field says how much of its bound it holds near the
 * bound, and says when a paste was cut, both announced politely and described on the control.
 */
export const LimitedTextarea = React.forwardRef<HTMLTextAreaElement, LimitedTextareaProps>(
  ({ maxLength, value, onPaste, label, id, 'aria-describedby': describedBy, ...props }, ref) => {
    const limitId = React.useId();
    const [cut, setCut] = React.useState(false);
    return (
      <div className="min-w-0 space-y-1.5">
        {/* The caller names the field: its label, its id for an outer label, or an aria name. */}
        <Textarea
          ref={ref}
          label={label}
          id={id}
          value={value}
          maxLength={maxLength}
          aria-describedby={describedBy ? `${describedBy} ${limitId}` : limitId}
          onPaste={event => {
            const field = event.currentTarget;
            const end = field.selectionEnd ?? field.value.length;
            const start = field.selectionStart ?? field.value.length;
            const pasted = event.clipboardData.getData('text').length;
            setCut(field.value.length - (end - start) + pasted > maxLength);
            onPaste?.(event);
          }}
          {...props}
        />
        <TextLimit id={limitId} length={value.length} max={maxLength} cut={cut} />
      </div>
    );
  }
);
LimitedTextarea.displayName = 'LimitedTextarea';

export { Textarea };
