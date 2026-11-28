'use client';

import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from 'react';
import { cva } from 'class-variance-authority';
import { Loader2, type LucideIcon } from '@/lib/icons';
import { cn } from '@/lib/utils';

import { useHeldPressable } from './held-disabled';

/**
 * The one chip of the application (owner rule 2026-11-24): a list filter, a view of
 * that list, a value picked among a few, a ready sentence or a quick value to apply.
 * Five chips were drawn by hand before it, at 26, 30, 32, 36 and 44 px; there are two
 * sizes now, and one corner, the control radius.
 *
 * - `regular` is a touch target (44 px), for a chip that stands alone in its row;
 * - `compact` is 36 px from `sm`, 32 px with smaller words on a phone, for a row that
 *   must hold several chips on one line (the mailbox's filters, a dialog's presets).
 *
 * `tone` says what the chip is: a choice (`neutral`, pressed when `active`) or a sentence
 * LIA offers (`suggestion`, its tint the chat's). A chip is a toggle when `active` is a
 * boolean (`aria-pressed`), a plain action otherwise.
 */
export const chipVariants = cva(
  'relative inline-flex max-w-full items-center justify-center rounded-lg border font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring aria-disabled:not-aria-busy:opacity-60 aria-disabled:not-aria-busy:cursor-not-allowed aria-busy:cursor-wait [&_svg]:pointer-events-none [&_svg]:shrink-0',
  {
    variants: {
      size: {
        regular: 'min-h-11 gap-1.5 px-3 py-2 text-sm [&_svg]:size-4',
        compact:
          'h-8 gap-1 px-2 text-[11px] [&_svg]:size-3 sm:h-9 sm:gap-1.5 sm:px-3 sm:text-xs sm:[&_svg]:size-3.5',
      },
      tone: {
        neutral: '',
        suggestion:
          'border-primary/30 bg-primary/5 text-foreground/90 hover:border-primary/50 hover:bg-primary/10',
      },
      /** `on`/`off` for a toggle, `none` for an action, which reads in the text colour. */
      state: {
        on: '',
        off: '',
        none: '',
      },
    },
    compoundVariants: [
      { tone: 'neutral', state: 'on', className: 'border-primary/40 bg-primary/10 text-primary' },
      {
        tone: 'neutral',
        state: 'off',
        className: 'border-border text-muted-foreground hover:bg-muted/60',
      },
      {
        tone: 'neutral',
        state: 'none',
        className: 'border-border text-foreground hover:bg-muted/60',
      },
      {
        tone: 'suggestion',
        state: 'on',
        className: 'border-primary/50 bg-primary/10 text-foreground hover:bg-primary/15',
      },
    ],
    defaultVariants: { size: 'regular', tone: 'neutral', state: 'none' },
  }
);

export interface FilterChipProps extends Omit<
  ButtonHTMLAttributes<HTMLButtonElement>,
  'children' | 'name'
> {
  /** Pressed or not: the chip is then a toggle (`aria-pressed`); left out, a plain action. */
  active?: boolean;
  label: ReactNode;
  icon?: LucideIcon;
  /** A decorative picture before the label, in place of an icon. */
  lead?: ReactNode;
  /** What follows the label (a chevron for a menu, a count). */
  trail?: ReactNode;
  /** The accessible name when the picture carries meaning; it contains the visible label. */
  name?: string;
  size?: 'regular' | 'compact';
  tone?: 'neutral' | 'suggestion';
  /** An answer is awaited: the chip keeps its focus and refuses a second press. */
  busy?: boolean;
  onToggle?: () => void;
}

export const FilterChip = forwardRef<HTMLButtonElement, FilterChipProps>(function FilterChip(
  {
    active,
    label,
    icon: Icon,
    lead,
    trail,
    name,
    size,
    tone,
    busy = false,
    onToggle,
    onClick,
    className,
    type = 'button',
    disabled,
    onFocus,
    onBlur,
    onPointerDown,
    onKeyDown,
    ...rest
  },
  ref
) {
  // Disabled while it holds the keyboard, it keeps it, refusing, until the focus moves on; a chip
  // opening a menu refuses the press or the key that would open it.
  const { refusing, props: held } = useHeldPressable<HTMLButtonElement>({
    disabled,
    busy,
    opensLayer: Boolean(rest['aria-haspopup']),
    onFocus,
    onBlur,
    onPointerDown,
    onKeyDown,
  });
  return (
    <button
      ref={ref}
      type={type}
      {...rest}
      {...held}
      aria-pressed={active ?? rest['aria-pressed']}
      aria-label={name ?? rest['aria-label']}
      title={name ?? rest.title}
      aria-busy={busy || undefined}
      aria-disabled={refusing || rest['aria-disabled'] || undefined}
      onClick={event => {
        if (refusing) return;
        onClick?.(event);
        onToggle?.();
      }}
      className={cn(
        chipVariants({ size, tone, state: active === undefined ? 'none' : active ? 'on' : 'off' }),
        className
      )}
    >
      {lead}
      {!lead && Icon && <Icon aria-hidden="true" />}
      {label}
      {trail}
      {busy && <Loader2 className="absolute right-0.5 !size-2.5 animate-spin" aria-hidden="true" />}
    </button>
  );
});
