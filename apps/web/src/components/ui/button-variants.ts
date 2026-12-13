import { cva } from 'class-variance-authority';

/** Keep fixed icon paints legible when a dark icon control is hovered. */
export const DARK_ICON_BUTTON_HOVER_CLASS =
  'dark:hover:bg-[color-mix(in_srgb,var(--color-card)_75%,black)]';

/**
 * A square toggle that stays down while it is on, filled so the eye sees it: `aria-pressed` alone
 * says it to a reader only. Read from the attribute, so the look cannot drift from the state.
 */
export const PRESSED_FILL_CLASS =
  'aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-primary-foreground ' +
  'aria-pressed:hover:bg-primary/90';

/** Mark an active icon control without washing out the colored glyph in dark mode. */
export const ACTIVE_ICON_BUTTON_CLASS =
  'border-primary bg-primary/10 hover:bg-primary/15 ' +
  'dark:bg-[color-mix(in_srgb,var(--color-card)_75%,black)] ' +
  DARK_ICON_BUTTON_HOVER_CLASS;

export const buttonVariants = cva(
  'relative inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg text-sm font-semibold transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-60 aria-disabled:not-aria-busy:opacity-60 aria-disabled:not-aria-busy:cursor-not-allowed aria-busy:cursor-wait [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0 btn-scale',
  {
    variants: {
      variant: {
        // Primary - Main action (soft blue)
        default:
          'bg-primary text-primary-foreground shadow-md hover:shadow-lg hover:bg-primary/90 active:scale-[0.98]',

        // Success - Positive actions (sage green)
        success:
          'bg-success text-success-foreground shadow-md hover:shadow-lg hover:bg-success/90 active:scale-[0.98]',

        // Warning - Warnings (coral orange)
        warning:
          'bg-warning text-warning-foreground shadow-md hover:shadow-lg hover:bg-warning/90 active:scale-[0.98]',

        // Destructive - Dangerous actions (terracotta)
        destructive:
          'bg-destructive text-destructive-foreground shadow-md hover:shadow-lg hover:bg-destructive/90 active:scale-[0.98]',

        // Secondary - Secondary actions (beige)
        secondary:
          'bg-secondary text-secondary-foreground shadow-sm hover:shadow-md hover:bg-secondary/80 active:scale-[0.98]',

        // Outline - Tertiary actions
        outline:
          'border-2 border-primary/30 bg-[color:var(--lia-field-background,var(--color-background))] text-primary shadow-sm hover:bg-primary/10 hover:border-primary hover:shadow-md active:scale-[0.98]',

        // Ghost - Subtle actions
        ghost: 'hover:bg-accent/50 hover:text-accent-foreground active:scale-[0.98]',

        // Link - Links
        link: 'text-primary underline-offset-4 hover:underline',

        // Soft variants - accent text on its own 15% tint. The tint stays at
        // /15 on hover (feedback = border + shadow): darkening it to /25 drops
        // the text below WCAG AA contrast (design-contrast.guard.test.ts).
        softPrimary:
          'bg-primary/15 text-primary border-2 border-primary/25 hover:bg-primary/15 hover:border-primary/40 shadow-sm hover:shadow-md active:scale-[0.98]',

        softSuccess:
          'bg-success/15 text-success border-2 border-success/25 hover:bg-success/15 hover:border-success/40 shadow-sm hover:shadow-md active:scale-[0.98]',

        softWarning:
          'bg-warning/15 text-warning border-2 border-warning/25 hover:bg-warning/15 hover:border-warning/40 shadow-sm hover:shadow-md active:scale-[0.98]',

        // The notice banner's controls (ADR-406): near-black words on its fixed mustard, a
        // darker mustard under the pointer, the focus ring in the words' colour — the accent's
        // ring is not measured on this ground, these are (design-contrast.guard.test.ts).
        notice:
          'text-notice-foreground hover:bg-notice-hover focus-visible:ring-notice-foreground focus-visible:ring-offset-notice active:scale-[0.98]',
      },
      size: {
        default: 'h-10 px-4 py-2',
        sm: 'h-8 px-3 text-xs',
        lg: 'h-11 px-8 text-base',
        icon: 'h-10 w-10',
        // The square of a compact row, beside `sm` buttons and 32 px fields (owner rule:
        // neighbouring controls share one height).
        'icon-sm': 'h-8 w-8',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'default',
    },
  }
);
